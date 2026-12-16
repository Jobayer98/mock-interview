import { memo, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { current, subscribe } from "./spoken";

// Inline, so this copy can never show up beside the subtitle if a tab holds an older stylesheet.
const hidden: React.CSSProperties = {
  position: "absolute",
  width: 1,
  height: 1,
  overflow: "hidden",
  clipPath: "inset(50%)",
};
const WORDS = 13; // about two short lines, as in a film
const WORDS_PER_SECOND = 2.6;
const START_MS = 2500; // begin anyway if the provider never reports that its audio started

// Sentences, and long sentences in pieces that break after a comma where possible.
export function pieces(lines: string[]) {
  const out: string[] = [];
  for (const sentence of lines.flatMap((line) => line.split(/(?<=[.!?])\s+/))) {
    let words = sentence.trim().split(/\s+/);
    while (words.length > WORDS) {
      let comma = WORDS;
      while (comma && !/[,;:]$/.test(words[comma - 1])) comma--;
      // Never leave a word or two alone on the last piece.
      const cut = comma >= 5 ? comma : Math.min(WORDS, Math.ceil(words.length / 2));
      out.push(words.slice(0, cut).join(" "));
      words = words.slice(cut);
    }
    if (words[0]) out.push(words.join(" "));
  }
  return out;
}

// Like subtitles on a video. While the interviewer talks they follow the words actually spoken (spoken.ts). If a
// provider sends no words, the script is paced by estimate. When the audio stops the whole question stays up.
export const Subtitles = memo(function Subtitles({
  lines,
  speaking,
  all,
}: {
  lines: string[];
  speaking: boolean;
  all: boolean; // nothing is heard, so everything has to be readable
}) {
  const live = useSyncExternalStore(subscribe, current);
  const box = useRef<HTMLDivElement>(null);
  const parts = useMemo(() => pieces(lines), [lines]);
  const [at, setAt] = useState(0);
  const [done, setDone] = useState(false);
  const started = useRef(false);
  useEffect(() => {
    setAt(0);
    setDone(false);
    started.current = false;
    box.current?.scrollTo({ top: 0 });
  }, [lines]);
  useEffect(() => {
    if (all || done) return;
    if (speaking) started.current = true;
    else if (started.current) return setDone(true);
    const last = at >= parts.length - 1;
    if (last && speaking) return;
    const wait = speaking ? Math.max(1100, (parts[at].split(" ").length / WORDS_PER_SECOND) * 1000) : START_MS;
    const timer = setTimeout(() => (speaking ? setAt(at + 1) : setDone(true)), wait);
    return () => clearTimeout(timer);
  }, [speaking, at, parts, all, done]);
  const shown = all ? lines : done ? lines.slice(-1) : [parts[Math.min(at, parts.length - 1)]];
  return (
    <div id="captions" className="subtitles" ref={box}>
      {/* Screen readers get each turn once and complete, not the changing pieces. */}
      <div id="question" style={hidden} aria-live="polite">
        {lines.map((line, i) => (
          <p key={i}>{line}</p>
        ))}
      </div>
      <div id="subtitle" aria-hidden="true">
        {live && !all ? (
          <p>
            <span>
              {live.words.slice(0, live.spoken).join(" ")}{" "}
              <em>{live.words.slice(live.spoken).join(" ")}</em>
            </span>
          </p>
        ) : (
          shown.map((line, i) => (
            <p key={i}>
              <span>{line}</span>
            </p>
          ))
        )}
      </div>
    </div>
  );
});
