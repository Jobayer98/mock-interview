import type { Preferences, ProfileData } from "./types";
import { Fragment, useLayoutEffect, useRef } from "react";
import {
  Avatar, call, cli, encode, Icon, interviewerLabel, Mode, newId, phases, portrait, ProviderHint, titleCase, useStudio,
} from "./shared";
import type { Interviewer } from "./shared";
import { providers, isNative } from "./voice";

function ResumeInput(props: React.ComponentProps<"input">) {
  const { file, chooseFile, busy } = useStudio();
  const input = useRef<HTMLInputElement>(null);
  useLayoutEffect(() => {
    if (!input.current || input.current.files?.[0] === file) return;
    const files = new DataTransfer();
    if (file) files.items.add(file);
    input.current.files = files.files;
  }, [file]);
  return (
    <input
      type="file"
      accept=".pdf,.docx,.txt"
      ref={input}
      disabled={busy}
      onChange={(e) => chooseFile(e.target.files?.[0] || null)}
      {...props}
    />
  );
}
const size = (bytes: number) => (bytes < 1024 * 1024 ? Math.max(1, Math.round(bytes / 1024)) + " KB" : (bytes / 1024 / 1024).toFixed(1) + " MB");
function ResumeStatus() {
  const { file, resume, chooseFile, setProfile, busy } = useStudio();
  if (!file && !resume) return null;
  return (
    <div id="resumeStatus" className="resumeCard">
      <Icon name="file-text" />
      <span>
        <strong>{file?.name || resume!.name}</strong>
        <small>
          {file
            ? size(file.size) + (resume ? " · Analyzed" : " · Not analyzed yet")
            : "Analyzed earlier · attach the file again to use it in a new interview"}
        </small>
      </span>
      <button
        type="button"
        id="removeResume"
        disabled={busy}
        onClick={() => (file ? chooseFile(null) : setProfile(null))}
      >
        {file ? "Remove" : "Forget"}
      </button>
    </div>
  );
}
function Notice() {
  return cli ? "Developer testing only. This session uses your signed-in Claude CLI. " : null;
}
function Insights() {
  const { profile } = useStudio();
  if (!profile) return <p>Analyze a resume to see skills, experience and projects here.</p>;
  return (
    <>
      <h3>Estimated level · {titleCase(profile.seniority.level)}</h3>
      {profile.skills.map((skill, i) => (
        <span className="pill" key={i}>
          {skill.name}
        </span>
      ))}
      {[...profile.experience, ...profile.projects, ...profile.education].map((item, i) => (
        <Fragment key={i}>
          <h3>
            {[item.title, item.company, item.name, item.degree, item.institution]
              .filter(Boolean)
              .join(" · ") || "Experience"}
          </h3>
          {item.bullets?.map((b, j) => <p key={j}>{b.text}</p>)}
        </Fragment>
      ))}
      <a href="#setup">Use in interview →</a>
    </>
  );
}

