import type { Entry } from "./types";
import { Fragment, useState } from "react";
import { useStudio, Icon, Mode, ProviderHint, Orb, shortDate, titleCase } from "./shared";
import { providers, isNative } from "./voice";

function HistoryRows({ rows }: { rows: Entry[] }) {
  const { busy, openReport } = useStudio();
  if (!rows.length) return <p>No interviews in this tab yet. Start a session to see your report here.</p>;
  return rows.map((row) => (
    <button key={row.id} className="session" disabled={busy} onClick={() => openReport(row)}>
      <span className="tile">
        <Icon name={row.voice ? "audio-lines" : "code-xml"} />
      </span>
      <span>
        {titleCase(row.role || "Junior Software Engineer")}
        <small>
          {providers[row.mode as keyof typeof providers] || (row.voice ? "Voice" : "Text")} · {row.minutes}{" "}
          min plan
        </small>
      </span>
      <time>
        {shortDate(row.date)}, {new Date(row.date).getFullYear()}
      </time>
      <strong>{row.overall == null ? "Partial" : row.overall + " / 4"}</strong>
      <Icon name="chevron-right" />
    </button>
  ));
}
export function History() {
  const { demo, entries } = useStudio();
  return (
    <section id="history">
      <div className="row">
        <h1>Interview history</h1>
        <a className="primary" href="#setup">
          Start interview <Icon name="arrow-right" />
        </a>
      </div>
      <p id="scope">
        {demo ? "Sample interviews for demonstration only." : "Interviews completed in this browser tab."}
      </p>
      <div className="panel" id="sessions">
        <HistoryRows rows={entries} />
      </div>
    </section>
  );
}
function Plot({ days }: { days: number }) {
  const { entries } = useStudio();
  const data = entries
    .filter(
      (r): r is Entry & { overall: number } => r.overall != null && Date.now() - r.date <= days * 86400000,
    )
    .reverse();
  if (!data.length) return <p>No overall scores in this period.</p>;
  const last = data.at(-1)!.overall;
  const delta = +(last - data[0].overall).toFixed(2);
  const points = data.map((r, i) => [
    data.length === 1 ? 200 : (i * 400) / (data.length - 1),
    144 - 36 * r.overall,
  ]);
  let path = "M" + points[0].join(" ");
  for (let i = 1; i < points.length; i++) {
    const [x, y] = points[i],
      [px, py] = points[i - 1],
      mid = (x + px) / 2;
    path += ` C${mid} ${py} ${mid} ${y} ${x} ${y}`;
  }
  const label = data.map((r) => shortDate(r.date) + " " + r.overall + "/4").join(", ");

  return (
    <>
      <div className="score">
        {last} <span>/ 4</span>
        {data.length > 1 && (
          <small className={delta < 0 ? "delta down" : "delta"}>
            <Icon name={delta < 0 ? "arrow-down-right" : "arrow-up-right"} />
            {Math.abs(delta)}
          </small>
        )}
      </div>
      <small>Latest score{data.length > 1 && " · Change since " + shortDate(data[0].date)}</small>
      <div className="chart">
        <svg role="img" aria-label={label} viewBox="0 0 400 144" preserveAspectRatio="none">
          <defs>
            <linearGradient id="fill" x2="0" y2="1">
              <stop stopColor="currentColor" stopOpacity=".23" />
              <stop offset="1" stopColor="currentColor" stopOpacity=".01" />
            </linearGradient>
          </defs>
          {[0, 36, 72, 108, 144].map((y) => (
            <path key={y} d={"M0 " + y + "h400"} stroke="var(--border)" strokeDasharray="4 4" />
          ))}
          <path d={path + " V144 H0Z"} fill="url(#fill)" />
          <path
            d={path}
            stroke="currentColor"
            strokeWidth="2.8"
            vectorEffect="non-scaling-stroke"
            fill="none"
          />
        </svg>
        {[0, 1, 2, 3, 4].map((n) => (
          <small key={n} style={{ top: n * 25 + "%" }}>
            {4 - n}
          </small>
        ))}
        {points.map(([x, y], i) => {
          const tick =
            i === points.length - 1 ||
            (i % Math.ceil(data.length / 5) === 0 && i < points.length - 1 - Math.floor(data.length / 8));
          return (
            <Fragment key={i}>
              <b
                style={{ left: x / 4 + "%", top: y / 1.44 + "%" }}
                data-value={shortDate(data[i].date) + " · " + data[i].overall}
              />
              {tick && <time style={{ left: x / 4 + "%" }}>{shortDate(data[i].date)}</time>}
            </Fragment>
          );
        })}
      </div>
    </>
  );
}

