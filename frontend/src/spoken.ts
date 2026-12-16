// The words being spoken right now, for the subtitles. Text reaches the browser ahead of the sound, so every word
// waits until its place in the audio is played. Kept outside React: only the subtitle itself updates.
const PACE_MS = 360; // a word, when nothing better is known
const LONGEST = 13;

type Word = { text: string; due: number; at: number };
export type Live = { words: string[]; spoken: number } | null;

let words: Word[] = [];
let shown = 0; // how many have been said
let over = true; // the last utterance ended, so new text starts a new one
let waiting = false; // text has arrived but its audio has not started
let timer: ReturnType<typeof setTimeout> | undefined;
let live: Live = null;
const listeners = new Set<() => void>();

export const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => void listeners.delete(listener);
};
export const current = () => live;

const ends = (i: number, size: number) =>
  /[.!?]["')\]]*$/.test(words[i].text) || size >= LONGEST || (size >= 7 && /[,;:]$/.test(words[i].text));

// The short phrase around the latest spoken word. Words still to come are in it too, so the line does not grow.
function publish() {
  let next: Live = null;
  if (!over && words.length) {
    const now = Math.max(0, shown - 1);
    let start = 0;
    let end = 0;
    for (let i = 0; i < words.length; i++) {
      end = i + 1;
      if (!ends(i, end - start)) continue;
      if (i >= now) break;
      start = end;
    }
    next = { words: words.slice(start, end).map((w) => w.text), spoken: Math.max(0, shown - start) };
  }
  if (!next && !live) return;
  live = next;
  listeners.forEach((listener) => listener());
}
function run() {
  clearTimeout(timer);
  if (over || waiting) return;
  const now = performance.now();
  const before = shown;
  while (shown < words.length && words[shown].due <= now) shown++;
  if (shown !== before) publish();
  if (shown < words.length && words[shown].due < Infinity) timer = setTimeout(run, words[shown].due - now + 5);
}
function reset() {
  clearTimeout(timer);
  words = [];
  shown = 0;
  over = false;
  waiting = false;
}
function pace(from: number) {
  words.slice(shown).forEach((word, i) => (word.due = from + i * PACE_MS));
}

// A piece of the provider's own transcript. `end` is when the audio received so far will have been played.
export function say(text: string, end = 0, audible = true) {
  if (over) {
    reset();
    waiting = !audible;
  }
  const now = performance.now();
  const fresh: Word[] = [];
  for (const [i, token] of text.trim().split(/\s+/).entries()) {
    if (!token) continue;
    const previous = words[words.length - 1];
    // Pieces can split a word, or join two sentences without a space.
    const joined = i === 0 && previous && !/^\s/.test(text) && !(/[.!?]$/.test(previous.text) && /^[A-Z]/.test(token));
    if (joined) previous.text += token;
    else {
      const word = { text: token, due: 0, at: 0 };
      words.push(word);
      fresh.push(word);
    }
  }
  const from = Math.max(now, words[words.length - fresh.length - 1]?.due || 0);
  const step = end > from ? (end - from) / Math.max(1, fresh.length) : PACE_MS;
  fresh.forEach((word, i) => (word.due = from + i * step));
  publish();
  run();
}
// The audio for waiting text is now being heard.
export function begin() {
  if (over || !waiting) return;
  waiting = false;
  pace(performance.now());
  run();
}
// Browser speech: the whole text is known and the browser reports each word as it says it.
export function follow(text: string) {
  reset();
  for (const match of text.matchAll(/\S+/g)) words.push({ text: match[0], due: Infinity, at: match.index });
  publish();
}
export function reach(position: number) {
  if (over) return;
  shown = words.filter((word) => word.at <= position).length;
  publish();
}
// Some voices never report words. Then an even pace is the best there is.
export function unreported() {
  if (over || shown) return;
  pace(performance.now());
  run();
}
export function finish() {
  clearTimeout(timer);
  over = true;
  publish();
}
