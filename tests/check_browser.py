"""Run via uv run --no-project --with playwright python tests/check_browser.py."""
import base64
import json
import os
import subprocess
import tempfile
import time
import wave
from pathlib import Path

from playwright.sync_api import sync_playwright


def accept_leaving(dialog):
    """Reloading during an interview asks first. Other dialogs are accepted by the step that expects them."""
    if dialog.type == "beforeunload":
        dialog.accept()


def check_native(browser, port, provider):
    page = browser.new_page(permissions=["microphone"], viewport={"width": 375, "height": 840})
    errors, answers = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda req: answers.append(req.post_data_json) if req.url.endswith("/answer") else None)
    page.set_default_timeout(8000)
    page.on("dialog", accept_leaving)

    def wait_for_event(condition):
        deadline = time.monotonic() + 8
        while not page.evaluate(condition):
            assert time.monotonic() < deadline, (condition, errors, page.inner_text("#heard"))
            page.wait_for_timeout(50)

    page.add_init_script("""
        window.sent = [];
        const capture = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
        navigator.mediaDevices.getUserMedia = async options => {
          const stream = await capture(options);
          window.captureTrack = stream.getAudioTracks()[0];
          return stream;
        };
        window.stoppedSources = 0;
        const stop = AudioBufferSourceNode.prototype.stop;
        AudioBufferSourceNode.prototype.stop = function(...args){
          window.stoppedSources++;
          return stop.apply(this,args);
        };
        window.receive = event => transport.onmessage({data:JSON.stringify(event)});
        class Transport {
          constructor(){window.transport=this; this.bufferedAmount=0;}
          send(data){sent.push(JSON.parse(data));}
          close(){}
        }
        window.WebSocket = class extends Transport {
          constructor(){super(); setTimeout(()=>this.onopen(),0);}
        };
        window.RTCPeerConnection = class {
          addTrack(track){window.track=track;}
          createDataChannel(){return new Transport();}
          createOffer(){return {sdp:"v=0 offer"};}
          setLocalDescription(offer){this.localDescription=offer;}
          setRemoteDescription(){receive({type:"session.created"});}
          close(){}
        };
    """)
    page.goto(f"http://127.0.0.1:{port}")
    page.select_option("#mode", provider)
    page.click(".hero a")
    assert page.input_value("#preferences [name=mode]") == provider
    page.select_option("[name=interviewer]", "male")
    page.click("#preferences button.primary")
    assert "Daniel" in page.inner_text("#interviewer") and "Male voice" in page.inner_text("#interviewer")
    page.check("[name=consent]")
    page.click("#ready button")
    if provider == "gemini":
        wait_for_event("sent.some(m=>m.setup)")
        page.evaluate("receive({setupComplete:{}})")
        wait_for_event("sent.some(m=>m.realtimeInput?.audio?.data)")
        page.evaluate("""receive({serverContent:{modelTurn:{parts:[
            {inlineData:{data:btoa(String.fromCharCode(0,0).repeat(24000))}}]}}})""")
        page.evaluate("receive({serverContent:{interrupted:true}})")
        assert page.evaluate("stoppedSources > 0")
    page.wait_for_selector("#mute")
    page.click("#mute")
    assert page.evaluate("!captureTrack.enabled")
    page.click("#mute")
    # A dropped transport reconnects by itself instead of leaving the candidate on a Disconnected screen.
    page.evaluate("transport.onclose()")
    page.locator("#connection", has_text="Reconnecting").wait_for()
    if provider == "gemini":
        wait_for_event("sent.filter(m=>m.setup).length === 2")
        page.evaluate("receive({setupComplete:{}})")
    page.wait_for_selector("#mute")
    assert page.inner_text("#connection") == "Online" and not answers
    if provider == "openai":
        page.evaluate("""receive({type:"response.done",response:{output:[
            {type:"function_call",name:"next_turn",call_id:"turn1"}]}})""")
        page.evaluate("""receive({type:"conversation.item.input_audio_transcription.completed",
                        item_id:"answer1",transcript:"I build web applications."})""")
        wait_for_event("sent.some(m=>m.item?.call_id==='turn1')")
    else:
        page.evaluate("""receive({serverContent:{inputTranscription:{text:"I build web applications."}},
                        toolCall:{functionCalls:[{id:"turn1",name:"next_turn"},{id:"turn1",name:"next_turn"}]}})""")
        wait_for_event("sent.some(m=>m.toolResponse)")
    assert [a["text"] for a in answers] == ["I build web applications."]
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.reload()
    page.wait_for_selector("#reconnect")
    assert page.evaluate("!window.captureTrack")
    page.click("#reconnect")
    if provider == "gemini":
        wait_for_event("sent.some(m=>m.setup)")
        page.evaluate("receive({setupComplete:{}})")
    page.wait_for_selector("#mute")
    assert len(answers) == 1
    context = page.evaluate("""() => {
        const msg = sent.find(m => m.item?.content || m.clientContent);
        const text = msg.item?.content[0].text || msg.clientContent.turns[0].parts[0].text;
        return JSON.parse(text.slice(text.indexOf("{")));
    }""")
    assert len(context["plan"]) == 6
    assert context["phase"] == "warmup" and not context["choices"]  # greeting answered, introduction is next
    if provider == "openai":
        page.evaluate("""receive({type:"response.done",response:{output:[
            {type:"function_call",name:"next_turn",call_id:"turn1b"}]}})""")
        page.evaluate("""receive({type:"conversation.item.input_audio_transcription.completed",
                        item_id:"answer1b",transcript:"I am a web developer who likes testing."})""")
        wait_for_event("sent.some(m=>m.item?.call_id==='turn1b')")
    else:
        page.evaluate("""receive({serverContent:{inputTranscription:{text:"I am a web developer who likes testing."}},
                        toolCall:{functionCalls:[{id:"turn1b",name:"next_turn"}]}})""")
        wait_for_event("sent.some(m=>m.toolResponse)")
    assert len(answers) == 2
    room = page.inner_text("#interview").lower()
    assert "background" not in page.inner_text(".roomBar").lower() and "technical ·" not in room  # stages are not shown
    example = "What did you learn from the dashboard?"
    if provider == "openai":
        page.evaluate("""receive({type:"conversation.item.input_audio_transcription.completed",
                        item_id:"answer2",transcript:"I built a dashboard to track deployments."})""")
        page.evaluate("""receive({type:"response.done",response:{status:"completed",output:[
            {type:"function_call",name:"next_turn",call_id:"turn2",arguments:JSON.stringify({
                move:"probe",question:"What did you learn from the dashboard?",anchor:"dashboard"})}]}})""")
        wait_for_event("sent.some(m=>m.item?.call_id==='turn2')")
    else:
        page.evaluate("""receive({serverContent:{inputTranscription:{text:"I built a dashboard to track deployments."}},
                        toolCall:{functionCalls:[{id:"turn2",name:"next_turn",args:{
                            move:"probe",question:"What did you learn from the dashboard?",anchor:"dashboard"}}]}})""")
        wait_for_event("sent.filter(m=>m.toolResponse).length === 2")
    assert answers[-1]["probe"] == example
    assert example in page.inner_text("#question")
    check_people(page, provider, wait_for_event)
    check_subtitles(page, provider, wait_for_event)
    check_silence(page, provider, answers, wait_for_event)
    check_long_answer(page, provider, answers, wait_for_event)
    # The room shows what each side said, and has no Skip button: declining is understood from the words.
    assert not page.locator("#skip").count()
    if provider == "gemini":
        # What you say is not echoed on screen. It is kept for the report's full conversation.
        page.evaluate("receive({serverContent:{inputTranscription:{text:'and I also wrote tests'}}})")
        assert not page.locator("#you").count() and "also wrote tests" not in page.inner_text("#captions")
    # Captions can be switched off while the interviewer speaks, but never while the question cannot be heard.
    page.click("#captionsToggle")
    assert page.is_visible("#captionsOff") and not page.locator("#question").count()
    page.click("#captionsToggle")
    assert page.inner_text("#question")
    # Controls are icon-only with a tooltip as their name, and there is no switch to text.
    assert page.get_attribute("#stop", "aria-label") == "End interview" and not page.inner_text("#stop").strip()
    assert page.get_attribute("#captionsToggle", "data-tip") == "Turn captions off"
    assert not page.locator("#typeInstead").count()
    # End asks first. Keeping going leaves the interview untouched; confirming ends it.
    page.click("#stop")
    assert page.is_visible("dialog.confirm")
    page.click("#confirmCancel")
    assert not page.is_visible("dialog.confirm") and page.is_visible("#stop")
    page.click("#stop")
    page.keyboard.press("Escape")
    assert not page.is_visible("dialog.confirm")
    page.click("#stop")
    page.click("#confirmOk")
    page.wait_for_selector("#complete")
    assert page.evaluate("captureTrack.readyState==='ended'")
    assert not errors, errors
    print(f"Native voice adapter passed for {provider}")
    page.close()


