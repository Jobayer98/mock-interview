"use strict";
// Provider audio never traverses the Python server. Only the input transcription
// can be committed as evidence. The tool can only select a bounded move.
import { analyser, listen } from "./meter";
import * as spoken from "./spoken";

export const providers = { openai: "OpenAI Realtime", gemini: "Gemini 3.8 Live" };
export const available = document.body.dataset.providers.split(" ").filter(Boolean);
export const isNative = (mode) => Object.hasOwn(providers, mode);

// A pause is not the end of an answer. These are measured in the browser, after the provider thinks the turn ended.
const QUIET_MS = 2200; // real silence needed before an answer is sent
const UNFINISHED_MS = 4500; // longer when the sentence trails off, as in "and then we"
const OPEN_MS = 3500; // transcripts put a full stop after a finished sentence, so none suggests more is coming
const SHORT_MS = 900; // "skip", "no" and similar need no wait
const MAX_HOLD_MS = 8000; // background noise without new words cannot hold a turn forever
const NUDGE_MS = 5000; // silence before the interviewer says something short
const MOVE_ON_MS = 5000; // further silence after that, 10 s in all, before the next question
const THINKING = 3; // someone who asked for a moment gets this many times longer
const MAX_SILENT = 2; // unanswered questions in a row before the interview waits instead of running on alone
const PATIENT_MS = 2500; // when the status says it is their turn
const NO_WORDS_MS = 8000; // the candidate spoke but the provider never ended the turn
const NO_VOICE_MS = 12000; // the provider was asked to speak and nothing came
const UNHEARD_MS = 2500; // cut off this early, a question has not been heard
const TRAILING =
  /(?:[,:;–-]|\.\.\.|…|\b(?:and|or|but|so|because|for|to|the|a|an|with|like|if|when|while|is|are|was|then|of|in|on|at|that|which|my|our|we|i|um+|uh+)[.]?)$/i;
