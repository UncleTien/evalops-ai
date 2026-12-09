import { useState } from "react";
import { get, post } from "../api";
import { useOwner } from "../main";
import { Async, Badge, Field, Json, num, short, Table, useAction, useLoad, when } from "../ui";
import { Select } from "./analysis";

const FINISHED = ["COMPLETED", "CANCELLED", "INTERRUPTED", "FAILED"];

function Criterion({ c, value, onChange }: { c: any; value: { left: string; right: string }; onChange: (v: { left: string; right: string }) => void }) {
  return (
    <fieldset>
      <legend>{c.key} ({c.scale_min} to {c.scale_max})</legend>
      <p>{c.criteria}</p>
      <div className="row">
        {(["left", "right"] as const).map((side) => (
          <Field key={side} label={`${c.key}: ${side} score`}>
            <input type="number" required min={c.scale_min} max={c.scale_max} value={value[side]} onChange={(e) => onChange({ ...value, [side]: e.target.value })} />
          </Field>
        ))}
      </div>
    </fieldset>
  );
}

const Shown = ({ item }: { item: any }) => (
  <>
    <h3>Case {item.case_id}</h3>
    <h3>Input</h3><Json value={item.input} />
    <h3>Reference</h3><Json value={item.reference} />
    <div className="row">
      <div><h3>Left output</h3><Json value={item.left} /></div>
      <div><h3>Right output</h3><Json value={item.right} /></div>
    </div>
  </>
);

const Preference = ({ value, onChange }: { value: string; onChange: (v: string) => void }) => (
  <Field label="Preference">
    <select required value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">Choose…</option>
      <option value="left">Left is better</option>
      <option value="right">Right is better</option>
      <option value="tie">Tie</option>
      <option value="cannot_judge">I cannot judge this</option>
    </select>
  </Field>
);

function Labelling({ id, onDone }: { id: string; onDone: () => void }) {
  const action = useAction();
  const load = useLoad(() => get(`/pair-studies/${id}/assignment`), [id]);
  const [preference, setPreference] = useState("");
  const [comment, setComment] = useState("");
  const [scores, setScores] = useState<Record<string, { left: string; right: string }>>({});
  return (
    <Async load={load}>
      {(data: any) => {
        const item = data.items[0];
        const abstain = preference === "cannot_judge";
        return (
          <section aria-label="Pair to label">
            <h2>Your labels</h2>
            <p role="status">{data.labelled} of {data.total} labelled by you.</p>
            {!item ? <p className="empty">Nothing left for you to label in this study.</p> : (
              <>
                <p className="muted">Which run produced each side is not shown here, and the sides are swapped for about half of the cases.</p>
                <Shown item={item} />
                <form onSubmit={(e) => { e.preventDefault(); void action.run(async () => {
                  await post(`/pair-studies/${id}/labels`, {
                    case_id: item.case_id, preference, comment: comment || null,
                    scores: abstain ? {} : Object.fromEntries(data.criteria.map((c: any) => [c.key, { left: Number(scores[c.key]?.left), right: Number(scores[c.key]?.right) }])),
                  });
                  setPreference(""); setComment(""); setScores({}); await load.reload(); onDone();
                  return "Label saved. It cannot be changed.";
                }); }}>
                  <Preference value={preference} onChange={setPreference} />
                  {!abstain && data.criteria.map((c: any) => (
                    <Criterion key={c.key} c={c} value={scores[c.key] ?? { left: "", right: "" }} onChange={(v) => setScores((old) => ({ ...old, [c.key]: v }))} />
                  ))}
                  <Field label="Comment" hint={abstain ? "Say why you cannot judge it." : "Optional."}>
                    <input maxLength={500} required={abstain} value={comment} onChange={(e) => setComment(e.target.value)} />
                  </Field>
                  <button className="primary" disabled={action.busy}>Save label</button>
                </form>
              </>
            )}
            {action.note}
          </section>
        );
      }}
    </Async>
  );
}

function Disputes({ id }: { id: string }) {
  const action = useAction();
  const load = useLoad(() => get(`/pair-studies/${id}/disputes`), [id]);
  const [preference, setPreference] = useState("");
  const [reason, setReason] = useState("");
  return (
    <Async load={load}>
      {(data: any) => {
        const item = data.disputes[0];
        return (
          <section aria-label="Adjudication">
            <h2>Adjudication</h2>
            <p className="muted">Cases where reviewers disagree and you did not label them. Their choices are not shown.</p>
            <p>{data.total} case(s) waiting for you. <button type="button" onClick={load.reload}>Check again</button></p>
            {item && (
              <>
                <Shown item={item} />
                <form onSubmit={(e) => { e.preventDefault(); void action.run(async () => {
                  await post(`/pair-studies/${id}/adjudications`, { case_id: item.case_id, preference, reason });
                  setPreference(""); setReason(""); await load.reload(); return "Decision recorded. It cannot be changed.";
                }); }}>
                  <Preference value={preference} onChange={setPreference} />
                  <Field label="Reason"><input required minLength={3} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
                  <button className="primary" disabled={action.busy}>Record decision</button>
                </form>
              </>
            )}
            {action.note}
          </section>
        );
      }}
    </Async>
  );
}

