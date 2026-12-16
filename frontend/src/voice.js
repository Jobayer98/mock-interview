"use strict";
// Provider audio never traverses the Python server. Only the input transcription
// can be committed as evidence. The tool can only select a bounded move.
export const providers = { openai: "OpenAI Realtime", gemini: "Gemini 3.8 Live" };
export const available = document.body.dataset.providers.split(" ").filter(Boolean);
export const isNative = (mode) => Object.hasOwn(providers, mode);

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
    clearTimeout(this.timeout);
    clearTimeout(this.wait);
    clearTimeout(this.watch);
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
  prompt(text, tool, context) {
    if (this.closed) return;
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
    clearTimeout(this.watch);
    this.watch = setTimeout(() => this.stalled(), 20000);
    this.commitSoon();
  }
  // The provider heard the candidate but never called the tool. The transcript is still good evidence, so
  // continue with it instead of dropping the call. Without a transcript there is nothing to continue with.
  stalled() {
    const text = this.transcript.trim();
    if (text && !this.pending && !this.closed && !this.ui.busy()) return this.advance(text, null);
    this.fail("No turn received.");
  }
  toolCall(tool) {
    if (tool.name !== "next_turn" || !tool.id || this.seen.has(tool.id)) return;
    this.seen.add(tool.id);
    if (this.pending || this.tool) return;
    this.tool = tool;
    this.commitSoon();
  }
  commitSoon() {
    if (!this.tool) return;
    clearTimeout(this.wait);
    // Transcription and tool calls arrive independently. Never synthesize an
    // answer from the assistant if the transcription is late or missing.
    this.wait = setTimeout(
      () => {
        const text = this.transcript.trim();
        if (!text || this.pending || this.ui.busy())
          return this.fail("No confirmed transcript for that turn.");
        const tool = this.tool;
        this.tool = null;
        this.advance(text, tool);
      },
      this.transcript.trim() ? (this.provider === "openai" ? 0 : 100) : 4500,
    );
  }
  advance(text, tool) {
    if (this.pending || this.ui.busy() || this.closed) return;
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
        });
        this.transcript = "";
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
    });
  }
  async openai() {
    const pc = (this.pc = new RTCPeerConnection());
    this.audio = new Audio();
    pc.ontrack = (e) => {
      this.audio.srcObject = e.streams[0] || new MediaStream([e.track]);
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
          this.state("AI speaking");
          break;
        case "output_audio_buffer.stopped":
        case "output_audio_buffer.cleared":
          this.state();
          break;
        case "input_audio_buffer.speech_started":
          this.state("Listening · You’re speaking");
          break;
        case "input_audio_buffer.speech_stopped":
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
    if (!this.closed) await pc.setRemoteDescription({ type: "answer", sdp: result.sdp });
  }
  async gemini() {
    await this.input.audioWorklet.addModule("/capture.js");
    if (this.closed) return;
    this.worklet = new AudioWorkletNode(this.input, "capture");
    this.input.createMediaStreamSource(this.stream).connect(this.worklet);
    this.worklet.connect(this.input.destination);
    const { token, setup, context } = await this.ui.call("voice", {
      provider: this.provider,
      seq: this.ui.seq(),
      consent: true,
    });
    this.context = context;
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
      if (content?.interrupted) this.clearAudio();
      if (event.toolCallCancellation?.ids?.includes(this.tool?.id)) {
        clearTimeout(this.wait);
        this.tool = null;
      }
      if (content?.inputTranscription?.text) this.heard(content.inputTranscription.text);
      for (const part of content?.modelTurn?.parts || [])
        if (part.inlineData?.data) this.play(part.inlineData.data);
      for (const tool of event.toolCall?.functionCalls || []) this.toolCall(tool);
    };
    this.worklet.port.onmessage = (e) => {
      if (this.closed || !this.ready || this.pending || this.muted) return;
      if (ws.bufferedAmount > 128000) return this.fail("Audio connection is too slow.");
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
    source.connect(context.destination);
    this.playing.add(source);
    source.onended = () => {
      this.playing.delete(source);
      if (!this.playing.size) this.state();
    };
    this.nextTime = Math.max(context.currentTime, this.nextTime || 0);
    source.start(this.nextTime);
    this.nextTime += source.buffer.duration;
    this.state("AI speaking");
  }
}