export function Resume() {
  const { task, profile, file, setProfile, chooseFile, message, busy } = useStudio();
  function analyze(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    task(async () => {
      setProfile(
        await call<ProfileData>("analyze", {
          session_id: newId(),
          consent: true,
          resume: await encode(file),
        }),
        file?.name,
      );
      message("Resume analyzed.");
    });
  }
  return (
    <section id="resume" className="narrow">
      <h1>Resume analysis</h1>
      <p>Review the skills and experience AI can use to tailor your interview.</p>
      <form id="upload" onSubmit={analyze} className="panel">
        <label className="drop">
          <Icon name="upload" />
          Choose a resume
          <ResumeInput id="file" required />
          <small>PDF, DOCX or TXT · Up to 5 MB</small>
        </label>
        <p className="note">
          <Notice />
          AI practice uses Anthropic to analyze filtered excerpts. Filtering can miss identifying details. This tab
          keeps the analysis, not the file, until you clear it or close the tab. Starting an interview with this
          file analyzes it again.
        </p>
        <label className="choice">
          <input required type="checkbox" name="agree" /> I agree to resume processing.
        </label>
        <div className="actions">
          <button disabled={busy} className="primary">
            Analyze resume
          </button>
          <button
            type="button"
            id="clear"
            disabled={busy}
            onClick={(e) => {
              e.currentTarget.form?.reset();
              chooseFile(null);
              message("Resume cleared.");
            }}
          >
            Clear resume
          </button>
        </div>
      </form>
      <ResumeStatus />
      {profile && (
        <div id="preview" className="panel">
          <Insights />
        </div>
      )}
    </section>
  );
}
export function Profile() {
  const { name, options, update, task, message, busy, prefs } = useStudio();
  function choose(e: React.ChangeEvent<HTMLInputElement>) {
    const input = e.target;
    const photo = input.files?.[0];
    if (!photo) return;
    task(async () => {
      try {
        update({ photo: await portrait(photo) });
      } finally {
        input.value = "";
      }
      message("Photo saved.");
    });
  }
  return (
    <section id="profile" className="narrow">
      <h1>Candidate profile</h1>
      <div className="panel">
        <div className="row">
          <h2 className="username">{name}</h2>
          <a href="#settings">Edit profile</a>
        </div>
        <div className="photoRow">
          <Avatar className="large" />
          <div>
            <p>{titleCase(prefs.level)} {prefs.role}</p>
            <div className="actions">
              <label className="button">
                {options.photo ? "Change photo" : "Add photo"}
                <input id="photo" type="file" accept="image/jpeg,image/png,image/webp" disabled={busy} onChange={choose} />
              </label>
              {options.photo && (
                <button type="button" id="removePhoto" onClick={() => update({ photo: "" })}>
                  Remove
                </button>
              )}
            </div>
            <small>Shown beside the interviewer. It stays in this browser tab and is never uploaded.</small>
          </div>
        </div>
        <p id="goal">{options.goal || "Set a practice goal in settings."}</p>
        <a href="#setup">
          Configure interview <Icon name="arrow-right" />
        </a>
      </div>
      <div className="panel">
        <div className="row">
          <h2>Resume insights</h2>
          <a href="#resume">Upload resume</a>
        </div>
        <div id="insights">
          <Insights />
        </div>
      </div>
    </section>
  );
}
export function Settings() {
  const { options, update, edit, message } = useStudio();
  function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = Object.fromEntries(
      Array.from(new FormData(e.currentTarget), ([key, value]) => [key, String(value)] as const),
    );
    update({
      ...data,
      displayName: data.displayName.trim(),
      duration: Number(data.duration),
      captions: new FormData(e.currentTarget).has("captions"),
    });
    edit({ minutes: Number(data.duration), goals: data.goal });
    message("Preferences saved.");
  }
  return (
    <section id="settings" className="narrow">
      <h1>Settings &amp; profile</h1>
      <form id="options" onSubmit={submit} className="panel">
        <h2>Practice preferences</h2>
        <p>Saved in this browser tab. Your practice goal is included when you start a session.</p>
        <label>
          Display name
          <input
            name="displayName"
            defaultValue={options.displayName}
            maxLength={50}
            placeholder="Candidate"
          />
        </label>
        <label>
          Practice goal
          <input
            name="goal"
            defaultValue={options.goal}
            maxLength={1000}
            placeholder="Explain trade-offs with concrete examples"
          />
        </label>
        <div className="grid">
          <label>
            Default duration in minutes
            <input
              name="duration"
              defaultValue={options.duration}
              type="number"
              required
              min="5"
              max="120"
            />
          </label>
          <label>
            Appearance
            <select name="appearance" key={options.appearance} defaultValue={options.appearance}>
              <option value="light">Light</option>
              <option value="dark">Dark</option>
              <option value="system">System</option>
            </select>
          </label>
        </div>
        <label>
          Interview mode
          <Mode defaultValue={options.mode} />
        </label>
        <label className="choice">
          <input type="checkbox" name="captions" defaultChecked={options.captions !== false} /> Show captions
          during voice interviews. You can also switch them on or off inside the room.
        </label>
        <button className="primary">Save changes</button>
      </form>
      <div className="panel">
        <h2>Local data</h2>
        <p>
          Closing this tab clears access to your interview history here. To erase saved interviews from disk,
          delete them from their reports before closing.
        </p>
        <a href="#history">Manage interviews</a>
      </div>
    </section>
  );
}
const levelsByRole: Record<string, string[]> = {
  "software engineer": ["junior", "intern", "mid", "senior", "lead"],
  "backend engineer": ["junior"],
  "frontend engineer": ["junior"],
  "data analyst": ["junior"],
  "data scientist": ["senior"],
  "product manager": ["mid"],
};

