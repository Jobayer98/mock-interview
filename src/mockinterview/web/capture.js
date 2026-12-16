// The capture context runs at 16 kHz. Batch 40 ms frames off the UI thread.
class Capture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.samples = new Int16Array(640);
    this.offset = 0;
  }
  process(inputs) {
    for (const sample of inputs[0][0] || []) {
      this.samples[this.offset++] = Math.max(-32768, Math.min(32767, sample * 32768));
      if (this.offset === this.samples.length) {
        this.port.postMessage(this.samples.buffer, [this.samples.buffer]);
        this.samples = new Int16Array(640);
        this.offset = 0;
      }
    }
    return true;
  }
}
registerProcessor("capture", Capture);