function Overview({ details = false }) {
  const { entries, openReport, busy } = useStudio();
  const [days, setDays] = useState(30);
  const groups = new Map<string, { name: string; values: number[]; latest: Entry }>();
  for (const row of entries) {
    for (const q of row.questions) {
      if (q.score == null) continue;
      const name = q.phase || q.topic;
      if (!groups.has(name)) groups.set(name, { name, values: [], latest: row });
      groups.get(name)!.values.push(q.score);
    }
  }
  const scores = [...groups.values()].map((group) => ({
    ...group,
    avg: (group.values.reduce((a, b) => a + b) / group.values.length).toFixed(1),
  }));
  return (
    <>
      <div id={details ? "breakdown" : "overview"} className="overview">
        <div className="panel">
          <div className="row">
            <h2>Performance trend</h2>
            <select aria-label="Trend period" value={days} onChange={(e) => setDays(+e.target.value)}>
              {[30, 7, 90].map((d) => (
                <option key={d} value={d}>
                  Last {d} days
                </option>
              ))}
            </select>
          </div>
          <div className="plot">
            <Plot days={days} />
          </div>
        </div>
        <div className="panel">
          <div className="row">
            <h2>Competency scores</h2>
            {details ? (
              <small>All sessions</small>
            ) : (
              <a href="#analytics">
                Details <Icon name="arrow-right" />
              </a>
            )}
          </div>
          <div className="bars">
            {!scores.length && <p>Scored topics will appear here after your interview.</p>}
            {scores.map(({ name, avg }) => (
              <div key={name}>
                <span>{titleCase(name)}</span>
                <progress max="4" value={avg} aria-label={titleCase(name)} />
                <strong>{avg}</strong>
              </div>
            ))}
          </div>
        </div>
      </div>
      {details && (
        <div id="detail">
          {scores.map(({ name, avg, latest, values }) => (
            <div key={name} className="panel">
              <h2>
                {titleCase(name)} · {avg} / 4
              </h2>
              <p>
                {values.length} scored answers · Latest {values[0]}/4 · Range {Math.min(...values)}–
                {Math.max(...values)}
              </p>
              <button disabled={busy} onClick={() => openReport(latest, name)}>
                Review latest evidence
              </button>
            </div>
          ))}
        </div>
      )}
    </>
  );
}
export function Analytics() {
  return (
    <section id="analytics">
      <h1>Competency analytics</h1>
      <p>Track scored interviews and compare the average level for each topic.</p>
      <Overview details />
    </section>
  );
}
function Waves() {
  return (
    <svg id="waves" aria-hidden="true" viewBox="0 0 650 240" preserveAspectRatio="none">
      {Array.from({ length: 64 }, (_, i) => {
        const t = i / 63;
        return (
          <path
            key={i}
            d={`M0 ${140 + 40 * t} C155 ${210 - 200 * t} 180 ${-70 + 370 * t} 350 120 S510 ${290 - 280 * t} 670 ${32 + 140 * t}`}
            fill="none"
            stroke="currentColor"
            opacity={0.18 + 0.2 * t}
            strokeWidth=".85"
          />
        );
      })}
    </svg>
  );
}
export function Dashboard() {
  const { demo, name, entries, prefs, options } = useStudio();
  const welcome = demo
    ? "Welcome back, " + name.split(" ")[0]
    : options.displayName
      ? "Welcome, " + name.split(" ")[0]
      : "Welcome to Mock Interview AI";
  return (
    <section id="dashboard">
      <div className="row greeting">
        <h1 id="welcome">{welcome}</h1>
        <span id="date">
          <Icon name="calendar-days" />
          {new Date().toLocaleDateString("en-US", {
            weekday: "long",
            month: "long",
            day: "numeric",
            year: "numeric",
          })}
        </span>
      </div>
      <div className="hero">
        <Waves />
        <Orb />
        <div className="heroCopy">
          <small>
            <Icon name="audio-lines" />{" "}
            {isNative(options.mode)
              ? "Live speech-to-speech"
              : options.mode === "text"
                ? "Text interview"
                : "Read aloud & dictation"}
          </small>
          <h2>Ready for your next interview?</h2>
          <p id="defaults">
            {titleCase(prefs.level)} {titleCase(prefs.role)} · Up to {prefs.minutes} min · {prefs.phases.length}{" "}
            {prefs.phases.length === 1 ? "topic" : "topics"}
          </p>
          <div className="modeRow">
            <Mode dashboard />
            <a className="primary" href="#setup">
              Start interview <Icon name="arrow-right" />
            </a>
          </div>
          <ProviderHint />
        </div>
      </div>
      <Overview />
      <div className="panel">
        <div className="row">
          <h2>Recent interviews</h2>
          <a href="#history">
            View all <Icon name="arrow-right" />
          </a>
        </div>
        <div id="recent">
          <HistoryRows rows={entries.slice(0, 3)} />
        </div>
      </div>
    </section>
  );
}