def speak(page, provider, text, turn):
    """The provider believes the turn ended: a transcript and a tool call."""
    if provider == "openai":
        page.evaluate("""([text,id])=>{
            receive({type:"conversation.item.input_audio_transcription.completed",item_id:"item-"+id,transcript:text});
            receive({type:"response.done",response:{status:"completed",output:[
                {type:"function_call",name:"next_turn",call_id:id,arguments:'{"move":"advance"}'}]}});}""", [text, turn])
    else:
        page.evaluate("""([text,id])=>receive({serverContent:{inputTranscription:{text}},
            toolCall:{functionCalls:[{id,name:"next_turn",args:{move:"advance"}}]}})""", [text + " ", turn])


def check_people(page, provider, wait_for_event):
    """Two tiles side by side, and the audio itself lights up the side that is talking."""
    boxes = [page.locator(f".person.{side}").bounding_box() for side in ("interviewer", "candidate")]
    assert boxes[0]["y"] == boxes[1]["y"] and boxes[0]["x"] + boxes[0]["width"] <= boxes[1]["x"]
    assert page.inner_text(".person.interviewer strong") == "Daniel" and "I'm Daniel," not in page.inner_text(".person.candidate")
    assert page.locator(".person.candidate .icon").count() == 1  # no name yet, so no initials from the sample profile
    talking = "document.querySelector('.person.%s').hasAttribute('data-talking')"
    wait_for_event("!" + talking % "interviewer")
    if provider == "gemini":
        page.evaluate("""() => {
            const tone = new Int16Array(24000), bytes = new Uint8Array(tone.buffer);
            for (let i = 0; i < tone.length; i++) for (const hz of [150,300,600,900,1400,2100,3000])
                tone[i] += 4000 * Math.sin(2 * Math.PI * hz * i / 24000);
            let text = ""; for (const b of bytes) text += String.fromCharCode(b);
            receive({serverContent:{modelTurn:{parts:[{inlineData:{data:btoa(text)}}]}}});
        }""")
        wait_for_event(talking % "interviewer")
        assert not page.evaluate(talking % "candidate")
        wait_for_event("!" + talking % "interviewer")


