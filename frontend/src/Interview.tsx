import type { Turn, Card } from "./types";
import { useEffect, useRef, useState } from "react";
import { ConfirmDialog, Icon, Orb, call, titleCase, useStudio } from "./shared";
import { createSpeech } from "./speech";
import { isNative, LiveRoom, providers } from "./voice";

const phaseNames: Record<string, string> = {
  rapport: "Introduction",
  warmup: "Introduction",
  exploration: "Your background",
  problem_solving: "Problem solving",
};
const phaseName = (phase: string) => phaseNames[phase] || titleCase(phase);
// Adaptive interviews have no fixed question count, so progress is time, not "question 2 of 5".
function position(turn: Turn) {
  if (turn.finished) return "Finished";
  if (turn.phase === "closing") return "Closing · Your questions";
  if (turn.number) {
    const label = phaseName(turn.topic);
    return turn.followup ? label + " · Follow-up " + turn.followup : label;
  }
  return phaseName(turn.phase);
}
const clock = (seconds: number) =>
  String(Math.floor(seconds / 60)).padStart(2, "0") + ":" + String(Math.floor(seconds % 60)).padStart(2, "0");
// Decorative level meters beside the avatar. Heights are fixed; the stage state decides whether they move.
const levels = Array.from({ length: 34 }, (_, i) => {
  const centre = 1 - i / 34;
  return Math.round(10 + 78 * centre * centre * (0.35 + 0.65 * Math.abs(Math.sin(i * 1.9 + 0.6))));
});
function Bars({ side }: { side: "left" | "right" }) {
  const order = side === "left" ? [...levels].reverse() : levels;
  return (
    <div className={"bars " + side} aria-hidden="true">
      {order.map((h, i) => (
        <span key={i} style={{ height: h + "%", ["--i" as string]: i }} />
      ))}
    </div>
  );
}
function Waves() {
  return (
    <svg className="waves" viewBox="0 0 1440 320" preserveAspectRatio="none" aria-hidden="true">
      <defs>
        <linearGradient id="waveA" x1="0" x2="1">
          <stop offset="0" stopColor="#6a3bff" stopOpacity="0.55" />
          <stop offset="1" stopColor="#2447e8" stopOpacity="0.2" />
        </linearGradient>
        <linearGradient id="waveB" x1="1" x2="0">
          <stop offset="0" stopColor="#2f6bff" stopOpacity="0.5" />
          <stop offset="1" stopColor="#6a3bff" stopOpacity="0.1" />
        </linearGradient>
      </defs>
      <path fill="url(#waveA)" d="M0 150C220 90 380 110 560 190S980 300 1440 220V320H0Z" />
      <path fill="url(#waveB)" d="M0 250C260 200 520 300 800 250S1200 150 1440 200V320H0Z" />
    </svg>
  );
}