const BRIEF =
  /^(?:(?:please|sorry|ok|okay)[, ]+)*(?:yes|no|nope|skip|pass|next|stop|skip (?:it|this)|i (?:don['’]t|do not) know|no,? thank(?:s| you)|(?:can you )?repeat(?: that)?(?: please)?)[.!?]*$/i;

export function quietNeeded(text) {
  if (BRIEF.test(text)) return SHORT_MS;
  if (TRAILING.test(text)) return UNFINISHED_MS;
  return /[.!?]["')\]]*$/.test(text) ? QUIET_MS : OPEN_MS;
}

export class LiveRoom {
  constructor(provider, callbacks) {
    this.ui = callbacks;
    this.provider = provider;
    this.seen = new Set();
    this.playing = new Set();
    this.transcript = "";
    this.muted = false;
    this.closed = false;
    this.ready = false;
    this.speaking = false;
    this.lastVoice = this.lastHeard = this.heldAt = 0;
    this.floor = 0.005;
    this.loudest = 0;
    this.promptAt = this.endedAt = 0;
    this.checkIns = 0;
    this.silences = 0;
    this.thinking = false;
    this.loud = 0;
  }
  voiced() {
    this.lastVoice = performance.now();
    if (this.tool && !this.pending) this.state("Listening · Take your time");
  }
  // Loudness against the room's own background, so a fan is not speech and a quiet speaker still is.
  level(samples) {
    let sum = 0;
    for (const s of samples) sum += (s / 32768) ** 2;
    const rms = Math.sqrt(sum / samples.length);
    this.loudest = Math.max(this.loudest, rms);
    this.floor += (rms - this.floor) * (rms < this.floor ? 0.3 : 0.005);
    this.loud = rms > Math.max(0.01, this.floor * 3) ? this.loud + 1 : 0;
    if (this.loud >= 3) this.voiced();
  }
  // The candidate carried on talking over a question they had not heard yet: that belongs to their last answer.
  cutIn() {
    if (this.answered && !this.checking && performance.now() - (this.audioAt || performance.now()) < UNHEARD_MS) this.continued = true;
  }
  audible() {
    this.audioAt ||= performance.now();
    this.sounding = true;
    this.retried = false;
  }
  quiet() {
    this.sounding = false;
    this.endedAt = performance.now();
  }
  // Silence must never leave the candidate wondering whether the interview is still working: a short nudge first, then
  // the next question. Any sound from them holds it, and a microphone that sends nothing is never taken as an answer.
  beat() {
    if (this.closed || !this.ready || this.pending || this.tool || this.muted || this.speaking || this.sounding) return;
    if (this.transcript.trim()) return; // an answer is in progress, and stalled() watches it
    const now = performance.now();
    if (!this.audioAt) {
      if (now - this.promptAt < NO_VOICE_MS) return;
      if (this.retried) return this.fail("The interviewer’s voice did not come through.");
      this.prompt(this.ui.question(), null, this.context);
      this.retried = true;
      return;
    }
    const idle = now - Math.max(this.lastHeard, this.endedAt);
    if (idle < PATIENT_MS) return;
    const waiting = this.silences >= MAX_SILENT;
    this.state(waiting ? "Listening · Waiting for you to speak" : "Listening · Go ahead when you are ready");
    const patience = this.thinking ? THINKING : 1;
    const limit = (this.checkIns ? MOVE_ON_MS : NUDGE_MS) * patience;
    if (idle < limit) return;
    const making = now - this.lastVoice < 3000;
    const dead = this.provider === "gemini" && this.loudest < 0.002;
    if (dead)
      this.ui.update({ heard: "No sound is coming from your microphone. Check that the right one is selected." });
    if (!this.checkIns) {
      // Constant background noise cannot put the nudge off for ever.
      if (making && idle < limit * 2) return;
      this.checkIns = 1;
      const line = this.lines?.[waiting ? 1 : 0];
      if (line) this.prompt(line, null, null, true);
    } else if (!making && !dead && !waiting && !this.ui.busy()) {
      this.silences++;
      this.advance("[no answer]", null, true);
    }
  }
  state(text) {
    if (this.closed) return;
    this.ui.sound(
      text ||
        (this.muted
          ? "Microphone muted"
          : this.pending
            ? "Preparing next question"
            : "Listening · Microphone on"),
    );
  }
  async connect() {
    this.ui.update({ connection: "Connecting" });
    this.ui.update({ heard: "Allow microphone access to join the conversation." });
    this.state("Connecting to " + providers[this.provider]);
    this.timeout = setTimeout(() => this.fail("Connection timed out."), 30000);
    try {
      if (!navigator.mediaDevices?.getUserMedia)
        throw Error("This browser needs a secure microphone connection.");
      if (this.provider === "gemini") {
        this.input = new AudioContext({ sampleRate: 16000 });
        this.output = new AudioContext({ sampleRate: 24000 });
        await Promise.all([this.input.resume(), this.output.resume()]);
      }
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
      });
      if (this.closed) return stream.getTracks().forEach((t) => t.stop());
      this.stream = stream;
      this.track = stream.getAudioTracks()[0];
      this.track.onended = () => this.fail("Microphone disconnected.");
      this.ui.update({ heard: "Setting up live audio…" });
      // One context per side for Gemini. OpenAI plays through WebRTC, so its context only measures.
      this.input ||= new AudioContext();
      this.mic = this.input.createMediaStreamSource(stream);
      const heard = analyser(this.input);
      this.mic.connect(heard);
      listen("candidate", heard);
      if (this.provider === "openai") await this.openai();
      else await this.gemini();
    } catch (error) {
      const blocked = ["NotAllowedError", "NotFoundError", "NotReadableError"].includes(error.name);
      this.fail(error.name === "NotAllowedError" ? "Microphone permission denied." : error.message, !blocked);
    }
  }
  start() {
    if (this.closed || this.ready) return;
    clearTimeout(this.timeout);
    this.ready = true;
    this.ui.update({ connection: "Live" });
    this.ui.update({ heard: "Speak naturally. You can interrupt the interviewer." });
    this.setMuted(false);
    this.pulse = setInterval(() => this.beat(), 500);
    this.prompt(this.ui.question(), null, this.context);
  }
  setMuted(value) {
    this.muted = value;
    this.ui.update({ muted: value });
    this.track.enabled = !value && !this.pending;
    this.state();
  }
  close() {
    if (this.closed) return;
    this.closed = true;
    listen("interviewer", null);
    listen("candidate", null);
    spoken.finish();
    clearTimeout(this.timeout);
    clearTimeout(this.wait);
    clearTimeout(this.watch);
    clearTimeout(this.silent);
    clearInterval(this.pulse);
    this.stream?.getTracks().forEach((t) => t.stop());
    this.pc?.close();
    if (this.audio) this.audio.srcObject = null;
    this.ws?.close();
    this.worklet?.disconnect();
    this.input?.close();
    this.output?.close();
    this.clearAudio();
  }
  // retry is false when trying again cannot help: the person or the browser has to change something first.
  fail(reason, retry = true) {
    if (this.closed) return;
    this.close();
    this.ui.update({ connection: "Disconnected" });
    this.ui.update({ heard: reason + " Reconnect to continue." });
    this.ui.sound("Microphone off");
    this.ui.lost(reason, retry);
  }
  send(payload) {
    if (this.closed) return;
    try {
      (this.channel || this.ws).send(JSON.stringify(payload));
    } catch {
      this.fail("Voice connection lost.");
    }
  }
  prompt(text, tool, context, checking = false) {
    if (this.closed) return;
    if (!checking) this.checkIns = 0;
    this.checking = checking;
    this.promptAt = performance.now();
    this.sounding = false;
    this.audioAt = 0;
    this.continued = false;
    const payload = { prompt: text, ...context };
    const instruction =
      "Deliver only the prompt. Other fields are private context. " + JSON.stringify(payload);
    if (this.provider === "openai") {
      const item = tool
        ? { type: "function_call_output", call_id: tool.id, output: JSON.stringify(payload) }
        : {
            type: "message",
            role: "user",
            content: [{ type: "input_text", text: instruction }],
          };
      this.send({ type: "conversation.item.create", item });
      this.send({ type: "response.create" });
    } else if (tool) {
      this.send({
        toolResponse: { functionResponses: [{ id: tool.id, name: "next_turn", response: payload }] },
      });
    } else {
      this.send({
        clientContent: {
          turns: [{ role: "user", parts: [{ text: instruction }] }],
          turnComplete: true,
        },
      });
    }
  }
  heard(text) {
    if (!text || this.pending) return;
    this.transcript += text;
    this.lastHeard = performance.now();
    clearTimeout(this.watch);
    this.watch = setTimeout(() => this.stalled(), NO_WORDS_MS);
    this.commitSoon();
  }
  // The provider heard the candidate but never called the tool. The transcript is still good evidence, so
  // continue with it instead of dropping the call. Without a transcript there is nothing to continue with.
  stalled() {
    const text = this.transcript.trim();
    if (this.closed || this.pending) return;
    if (this.speaking || performance.now() - this.lastVoice < UNFINISHED_MS) {
      this.watch = setTimeout(() => this.stalled(), UNFINISHED_MS); // still talking
      return;
    }
    if (text && !this.pending && !this.closed && !this.ui.busy()) return this.advance(text, null);
    this.fail("No turn received.");
  }
  toolCall(tool) {
    if (tool.name !== "next_turn" || !tool.id || this.seen.has(tool.id)) return;
    this.seen.add(tool.id);
    if (this.pending) return;
    // Someone who pauses and goes on gets a second call. The latest one has heard the most.
    this.tool = tool;
    this.heldAt = performance.now();
    this.commitSoon();
  }
  commitSoon() {
    if (!this.tool) return;
    clearTimeout(this.wait);
    // Transcription and tool calls arrive independently. Never synthesize an
    // answer from the assistant if the transcription is late or missing.
    this.wait = setTimeout(() => this.settle(), this.transcript.trim() ? 100 : 4500);
  }
  // Send the answer only once the candidate has really stopped. Anything said meanwhile joins the same answer.
  settle() {
    if (this.closed || this.pending || !this.tool) return;
    const now = performance.now();
    const text = this.transcript.trim();
    const stuck = !this.speaking && now - Math.max(this.lastHeard, this.heldAt) > MAX_HOLD_MS;
    const left = quietNeeded(text) - (now - Math.max(this.lastVoice, this.lastHeard));
    if (!stuck && (this.speaking || left > 0)) {
      this.wait = setTimeout(() => this.settle(), Math.max(100, left));
      return;
    }
    if (!text || this.ui.busy()) return this.fail("No confirmed transcript for that turn.");
    const tool = this.tool;
    this.tool = null;
    this.advance(text, tool);
  }
  advance(text, tool, silent = false) {
    if (this.pending || this.ui.busy() || this.closed) return;
    if (!silent) this.silences = 0;
    this.thinking = !silent && /\b(think|moment|sec|second|minute|hold on|wait)\b/i.test(text) && text.split(/\s+/).length <= 12;
    this.pending = true;
    this.tool = null;
    this.track.enabled = false;
    clearTimeout(this.watch);
    clearTimeout(this.wait);
    this.state();
    this.ui.task(async () => {
      try {
        const turn = await this.ui.call("answer", {
          seq: this.ui.seq() + 1,
          text,
          voice_move: tool?.args?.move || "advance",
          probe: tool?.args?.question,
          anchor: tool?.args?.anchor,
          read: tool?.args?.read,
          continued: !!this.continued,
          silent,
        });
        this.transcript = "";
        this.answered = true;
        await this.ui.display(turn);
        if (!turn.finished && !this.closed) {
          this.pending = false;
          this.track.enabled = !this.muted;
          if (this.renew && !this.muted) {
            this.ui.join();
            return;
          }
          this.prompt(turn.lines.join("\n"), tool, turn.context);
          this.state();
        }
      } catch (error) {
        this.fail("Could not confirm the answer. Reload to recover the saved turn.");
        throw error;
      }
    }, true); // the stage already shows that the next question is coming
  }
  async openai() {
    const pc = (this.pc = new RTCPeerConnection());
    this.audio = new Audio();
    pc.ontrack = (e) => {
      const remote = (this.audio.srcObject = e.streams[0] || new MediaStream([e.track]));
      const heard = analyser(this.input);
      this.input.createMediaStreamSource(remote).connect(heard);
      listen("interviewer", heard);
      this.audio.play().catch(() => this.fail("Audio playback was blocked.", false));
    };
    pc.onconnectionstatechange = () => {
      if (["failed", "disconnected", "closed"].includes(pc.connectionState)) this.fail("Peer disconnected.");
    };
    pc.addTrack(this.track, this.stream);
    const channel = (this.channel = pc.createDataChannel("oai-events"));
    channel.onclose = () => this.fail("Voice channel closed.");
    channel.onmessage = (e) => {
      if (this.closed) return;
      const event = JSON.parse(e.data);
      switch (event.type) {
        case "session.created":
          this.start();
          break;
        case "output_audio_buffer.started":
          this.audible();
          spoken.begin();
          this.state("AI speaking");
          break;
        case "response.output_audio_transcript.delta":
          spoken.say(event.delta, 0, false);
          break;
        case "output_audio_buffer.stopped":
        case "output_audio_buffer.cleared":
          spoken.finish();
          this.quiet();
          this.state();
          break;
        case "input_audio_buffer.speech_started":
          this.speaking = true;
          this.cutIn();
          this.voiced();
          this.state("Listening · You’re speaking");
          break;
        case "input_audio_buffer.speech_stopped":
          this.speaking = false;
          this.voiced();
          this.state("Processing speech");
          break;
        case "conversation.item.input_audio_transcription.completed":
          if (!this.seen.has(event.item_id)) {
            this.seen.add(event.item_id);
            if (event.transcript?.trim()) this.heard(event.transcript + " ");
          }
          break;
        case "response.done":
          if (event.response.status === "failed") return this.fail("OpenAI could not respond.");
          if (event.response.status && event.response.status !== "completed") break;
          for (const item of event.response.output || []) {
            if (item.type !== "function_call") continue;
            let args;
            try {
              args = JSON.parse(item.arguments || "{}");
            } catch {
              args = {};
            }
            this.toolCall({ name: item.name, id: item.call_id, args });
          }
          break;
        case "error":
        case "conversation.item.input_audio_transcription.failed":
          this.fail("OpenAI voice error.");
          break;
      }
    };
    await pc.setLocalDescription(await pc.createOffer());
    if (this.closed) return;
    const result = await this.ui.call("voice", {
      provider: this.provider,
      seq: this.ui.seq(),
      consent: true,
      sdp: pc.localDescription.sdp,
    });
    this.context = result.context;
    this.lines = result.check_ins;
    if (!this.closed) await pc.setRemoteDescription({ type: "answer", sdp: result.sdp });
  }
  async gemini() {
    await this.input.audioWorklet.addModule("/capture.js");
    if (this.closed) return;
    this.worklet = new AudioWorkletNode(this.input, "capture");
    this.mic.connect(this.worklet);
    this.speaker = analyser(this.output);
    this.speaker.connect(this.output.destination);
    listen("interviewer", this.speaker);
    this.worklet.connect(this.input.destination);
    const { token, setup, context, check_ins } = await this.ui.call("voice", {
      provider: this.provider,
      seq: this.ui.seq(),
      consent: true,
    });
    this.context = context;
    this.lines = check_ins;
    if (this.closed) return;
    const ws = (this.ws = new WebSocket(
      "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContentConstrained?access_token=" +
        encodeURIComponent(token),
    ));
    ws.binaryType = "arraybuffer";
    ws.onopen = () => this.send({ setup });
    ws.onclose = () => this.fail("Gemini session closed.");
    ws.onerror = () => this.fail("Gemini unavailable. Check model access.");
    ws.onmessage = (e) => {
      if (this.closed) return;
      const event = JSON.parse(typeof e.data === "string" ? e.data : new TextDecoder().decode(e.data));
      if (event.setupComplete) this.start();
      // Renew only between answers so a scheduled rotation cannot commit
      // a partial transcript or silently unmute someone.
      if (event.goAway) this.renew = true;
      if (event.error) return this.fail("Gemini voice error.");
      const content = event.serverContent;
      if (content?.interrupted) {
        this.cutIn();
        this.clearAudio();
        this.quiet();
        spoken.finish();
      }
      if (event.toolCallCancellation?.ids?.includes(this.tool?.id)) {
        clearTimeout(this.wait);
        this.tool = null;
      }
      if (content?.inputTranscription?.text) this.heard(content.inputTranscription.text);
      for (const part of content?.modelTurn?.parts || [])
        if (part.inlineData?.data) this.play(part.inlineData.data);
      // After the audio in the same message, so the words know where in the playback they belong.
      if (content?.outputTranscription?.text) {
        const left = Math.max(0, (this.nextTime || 0) - this.output.currentTime);
        spoken.say(content.outputTranscription.text, performance.now() + left * 1000);
      }
      for (const tool of event.toolCall?.functionCalls || []) this.toolCall(tool);
    };
    this.worklet.port.onmessage = (e) => {
      if (this.closed || !this.ready || this.pending || this.muted) return;
      if (ws.bufferedAmount > 128000) return this.fail("Audio connection is too slow.");
      this.level(new Int16Array(e.data));
      const data = btoa(String.fromCharCode(...new Uint8Array(e.data)));
      this.send({ realtimeInput: { audio: { mimeType: "audio/pcm;rate=16000", data } } });
    };
  }
  clearAudio() {
    for (const source of this.playing) source.stop();
    this.playing.clear();
    this.nextTime = 0;
  }
  play(data) {
    const samples = new Int16Array(Uint8Array.from(atob(data), (c) => c.charCodeAt(0)).buffer);
    if (!samples.length) return;
    const context = this.output;
    const source = context.createBufferSource();
    source.buffer = context.createBuffer(1, samples.length, 24000);
    source.buffer.copyToChannel(
      Float32Array.from(samples, (n) => n / 32768),
      0,
    );
    source.connect(this.speaker);
    this.playing.add(source);
    source.onended = () => {
      this.playing.delete(source);
      // Audio arrives in chunks. A short gap between two is not the end, and flickering there makes the room jump.
      clearTimeout(this.silent);
      this.silent = setTimeout(() => {
        if (this.playing.size) return;
        spoken.finish();
        this.quiet();
        this.state();
      }, 300);
    };
    this.nextTime = Math.max(context.currentTime, this.nextTime || 0);
    source.start(this.nextTime);
    this.nextTime += source.buffer.duration;
    this.audible();
    this.state("AI speaking");
  }
}