def check_subtitles(page, provider, wait_for_event):
    """The subtitle follows the words the provider is actually speaking, and only as fast as they are heard."""
    said = """(() => { const e = document.querySelector('#subtitle span').cloneNode(true);
        e.querySelector('em')?.remove(); return e.innerText.trim(); })()"""
    whole = "document.querySelector('#subtitle').innerText.trim()"
    if provider == "openai":
        for piece in ("Right, thanks", " for that. Now tell", " me about your dash", "board project."):
            page.evaluate("d=>receive({type:'response.output_audio_transcript.delta',delta:d})", piece)
        assert page.evaluate(said) == ""  # the text is here but nothing has been heard yet
        page.evaluate("receive({type:'output_audio_buffer.started'})")
    else:
        for piece in ("Right, thanks", " for that. Now tell", " me about your dash", "board project."):
            page.evaluate("""d=>receive({serverContent:{outputTranscription:{text:d},modelTurn:{parts:[
                {inlineData:{data:btoa(String.fromCharCode(1,0).repeat(19200))}}]}}})""", piece)  # 0.8 s of audio each
    page.wait_for_timeout(500)
    assert page.evaluate(whole) == "Right, thanks for that." and page.evaluate(said).startswith("Right,")
    assert page.evaluate(said) != "Right, thanks for that."
    wait_for_event(whole + " === 'Now tell me about your dashboard project.'")
    wait_for_event(said + " === 'Now tell me about your dashboard project.'")
    if provider == "openai":
        page.evaluate("receive({type:'output_audio_buffer.stopped'})")
    wait_for_event(whole + " === document.querySelector('#question p:last-child').textContent")


