import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Options, Entry, Card, Preferences, ProfileData, ReportData, Session, Turn } from "./types";
import { pages, read, useStored, call, phases, newId, encode } from "./shared";
import { available, isNative } from "./voice";
import { samples } from "./samples";
const initialOptions = read<Options>("options", {
  mode: "",
  appearance: "system",
  duration: 30,
  displayName: "",
  goal: "",
  captions: true,
});
initialOptions.mode ||= initialOptions.voice === false ? "text" : available[0] || "manual";

const endSession = () => ["interview", "startedAt", "tailored"].forEach((key) => sessionStorage.removeItem(key));

export function useStudioState() {
  const [hash, setHash] = useState(location.hash.slice(1));
  const [options, setOptions] = useStored("options", initialOptions);
  const mode = options.mode ?? initialOptions.mode;
  const [records, setRecords] = useStored<Entry[]>("records", []);
  const [demo, setDemo] = useStored("demo", !records.length);
  // The analysis (skills and experience, never the file) survives reloads in this tab so a candidate can
  // still see what their resume contributed. The file itself is only kept in memory.
  const [saved, save] = useStored<{ name: string; profile: ProfileData } | null>("resume", null);
  const [file, setFile] = useState<File | null>(null);
  const profile = saved?.profile ?? null;
  const resume = saved ? { name: saved.name, attached: !!file } : null;
  const [prefs, setPrefs] = useState<Preferences>({
    role: "software engineer",
    level: "junior",
    minutes: options.duration,
    goals: options.goal,
    job_description: "",
    difficulty: "standard",
    phases,
    interviewer: options.interviewer || "female",
  });
  const [ready, setReady] = useState(false);
  const [session, setSession] = useState<Session | null>(() =>
    sessionStorage.interview
      ? {
          id: sessionStorage.interview,
          mode: sessionStorage.activeMode || (sessionStorage.voice === "true" ? "manual" : "text"),
        }
      : null,
  );
  const [report, setReport] = useState<ReportData | null>(null);
  const [status, message] = useState("");
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  const attempt = useRef<string | null>(null);
  const entries: Entry[] = demo ? samples.map((row) => ({ ...row, sample: true as const })) : records;
  const name = options.displayName || (demo ? "Alex Morgan" : "Candidate");
  const missing = isNative(mode) && !available.includes(mode);
  let page = Object.hasOwn(pages, hash) ? hash : "dashboard";
  if (page === "interview" && !session) page = "dashboard";
  if (page === "prepare" && !ready) page = "setup";
  if (page === "report" && !report) page = "history";
  if (page === "complete" && report?.closing == null) page = "dashboard";
  if (session) page = "interview";

  function go(next: string) {
    if (location.hash !== "#" + next) history.pushState(null, "", "#" + next);
    setHash(next);
    message("");
  }
  useEffect(() => {
    function changed() {
      setHash(location.hash.slice(1));
      message("");
    }
    window.addEventListener("hashchange", changed);
    return () => window.removeEventListener("hashchange", changed);
  }, []);
  useLayoutEffect(() => {
    if (location.hash !== "#" + page) history.replaceState(null, "", "#" + page);
    document.title = pages[page][0] + " · Mock Interview AI";
    window.scrollTo(0, 0);
    document.getElementById("main")?.focus({ preventScroll: true });
  }, [page, hash]);
  function update(values: Partial<Options>) {
    if (values.mode && values.mode !== mode) setReady(false);
    setOptions({ ...options, mode, ...values });
  }
  function edit(values: Partial<Preferences>) {
    setPrefs((prev) => ({ ...prev, ...values }));
    setReady(false);
  }
  function setProfile(next: ProfileData | null, name = file?.name || saved?.name || "Resume") {
    save(next && { name, profile: next });
  }
  function chooseFile(next: File | null) {
    setFile(next);
    setProfile(null);
    setReady(false);
  }
  async function task(action: () => Promise<void>, quiet = false) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    message(quiet ? "" : "Working…");
    try {
      await action();
      message((prev) => (prev === "Working…" ? "" : prev));
    } catch (e) {
      message(
        e instanceof TypeError
          ? "Connection lost. Retry or reload to resume."
          : e instanceof Error
            ? e.message
            : "Request failed.",
      );
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  function start(e: React.FormEvent) {
    e.preventDefault();
    if (!ready || missing) return go("setup");
    task(async () => {
      const id = (attempt.current ||= newId());
      const turn = await call<Turn>("start", {
        session_id: id,
        preferences: { ...prefs, minutes: Number(prefs.minutes) },
        consent: true,
        resume: await encode(file),
      });
      attempt.current = null;
      const { resume: tailored, ...first } = turn;
      if (tailored) setProfile(tailored);
      Object.assign(sessionStorage, {
        interview: id,
        startedAt: String(Date.now()),
        tailored: tailored && file ? file.name : "",
        startedMode: mode,
        activeMode: mode,
        minutes: String(prefs.minutes),
        voice: String(mode !== "text"),
      });
      setSession({ id, turn: first, mode });
      setReady(false);
      go("interview");
    });
  }
  function finish(card: Card, closing: string) {
    if (!session) return;
    const row = {
      id: session.id,
      role: card.role,
      date: Date.now(),
      voice: session.mode !== "text",
      mode: sessionStorage.startedMode || session.mode,
      minutes: read<number>("minutes", 30),
      overall: card.overall,
      questions: card.questions.map(({ phase, topic, score }) => ({ phase, topic, score })),
      roadmap: card.roadmap,
      summary: card.summary,
    };
    setRecords([row, ...records.filter((r) => r.id !== row.id)]);
    setReport({ row, card, closing });
    setDemo(false);
    endSession();
    setSession(null);
    go("complete");
  }
  function leave() {
    endSession();
    setSession(null);
    go("dashboard");
  }
  function openReport(row: Entry, topic?: string) {
    task(async () => {
      const card = row.sample ? row : await call<Card>("report", { session_id: row.id });
      setReport({ row, card, topic });
      go("report");
    });
  }
  function remove() {
    if (
      !report ||
      report.row.sample ||
      !confirm("Delete this local interview and its report? Exported files are separate.")
    )
      return;
    task(async () => {
      const { id, roadmap } = report.row;
      await call("delete", { session_id: id });
      roadmap.forEach((_, i) => sessionStorage.removeItem(id + ":" + i));
      setRecords(records.filter((r) => r.id !== id));
      setReport(null);
      go("history");
    });
  }
  function toggleDemo() {
    setDemo(!demo);
    setReport(null);
    if (page === "report") go("history");
  }
  return {
    page,
    go,
    options: { ...options, mode },
    update,
    missing,
    name,
    entries,
    demo,
    toggleDemo,
    profile,
    resume,
    setProfile,
    file,
    chooseFile,
    prefs,
    edit,
    setReady,
    start,
    session,
    leave,
    finish,
    report,
    openReport,
    remove,
    task,
    busy,
    lock,
    status,
    message,
  };
}
