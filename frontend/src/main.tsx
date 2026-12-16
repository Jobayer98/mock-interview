import { createRoot } from "react-dom/client";
import { Studio } from "./shared";
import { useStudioState } from "./state";
import Shell from "./Shell";
import { Dashboard, Analytics, History } from "./Dashboard";
import { Setup, Prepare, Profile, Settings, Resume } from "./Candidate";
import Interview from "./Interview";
import { Roadmap, Report, Complete } from "./Report";

const routes = {
  dashboard: Dashboard,
  analytics: Analytics,
  history: History,
  setup: Setup,
  prepare: Prepare,
  profile: Profile,
  settings: Settings,
  resume: Resume,
  interview: Interview,
  roadmap: Roadmap,
  report: Report,
  complete: Complete,
};

function App() {
  const state = useStudioState();
  const Screen = routes[state.page as keyof typeof routes];
  return (
    <Studio.Provider value={state}>
      <Shell>
        <Screen />
      </Shell>
    </Studio.Provider>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