def check_silence(page, provider, answers, wait_for_event):
    """Five quiet seconds bring a short nudge, ten the next question. A dead microphone is reported, never skipped past."""
    count, asked = len(answers), page.inner_text("#question")
    page.locator("#sound.on", has_text="Go ahead when you are ready").wait_for(timeout=5000)
    line = "I'm listening. Go ahead when you're ready."
    deadline = time.monotonic() + 7
    while not page.evaluate("line => sent.some(m => JSON.stringify(m).includes(line))", line):
        assert time.monotonic() < deadline, "no spoken nudge"
        page.wait_for_timeout(100)
    assert len(answers) == count and page.inner_text("#question") == asked
    if provider == "openai":
        page.evaluate("receive({type:'output_audio_buffer.started'}); receive({type:'output_audio_buffer.stopped'})")
        page.wait_for_timeout(3500)
        assert len(answers) == count
        wait_for_event("document.querySelector('#question').textContent !== " + json.dumps(page.locator("#question").text_content()))
        assert len(answers) == count + 1 and answers[-1]["silent"] is True
        page.evaluate("receive({type:'output_audio_buffer.started'}); receive({type:'output_audio_buffer.stopped'})")
    else:
        page.evaluate("""receive({serverContent:{modelTurn:{parts:[
            {inlineData:{data:btoa(String.fromCharCode(1,0).repeat(4800))}}]}}})""")
        page.wait_for_timeout(7500)  # the test microphone sends pure silence
        assert "No sound is coming from your microphone" in page.inner_text("#heard")
        assert len(answers) == count and page.inner_text("#question") == asked


def check_long_answer(page, provider, answers, wait_for_event):
    """A long answer with thinking pauses is one answer, and nothing in the room moves when the question changes."""
    layout = """JSON.stringify([".people",".person.candidate .portrait","#captions",".controls"].map(s=>{
        const e=document.querySelector(s); return [Math.round(e.offsetLeft),Math.round(e.offsetTop),e.offsetWidth,e.offsetHeight];}))"""
    before, count = page.evaluate(layout), len(answers)
    asked = page.inner_text("#question")
    speak(page, provider, "I chose Next.js for the front end and for caching", "long1")
    page.wait_for_timeout(2600)  # past the normal wait, but the sentence is unfinished
    assert len(answers) == count and page.inner_text("#question") == asked
    speak(page, provider, "I used Redis and BullMQ for background jobs.", "long2")
    page.wait_for_timeout(1200)
    assert len(answers) == count  # a short pause after a finished sentence is not the end either
    wait_for_event("document.querySelector('#question').innerText !== " + repr(asked).replace("\\n", "\\n"))
    assert len(answers) == count + 1 and not answers[-1]["continued"]
    assert answers[-1]["text"] == "I chose Next.js for the front end and for caching I used Redis and BullMQ for background jobs."
    assert page.evaluate(layout) == before, (before, page.evaluate(layout))
    # Subtitles: no bubble or name, one short piece while the interviewer speaks, then the question stays up.
    full = page.locator("#question").bounding_box()
    assert full["width"] <= 1 and full["height"] <= 1  # the full text is for screen readers only, never a second subtitle
    assert not page.locator("#captions .bubble, #captions .who, #captions .badge").count()
    page.wait_for_timeout(2600)
    assert page.inner_text("#subtitle").strip() == page.evaluate("[...document.querySelectorAll('#question p')].at(-1).textContent")
    # Still talking when the next question starts: the words go to the last answer and the question is asked again.
    question = page.evaluate("[...document.querySelectorAll('#question p')].at(-1).textContent")
    if provider == "openai":
        page.evaluate("receive({type:'output_audio_buffer.started'})")
        page.evaluate("receive({type:'input_audio_buffer.speech_started'})")
        page.evaluate("receive({type:'input_audio_buffer.speech_stopped'})")
    else:
        page.evaluate("""receive({serverContent:{modelTurn:{parts:[
            {inlineData:{data:btoa(String.fromCharCode(0,0).repeat(24000))}}]}}})""")
        page.evaluate("receive({serverContent:{interrupted:true}})")
    speak(page, provider, "The queue also sends the emails.", "long3")
    wait_for_event("document.querySelector('#question').innerText.includes('Thanks for adding that')")
    assert answers[-1]["continued"] is True and question in page.inner_text("#question")
    assert page.evaluate(layout) == before


