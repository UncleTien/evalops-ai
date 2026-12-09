import { useState } from "react";
import { download, get, post } from "../api";
import { useOwner } from "../main";
import { Async, Badge, Confirm, Field, Json, num, Pager, short, Table, usd, useAction, useLoad, when } from "../ui";
import { PairwiseResult } from "./pairs";

const METRICS = ["exact-match", "normalized-exact-match", "schema-validity", "field-accuracy"];
const KINDS: Record<string, string> = {
  stability: "Stability over repeats", paired: "Paired comparison", pareto: "Trade-offs (Pareto)",
  diagnosis: "Stage diagnosis", calibration: "Judge agreement", "judge-consistency": "Judge consistency", pairwise: "Pairwise review",
};
const FINISHED = ["COMPLETED", "CANCELLED", "INTERRUPTED", "FAILED"];

const useRuns = () => useLoad(async () => {
  const data: any = await get("/experiments?limit=100");
  return data.experiments.filter((e: any) => FINISHED.includes(e.state));
}, []);

const runLabel = (r: any) => `${r.name} · ${r.target} · ${short(r.id)}`;

export function Select({ label, value, onChange, options, hint }: { label: string; value: string; onChange: (v: string) => void; options: [string, string][]; hint?: string }) {
  return (
    <Field label={label} hint={hint}>
      <select value={value} onChange={(e) => onChange(e.target.value)} required>
        <option value="">Choose…</option>
        {options.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
      </select>
    </Field>
  );
}

const OBJECTIVE: Record<string, string> = { quality: "quality", cost_micro: "cost", latency_p95_ms: "P95 latency" };

const range = (ci?: number[] | null) => (ci ? `${num(ci[0])} to ${num(ci[1])}` : "—");

/** One experiment's judge runs, for calibration and consistency forms. */
function useJudgeRuns(experiment: string) {
  return useLoad(async () => (experiment ? ((await get(`/experiments/${experiment}/judge-runs`)) as any).runs : []), [experiment]);
}

const judgeLabel = (r: any) => `${r.exploratory ? "exploratory" : "frozen"} · ${r.model ?? r.adapter} · rubric ${r.rubric.key} v${r.rubric.version} · ${r.perturbation} · ${r.state} · ${short(r.id)}`;

function NewAnalysis({ onDone }: { onDone: () => void }) {
  const runs = useRuns();
  const action = useAction();
  const [kind, setKind] = useState("stability");
  const [form, setForm] = useState({ experiment: "", baseline: "", candidate: "", metric: "exact-match", cluster: "source_family", seed: 20260101, resamples: 2000, coverage: 1, axes: "target", records: "", labels: "", first: "", second: "" });
  const [picked, setPicked] = useState<string[]>([]);
  const judges = useJudgeRuns(kind === "judge-consistency" ? form.experiment : "");
  const set = (key: string, value: string | number) => setForm((old) => ({ ...old, [key]: value }));
  const options: [string, string][] = ((runs.data as any[]) ?? []).map((r) => [r.id, runLabel(r)]);
  const judgeOptions: [string, string][] = ((judges.data as any[]) ?? []).filter((r) => !r.pair_experiment_id).map((r) => [r.id, judgeLabel(r)]);
  const body = () => {
    if (kind === "stability") return { experiment_id: form.experiment, metric: form.metric };
    if (kind === "paired") return {
      baseline_experiment_id: form.baseline, candidate_experiment_id: form.candidate, metrics: [form.metric], primary_metric: form.metric,
      cluster: form.cluster, seed: form.seed, resamples: form.resamples, allowed_axes: form.axes.split(",").map((a) => a.trim()).filter(Boolean),
    };
    if (kind === "pareto") return { experiment_ids: picked, quality_metric: form.metric, min_coverage: form.coverage };
    if (kind === "judge-consistency") return { first_run_id: form.first, second_run_id: form.second };
    return { experiment_id: form.experiment, labels: form.labels.trim() ? JSON.parse(form.labels) : {} };
  };
  const ready = kind === "paired" ? form.baseline && form.candidate : kind === "pareto" ? picked.length >= 2
    : kind === "judge-consistency" ? form.first && form.second : form.experiment;
  return (
    <section aria-label="New analysis">
      <h2>New analysis</h2>
      <p className="muted">An analysis reads stored evidence and saves its own result. It never changes a run, a baseline or a gate.</p>
      <form onSubmit={(e) => { e.preventDefault(); void action.run(async () => {
        const made: any = await post(`/analyses/${kind}`, body());
        onDone();
        location.hash = `#/analysis/${made.id}`;
        return "Report saved.";
      }); }}>
        <div className="row">
          <Field label="Analysis">
            <select value={kind} onChange={(e) => setKind(e.target.value)}>
              {["stability", "paired", "pareto", "diagnosis", "judge-consistency"].map((k) => <option key={k} value={k}>{KINDS[k]}</option>)}
            </select>
          </Field>
          {["stability", "diagnosis", "judge-consistency"].includes(kind) && <Select label="Run" value={form.experiment} onChange={(v) => set("experiment", v)} options={options} />}
          {kind === "paired" && <>
            <Select label="Baseline run" value={form.baseline} onChange={(v) => set("baseline", v)} options={options} />
            <Select label="Candidate run" value={form.candidate} onChange={(v) => set("candidate", v)} options={options} />
          </>}
          {["stability", "paired", "pareto"].includes(kind) && (
            <Field label="Metric">
              <select value={form.metric} onChange={(e) => set("metric", e.target.value)}>
                {METRICS.map((m) => <option key={m} value={m}>{m}</option>)}
              </select>
            </Field>
          )}
          {kind === "judge-consistency" && <>
            <Select label="First judge run" value={form.first} onChange={(v) => set("first", v)} options={judgeOptions} />
            <Select label="Second judge run" value={form.second} onChange={(v) => set("second", v)} options={judgeOptions} />
          </>}
        </div>
        {kind === "paired" && (
          <div className="row">
            <Field label="Resample unit">
              <select value={form.cluster} onChange={(e) => set("cluster", e.target.value)}>
                <option value="source_family">Source family</option><option value="case">Case</option>
              </select>
            </Field>
            <Field label="Seed"><input type="number" min={0} value={form.seed} onChange={(e) => set("seed", Number(e.target.value))} /></Field>
            <Field label="Resamples"><input type="number" min={100} max={20000} value={form.resamples} onChange={(e) => set("resamples", Number(e.target.value))} /></Field>
            <Field label="Changed axes" hint="Comma separated, for example target or prompt"><input value={form.axes} onChange={(e) => set("axes", e.target.value)} /></Field>
          </div>
        )}
        {kind === "pareto" && (
          <>
            <fieldset>
              <legend>Runs to compare</legend>
              {options.map(([id, text]) => (
                <label key={id} className="check">
                  <input type="checkbox" checked={picked.includes(id)} onChange={(e) => setPicked(e.target.checked ? [...picked, id] : picked.filter((x) => x !== id))} /> {text}
                </label>
              ))}
            </fieldset>
            <Field label="Minimum coverage"><input type="number" min={0} max={1} step={0.05} value={form.coverage} onChange={(e) => set("coverage", Number(e.target.value))} /></Field>
          </>
        )}
        {kind === "diagnosis" && (
          <>
            <Field label="Stage records (JSON lines)" hint="Optional. Records written by the application, one per line. Added to this run before the report.">
              <textarea value={form.records} onChange={(e) => set("records", e.target.value)} />
            </Field>
            <button type="button" disabled={!form.experiment || !form.records.trim()} onClick={() => void action.run(async () => {
              const records = form.records.split("\n").filter((l) => l.trim()).map((l) => JSON.parse(l));
              const done: any = await post(`/experiments/${form.experiment}/stage-evidence`, { records });
              set("records", "");
              return `${done.stored} records stored, ${done.duplicates} already present.`;
            })}>Add stage records</button>
            <Field label="Known fault labels (JSON)" hint='Optional, for scoring only. For example {"case-1": "retrieval"}'>
              <textarea value={form.labels} onChange={(e) => set("labels", e.target.value)} />
            </Field>
          </>
        )}
        <button className="primary" disabled={!ready || action.busy}>Create report</button>
      </form>
      {action.note}
    </section>
  );
}

const Limits = ({ items }: { items?: string[] }) => (items?.length ? <p className="stale">Limitations: {items.join(", ").replaceAll("_", " ")}</p> : null);

function Result({ report }: { report: any }) {
  const r = report.result;
  if (report.kind === "pairwise") return <PairwiseResult r={r} />;
  if (report.kind === "stability")
    return (
      <>
        <dl>
          <dt>Flaky rate</dt><dd>{num(r.flaky_rate)} (over {r.flaky_denominator} cases with at least two scored repeats)</dd>
          <dt>All-repeats pass rate</dt><dd>{num(r.all_pass_rate)} (over {r.all_pass_denominator} cases with every repeat scored)</dd>
          <dt>Cases</dt><dd>{r.n_cases}, {r.planned_repeats} planned repeats each</dd>
          <dt>Repeat coverage</dt><dd>{num(r.repeat_coverage)}</dd>
          <dt>Cases with operational errors</dt><dd>{r.cases_with_operational_errors}</dd>
        </dl>
        <p className="muted">These are observed rates in this run, without an interval. They do not predict how a later run will behave.</p>
        <Limits items={r.limitations} />
        <Table caption="Case stability" head={["Case", "Classification", "Passed", "Scored", "Operational errors"]}
          rows={(r.cases ?? []).map((c: any) => [c.case_id, c.classification.replaceAll("_", " "), c.passes, `${c.valid} of ${c.planned}`, c.operational_errors])} />
      </>
    );
  if (report.kind === "paired")
    return (
      <>
        <p>Changed axes: {r.changed_axes.join(", ") || "none"}</p>
        {Object.entries<any>(r.metrics).map(([name, m]) => (
          <section key={name}>
            <h2>{name} <span className="muted">({m.role})</span></h2>
            <dl>
              <dt>Complete pairs</dt><dd>{m.n_pairs} of {m.eligible_pairs} (coverage {num(m.pair_coverage)})</dd>
              <dt>Independent units resampled</dt><dd>{m.n_clusters}</dd>
              <dt>Baseline pass rate</dt><dd>{num(m.baseline_pass_rate)} (Wilson 95% {range(m.baseline_wilson95)})</dd>
              <dt>Candidate pass rate</dt><dd>{num(m.candidate_pass_rate)} (Wilson 95% {range(m.candidate_wilson95)})</dd>
              <dt>Pass to fail</dt><dd>{m.b_pass_to_fail}</dd>
              <dt>Fail to pass</dt><dd>{m.c_fail_to_pass}</dd>
              <dt>Difference in pass rate</dt><dd>{num(m.effect)}</dd>
              <dt>Mean score difference</dt><dd>{num(m.mean_score_difference)}</dd>
              <dt>Bootstrap 95% interval of the mean score difference</dt><dd>{m.bootstrap_ci95 ? range(m.bootstrap_ci95) : "not computed"}</dd>
              <dt>McNemar exact p</dt><dd>{num(m.mcnemar_p, 4)}</dd>
              <dt>Holm adjusted p</dt><dd>{num(m.holm_adjusted_p, 4)}</dd>
            </dl>
            {m.excluded_case_ids.length > 0 && <p className="stale">Excluded because a repeat was not scored: {m.excluded_case_ids.join(", ")}</p>}
            {m.bootstrap_ci95 && m.bootstrap_ci95[0] === m.bootstrap_ci95[1] && <p className="stale">The interval has no width because every resample gave the same mean. That is not certainty.</p>}
            {m.n_clusters < m.n_pairs && <p className="stale">Some cases share a source family. Only the bootstrap keeps them together: the Wilson intervals and McNemar p treat every case as independent.</p>}
            <Limits items={m.limitations} />
          </section>
        ))}
      </>
    );
  if (report.kind === "pareto")
    return (
      <>
        <Limits items={r.limitations} />
        <p className="muted">On the frontier means that no other run in this list is at least as good on quality, cost and latency at once. It does not make a run the best choice, and dominance compares point estimates.</p>
        <Table caption="Compared runs" head={["Run", "Quality", "Coverage", "Wilson 95%", "Cost", "P95 latency", "Frontier"]}
          empty="No run could be compared."
          rows={r.points.map((p: any) => [
            <a href={`#/experiments/${p.id}`}>{p.name}</a>, num(p.quality), num(p.coverage, 2), range(p.pass_rate_wilson95),
            `${usd(p.cost_micro)} (${p.cost_provenance})`, `${p.latency_p95_ms} ms (${p.latency_provenance}, n=${p.latency_n})`,
            p.on_frontier ? "on the frontier" : (p.dominance ?? []).map((d: any) => (
              <div key={d.by}>
                dominated by {r.points.find((x: any) => x.id === d.by)?.name ?? short(d.by)}: better on {d.better_on.map((n: string) => OBJECTIVE[n]).join(", ")}
                {d.equal_on.length > 0 && `; equal on ${d.equal_on.map((n: string) => OBJECTIVE[n]).join(", ")}`}
                {d.quality_intervals_overlap && "; quality intervals overlap, so the quality order is uncertain"}
              </div>
            )),
          ])} />
        <h3>Excluded runs</h3>
        <Table caption="Excluded runs" head={["Run", "Reason"]} empty="None."
          rows={r.excluded.map((e: any) => [<a href={`#/experiments/${e.id}`}>{e.name}</a>, e.reason.replaceAll("_", " ")])} />
      </>
    );
  if (report.kind === "diagnosis")
    return (
      <>
        {r.summary && (
          <dl>
            <dt>Failures examined</dt><dd>{r.summary.applicable}</dd>
            <dt>Attributed</dt><dd>{r.summary.attributed}</dd>
            <dt>Abstained</dt><dd>{r.summary.abstained}</dd>
            <dt>Correct against labels</dt><dd>{r.summary.verified_attributions ? `${r.summary.correct} of ${r.summary.verified_attributions}` : "no labels"}</dd>
          </dl>
        )}
        <p className="muted">Counts for this run only. Agreement with injected fault labels is not a measure of diagnostic accuracy on other systems.</p>
        <Table caption="Diagnosis by case" head={["Case", "Output alone says", "With trace", "Stage or reason", "Evidence"]}
          rows={r.cases.map((c: any) => [c.case_id, c.black_box.replaceAll("_", " "), c.trace_aware.status.replaceAll("_", " "),
            c.trace_aware.stage ?? c.trace_aware.reason.replaceAll("_", " "), <code>{c.trace_aware.evidence.join(" ")}</code>])} />
      </>
    );
  const agreement = (a: any) => [num(a.exact_agreement), num(a.cohen_kappa), num(a.weighted_kappa_linear), num(a.mae), num(a.spearman)];
  const head = ["Exact", "Cohen kappa", "Weighted kappa", "Mean abs. error", "Spearman"];
  if (report.kind === "calibration")
    return (
      <>
        {report.result.held_out_guard && (
          <p>
            {report.result.held_out_guard.judge_config
              ? `Judge configuration ${report.result.held_out_guard.judge_config.key} v${report.result.held_out_guard.judge_config.version}, checksum ${report.result.held_out_guard.judge_config.checksum.slice(0, 12)}.`
              : "Exploratory judge run: no frozen configuration."}{" "}
            Held-out items shown: {report.result.held_out_guard.held_out_items}.
            {report.result.held_out_guard.other_configs_evaluated_on_these_cases > 0 && ` Other configurations already evaluated on these cases: ${report.result.held_out_guard.other_configs_evaluated_on_these_cases}.`}
          </p>
        )}
        <p>Split {r.split} · {r.items} items · judge failures {r.judge_failures} · judge spend {usd(r.judge_budget.spent_micro)}</p>
        <Table caption="Judge and reviewer agreement" head={["Reviewer", "Pairs", ...head, "Disagreements"]} empty="No label yet."
          rows={Object.entries<any>(r.reviewers).map(([name, a]) => [a.blinding_enforced ? name : `${name} (not blind)`, a.n_pairs, ...agreement(a), a.disagreements.join(", ") || "none"])} />
        {r.between_reviewers && (
          <Table caption="Agreement between reviewers" head={["Reviewers", "Pairs", ...head]}
            rows={[[r.between_reviewers.reviewers.join(" and "), r.between_reviewers.n_pairs, ...agreement(r.between_reviewers)]]} />
        )}
      </>
    );
  return (
    <>
      <p>Varied between the two runs: {r.varied.join(", ")} · mean score shift {num(r.mean_shift)}</p>
      <Table caption="Consistency" head={["Pairs", ...head]} rows={[[r.n_pairs, ...agreement(r)]]} />
    </>
  );
}

function Report({ id }: { id: string }) {
  const owner = useOwner();
  const action = useAction();
  const load = useLoad(() => get(`/analyses/${id}`), [id]);
  return (
    <>
      <p><a href="#/analysis">All reports</a></p>
      <Async load={load}>
        {(report: any) => (
          <>
            <h1>{KINDS[report.kind]}</h1>
            <p className="muted">{when(report.created_at)} by {report.created_by} · digest <code>{short(report.digest)}</code> · method {report.result.method}</p>
            {report.result.claim && <p className="muted">{report.result.claim}</p>}
            {report.result.evidence_class === "mock-simulated" && <p className="stale">Mock evidence: this says nothing about model quality.</p>}
            <section><Result report={report} /></section>
            <p className="actions">
              <button onClick={() => void action.run(async () => {
                const replay: any = await post(`/analyses/${id}/replay`, {});
                if (!replay.identical && replay.recorded_method !== replay.current_method)
                  throw new Error(`The method changed from ${replay.recorded_method} to ${replay.current_method} since this report was made. The stored result is unchanged; create a new report to apply the current method.`);
                if (!replay.identical) throw new Error("Replay differs from the stored report.");
                return "Replayed from stored evidence: identical.";
              })}>Replay</button>
              {owner && <button onClick={() => void action.run(async () => { await download(`/analyses/${id}/export`, `evalops-${report.kind}-${short(id)}.json`); return "Exported."; })}>Export JSON</button>}
            </p>
            {action.note}
            <details><summary>Stored configuration and result</summary><Json value={{ config: report.config, result: report.result }} /></details>
          </>
        )}
      </Async>
    </>
  );
}

export function Analysis({ id }: { id?: string }) {
  const owner = useOwner();
  const [offset, setOffset] = useState(0);
  const load = useLoad(() => get(`/analyses?limit=20&offset=${offset}`), [offset]);
  if (id) return <Report id={id} />;
  return (
    <>
      <h1>Analysis</h1>
      <section>
        <h2>Saved reports</h2>
        <Async load={load}>
          {(data: any) => (
            <>
              <Table caption="Saved reports" head={["Report", "Kind", "By", "Created", "Digest"]} empty="No report yet."
                rows={data.reports.map((r: any) => [<a href={`#/analysis/${r.id}`}>{short(r.id)}</a>, KINDS[r.kind], r.created_by, when(r.created_at), <code>{short(r.digest)}</code>])} />
              <Pager offset={offset} limit={20} total={data.total} onChange={setOffset} />
            </>
          )}
        </Async>
      </section>
      {owner && <NewAnalysis onDone={load.reload} />}
    </>
  );
}

// ---- blind calibration ------------------------------------------------------------------------------------------
function Labelling({ id }: { id: string }) {
  const owner = useOwner();
  const action = useAction();
  const load = useLoad(() => get(`/calibration-studies/${id}/assignment`), [id]);
  const [score, setScore] = useState("");
  const [comment, setComment] = useState("");
  const [split, setSplit] = useState("calibration");
  return (
    <>
      <p><a href="#/calibration">All studies</a></p>
      <Async load={load}>
        {(data: any) => {
          const item = data.items[0];
          return (
            <>
              <h1>{data.name}</h1>
              <p role="status">{data.labelled} of {data.total} labelled by you.</p>
              {item ? (
                <section aria-label="Item to label">
                  <p className="muted">Judge scores, the target and other labels are hidden on this page.</p>
                  <h3>Rubric ({data.rubric.scale_min} to {data.rubric.scale_max})</h3><p>{data.rubric.criteria}</p>
                  <h3>Input</h3><Json value={item.input} />
                  <h3>Reference</h3><Json value={item.reference} />
                  <h3>Output</h3><Json value={item.output} />
                  <form onSubmit={(e) => { e.preventDefault(); void action.run(async () => {
                    await post(`/calibration-studies/${id}/labels`, { work_item_id: item.work_item_id, score: Number(score), comment: comment || null });
                    setScore(""); setComment(""); await load.reload(); return "Label saved. It cannot be changed.";
                  }); }}>
                    <Field label="Score"><input type="number" required min={data.rubric.scale_min} max={data.rubric.scale_max} value={score} onChange={(e) => setScore(e.target.value)} /></Field>
                    <Field label="Comment"><input maxLength={500} value={comment} onChange={(e) => setComment(e.target.value)} /></Field>
                    <button className="primary" disabled={action.busy}>Save label</button>
                  </form>
                </section>
              ) : <p className="empty">Nothing left for you to label in this study.</p>}
              <section>
                <h2>Agreement report</h2>
                {owner ? (
                  <div className="row">
                    <Field label="Split">
                      <select value={split} onChange={(e) => setSplit(e.target.value)}>
                        <option value="calibration">Calibration</option><option value="held_out">Held out</option><option value="all">All</option>
                      </select>
                    </Field>
                    <button onClick={() => void action.run(async () => {
                      const made: any = await post("/analyses/calibration", { study_id: id, split });
                      location.hash = `#/analysis/${made.id}`;
                    })}>Create agreement report</button>
                  </div>
                ) : <p className="muted">The owner creates reports. You can read them under Analysis after labelling.</p>}
                {action.note}
              </section>
            </>
          );
        }}
      </Async>
    </>
  );
}

export function Calibration({ id }: { id?: string }) {
  const owner = useOwner();
  const action = useAction();
  const runs = useRuns();
  const load = useLoad(() => get("/calibration-studies"), []);
  const [form, setForm] = useState({ name: "", experiment: "", judge: "", held: 30 });
  const judges = useJudgeRuns(owner ? form.experiment : "");
  const frozenRun = ((judges.data as any[]) ?? []).some((r) => r.id === form.judge && !r.exploratory);
  if (id) return <Labelling id={id} />;
  return (
    <>
      <h1>Calibration</h1>
      <p className="muted">People label judge-scored outputs without seeing the judge. The judge stays advisory.</p>
      <section>
        <Async load={load}>
          {(data: any) => (
            <Table caption="Studies" head={["Study", "Judge configuration", "Items", "Calibration / held out", "Labelled by you", "Created"]} empty="No study yet."
              rows={data.studies.map((s: any) => [<a href={`#/calibration/${s.id}`}>{s.name}</a>, s.judge_config ? <>{s.judge_config.key} v{s.judge_config.version} <Badge value={s.judge_config.state} /></> : "exploratory", s.items, `${s.splits.calibration} / ${s.splits.held_out}`, `${s.labelled_by_you} of ${s.items}`, when(s.created_at)])} />
          )}
        </Async>
      </section>
      {owner && (
        <section>
          <h2>New study</h2>
          <form onSubmit={(e) => { e.preventDefault(); void action.run(async () => {
            await post("/calibration-studies", { name: form.name, judge_run_id: form.judge, ...(frozenRun ? {} : { held_out_percent: form.held }) });
            load.reload(); return "Study created. Items are fixed.";
          }); }}>
            <div className="row">
              <Field label="Study name"><input required minLength={3} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
              <Select label="Run" value={form.experiment} onChange={(v) => setForm({ ...form, experiment: v, judge: "" })} options={((runs.data as any[]) ?? []).map((r) => [r.id, runLabel(r)])} />
              <Select label="Judge run" value={form.judge} onChange={(v) => setForm({ ...form, judge: v })} options={((judges.data as any[]) ?? []).filter((r) => r.state === "COMPLETED" && !r.pair_experiment_id).map((r) => [r.id, judgeLabel(r)])} />
              <Field label="Held out percent" hint={frozenRun ? "Set by the frozen configuration." : "By source family"}><input type="number" min={0} max={100} disabled={frozenRun} value={form.held} onChange={(e) => setForm({ ...form, held: Number(e.target.value) })} /></Field>
              <button className="primary" disabled={!form.judge || action.busy}>Create study</button>
            </div>
          </form>
          {action.note}
        </section>
      )}
    </>
  );
}

// ---- governed feedback ------------------------------------------------------------------------------------------
function Decide({ item, onDone }: { item: any; onDone: () => void }) {
  const action = useAction();
  const [answer, setAnswer] = useState("");
  const [reason, setReason] = useState("");
  const decide = (decision: string) => void action.run(async () => {
    await post(`/feedback/items/${item.id}/decision`, { decision, reason, expected_answer: decision === "APPROVE" ? answer : null });
    onDone();
  });
  return (
    <div className="decide">
      <Field label={`Correct answer for ${short(item.id)}`} hint="Written by you. The model output is never copied automatically."><input value={answer} onChange={(e) => setAnswer(e.target.value)} /></Field>
      <Field label={`Reason for ${short(item.id)}`}><input value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
      <p className="actions">
        <button disabled={!answer.trim() || reason.length < 3 || action.busy} onClick={() => decide("APPROVE")}>Approve</button>
        <button disabled={reason.length < 3 || action.busy} onClick={() => decide("REJECT")}>Reject</button>
      </p>
      {action.note}
    </div>
  );
}

function Erase({ item, onDone }: { item: any; onDone: () => void }) {
  const action = useAction();
  const [reason, setReason] = useState("");
  const [scope, setScope] = useState<any>(null);
  if (scope?.already_erased) return <>erased</>;
  return (
    <>
      {!scope
        ? <button type="button" onClick={() => void action.run(async () => { setScope(await get(`/feedback/items/${item.id}/erasure`)); return ""; })}>Erase…</button>
        : (
          <>
            <p>Reaches {scope.dataset_versions} dataset version(s), {scope.experiments} run(s), {scope.work_items} case result(s). Cannot be undone. Not reached: {scope.out_of_reach.join("; ")}.</p>
            {scope.blocked_by_active_run && <p className="stale">A run over a copy is still active. Wait for it to finish or cancel it.</p>}
            <Field label={`Erasure reason for ${short(item.id)}`}><input value={reason} maxLength={300} onChange={(e) => setReason(e.target.value)} /></Field>
            <Confirm trigger="Erase content…" title="Erase this content everywhere the application copied it?" confirmLabel="Erase"
              disabled={reason.length < 3 || scope.blocked_by_active_run}
              onConfirm={() => void action.run(async () => { await post(`/feedback/items/${item.id}/erasure`, { reason, confirm: "erase-content" }); setScope(null); onDone(); return "Erased."; })}>
              <p>Dataset versions that held it can no longer be used for new runs, judging or release evidence.</p>
            </Confirm>
          </>
        )}
      {action.note}
    </>
  );
}

export function Feedback() {
  const owner = useOwner();
  const action = useAction();
  const policies = useLoad(() => get("/feedback/policies"), []);
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const items = useLoad(() => get(`/feedback/items?limit=20&offset=${offset}${status ? `&status=${status}` : ""}`), [offset, status]);
  const [policy, setPolicy] = useState({ name: "", purpose: "", sample_percent: 10, retention_days: 30, daily_limit: 100 });
  const [entry, setEntry] = useState({ policy_id: "", source_ref: "", consent_ref: "", rights_confirmed: false, input: "", output: "" });
  const [draft, setDraft] = useState({ dataset_key: "", title: "" });
  const [picked, setPicked] = useState<string[]>([]);
  const all: any[] = (policies.data as any)?.policies ?? [];
  const current = all.filter((p) => !all.some((o) => o.name === p.name && o.version > p.version));
  return (
    <>
      <h1>Feedback</h1>
      <p className="muted">Opt-in only. Content is redacted before storage, expires, and never reaches a gate. Redaction is pattern based: check items before approving.</p>
      <section>
        <h2>Policies</h2>
        <Async load={policies}>
          {() => (
            <Table caption="Sampling policies" head={["Policy", "Purpose", "Sample", "Retention", "Daily limit", "Received (sampled / not)"]} empty="No policy: nothing can be collected."
              rows={current.map((p) => [`${p.name} v${p.version}`, p.purpose, `${p.sample_percent}%`, `${p.retention_days} days`, p.daily_limit, `${p.received.sampled} / ${p.received.not_sampled}`])} />
          )}
        </Async>
        {owner && (
          <form onSubmit={(e) => { e.preventDefault(); void action.run(async () => { await post("/feedback/policies", policy); policies.reload(); return "Policy version saved."; }); }}>
            <div className="row">
              <Field label="Policy name"><input required value={policy.name} onChange={(e) => setPolicy({ ...policy, name: e.target.value })} /></Field>
              <Field label="Purpose"><input required minLength={10} value={policy.purpose} onChange={(e) => setPolicy({ ...policy, purpose: e.target.value })} /></Field>
              <Field label="Sample percent"><input type="number" min={0} max={100} value={policy.sample_percent} onChange={(e) => setPolicy({ ...policy, sample_percent: Number(e.target.value) })} /></Field>
              <Field label="Retention days"><input type="number" min={1} max={365} value={policy.retention_days} onChange={(e) => setPolicy({ ...policy, retention_days: Number(e.target.value) })} /></Field>
              <Field label="Daily limit"><input type="number" min={1} max={10000} value={policy.daily_limit} onChange={(e) => setPolicy({ ...policy, daily_limit: Number(e.target.value) })} /></Field>
              <button className="primary" disabled={action.busy}>Save policy</button>
            </div>
          </form>
        )}
      </section>
      {owner && current.length > 0 && (
        <section>
          <h2>Submit an interaction</h2>
          <form onSubmit={(e) => { e.preventDefault(); void action.run(async () => {
            const done: any = await post("/feedback/items", entry);
            items.reload(); policies.reload();
            return done.stored ? `Stored in quarantine, ${done.redactions} redactions.` : `Not stored: ${done.reason.replaceAll("_", " ")}.`;
          }); }}>
            <div className="row">
              <Select label="Policy" value={entry.policy_id} onChange={(v) => setEntry({ ...entry, policy_id: v })} options={current.map((p) => [p.id, `${p.name} v${p.version}`])} />
              <Field label="Source reference"><input required value={entry.source_ref} onChange={(e) => setEntry({ ...entry, source_ref: e.target.value })} /></Field>
              <Field label="Consent reference"><input value={entry.consent_ref} onChange={(e) => setEntry({ ...entry, consent_ref: e.target.value })} /></Field>
              <Field label="User input"><input required value={entry.input} onChange={(e) => setEntry({ ...entry, input: e.target.value })} /></Field>
              <Field label="Application output"><input required value={entry.output} onChange={(e) => setEntry({ ...entry, output: e.target.value })} /></Field>
            </div>
            <label className="check"><input type="checkbox" checked={entry.rights_confirmed} onChange={(e) => setEntry({ ...entry, rights_confirmed: e.target.checked })} /> I confirm we may use this content for this purpose</label>
            <button className="primary" disabled={action.busy}>Submit</button>
          </form>
        </section>
      )}
      {action.note}
      <section>
        <h2>Queue</h2>
        <Field label="Status">
          <select value={status} onChange={(e) => { setStatus(e.target.value); setOffset(0); }}>
            <option value="">All</option>
            {["QUARANTINED", "APPROVED", "REJECTED", "PROMOTED", "EXPIRED"].map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </Field>
        <Async load={items}>
          {(data: any) => (
            <>
              <Table caption="Feedback items" head={["Item", "Status", "Input", "Output", "Expires", "Decision", ...(owner ? ["Erasure"] : [])]} empty="Nothing in the queue."
                rows={data.items.map((i: any) => [
                  owner && i.status === "APPROVED"
                    ? <label className="check"><input type="checkbox" checked={picked.includes(i.id)} onChange={(e) => setPicked(e.target.checked ? [...picked, i.id] : picked.filter((x) => x !== i.id))} /> {short(i.id)}</label>
                    : short(i.id),
                  <Badge value={i.status} />, i.input ?? "removed", i.output ?? "removed", when(i.expires_at),
                  i.status === "QUARANTINED" ? <Decide item={i} onDone={items.reload} /> : i.decided_by ? `${i.decided_by}: ${i.expected_answer ?? i.decision_reason}` : "—",
                  ...(owner ? [<Erase item={i} onDone={items.reload} />] : []),
                ])} />
              <Pager offset={offset} limit={20} total={data.total} onChange={setOffset} />
            </>
          )}
        </Async>
      </section>
      {owner && (
        <section>
          <h2>Propose a draft dataset</h2>
          <p className="muted">Select approved items above. This creates an unfrozen draft. Freezing is a separate decision on the Datasets page.</p>
          <div className="row">
            <Field label="Draft dataset key"><input value={draft.dataset_key} onChange={(e) => setDraft({ ...draft, dataset_key: e.target.value })} /></Field>
            <Field label="Draft title"><input value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} /></Field>
            <Confirm trigger="Create draft…" title="Create a draft dataset from approved feedback?" confirmLabel="Create draft"
              disabled={!picked.length || !draft.dataset_key || draft.title.length < 3}
              onConfirm={() => void action.run(async () => {
                const made: any = await post("/feedback/proposals", { ...draft, item_ids: picked, confirm: "create-draft" });
                setPicked([]); items.reload(); return `Draft created with ${made.cases} case(s). It is not frozen.`;
              })}>
              <p>{picked.length} approved item(s) will become cases of {draft.dataset_key}. The copy is erased with its source when the retention period ends or when erasure is requested.</p>
            </Confirm>
          </div>
        </section>
      )}
    </>
  );
}
