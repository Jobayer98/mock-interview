import { memo, useEffect, useRef } from "react";

// Who is talking, drawn from the real audio. Sound changes 60 times a second, so none of this goes through React:
// one shared loop reads the analysers and paints two small canvases, and it sleeps when there is nothing to show.
export type Side = "interviewer" | "candidate";
// Browser speech exposes no audio to measure. There the bars only show that someone is speaking.
type Source = AnalyserNode | "simulated" | null;

const BARS = 28;
const FRAME_MS = 33; // 30 frames a second looks smooth for bars and halves the work
const LOW_HZ = 120;
const HIGH_HZ = 3800;
const TALKING = 0.16;
const HOLD_MS = 350; // keeps the highlight steady between words

const sources: Record<Side, Source> = { interviewer: null, candidate: null };
const views = new Map<Side, View>();
let frame = 0;
let last = 0;

class View {
  private context: CanvasRenderingContext2D;
  private bytes = new Uint8Array(128);
  private bars = new Float32Array(BARS);
  private until = 0;
  private talking = false;
  private width = 0;
  private height = 0;
  private still = matchMedia("(prefers-reduced-motion: reduce)");
  private resize: ResizeObserver;

  constructor(
    private canvas: HTMLCanvasElement,
    private tile: HTMLElement,
    private side: Side,
  ) {
    this.context = canvas.getContext("2d")!;
    this.resize = new ResizeObserver(() => this.measure());
    this.resize.observe(canvas);
    this.measure();
  }
  measure() {
    const ratio = Math.min(devicePixelRatio || 1, 2);
    this.width = this.canvas.clientWidth;
    this.height = this.canvas.clientHeight;
    this.canvas.width = this.width * ratio;
    this.canvas.height = this.height * ratio;
    this.context.setTransform(ratio, 0, 0, ratio, 0, 0);
    this.paint();
  }
  // True while there is still something to animate.
  update(now: number) {
    const source = sources[this.side];
    let total = 0;
    let moved = false;
    if (source instanceof AnalyserNode) source.getByteFrequencyData(this.bytes);
    for (let i = 0; i < BARS; i++) {
      // The middle bars carry the low voice frequencies, so the shape is symmetrical.
      const step = Math.abs(i - (BARS - 1) / 2) / (BARS / 2);
      let value = 0;
      if (source === "simulated") value = 0.3 + 0.25 * Math.sin(now / 140 + i * 0.9) * Math.cos(now / 310 + i * 0.4);
      else if (source) {
        const hz = LOW_HZ * (HIGH_HZ / LOW_HZ) ** step;
        value = this.bytes[Math.round((hz * source.fftSize) / source.context.sampleRate)] / 255;
      }
      total += value;
      if (this.still.matches) value = 0;
      const next = this.bars[i] + (value - this.bars[i]) * 0.5;
      if (Math.abs(next - this.bars[i]) > 0.004) moved = true;
      this.bars[i] = next;
    }
    if (total / BARS > TALKING) this.until = now + HOLD_MS;
    const talking = now < this.until;
    if (talking !== this.talking) {
      this.talking = talking;
      this.tile.toggleAttribute("data-talking", talking);
      moved = true;
    }
    if (moved) this.paint();
    return !!source || moved || talking;
  }
  private paint() {
    const { context, width, height } = this;
    const gap = width / BARS;
    const bar = Math.max(2, gap * 0.5);
    context.clearRect(0, 0, width, height);
    context.fillStyle = getComputedStyle(this.canvas).color;
    context.beginPath();
    for (let i = 0; i < BARS; i++) {
      const tall = Math.max(bar, this.bars[i] * height);
      context.roundRect(i * gap + (gap - bar) / 2, (height - tall) / 2, bar, tall, bar / 2);
    }
    context.fill();
  }
  close() {
    this.resize.disconnect();
    this.tile.removeAttribute("data-talking");
  }
}

function tick(now: number) {
  frame = 0;
  let busy = false;
  if (now - last < FRAME_MS - 4) busy = true;
  else {
    last = now;
    for (const view of views.values()) busy = view.update(now) || busy;
  }
  if (busy && views.size) frame = requestAnimationFrame(tick);
}
const wake = () => {
  frame ||= requestAnimationFrame(tick);
};
export function listen(side: Side, source: Source) {
  if (sources[side] === source) return;
  sources[side] = source;
  wake();
}
export function analyser(context: AudioContext) {
  const node = context.createAnalyser();
  node.fftSize = 256;
  node.smoothingTimeConstant = 0.6;
  node.minDecibels = -75;
  node.maxDecibels = -20;
  return node;
}

// memo: the once-a-second clock and the changing captions never touch the tiles.
export const Person = memo(function Person({
  side,
  name,
  role,
  children,
}: React.PropsWithChildren<{ side: Side; name: string; role: string }>) {
  const tile = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const view = new View(canvas.current!, tile.current!, side);
    views.set(side, view);
    wake();
    return () => {
      views.delete(side);
      view.close();
    };
  }, [side]);
  return (
    <div className={"person " + side} ref={tile} role="group" aria-label={name + ", " + role}>
      <div className="portrait">{children}</div>
      <strong>{name}</strong>
      <small>{role}</small>
      <canvas className="meter" ref={canvas} aria-hidden="true" />
    </div>
  );
});
