import type { QuestionData, DrillData, Turn_ } from "./types";
import { useLayoutEffect, useRef } from "react";
import { Icon, useStudio, useStored, titleCase, shortDate } from "./shared";

export function Complete() {
  const { closing, card } = useStudio().report!;
  return (
    <section id="complete" className="narrow">
      <div className="panel">
        <Icon name="circle-check" />
        <h1>Interview complete</h1>
        <p id="closing">{closing}</p>
        <p id="count">
          {card.scored} scored · {card.unscored} unscored
        </p>
        <a href="#report" className="primary">
          View report <Icon name="arrow-right" />
        </a>
      </div>
    </section>
  );
}
function Question({ q, focus }: { q: QuestionData; focus: boolean }) {
  const item = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    if (focus) requestAnimationFrame(() => item.current?.scrollIntoView());
  }, [focus]);
  return (
    <article ref={item} data-topic={q.phase || q.topic}>
      <small>
        {q.topic.replaceAll("_", " ")} ·{" "}
        {q.score == null ? "Unscored" : q.score + "/4 · " + q.confidence + " confidence"}
      </small>
      <h2>{q.question}</h2>
      {q.phase && (
        <small>
          {q.phase.replaceAll("_", " ")} · {q.difficulty} · {Math.round(q.weight * 100)}% weight
        </small>
      )}
      {q.score != null && <meter min="0" max="4" value={q.score} aria-label="Question score" />}
      {!!q.answers?.length && (
        <>
          <h3>Your answer</h3>
          {q.answers.map((answer, i) => (
            <div key={i}>
              {i > 0 && q.followup_questions?.[i - 1] && <h4>{q.followup_questions[i - 1]}</h4>}
              <p>{answer}</p>
            </div>
          ))}
        </>
      )}
      {q.evidence.map((e, i) => (
        <blockquote key={i}>
          “{e.quote}” — {e.signal}
        </blockquote>
      ))}
      {q.skipped && <p>Skipped</p>}
      {q.rationale && <p>{q.rationale}</p>}
      {q.missed.map((m, i) => (
        <p key={i}>To demonstrate · {m}</p>
      ))}
      {q.strengths.map((s, i) => (
        <p key={i}>{s}</p>
      ))}
      {q.practice_next && <p className="note">{q.practice_next}</p>}
    </article>
  );
}
function Conversation({ turns }: { turns: Turn_[] }) {
  return (
    <details id="conversation" className="panel">
      <summary>Full conversation · {turns.length} turns</summary>
      <ol className="transcript">
        {turns.map((t, i) => (
          <li key={i} className={t.speaker + (t.kind === "ack" ? " ack" : "")}>
            <small>{t.speaker === "interviewer" ? "Interviewer" : "You"}</small>
            <p>{t.text}</p>
          </li>
        ))}
      </ol>
    </details>
  );
}
export function Report() {
  const { report, remove, busy } = useStudio();
  const { row, card, topic } = report!;
  function download() {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([JSON.stringify(card, null, 2)], { type: "application/json" }));
    link.download = "practice-" + row.id + ".json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }
  return (
    <section id="report" className="narrow">
      <div className="row">
        <h1>Interview report</h1>
        <a href="#roadmap">
          Learning roadmap <Icon name="arrow-right" />
        </a>
      </div>
      <div id="card">
        <div className="panel summary">
          <small>
            {shortDate(row.date)} · {row.sample ? "Sample data" : "Local ID · " + row.id}
          </small>
          <h2>
            {card.overall == null
              ? "Insufficient evidence for an overall level"
              : "Practice level " + card.overall + " / 4"}
          </h2>
          <p>
            {card.scored} scored · {card.unscored} unscored
          </p>
          {!!card.summary?.strongest?.length && (
            <p>Strengths to build on · {card.summary.strongest.join(", ").replaceAll("_", " ")}</p>
          )}
          <small>{card.disclaimer}</small>
        </div>
        {card.questions.map((q, i) => (
          <Question key={i} q={q} focus={topic === (q.phase || q.topic)} />
        ))}
        {!!card.conversation?.length && <Conversation turns={card.conversation} />}
        {card.summary && (
          <>
            <h2>Practice plan</h2>
            <p>{card.summary.next}</p>
            {card.roadmap.map((d, i) => (
              <article key={i}>
                <small>Days {d.days}</small>
                <h2>{d.topic}</h2>
                <p>{d.criterion}</p>
                <p>{d.exercise}</p>
                <p>{d.project}</p>
                <p>{d.resource}</p>
              </article>
            ))}
          </>
        )}
      </div>
      <div className="actions">
        <button id="print" onClick={() => window.print()}>
          Print or save PDF
        </button>
        <button id="download" onClick={download}>
          Download JSON
        </button>
        <a href="#setup" className="primary">
          New session
        </a>
        {!row.sample && (
          <button id="delete" disabled={busy} onClick={remove}>
            Delete session
          </button>
        )}
      </div>
    </section>
  );
}
function Drill({ drill, id }: { drill: DrillData; id: string }) {
  const [done, setDone] = useStored(id, false);
  const { edit, go } = useStudio();
  return (
    <article>
      <label className="choice">
        <input type="checkbox" checked={done} onChange={(e) => setDone(e.target.checked)} />
        Days {drill.days} · {titleCase(drill.topic)}
      </label>
      <h2>{drill.exercise}</h2>
      <p>{drill.criterion}</p>
      <p>{drill.project}</p>
      <p>{drill.resource}</p>
      <button
        onClick={() => {
          edit({ goals: drill.exercise.slice(0, 1000) });
          go("setup");
        }}
      >
        Practice this topic
      </button>
    </article>
  );
}
export function Roadmap() {
  const { report, entries } = useStudio();
  const row = report?.row || entries[0];
  return (
    <section id="roadmap">
      <h1>Learning roadmap</h1>
      <p id="source">
        {row
          ? "Based on your " +
            shortDate(row.date) +
            " interview · " +
            (row.sample ? "Sample data" : "My data")
          : "Complete an interview to get a practice plan."}
      </p>
      <div id="tasks">
        {row && !row.roadmap.length && <p>{row.summary?.next || "More scored answers are needed."}</p>}
        {row?.roadmap.map((d, i) => <Drill key={row.id + ":" + i} id={row.id + ":" + i} drill={d} />)}
      </div>
    </section>
  );
}
