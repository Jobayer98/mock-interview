import { Fragment, useLayoutEffect, useRef, useState, useSyncExternalStore } from "react";
import { Icon, pages, useStudio } from "./shared";

function mediaQuery(query: string) {
  const media = matchMedia(query);
  const subscribe = (fn: () => void) => {
    media.addEventListener("change", fn);
    return () => media.removeEventListener("change", fn);
  };
  return () => useSyncExternalStore(subscribe, () => media.matches);
}
const useMobile = mediaQuery("(max-width: 900px)");
const useDark = mediaQuery("(prefers-color-scheme: dark)");
const groups: Record<string, string> = { dashboard: "Workspace", analytics: "Progress", resume: "Candidate" };
export default function Shell({ children }: React.PropsWithChildren) {
  const { page, options, name, update, demo, toggleDemo, status, busy } = useStudio();
  const mobile = useMobile(),
    systemDark = useDark();
  const dark = options.appearance === "system" ? systemDark : options.appearance === "dark";
  const [expanded, setExpanded] = useState(!mobile);
  const menu = useRef<HTMLButtonElement>(null),
    close = useRef<HTMLButtonElement>(null);
  const live = page === "interview";
  const modal = mobile && expanded && !live;
  const current = (id: string) => (page === id ? "page" : undefined);
  const toggleHint = demo ? "Switch to my data" : "Explore sample data";
  function dismiss() {
    setExpanded(false);
    requestAnimationFrame(() => menu.current?.focus());
  }
  useLayoutEffect(() => setExpanded(!mobile), [mobile]);
  useLayoutEffect(() => {
    if (mobile) setExpanded(false);
  }, [page]);
  useLayoutEffect(() => {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    document.body.classList.toggle("live", live);
    document.body.classList.toggle("expanded", expanded);
  }, [dark, live, expanded]);
  useLayoutEffect(() => {
    if (!modal) return;
    close.current?.focus();
    const escape = (e: KeyboardEvent) => {
      if (e.key === "Escape") dismiss();
    };
    const outside = (e: MouseEvent) => {
      if (e.target === document.body) dismiss();
    };
    document.addEventListener("keydown", escape);
    document.addEventListener("click", outside);
    return () => {
      document.removeEventListener("keydown", escape);
      document.removeEventListener("click", outside);
    };
  }, [modal]);
  return (
    <>
      <a
        className="skip"
        href="#main"
        onClick={(e) => {
          e.preventDefault();
          document.getElementById("main")?.focus();
        }}
      >
        Skip to content
      </a>
      <aside
        id="sidebar"
        inert={mobile && !expanded}
        onClick={(e) => {
          if (mobile && (e.target as Element).closest("a")) setExpanded(false);
        }}
      >
        <button id="closeMenu" ref={close} aria-label="Close navigation" onClick={dismiss}>
          <Icon name="x" />
        </button>
        <a className="brand" href="#dashboard">
          <Icon name="audio-lines" />
          Mock Interview <em>AI</em>
        </a>
        <nav id="navigation" aria-label="Main">
          {Object.entries(pages)
            .filter(([id, [, icon]]) => icon && id !== "settings")
            .map(([id, [title, icon]]) => (
              <Fragment key={id}>
                {groups[id] && <small>{groups[id]}</small>}
                <a href={"#" + id} aria-current={current(id)}>
                  <Icon name={icon!} />
                  {title}
                </a>
              </Fragment>
            ))}
        </nav>
        <div className="bottom">
          <a href="#settings" aria-current={current("settings")}>
            <Icon name="settings" />
            Settings
          </a>
          <a className="account" href="#profile" aria-current={current("profile")}>
            <b className="avatar">
              {name
                .split(/\s+/)
                .slice(0, 2)
                .map((s) => s[0])
                .join("")
                .toUpperCase()}
            </b>
            <span>
              <strong className="username">{name}</strong>
              <small>Candidate profile</small>
            </span>
            <Icon name="chevron-right" />
          </a>
        </div>
      </aside>
      <div id="workspace" inert={modal}>
        <header>
          <button
            ref={menu}
            id="menu"
            aria-controls="sidebar"
            aria-label="Toggle navigation"
            aria-expanded={expanded}
            onClick={() => setExpanded(!expanded)}
          >
            <Icon name="panel-left" />
          </button>
          <strong id="breadcrumb">{pages[page][0]}</strong>
          <button
            id="sample"
            className="pill"
            disabled={busy}
            hidden={!["dashboard", "analytics", "roadmap", "history", "profile", "report"].includes(page)}
            aria-pressed={demo}
            title={toggleHint}
            onClick={toggleDemo}
          >
            <Icon name="database" />
            {demo ? "Sample data" : "My data"}
          </button>
          <button
            id="theme"
            aria-label="Toggle dark mode"
            aria-pressed={dark}
            onClick={() => update({ appearance: dark ? "light" : "dark" })}
          >
            <Icon name={dark ? "sun" : "moon"} />
          </button>
        </header>
        <main id="main" tabIndex={-1}>
          {children}
          <p role="status" id="status">
            {status}
          </p>
        </main>
      </div>
    </>
  );
}