def start_server():
    python = Path(".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")
    return subprocess.Popen([str(python), "tests/test_web.py"], env=dict(os.environ, PYTHONPATH="src"),
                            stdout=subprocess.PIPE, text=True)


def check():
    server = start_server()
    try:
        port = int(server.stdout.readline())
        with sync_playwright() as runtime:
            # Chrome's own fake microphone beeps all the time, which counts as someone still talking.
            silence = Path(tempfile.mkdtemp()) / "silence.wav"
            with wave.open(str(silence), "wb") as file:
                file.setnchannels(1), file.setsampwidth(2), file.setframerate(16000), file.writeframes(bytes(64000))
            browser = runtime.chromium.launch(channel="chrome", headless=True, args=[
                "--use-fake-device-for-media-stream", f"--use-file-for-fake-audio-capture={silence}"])
            for provider in ("openai", "gemini"):
                check_native(browser, port, provider)
            for width in (375, 768, 1280):
                if width != 375:
                    # The app allows 60 requests a minute. A fresh server keeps each journey independent of the last.
                    server.terminate()
                    server.wait(timeout=10)
                    server = start_server()
                    port = int(server.stdout.readline())
                page = browser.new_page(viewport={"width": width, "height": 840})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.set_default_timeout(8000)
                page.on("dialog", accept_leaving)
                page.goto(f"http://127.0.0.1:{port}")
                page.wait_for_selector("#root #dashboard")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert page.evaluate("scrollY === 0")
                if width == 1280:
                    page.click('aside a[href="#settings"]')
                    page.fill("[name=displayName]", "Test Candidate")
                    page.fill("[name=duration]", "25")
                    page.click("#options button")
                    page.click('nav a[href="#profile"]')
                    assert page.inner_text("#profile .username") == "Test Candidate"
                    # A wide photo is cropped to a small square, kept in the tab and shown in the app.
                    photo = page.evaluate("""() => { const c = document.createElement("canvas"); c.width = 900; c.height = 500;
                        c.getContext("2d").fillRect(0, 0, 900, 500); return c.toDataURL("image/png").split(",")[1]; }""")
                    page.set_input_files("#photo", {"name": "me.png", "mimeType": "image/png", "buffer": base64.b64decode(photo)})
                    page.locator("#status", has_text="Photo saved").wait_for()
                    assert page.evaluate("""async () => { const i = document.querySelector("#profile img.avatar");
                        await i.decode(); return [i.naturalWidth, i.naturalHeight]; }""") == [320, 320]
                    assert page.evaluate("JSON.parse(sessionStorage.options).photo.length") < 60000
                    page.set_input_files("#photo", {"name": "me.gif", "mimeType": "image/gif", "buffer": b"GIF89a"})
                    page.locator("#status", has_text="Choose a JPG").wait_for()
                    page.click('nav a[href="#analytics"]')
                    page.select_option("#breakdown select", "7")
                    page.locator("#detail button").first.click()
                    page.click('#report a[href="#roadmap"]')
                    page.locator("#tasks input").first.check()
                    page.locator("#tasks button").first.click()
                    assert page.input_value("[name=goals]")
                    assert page.input_value("[name=minutes]") == "25"
                if width < 900:
                    page.click("#menu")
                    page.click("#closeMenu")
                    page.click("#menu")
                page.click('nav a[href="#resume"]')
                page.set_input_files("#file", {"name": "resume.txt", "mimeType": "text/plain",
                                               "buffer": b"Built a Python app with tests. " * 5})
                page.check("[name=agree]")
                page.click("#upload .primary")
                page.locator("#preview", has_text="Python").wait_for()
                page.click("#preview a")
                assert page.input_value("[name=resume]").endswith("resume.txt")
                if width < 900:
                    page.click("#menu")
                page.click('nav a[href="#dashboard"]')
                page.click("#theme")
                page.click("#recent button:first-child")
                page.wait_for_selector("#card article")
                assert not page.is_visible("#delete")
                page.go_back()
                page.click("#sample")
                page.click(".hero a")
                page.select_option("#preferences [name=mode]", "manual")
                page.evaluate("window.SpeechRecognition = window.webkitSpeechRecognition = undefined")
                page.click("#preferences button.primary")
                page.check("[name=consent]")
                page.click("#ready button")
                page.click("#mic")
                page.locator("#status", has_text="unavailable").wait_for()
                page.reload()
                page.wait_for_selector("#mic")
                page.evaluate("""() => {
                  window.SpeechRecognition = class {
                    start() { window.micStub = this; }
                    stop() { this.onend(); }
                    abort() { this.onend(); }
                  };
                }""")
                page.click("#mic")
                page.evaluate("micStub.onerror({error:'not-allowed'}); micStub.onend()")
                page.locator("#status", has_text="microphone access").wait_for()
                page.click("#mic")
                page.evaluate("micStub.onend()")
                assert not page.input_value("#answer")
                page.click("#mic")
                page.evaluate("""() => {
                  const result = [{transcript:"A misheard word"}];
                  result.isFinal = true;
                  micStub.onresult({resultIndex:0,results:[result]});
                }""")
                page.click("#mic")
                assert page.input_value("#answer") == "A misheard word"
                page.fill("#answer", "A corrected example.")
                page.route("**/answer", lambda route: route.abort(), times=1)
                page.get_by_text("Send answer", exact=False).click()
                page.locator("#status", has_text="Connection lost").wait_for()
                assert page.input_value("#answer") == "A corrected example."
                if width == 1280:
                    assert page.locator(".person.candidate img.avatar").count() == 1
                    assert page.inner_text(".person.candidate strong") == "Test Candidate"
                places = set()
                for index in range(12):  # greeting, introduction, background and follow-up, career goals, six questions, closing
                    if index:
                        page.fill("#answer", "A sample response to the question.")
                    page.get_by_text("Send answer", exact=False).click()
                    if index < 11:
                        page.locator("#reply button:enabled").first.wait_for(state="attached")
                        places.add(page.evaluate("""JSON.stringify(["#captions","#reply"].map(s=>{
                            const e=document.querySelector(s); return [e.offsetLeft,e.offsetTop,e.offsetWidth,e.offsetHeight];}))"""))
                assert len(places) == 1, places  # the room keeps still when the question changes
                page.click("#complete a")
                page.wait_for_selector("#card article")
                page.click("#conversation summary")
                assert "A sample response to the question." in page.inner_text("#conversation")
                assert page.locator("#conversation li.interviewer").count() and page.locator("#conversation li.candidate").count()
                assert page.inner_text("#sample") == "My data"
                page.click('#report a[href="#roadmap"]')
                page.wait_for_selector("#roadmap")
                page.go_back()
                assert page.locator("#card article meter").count() == 6
                assert page.pdf(format="A4").startswith(b"%PDF-")
                with page.expect_download() as download:
                    page.click("#download")
                assert download.value.suggested_filename.endswith(".json")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                with page.expect_response("**/delete") as deletion:
                    page.once("dialog", lambda dialog: dialog.accept())
                    page.click("#delete")
                assert deletion.value.ok
                page.wait_for_selector("#history")
                assert not page.locator("#sessions button").count()
                assert not errors, errors
                print(f"Browser journey passed at {width}px")
                page.close()
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=10)


if __name__ == "__main__":
    check()