const BEHAVIOURS: [string, string][] = [["longer", "Prefers the longer answer"], ["first", "Always prefers the first answer (position bias)"], ["tie", "Always a tie"]];

function OwnerTools({ study }: { study: any }) {
  const action = useAction();
  const runs = useLoad(async () => ((await get(`/experiments/${study.experiment_a}/judge-runs`)) as any).runs.filter((r: any) => r.pair_experiment_id === study.experiment_b),
    [study.id], (rows: any) => (rows.some((r: any) => ["QUEUED", "RUNNING"].includes(r.state)) ? 1500 : null));
  const configs = useLoad(async () => ((await get("/judge-configs?limit=100")) as any).configs.filter((c: any) => c.state === "FROZEN" && c.content.mode === "pairwise" && c.content.provider === "mock"), []);
  const [config, setConfig] = useState("");
  const [behaviour, setBehaviour] = useState("longer");
  const [judge, setJudge] = useState("");
  const [own, setOwn] = useState("");
  const [events, setEvents] = useState<any>(null);
  const rows = (runs.data as any[]) ?? [];
  return (
    <>
      <section aria-label="Simulated pairwise judge">
        <h2>Simulated pairwise judge</h2>
        <p className="stale">A scripted mock that sends nothing anywhere. It exercises both answer orders; it says nothing about any model.</p>
        <div className="row">
          <Field label="Frozen configuration">
            <select value={config} onChange={(e) => setConfig(e.target.value)}>
              <option value="">None (exploratory)</option>
              {((configs.data as any[]) ?? []).map((c) => <option key={c.id} value={c.id}>{c.key} v{c.version}</option>)}
            </select>
          </Field>
          <Field label="Mock behaviour"><select disabled={!!config} value={behaviour} onChange={(e) => setBehaviour(e.target.value)}>{BEHAVIOURS.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select></Field>
          <button type="button" disabled={action.busy} onClick={() => void action.run(async () => {
            await post("/judge-runs", { experiment_id: study.experiment_a, pair_experiment_id: study.experiment_b, cap_micro_usd: 100_000,
              ...(config ? { judge_config_id: config } : { rubric_id: study.criteria[0].rubric_id, profile: { adapter: "mock-judge", default: behaviour } }) });
            runs.reload(); return "Pairwise judge run queued for the worker.";
          })}>Run simulated judge</button>
        </div>
        <Table caption="Pairwise judge runs" head={["Run", "Configuration", "State", "Calls answered", "Created"]} empty="No pairwise judge run yet."
          rows={rows.map((r) => [<code>{short(r.id)}</code>, r.exploratory ? "exploratory" : `frozen ${short(r.config_checksum)}`, <Badge value={r.state} />, `${r.coverage.scored} of ${r.coverage.attempted}`, when(r.created_at)])} />
      </section>
      <section aria-label="Pairwise report">
        <h2>Report</h2>
        <div className="row">
          <Select label="Include judge run" value={judge} onChange={setJudge} options={rows.filter((r) => r.state === "COMPLETED").map((r) => [r.id, `${r.adapter} ${short(r.id)}`])} />
          <Field label="Candidate from the judge's model family" hint="Declare it to measure self-preference.">
            <select value={own} onChange={(e) => setOwn(e.target.value)}><option value="">Not declared</option><option value="a">Run A</option><option value="b">Run B</option></select>
          </Field>
          <button type="button" disabled={action.busy} onClick={() => void action.run(async () => {
            const made: any = await post("/analyses/pairwise", { study_id: study.id, judge_run_id: judge || null, judge_family_candidate: judge && own ? own : null });
            location.hash = `#/analysis/${made.id}`;
          })}>Create pairwise report</button>
          <button type="button" onClick={() => void action.run(async () => { setEvents(await get(`/pair-studies/${study.id}/events`)); return ""; })}>Show decision history</button>
        </div>
        {action.note}
        {events && (
          <>
            <Table caption="Decision history" head={["When", "Who", "Action", "Case", "Choice", "Note"]} empty="No decision yet."
              rows={[...events.labels.map((e: any) => [when(e.at), e.reviewer, "label", e.case_id, e.preference, e.comment ?? "—"]),
                ...events.adjudications.map((e: any) => [when(e.at), e.adjudicator, "adjudication", e.case_id, e.preference, e.reason])]} />
          </>
        )}
      </section>
    </>
  );
}

function Study({ id }: { id: string }) {
  const owner = useOwner();
  const load = useLoad(async () => {
    const found = ((await get("/pair-studies?limit=100")) as any).studies.find((s: any) => s.id === id);
    if (!found) throw new Error("This study is not among the latest 100.");
    return found;
  }, [id]);
  const [version, setVersion] = useState(0);
  return (
    <>
      <p><a href="#/pairs">All pairwise studies</a></p>
      <Async load={load}>
        {(study: any) => (
          <>
            <h1>{study.name}</h1>
            <p className="muted">
              {study.items} cases · criteria {study.criteria.map((c: any) => `${c.key} v${c.version}`).join(", ")} · thresholds{" "}
              {Object.keys(study.thresholds).length ? Object.entries(study.thresholds).map(([k, v]) => `${k.replaceAll("_", " ")} ${v}`).join(", ") : "none set"}
            </p>
            {owner && <p className="stale">Run A is {short(study.experiment_a)}, run B is {short(study.experiment_b)}. Your own labels are not blind and are marked so in reports.</p>}
            <Labelling id={id} onDone={() => setVersion((v) => v + 1)} />
            <Disputes key={version} id={id} />
            {owner ? <OwnerTools study={study} /> : <p className="muted">The owner creates reports. You can read them under Analysis after labelling every case.</p>}
          </>
        )}
      </Async>
    </>
  );
}

function NewStudy({ onDone }: { onDone: () => void }) {
  const action = useAction();
  const runs = useLoad(async () => ((await get("/experiments?limit=100")) as any).experiments.filter((e: any) => FINISHED.includes(e.state)), []);
  const rubrics = useLoad(() => get("/rubrics"), []);
  const [form, setForm] = useState({ name: "", a: "", b: "", items: "", exact: "", kappa: "" });
  const [picked, setPicked] = useState<string[]>([]);
  const options: [string, string][] = ((runs.data as any[]) ?? []).map((r) => [r.id, `${r.name} · ${r.target} · ${short(r.id)}`]);
  const set = (key: string, value: string) => setForm((old) => ({ ...old, [key]: value }));
  const thresholds = () => Object.fromEntries(Object.entries({ min_items_with_two_labels: form.items, min_exact_agreement: form.exact, min_kappa: form.kappa })
    .filter(([, v]) => v !== "").map(([k, v]) => [k, Number(v)]));
  return (
    <section aria-label="New pairwise study">
      <h2>New pairwise study</h2>
      <form onSubmit={(e) => { e.preventDefault(); void action.run(async () => {
        await post("/pair-studies", { name: form.name, experiment_a: form.a, experiment_b: form.b, rubric_ids: picked, thresholds: thresholds() });
        onDone(); return "Study created. Items and criteria are fixed.";
      }); }}>
        <div className="row">
          <Field label="Study name"><input required minLength={3} value={form.name} onChange={(e) => set("name", e.target.value)} /></Field>
          <Select label="Run A" value={form.a} onChange={(v) => set("a", v)} options={options} />
          <Select label="Run B" value={form.b} onChange={(v) => set("b", v)} options={options} hint="Same dataset as run A" />
        </div>
        <fieldset>
          <legend>Criteria (rubric versions, one to eight)</legend>
          {((rubrics.data as any)?.rubrics ?? []).map((r: any) => (
            <label key={r.id} className="check">
              <input type="checkbox" checked={picked.includes(r.id)} onChange={(e) => setPicked(e.target.checked ? [...picked, r.id] : picked.filter((x) => x !== r.id))} /> {r.rubric_key} v{r.version}
            </label>
          ))}
          {!(rubrics.data as any)?.rubrics.length && <p className="empty">Create a rubric in <a href="#/settings">Settings</a> first.</p>}
        </fieldset>
        <div className="row">
          <Field label="Minimum doubly labelled cases" hint="Optional threshold"><input type="number" min={1} value={form.items} onChange={(e) => set("items", e.target.value)} /></Field>
          <Field label="Minimum exact agreement" hint="Optional, 0 to 1"><input type="number" min={0} max={1} step={0.01} value={form.exact} onChange={(e) => set("exact", e.target.value)} /></Field>
          <Field label="Minimum kappa" hint="Optional, -1 to 1"><input type="number" min={-1} max={1} step={0.01} value={form.kappa} onChange={(e) => set("kappa", e.target.value)} /></Field>
        </div>
        <button className="primary" disabled={!form.a || !form.b || !picked.length || action.busy}>Create study</button>
      </form>
      {action.note}
    </section>
  );
}

export function Pairs({ id }: { id?: string }) {
  const owner = useOwner();
  const load = useLoad(() => get("/pair-studies"), []);
  if (id) return <Study id={id} />;
  return (
    <>
      <h1>Pairwise review</h1>
      <p className="muted">People compare two recorded outputs for the same case without being told which run made them.</p>
      <section>
        <Async load={load}>
          {(data: any) => (
            <Table caption="Pairwise studies" head={["Study", "Cases", "Criteria", "Labelled by you", "Created"]} empty="No study yet."
              rows={data.studies.map((s: any) => [<a href={`#/pairs/${s.id}`}>{s.name}</a>, s.items, s.criteria.map((c: any) => c.key).join(", "), `${s.labelled_by_you} of ${s.items}`, when(s.created_at)])} />
          )}
        </Async>
      </section>
      {owner && <NewStudy onDone={load.reload} />}
    </>
  );
}

const share = (v: number | null | undefined, ci?: number[] | null) => (v === null || v === undefined ? "—" : `${num(v)}${ci ? ` (${num(ci[0])} to ${num(ci[1])})` : ""}`);

export function PairwiseResult({ r }: { r: any }) {
  const j = r.judge;
  return (
    <>
      <dl>
        <dt>Cases</dt><dd>{r.items}</dd>
        <dt>Reviewers</dt><dd>{r.reviewers.map((x: any) => `${x.name}: ${x.labelled} labelled, ${x.abstained} abstained${x.blinding_enforced ? "" : " (not blind)"}`).join("; ") || "none"}</dd>
        <dt>Human reference</dt><dd>{Object.entries<any>(r.reference_counts).map(([k, v]) => `${k.replaceAll("_", " ")} ${v}`).join(", ")}</dd>
        <dt>Owner thresholds</dt><dd><Badge value={r.thresholds.status} />{" "}{r.thresholds.checks.map((c: any) => `${c.name.replaceAll("_", " ")}: ${c.observed ?? "—"} (needs ${c.required})`).join("; ")}</dd>
      </dl>
      {r.limitations.length > 0 && <p className="stale">Limitations: {r.limitations.join(", ").replaceAll("_", " ")}</p>}
      <Table caption="Agreement between reviewers" head={["Reviewers", "Shared", "Exact agreement (95%)", "Kappa (95%)", "Limitations"]} empty="Needs two reviewers."
        rows={r.between_reviewers.map((p: any) => [p.reviewers.join(" and "), p.shared, share(p.preference.exact_agreement, p.preference.exact_agreement_ci95), share(p.preference.kappa, p.preference.kappa_ci95), p.preference.limitations.join(", ").replaceAll("_", " ") || "none"])} />
      <Table caption="Mean criterion scores" head={["Criterion", "Run A mean (n)", "Run B mean (n)"]}
        rows={Object.entries<any>(r.criteria_means).map(([k, v]) => [k, `${num(v.a.mean)} (${v.a.n})`, `${num(v.b.mean)} (${v.b.n})`])} />
      <Table caption="Cases" head={["Case", "Labels", "Reference", "How it was reached"]}
        rows={r.cases.map((c: any) => [c.case_id, c.labels, c.reference ?? "—", c.basis.replaceAll("_", " ")])} />
      {j && (
        <section aria-label="Judge in both orders">
          <h2>Judge in both orders ({j.evidence})</h2>
          <dl>
            <dt>Same choice after swapping</dt><dd>{num(j.position.swap_consistency)} over {j.position.complete_pairs} cases</dd>
            <dt>Share of decisive calls won by the first position</dt><dd>{share(j.position.first_position_share, j.position.first_position_wilson95)}</dd>
            <dt>Tie rate</dt><dd>{num(j.position.tie_rate)}</dd>
            <dt>Judge configuration</dt><dd>{!j.config ? "exploratory, not frozen" : j.config.frozen_before_first_label ? "frozen before the first label" : "frozen after labelling had started"}</dd>
            <dt>Agreement with the human reference</dt><dd>{share(j.agreement_with_reference.exact_agreement)} over {j.agreement_with_reference.n} cases</dd>
            {j.self_preference && <><dt>Self-preference difference</dt><dd>{share(j.self_preference.difference, j.self_preference.difference_ci95)} over {j.self_preference.n} cases</dd></>}
          </dl>
          <p className="muted">{j.position.note} {j.note}</p>
        </section>
      )}
    </>
  );
}
