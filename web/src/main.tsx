import { createContext, FormEvent, StrictMode, useContext, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { get, token } from "./api";
import { Analysis, Calibration, Feedback } from "./pages/analysis";
import { Analytics, Overview, Settings } from "./pages/insight";
import { Pairs } from "./pages/pairs";
import { Datasets, Prompts, Targets } from "./pages/assets";
import { ExperimentDetail, Experiments, NewExperiment } from "./pages/experiments";
import { Baselines, Comparisons, Gates } from "./pages/release";
import "./styles.css";
import { explain, Field } from "./ui";

export type Me = { actor: string; role: "owner" | "reviewer" };
export const User = createContext<Me>({ actor: "", role: "reviewer" });
export const useOwner = () => useContext(User).role === "owner";

const NAV: [string, [string, string][]][] = [
  ["", [["overview", "Overview"], ["analytics", "Analytics"]]],
  ["Assets", [["datasets", "Datasets"], ["targets", "Targets"], ["prompts", "Prompts"]]],
  ["Run", [["experiments", "Experiments"]]],
  ["Release", [["baselines", "Baselines"], ["comparisons", "Comparisons"], ["gates", "Quality gates"]]],
  ["Study", [["analysis", "Analysis"], ["calibration", "Calibration"], ["pairs", "Pairwise"], ["feedback", "Feedback"]]],
  ["", [["settings", "Settings"]]],
];

function useRoute() {
  const read = () => location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  const [parts, setParts] = useState(read);
  useEffect(() => {
    const on = () => setParts(read());
    addEventListener("hashchange", on);
    return () => removeEventListener("hashchange", on);
  }, []);
  return parts;
}

function Login({ onDone }: { onDone: (me: Me) => void }) {
  const [value, setValue] = useState("");
  const [error, setError] = useState("");
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    token.set(value.trim());
    try {
      onDone(await get<Me>("/me"));
    } catch (e) {
      token.set("");
      setError(explain(e));
    }
  };
  return (
    <main className="login">
      <h1>EvalOps AI</h1>
      <form onSubmit={submit}>
        <Field label="Access token" hint="Owner or reviewer token from your local configuration. Kept for this tab only.">
          <input type="password" value={value} onChange={(e) => setValue(e.target.value)} autoComplete="off" required />
        </Field>
        <button className="primary">Sign in</button>
        {error && <p className="error" role="alert">{error}</p>}
      </form>
    </main>
  );
}

function Page({ parts }: { parts: string[] }) {
  const [section, id, extra] = parts;
  switch (section) {
    case undefined:
    case "overview": return <Overview />;
    case "analytics": return <Analytics />;
    case "datasets": return <Datasets />;
    case "targets": return <Targets />;
    case "prompts": return <Prompts />;
    case "experiments":
      if (id === "new") return <NewExperiment />;
      return id ? <ExperimentDetail key={id} id={id} tab={extra ?? "summary"} /> : <Experiments />;
    case "baselines": return <Baselines />;
    case "comparisons": return <Comparisons />;
    case "gates": return <Gates reportId={id} />;
    case "analysis": return <Analysis key={id} id={id} />;
    case "calibration": return <Calibration key={id} id={id} />;
    case "pairs": return <Pairs key={id} id={id} />;
    case "feedback": return <Feedback />;
    case "settings": return <Settings />;
    default: return <p className="empty">Unknown page.</p>;
  }
}

function App() {
  const [me, setMe] = useState<Me | null>(null);
  const [checking, setChecking] = useState(Boolean(token.get()));
  const parts = useRoute();
  useEffect(() => {
    if (!token.get()) return;
    get<Me>("/me").then(setMe).catch(() => token.set("")).finally(() => setChecking(false));
  }, []);
  if (checking) return <p className="muted">Loading…</p>;
  if (!me) return <Login onDone={setMe} />;
  const section = parts[0] ?? "overview";
  return (
    <User.Provider value={me}>
      <a className="skip" href="#content" onClick={(e) => { e.preventDefault(); document.getElementById("content")?.focus(); }}>Skip to content</a>
      <div className="shell">
        <nav aria-label="Main">
          <strong className="brand">EvalOps AI</strong>
          {NAV.map(([group, links], i) => (
            <div key={i}>
              {group && <h2>{group}</h2>}
              {links.map(([key, label]) => (
                <a key={key} href={`#/${key}`} aria-current={section === key ? "page" : undefined}>{label}</a>
              ))}
            </div>
          ))}
          <div className="who">
            <span>{me.actor} · {me.role}</span>
            <button onClick={() => { token.set(""); setMe(null); location.hash = ""; }}>Sign out</button>
          </div>
        </nav>
        <main id="content" tabIndex={-1}>
          <Page parts={parts} />
        </main>
      </div>
    </User.Provider>
  );
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