export function Setup() {
  const { prefs, edit, update, file, resume, missing, setReady, go, message, busy } = useStudio();
  function field(name: keyof Omit<Preferences, "phases" | "interviewer">) {
    return {
      name,
      value: prefs[name],
      onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) =>
        edit({ [name]: e.target.value }),
    };
  }
  function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!prefs.phases.length || Number(prefs.minutes) < Math.max(5, 2 + prefs.phases.length))
      return message("Choose at least one topic. Allow one minute per topic plus two minutes.");
    if (missing) return message("Configure the selected provider or choose another interview mode.");
    setReady(true);
    go("prepare");
  }
  return (
    <section id="setup" className="narrow">
      <small className="step">Step 1 of 2 · Configuration</small>
      <h1>Plan your interview</h1>
      <form id="preferences" onSubmit={submit} className="panel">
        <div className="grid">
          <label>
            Target role
            <select name="role" value={prefs.role} onChange={(e) => {
              const role = e.target.value;
              edit({ role, level: levelsByRole[role][0] });
            }}>
              {Object.keys(levelsByRole).map(role => <option key={role} value={role}>{titleCase(role)}</option>)}
            </select>
          </label>
          <label>
            Experience level
            <select {...field("level")}>
              {levelsByRole[prefs.role].map(level => <option key={level} value={level}>{titleCase(level)}</option>)}
            </select>
          </label>
          <label>
            Difficulty
            <select {...field("difficulty")}>
              <option value="foundation">Foundation</option>
              <option value="standard">Standard</option>
              <option value="stretch">Stretch</option>
            </select>
          </label>
          <label>
            Maximum duration in minutes
            <input {...field("minutes")} type="number" min="5" max="120" required />
          </label>
        </div>
        <fieldset>
          <legend>Practice topics</legend>
          <div id="topics" className="grid">
            {phases.map((phase) => (
              <label key={phase}>
                <input
                  type="checkbox"
                  name="phases"
                  value={phase}
                  checked={prefs.phases.includes(phase)}
                  onChange={(e) =>
                    edit({
                      phases: phases.filter((p) =>
                        p === phase ? e.target.checked : prefs.phases.includes(p),
                      ),
                    })
                  }
                />
                {titleCase(phase)}
              </label>
            ))}
          </div>
        </fieldset>
        <details id="tailor" open={!!(prefs.goals || prefs.job_description || file || resume)}>
          <summary>
            Tailor with a resume, job description or goal
            {file && <span className="pill">{file.name}</span>}
          </summary>
          <label>
            Resume · PDF, DOCX or TXT up to 5 MB
            <ResumeInput name="resume" />
          </label>
          <ResumeStatus />
          <label>
            Job description<textarea {...field("job_description")} maxLength={20000} rows={3}></textarea>
          </label>
          <label>
            Practice goals
            <input {...field("goals")} maxLength={1000} placeholder="For example, SQL and testing" />
          </label>
        </details>
        <div className="grid">
          <label>
            Interview mode
            <Mode />
          </label>
          <label>
            Interviewer
            <select
              name="interviewer"
              value={prefs.interviewer}
              onChange={(e) => {
                const interviewer = e.target.value as Interviewer;
                update({ interviewer });
                edit({ interviewer });
              }}
            >
              <option value="female">{interviewerLabel("female")}</option>
              <option value="male">{interviewerLabel("male")}</option>
            </select>
          </label>
        </div>
        <ProviderHint />
        <button disabled={busy} className="primary">
          Continue <Icon name="arrow-right" />
        </button>
      </form>
    </section>
  );
}
export function Prepare() {
  const {
    prefs,
    options: { mode },
    file,
    busy,
    start,
  } = useStudio();
  const native = isNative(mode);
  const instructions = native
    ? "Live with " +
      providers[mode as keyof typeof providers] +
      ". Allow microphone access, then speak naturally. Pause to submit your answer. Use headphones to avoid echo."
    : mode === "manual"
      ? "Find a quiet spot. Select Dictate and allow microphone access, then review each answer before sending. You can also type."
      : "Type each answer and review it before sending.";
  return (
    <section id="prepare" className="narrow">
      <small className="step">Step 2 of 2 · Preparation</small>
      <h1>Before you begin</h1>
      <form id="ready" onSubmit={start} className="panel">
        <h2 id="plan">{titleCase(prefs.level)} {titleCase(prefs.role)} · Up to {prefs.minutes} min</h2>
        <p id="selected">
          {prefs.phases.map(titleCase).join(" · ")}
          {file && " · Resume attached"}
        </p>
        <p id="interviewer">Interviewer: {interviewerLabel(prefs.interviewer)}</p>
        <ol>
          <li>Start with a greeting and your background. This opening is unscored.</li>
          <li id="instructions">{instructions}</li>
          <li>
            Ask your own questions at the end. Answers come only from the job description you add, and the sentence
            used is read out.
          </li>
        </ol>
        <p className="note">
          <Notice />
          AI practice uses draft rubrics. Feedback is for learning only. Anthropic receives filtered resume
          excerpts and answers. Filtering can miss identifying details. Browser speech services may process
          audio and spoken text remotely. The app saves text locally until deleted. Use a private computer.
        </p>
        <label className="choice">
          <input type="checkbox" name="consent" required /> I agree to this processing and local storage.
        </label>
        {native && (
          <p id="voiceConsent" className="note">
            {providers[mode as keyof typeof providers]} receives microphone audio and planned interview
            questions directly. Speech is transcribed and submitted automatically. Provider charges may apply.
          </p>
        )}
        <div className="actions">
          <a href="#setup">Back to setup</a>
          <button disabled={busy} className="primary">
            Begin interview <Icon name="mic" />
          </button>
        </div>
      </form>
    </section>
  );
}
