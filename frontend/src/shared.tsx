import { createContext, useContext, useLayoutEffect, useRef, useState } from "react";
export const Studio = createContext<ReturnType<typeof import("./state").useStudioState> | null>(null);
export const useStudio = () => useContext(Studio)!;
export const titleCase = (s: string) => s[0].toUpperCase() + s.slice(1).replaceAll("_", " ");
export const read = <T,>(key: string, fallback: T): T =>
  JSON.parse(sessionStorage.getItem(key) || "null") ?? fallback;
export const save = (key: string, value: unknown) => sessionStorage.setItem(key, JSON.stringify(value));
export const pages: Record<string, [string, string?]> = {
  dashboard: ["Dashboard", "layout-dashboard"],
  setup: ["New interview", "mic"],
  history: ["Interview history", "history"],
  analytics: ["Analytics", "chart-no-axes-column"],
  roadmap: ["Learning roadmap", "map"],
  resume: ["Resume", "file-text"],
  profile: ["My profile", "user-round"],
  settings: ["Settings", "settings"],
  prepare: ["Preparation"],
  interview: ["Interview room"],
  complete: ["Interview complete"],
  report: ["Interview report"],
};

export const shortDate = (date: number) =>
  new Date(date).toLocaleDateString("en-US", { month: "short", day: "numeric" });
export const phases = [
  "technical",
  "problem_solving",
  "communication",
  "practical",
  "behavioral",
  "adaptability",
];
// Keep the names in step with INTERVIEWERS in interview/voice.py.
export const interviewers = { female: "Sarah", male: "Daniel" };
export type Interviewer = keyof typeof interviewers;
export const interviewerLabel = (who: Interviewer) => `${interviewers[who]} · ${titleCase(who)} voice`;
export const newId = () => crypto.randomUUID().replaceAll("-", "");
export const cli = document.body.dataset.cli === "true";
export function useStored<T>(key: string, fallback: T): [T, (next: T) => void] {
  const [value, set] = useState(() => read(key, fallback));
  return [
    value,
    (next) => {
      save(key, next);
      set(next);
    },
  ];
}
export async function call<T>(route: string, data: unknown): Promise<T> {
  const response = await fetch("/" + route, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  const body = await response.json();
  if (!response.ok)
    throw Object.assign(Error(body.error || "Request failed. Reload to resume."), {
      status: response.status,
    });
  return body;
}
export async function encode(file: File | null) {
  if (!file?.name) return null;
  if (!file.size || file.size > 5 * 1024 * 1024) throw Error("Choose a non-empty file up to 5 MB.");
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  for (let i = 0; i < bytes.length; i += 8192) binary += String.fromCharCode(...bytes.subarray(i, i + 8192));
  return { suffix: file.name.slice(file.name.lastIndexOf(".")).toLowerCase(), content: btoa(binary) };
}

export function Icon({ name }: { name: string }) {
  return (
    <i>
      <svg className="icon" aria-hidden="true">
        <use href={"/icons.svg#" + name} />
      </svg>
    </i>
  );
}
export function ConfirmDialog({
  title,
  children,
  confirm,
  cancel,
  busy,
  onConfirm,
  onCancel,
}: React.PropsWithChildren<{
  title: string;
  confirm: string;
  cancel: string;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}>) {
  const dialog = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    // showModal traps focus, makes the page inert and closes on Escape.
    if (dialog.current && !dialog.current.open) dialog.current.showModal();
  }, []);
  return (
    <dialog
      ref={dialog}
      className="confirm"
      aria-labelledby="confirmTitle"
      onCancel={(e) => {
        e.preventDefault();
        onCancel();
      }}
      onClick={(e) => e.target === dialog.current && onCancel()}
    >
      <Icon name="triangle-alert" />
      <h2 id="confirmTitle">{title}</h2>
      {children}
      <div className="actions">
        <button type="button" id="confirmCancel" autoFocus onClick={onCancel}>
          {cancel}
        </button>
        <button type="button" id="confirmOk" className="danger solid" disabled={busy} onClick={onConfirm}>
          {confirm}
        </button>
      </div>
    </dialog>
  );
}
const initials = (name: string) =>
  name
    .split(/\s+/)
    .slice(0, 2)
    .map((s) => s[0])
    .join("")
    .toUpperCase();
// `own` is for the interview itself, where the sample profile's initials would be someone else's.
export function Avatar({ className = "", own = false }: { className?: string; own?: boolean }) {
  const { name, options } = useStudio();
  return options.photo ? (
    <img className={"avatar " + className} src={options.photo} alt="" decoding="async" />
  ) : (
    <b className={"avatar " + className} aria-hidden="true">
      {own && !options.displayName ? <Icon name="user-round" /> : initials(name)}
    </b>
  );
}
// Cropped to a small square here in the browser. This also drops the location and camera details phones add to photos.
export async function portrait(file: File) {
  if (!/^image\/(jpeg|png|webp)$/.test(file.type) || file.size > 10 * 1024 * 1024)
    throw Error("Choose a JPG, PNG or WebP photo up to 10 MB.");
  const image = await createImageBitmap(file).catch(() => {
    throw Error("That photo could not be read. Try another one.");
  });
  const side = Math.min(image.width, image.height);
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 320;
  canvas
    .getContext("2d")!
    .drawImage(image, (image.width - side) / 2, (image.height - side) / 2, side, side, 0, 0, 320, 320);
  image.close();
  return canvas.toDataURL("image/jpeg", 0.85);
}
export function Orb() {
  return (
    <div className="orb" aria-hidden="true">
      <svg viewBox="0 0 100 100">
        {[8, 18, 32, 21, 51, 34, 58, 24, 38, 18, 8].map((h, i) => (
          <path
            key={i}
            d={`M${18 + i * 6.4} ${50 - h / 2}v${h}`}
            stroke="white"
            strokeWidth="3.6"
            strokeLinecap="round"
          />
        ))}
      </svg>
    </div>
  );
}
export function Mode({ dashboard = false, defaultValue }: { dashboard?: boolean; defaultValue?: string }) {
  const { options, update } = useStudio();
  const binding = defaultValue
    ? { defaultValue }
    : {
        value: options.mode,
        onChange: (e: React.ChangeEvent<HTMLSelectElement>) => update({ mode: e.target.value }),
      };
  return (
    <select
      id={dashboard ? "mode" : undefined}
      name={dashboard ? undefined : "mode"}
      aria-label="Interview mode"
      {...binding}
    >
      <option value="openai">OpenAI Realtime</option>
      <option value="gemini">Gemini 3.8 Live</option>
      <option value="manual">Read aloud &amp; dictate</option>
      <option value="text">Text only</option>
    </select>
  );
}
export function ProviderHint() {
  const { missing, options } = useStudio();
  return missing ? (
    <p className="providerHint">
      Set {options.mode === "openai" ? "OPENAI_API_KEY" : "GEMINI_API_KEY"} on the server and restart.
    </p>
  ) : null;
}