function useElapsed(done: boolean) {
  const [now, setNow] = useState(Date.now());
  const [began] = useState(() => Number(sessionStorage.startedAt) || Date.now());
  useEffect(() => {
    if (done) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [done]);
  return { elapsed: Math.max(0, (now - began) / 1000), budget: (Number(sessionStorage.minutes) || 30) * 60 };
}
function Clock({ done }: { done: boolean }) {
  const { elapsed, budget } = useElapsed(done);
  return (
    <span id="clock" title="Time used of the planned duration">
      <Icon name="clock-3" />
      {clock(elapsed)} <small>/ {clock(budget)}</small>
    </span>
  );
}
function TimeBar({ done }: { done: boolean }) {
  const { elapsed, budget } = useElapsed(done);
  return (
    <progress
      id="progress"
      max={budget}
      value={Math.min(elapsed, budget)}
      aria-label="Time used"
      aria-valuetext={clock(elapsed) + " of " + clock(budget)}
    />
  );
}

// Icon-only control. The tooltip shows on hover and keyboard focus and doubles as the accessible name.
function IconButton({
  tip,
  icon,
  pressed,
  className,
  ...rest
}: { tip: string; icon: string; pressed?: boolean } & React.ComponentProps<"button">) {
  return (
    <button
      type="button"
      className={"iconBtn " + (className || "")}
      aria-label={tip}
      data-tip={tip}
      aria-pressed={pressed}
      {...rest}
    >
      <Icon name={icon} />
    </button>
  );
}

export default function Interview() {
  const { session: activeSession, finish, leave, message, busy, task, lock, options, update: save } = useStudio();
  const session = activeSession!;
  const [turn, setTurn] = useState(session.turn);
  const current = useRef(session.turn);
  const [mode] = useState(session.mode);
  const native = isNative(mode);
  const [answer, setAnswer] = useState("");
  const [recording, setRecording] = useState(false);
  const [audio, sound] = useState("");
  const [ending, setEnding] = useState(false);
  const [state, setState] = useState({
    connection: native ? "Paused" : "Connected",
    muted: false,
    heard: "Reconnect to resume microphone audio and automatic submission.",
  });
  const [speech] = useState(() => createSpeech({ sound, setAnswer, setRecording, message }));
  const room = useRef<LiveRoom | null>(null);
  const retries = useRef({ count: 0, timer: 0 as number | ReturnType<typeof setTimeout> });
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // Each new question starts at its first line.
    box.current?.scrollTo({ top: 0 });
  }, [turn]);
  const request = (route: string, data: object = {}) =>
    call<Turn>(route, { session_id: session.id, ...data });
  const update = (patch: Partial<typeof state>) => setState((prev) => ({ ...prev, ...patch }));

  async function display(next: Turn) {
    retries.current.count = 0; // a committed turn means the connection worked
    current.current = next;
    setTurn(next);
    setAnswer("");
    if (next.finished) {
      room.current?.close();
      speech.stop();
      update({ connection: "Interview complete" });
      if (next.reason === "crisis") {
        sessionStorage.removeItem("interview");
        return;
      }
      sound("Microphone off · Preparing your report");
      const card = await call<Card>("report", { session_id: session.id });
      finish(card, next.lines.join(" "));
    } else if (mode === "manual") {
      speech.speak(next.lines.join(" "));
    }
  }
  function join() {
    room.current?.close();
    room.current = new LiveRoom(mode, {
      call: request,
      question: () => current.current!.lines.join("\n\n"),
      seq: () => current.current!.seq,
      busy: () => lock.current,
      update,
      sound,
      join,
      display,
      task,
      lost,
    });
    room.current.connect();
  }
  // Brief glitches should not end a conversation. Reconnect on our own a few times, then hand the choice back.
  function lost(reason: string, retry: boolean) {
    console.warn("Voice connection lost:", reason);
    const tries = retries.current;
    if (!retry || tries.count >= 3 || current.current?.finished) return;
    tries.count += 1;
    update({ connection: "Reconnecting", heard: reason + " Reconnecting…" });
    clearTimeout(tries.timer);
    tries.timer = setTimeout(() => {
      if (!current.current?.finished && room.current?.closed) join();
    }, 700 * tries.count);
  }
  function close() {
    room.current?.close();
    speech.stop();
    if (room.current) update({ connection: "Disconnected", heard: "Reconnect to continue." });
  }
  useEffect(() => {
    if (session.turn && !session.turn.finished) {
      if (native) join();
      else if (mode === "manual") speech.speak(session.turn.lines.join(" "));
    } else {
      task(async () => {
        try {
          await display(session.turn || (await request("current")));
        } catch (e) {
          if (!current.current && e instanceof Error && "status" in e && e.status === 400) {
            leave();
            throw Error("This tab can no longer access the saved interview.");
          }
          throw e;
        }
      });
    }
    window.addEventListener("pagehide", close);
    return () => {
      window.removeEventListener("pagehide", close);
      clearTimeout(retries.current.timer);
      room.current?.close();
      speech.stop();
    };
  }, []);
  const over = !!turn?.finished;
  useEffect(() => {
    // Reloading or closing the tab ends live audio and abandons the dictation in progress.
    if (over) return;
    const warn = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [over]);
  function send(text: string) {
    if (speech.active) return message("Finish dictation and review the transcript first.");
    speech.stop();
    task(async () => {
      try {
        const move = native && room.current?.ready ? { voice_move: "advance" } : {};
        const next = await request("answer", { seq: current.current!.seq + 1, text, ...move });
        if (!native) update({ connection: "Connected" });
        await display(next);
      } catch (e) {
        if (e instanceof TypeError) update({ connection: "Disconnected" });
        throw e;
      }
    });
  }
  function endInterview() {
    clearTimeout(retries.current.timer);
    setEnding(false);
    close();
    send("stop");
  }
  if (!turn)
    return (
      <section id="interview" className="room">
        <h1>Restoring your interview</h1>
        {!busy && <button onClick={() => location.reload()}>Retry</button>}
      </section>
    );
  const connected = state.connection === "Live";
  // The question must stay readable whenever it cannot be heard: text mode, no audio connection, no speech output.
  const unheard =
    mode === "text" || (native && !connected) || (mode === "manual" && !window.speechSynthesis);
  const captions = options.captions !== false || unheard || turn.finished;
  const stage = turn.finished
    ? "done"
    : state.muted
      ? "muted"
      : /^AI speaking/.test(audio)
        ? "speaking"
        : busy || /^(Preparing|Processing|Connecting)/.test(audio)
          ? "thinking"
          : /^Listening/.test(audio)
            ? "listening"
            : "idle";
  const tone = /^(Disconnected|Paused)/.test(state.connection) ? "bad" : /^(Live|Connected)/.test(state.connection) ? "good" : "";
  const online = tone === "good" ? "Online" : state.connection;
  const tailored = sessionStorage.tailored;
  return (
    <section id="interview" className="room" data-stage={stage}>
      <Waves />
      <TimeBar done={turn.finished} />
      <div className="roomBar">
        <div className="roomTitle">
          <i className="dot" aria-hidden="true" />
          <h1>{native ? "Live Interview" : "Interview"}</h1>
          <small id="position">{position(turn)}</small>
        </div>
        <div className="roomMeta">
          <Clock done={turn.finished} />
          <span id="connection" data-tone={tone}>
            {online}
          </span>
        </div>
      </div>
      <div className="stage">
        <div className="stageRow">
          <Bars side="left" />
          <div className="portrait">
            <Orb />
          </div>
          <Bars side="right" />
        </div>
        <div className="namePill">
          <Icon name="audio-lines" /> AI Interviewer
        </div>
        <small id="sound" aria-live="polite">
          {audio || (mode === "text" ? "Text mode" : "Microphone off")}
        </small>
        {tailored && (
          <small className="chip" id="tailored">
            <Icon name="file-text" /> Tailored to {tailored}
          </small>
        )}
      </div>
      {captions ? (
        <div id="captions" className="captions" ref={box}>
          <div className="bubbleRow">
            <span className="badge" aria-hidden="true">
              <Icon name="audio-lines" />
            </span>
            <div className="bubble">
              <p className="who">AI Interviewer</p>
              <div id="question" aria-live="polite">
                {turn.lines.map((line, i) => (
                  <p key={i}>{line}</p>
                ))}
              </div>
            </div>
          </div>
        </div>
      ) : (
        <p id="captionsOff" className="captions off">
          Captions are off. The interviewer is speaking aloud.
        </p>
      )}
      {turn.finished ? (
        turn.reason === "crisis" ? (
          <button onClick={leave}>Return to dashboard</button>
        ) : (
          !busy && <button onClick={() => task(() => display(turn))}>Retry report</button>
        )
      ) : (
        <>
          {native && (
            <p id="heard" className="hint" aria-live="polite">
              {state.heard}
            </p>
          )}
          <form
            id="reply"
            onSubmit={(e) => {
              e.preventDefault();
              send(answer);
            }}
          >
            {!native && (
              <div id="manualControls">
                <label>
                  Your answer
                  <textarea
                    id="answer"
                    required
                    maxLength={12000}
                    rows={5}
                    value={answer}
                    onChange={(e) => setAnswer(e.target.value)}
                    readOnly={busy}
                    placeholder={
                      mode === "manual" ? "Type or dictate, then review before sending." : "Type your answer."
                    }
                  />
                </label>
                <div className="actions">
                  {mode === "manual" && (
                    <>
                      <button type="button" id="mic" disabled={busy} onClick={() => speech.dictate()}>
                        {recording ? "Finish dictation" : "Dictate"}
                      </button>
                      <button
                        type="button"
                        id="repeat"
                        disabled={busy}
                        onClick={() => speech.speak(turn.lines.join(" "))}
                      >
                        <Icon name="volume-2" /> Hear again
                      </button>
                    </>
                  )}
                  <button className="primary" disabled={busy}>
                    Send answer <Icon name="arrow-right" />
                  </button>
                </div>
              </div>
            )}
            <div className="controls">
              {mode !== "text" && (
                <div className="ctl small">
                  <IconButton
                    id="captionsToggle"
                    tip={
                      unheard
                        ? "Captions stay on while the question cannot be heard"
                        : captions
                          ? "Turn captions off"
                          : "Turn captions on"
                    }
                    icon="captions"
                    pressed={captions}
                    disabled={unheard}
                    onClick={() => save({ captions: !captions })}
                  />
                </div>
              )}
              {native && (
                <div className="ctl main">
                  {connected ? (
                    <IconButton
                      id="mute"
                      className="primary big"
                      tip={state.muted ? "Unmute microphone" : "Mute microphone"}
                      icon={state.muted ? "mic-off" : "mic"}
                      pressed={state.muted}
                      onClick={() => room.current?.setMuted(!state.muted)}
                    />
                  ) : (
                    !["Connecting", "Reconnecting"].includes(state.connection) && (
                      <IconButton
                        id="reconnect"
                        className="primary big"
                        tip="Reconnect"
                        icon="rotate-cw"
                        disabled={busy}
                        onClick={join}
                      />
                    )
                  )}
                  <small aria-hidden="true">
                    {connected ? (state.muted ? "Muted · tap to unmute" : "Mic on · tap to mute") : "Tap to reconnect"}
                  </small>
                </div>
              )}
              <div className="ctl">
                <button
                  type="button"
                  id="stop"
                  className="endBtn"
                  aria-label="End interview"
                  onClick={() => setEnding(true)}
                >
                  <Icon name="phone" />
                </button>
                <small aria-hidden="true">End Interview</small>
              </div>
            </div>
            <p className="hint">
              {native ? providers[mode as keyof typeof providers] + " · " : ""}Say or type “skip” or “I don’t
              know” to move to the next question.
            </p>
          </form>
        </>
      )}
      {ending && !turn.finished && (
        <ConfirmDialog
          title="End this interview?"
          confirm="End and view report"
          cancel="Keep going"
          busy={busy}
          onConfirm={endInterview}
          onCancel={() => setEnding(false)}
        >
          <p>
            Your report will cover only the answers you have given so far, and unanswered topics will be
            unscored. You cannot resume this interview afterwards.
          </p>
        </ConfirmDialog>
      )}
    </section>
  );
}
