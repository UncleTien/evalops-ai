import { useEffect, useRef, useState } from "react";
import { download, get, newKey, post } from "../api";
import { useOwner } from "../main";
import { Async, Badge, Confirm, Evidence, Field, Json, num, Pager, short, Table, usd, useAction, useLoad, when } from "../ui";

const ACTIVE = ["QUEUED", "RUNNING", "CANCEL_REQUESTED"];

export function Experiments() {
  const owner = useOwner();
  const [filter, setFilter] = useState({ q: "", state: "", mode: "" });
  const [offset, setOffset] = useState(0);
  const query = new URLSearchParams({ limit: "15", offset: String(offset), ...Object.fromEntries(Object.entries(filter).filter(([, v]) => v)) });
  const load = useLoad(() => get(`/experiments?${query}`), [query.toString()], (d: any) => (d.experiments.some((e: any) => ACTIVE.includes(e.state)) ? 2000 : null));
  const set = (patch: Partial<typeof filter>) => { setFilter({ ...filter, ...patch }); setOffset(0); };
  return (
    <>
      <h1>Experiments</h1>
      {owner && <p><a href="#/experiments/new">New experiment</a></p>}
      <div className="row">
        <Field label="Search name or id"><input value={filter.q} onChange={(e) => set({ q: e.target.value })} /></Field>
        <Field label="State">
          <select value={filter.state} onChange={(e) => set({ state: e.target.value })}>
            <option value="">Any</option>{["QUEUED", "RUNNING", "PAUSED", "COMPLETED", "CANCELLED", "INTERRUPTED", "FAILED"].map((s) => <option key={s}>{s}</option>)}
          </select>
        </Field>
        <Field label="Target mode">
          <select value={filter.mode} onChange={(e) => set({ mode: e.target.value })}>
            <option value="">Any</option><option value="mock">Mock</option><option value="http">HTTP</option><option value="llm">Model</option>
          </select>
        </Field>
      </div>
      <section>
        <Async load={load}>
          {(data: any) => (
            <>
              <Table caption="Experiments" head={["Run", "State", "Coverage", "Dataset", "Target", "Spent / cap", "Evidence", "Created"]}
                empty="No experiment matches."
                rows={data.experiments.map((e: any) => [<a href={`#/experiments/${e.id}`}>{e.name}</a>, <Badge value={e.state} />, <Badge value={e.completion} />,
                  `${e.dataset.key} v${e.dataset.version}`, e.target, `${usd(e.spent_micro)} / ${usd(e.cap_micro)}${e.held_micro ? ` (held ${usd(e.held_micro)})` : ""}${e.overrun_micro ? ` (overrun ${usd(e.overrun_micro)})` : ""}`, <Evidence value={e.evidence_class} />, when(e.created_at)])} />
              <Pager offset={offset} limit={15} total={data.total} onChange={setOffset} />
            </>
          )}
        </Async>
      </section>
    </>
  );
}

const MOCK_PRESETS: Record<string, unknown> = {
  "All correct": { default: [{ kind: "correct" }] },
  "All wrong": { default: [{ kind: "incorrect" }] },
  "All provider errors": { default: [{ kind: "provider_error" }] },
  "All timeouts": { default: [{ kind: "timeout" }] },
};
const METRICS = ["exact-match", "normalized-exact-match", "schema-validity", "field-accuracy"];

export function NewExperiment() {
  const action = useAction();
  const datasets = useLoad(async () => {
    const list: any = await get("/datasets?limit=100");
    const all = await Promise.all(list.datasets.map((d: any) => get(`/datasets/${encodeURIComponent(d.dataset_key)}?limit=100`)));
    return all.flatMap((d: any) => d.versions.filter((v: any) => v.state === "FROZEN"));
  }, []);
  const targets = useLoad(() => get("/targets"), []);
  const prompts = useLoad(() => get("/prompts"), []);
  const [form, setForm] = useState({ name: "", dataset: "", metrics: ["exact-match"], target: "preset:All correct", prompt: "", preset: "", max_input_tokens: 512, max_output_tokens: 256, concurrency: 1, attempt_timeout_ms: 1000, dispatch_limit: "", cap: 100000, approval: "" });
  const [estimate, setEstimate] = useState<any>(null);
  const [reason, setReason] = useState("");
  const key = useRef(newKey()); // one submission intent keeps one idempotency key
  const set = (patch: Partial<typeof form>) => { setForm({ ...form, ...patch }); setEstimate(null); key.current = newKey(); };

  const body = () => {
    let target: any;
    if (form.target.startsWith("preset:")) target = { adapter: "scripted-mock", adapter_version: "1", scenario: MOCK_PRESETS[form.target.slice(7)] };
    else target = (targets.data as any).targets.find((t: any) => t.id === form.target).profile;
    const prompt = (prompts.data as any)?.prompts.find((p: any) => p.id === form.prompt);
    return {
      name: form.name, dataset_version_id: form.dataset, metrics: form.metrics, target,
      ...(prompt ? { prompt: { prompt_id: prompt.prompt_id, version: prompt.version, system: prompt.system, template: prompt.template } } : {}),
      execution: {
        max_input_tokens: form.max_input_tokens, max_output_tokens: form.max_output_tokens, concurrency: form.concurrency,
        attempt_timeout_ms: form.attempt_timeout_ms, lease_ttl_seconds: Math.max(30, Math.ceil((form.attempt_timeout_ms * 3) / 1000)),
        ...(form.dispatch_limit ? { dispatch_limit: Number(form.dispatch_limit) } : {}),
      },
      budget: { cap_micro_usd: form.cap, ...(form.approval ? { approval_id: form.approval } : {}) },
    };
  };
  const number = (name: "max_input_tokens" | "max_output_tokens" | "concurrency" | "attempt_timeout_ms" | "cap", label: string) => (
    <Field label={label}><input type="number" min={1} value={form[name]} onChange={(e) => set({ [name]: Number(e.target.value) } as any)} /></Field>
  );
  return (
    <>
      <h1>New experiment</h1>
      <section>
        <form onSubmit={(e) => { e.preventDefault(); void action.run(async () => { setEstimate(await post("/experiments/estimate", body())); return "Estimate ready. Nothing has run."; }); }}>
          <div className="row">
            <Field label="Name"><input required value={form.name} onChange={(e) => set({ name: e.target.value })} /></Field>
            <Field label="Frozen dataset">
              <select required value={form.dataset} onChange={(e) => set({ dataset: e.target.value })}>
                <option value="">Choose…</option>
                {((datasets.data as any[]) ?? []).map((v) => <option key={v.id} value={v.id}>{v.dataset_key} v{v.version} · {short(v.checksum)}</option>)}
              </select>
            </Field>
            <Field label="Target">
              <select value={form.target} onChange={(e) => set({ target: e.target.value })}>
                {Object.keys(MOCK_PRESETS).map((p) => <option key={p} value={`preset:${p}`}>Mock: {p}</option>)}
                {((targets.data as any)?.targets ?? []).map((t: any) => <option key={t.id} value={t.id}>{t.target_key} v{t.version} ({t.mode})</option>)}
              </select>
            </Field>
            <Field label="Prompt snapshot" hint="Required for model targets.">
              <select value={form.prompt} onChange={(e) => set({ prompt: e.target.value })}>
                <option value="">Case input only</option>
                {((prompts.data as any)?.prompts ?? []).map((p: any) => <option key={p.id} value={p.id}>{p.prompt_id} v{p.version}</option>)}
              </select>
            </Field>
          </div>
          <fieldset>
            <legend>Metrics</legend>
            {METRICS.map((m) => (
              <label key={m}><input type="checkbox" checked={form.metrics.includes(m)} onChange={(e) => set({ metrics: e.target.checked ? [...form.metrics, m] : form.metrics.filter((x) => x !== m) })} /> {m} </label>
            ))}
          </fieldset>
          <div className="row">
            {number("max_input_tokens", "Max input tokens")}
            {number("max_output_tokens", "Max output tokens")}
            {number("concurrency", "Concurrency")}
            {number("attempt_timeout_ms", "Timeout (ms)")}
            <Field label="Pause after N dispatches" hint="Optional checkpoint."><input type="number" min={1} value={form.dispatch_limit} onChange={(e) => set({ dispatch_limit: e.target.value })} /></Field>
            {number("cap", "Budget cap (micro-USD)")}
            <Field label="Budget approval id" hint="Needed for real inference."><input value={form.approval} onChange={(e) => set({ approval: e.target.value.trim() })} /></Field>
          </div>
          <button disabled={action.busy || !form.dataset || !form.metrics.length}>Estimate</button>
        </form>
        {action.note}
      </section>
      {estimate && (
        <section aria-label="Estimate">
          <h2>Estimate</h2>
          <dl>
            <dt>Work items</dt><dd>{estimate.work_items} × up to {estimate.max_attempts_per_item} attempt(s)</dd>
            <dt>Worst case per attempt</dt><dd>{usd(estimate.worst_case_attempt_micro)}</dd>
            <dt>Worst case total</dt><dd>{usd(estimate.worst_case_total_micro)} {estimate.fully_funded ? "(within cap)" : "(exceeds cap: some cases would be blocked)"}</dd>
            <dt>Cost class</dt><dd>{estimate.cost_class}</dd>
          </dl>
          <p className="actions">
            <button className="primary" disabled={action.busy || !estimate.can_dispatch_one_attempt}
              onClick={() => void action.run(async () => { const made: any = await post("/experiments", body(), { "Idempotency-Key": key.current }); location.hash = `#/experiments/${made.id}`; })}>
              Start experiment
            </button>
            <Confirm trigger="Approve this budget" title="Authorize spending for exactly this configuration?" confirmLabel="Approve"
              onConfirm={() => void action.run(async () => { const a: any = await post("/budget-approvals", { request: body(), reason, confirm: "approve-budget" }); setForm({ ...form, approval: a.id }); key.current = newKey(); return `Approved until ${when(a.expires_at)}. The approval id was filled in.`; })}>
              <p>Cap {usd(form.cap)}, up to {estimate.work_items * estimate.max_attempts_per_item} requests, valid 24 hours, single use.</p>
              <Field label="Reason"><input value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
            </Confirm>
          </p>
        </section>
      )}
    </>
  );
}

function Checkpoint({ id, view, reload }: { id: string; view: any; reload: () => void }) {
  const owner = useOwner();
  const action = useAction();
  const [reason, setReason] = useState("");
  const [more, setMore] = useState(view.pending_cases);
  const [renewal, setRenewal] = useState("");
  const expired = view.blockers.includes("approval_invalid");
  const stuck = view.blockers.filter((b: string) => b !== "approval_invalid" || !renewal).length > 0;
  const key = useRef(newKey());
  return (
    <section aria-label="Dispatch checkpoint">
      <h2>Dispatch checkpoint <Badge value={view.state} /></h2>
      <p>{view.dispatched} of {view.allowance} allowed dispatches used (initial limit {view.dispatch_limit}). {view.pending_cases} case(s) waiting.</p>
      {view.blockers.length > 0 && <p className="error">Resume is blocked: {view.blockers.join(", ")}. Open the affected case to reconcile or acknowledge it.</p>}
      {owner && expired && <Field label="New budget approval id" hint="The earlier approval expired or was revoked. Approve the same configuration again."><input value={renewal} onChange={(e) => setRenewal(e.target.value.trim())} /></Field>}
      {owner && view.state === "PAUSED" && (
        <p className="actions">
          <Confirm trigger="Resume…" title="Dispatch more cases?" confirmLabel="Resume" disabled={stuck}
            onConfirm={() => void action.run(async () => {
              await post(`/experiments/${id}/checkpoint/resume`, { actor: "owner", reason, additional_dispatches: Number(more), expected_dispatched: view.dispatched, confirm: "resume-checkpoint", ...(expired && renewal ? { approval_id: renewal } : {}) }, { "Idempotency-Key": key.current });
              key.current = newKey(); setRenewal(""); reload(); return "Resumed.";
            })}>
            <Field label="Additional dispatches"><input type="number" min={1} max={view.pending_cases} value={more} onChange={(e) => setMore(Number(e.target.value))} /></Field>
            <Field label="Reason (recorded)"><input value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
          </Confirm>
        </p>
      )}
      {action.note}
      {view.audit.length > 0 && (
        <Table caption="Resume history" head={["#", "Actor", "Reason", "Allowance", "When"]}
          rows={view.audit.map((a: any) => [a.resume_no, a.actor, a.reason, `${a.allowance_before} → ${a.allowance_after}`, when(a.at)])} />
      )}
    </section>
  );
}

function Summary({ id, report, manifest, reload }: { id: string; report: any; manifest: any; reload: () => void }) {
  const owner = useOwner();
  const action = useAction();
  const b = report.budget;
  const finished = !ACTIVE.includes(report.job.state) && report.job.state !== "PAUSED";
  return (
    <>
      <section>
        <h2>Lifecycle</h2>
        <dl>
          <dt>State</dt><dd><Badge value={report.job.state} /> {report.job.terminal_reason ?? ""}</dd>
          <dt>Completion</dt><dd><Badge value={report.job.completion} /></dd>
          <dt>Progress</dt><dd role="status">{report.progress.finished} of {report.progress.total} cases finished ({Object.entries(report.progress.by_state).map(([k, v]) => `${k} ${v}`).join(", ")})</dd>
          <dt>Manifest</dt><dd><code>{report.manifest_checksum}</code></dd>
          <dt>Dataset</dt><dd>{report.dataset.dataset_key} v{report.dataset.version} · <code>{short(report.dataset.checksum)}</code></dd>
          <dt>Traces</dt><dd>{report.telemetry.local_evidence.observations} local observation(s) · export {report.telemetry.export.overall}{report.telemetry.configuration_error ? ` · export configuration refused: ${report.telemetry.configuration_error}` : ""}</dd>
        </dl>
        <p className="actions">
          {owner && ["QUEUED", "RUNNING", "PAUSED"].includes(report.job.state) && (
            <Confirm trigger="Cancel run" title="Cancel this experiment?" confirmLabel="Cancel run"
              onConfirm={() => void action.run(async () => { await post(`/experiments/${id}/cancel`, {}); reload(); return "Cancel requested."; })}>
              <p>No new request is admitted. A request already in flight may still complete and be billed.</p>
            </Confirm>
          )}
          {owner && <button onClick={() => void action.run(() => download(`/experiments/${id}/export?format=json`, `experiment-${id}.json`))}>Export JSON</button>}
          {owner && <button onClick={() => void action.run(() => download(`/experiments/${id}/export?format=html`, `experiment-${id}.html`))}>Export HTML</button>}
        </p>
        {action.note}
      </section>
      {report.checkpoint && <Checkpoint id={id} view={report.checkpoint} reload={reload} />}
      <section>
        <h2>Metrics</h2>
        {!finished && <p className="muted">Partial while the run is active.</p>}
        <Table caption="Metrics" head={["Metric", "Mean", "Coverage", "Eligible", "Outcomes"]} empty="No metric has a complete set of results yet."
          rows={report.aggregates.map((m: any) => [m.metric, num(m.mean), num(m.coverage, 2), m.eligible, Object.entries(m.counts).map(([k, v]) => `${k} ${v}`).join(", ")])} />
      </section>
      <section>
        <h2>Budget <span className="muted">({b.cost_class})</span></h2>
        <dl>
          <dt>Cap</dt><dd>{usd(b.cap_micro)}</dd>
          <dt>{b.cost_class === "simulated" ? "Simulated spend" : "Settled spend"}</dt><dd>{usd(b.spent_micro ?? b.simulated_spent_micro)}</dd>
          <dt>Held (unknown)</dt><dd>{usd(b.held_unknown_micro)}</dd>
          <dt>Overrun</dt><dd>{usd(b.overrun_micro)} {b.budget_breach ? <Badge value="FAIL" /> : null}</dd>
          <dt>Invoiced</dt><dd>{usd(b.actual_billed_micro)}</dd>
          <dt>Unreconciled holds</dt><dd>{b.unreconciled_holds}</dd>
        </dl>
        <p className="muted">{b.billing}</p>
      </section>
      <section><h2>Pinned configuration</h2><details><summary>Show immutable manifest</summary><Json value={manifest} /></details></section>
    </>
  );
}

function AttemptActions({ experiment, attempt, reload }: { experiment: string; attempt: any; reload: () => void }) {
  const owner = useOwner();
  const action = useAction();
  const [reason, setReason] = useState("");
  const [actual, setActual] = useState("");
  const held = attempt.reconciliation === null && (attempt.state === "AMBIGUOUS" || attempt.cost_provenance === "UNKNOWN");
  const evidenceMissing = attempt.target_status === "OK" && attempt.response_meta && (!attempt.response_meta.returned_model || !attempt.usage);
  const failed = attempt.reconciliation === null && !held && (["ERROR", "TIMEOUT"].includes(attempt.target_status) || evidenceMissing);
  if (!owner || (!held && !failed)) return action.note;
  return (
    <>
      {held && (
        <Confirm trigger="Reconcile hold…" title="Record the real cost of this held attempt" confirmLabel="Record"
          onConfirm={() => void action.run(async () => { await post(`/experiments/${experiment}/attempts/${attempt.attempt_id}/reconcile`, { reason, ...(actual ? { actual_micro_usd: Number(actual) } : {}) }); reload(); return "Reconciled."; })}>
          <Field label="Billed amount (micro-USD)" hint="Leave empty only if evidence shows it was never billed."><input type="number" min={0} value={actual} onChange={(e) => setActual(e.target.value)} /></Field>
          <Field label="Evidence and reason"><input value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
        </Confirm>
      )}
      {failed && (
        <Confirm trigger="Acknowledge failure…" title="Record that you reviewed this failed attempt" confirmLabel="Acknowledge"
          onConfirm={() => void action.run(async () => { await post(`/experiments/${experiment}/attempts/${attempt.attempt_id}/acknowledge`, { reason, confirm: "acknowledge-attempt" }); reload(); return "Acknowledged. No money moved and nothing is resent."; })}>
          <Field label="Reason"><input value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
        </Confirm>
      )}
      {action.note}
    </>
  );
}

function ReviewForm({ detail, reload }: { detail: any; reload: () => void }) {
  const action = useAction();
  const rubrics = useLoad(() => get("/rubrics"), []);
  const [form, setForm] = useState({ rubric_id: "", verdict: "PASS", score: "", rationale: "" });
  return (
    <Async load={rubrics}>
      {(data: any) => {
        if (!data.rubrics.length) return <p className="empty">Create a rubric in <a href="#/settings">Settings</a> before reviewing.</p>;
        const rubric = data.rubrics.find((r: any) => r.id === form.rubric_id) ?? data.rubrics[0];
        return (
          <form onSubmit={(e) => { e.preventDefault(); void action.run(async () => {
            await post("/reviews", { experiment_id: detail.experiment_id, work_item_id: detail.work_item_id, rubric_id: rubric.id, verdict: form.verdict, score: form.score === "" ? null : Number(form.score), rationale: form.rationale, expected_predecessor_id: detail.latest_review_ids[rubric.rubric_key] ?? null });
            setForm({ ...form, rationale: "", score: "" }); reload(); return "Review recorded.";
          }); }}>
            <div className="row">
              <Field label="Rubric"><select value={rubric.id} onChange={(e) => setForm({ ...form, rubric_id: e.target.value })}>{data.rubrics.map((r: any) => <option key={r.id} value={r.id}>{r.rubric_key} v{r.version}</option>)}</select></Field>
              <Field label="Verdict"><select value={form.verdict} onChange={(e) => setForm({ ...form, verdict: e.target.value })}><option>PASS</option><option>FAIL</option><option>UNSURE</option></select></Field>
              <Field label={`Score (${rubric.scale_min}–${rubric.scale_max})`}><input type="number" value={form.score} onChange={(e) => setForm({ ...form, score: e.target.value })} /></Field>
            </div>
            <Field label="Rationale"><textarea required minLength={3} value={form.rationale} onChange={(e) => setForm({ ...form, rationale: e.target.value })} /></Field>
            <button className="primary" disabled={action.busy}>{detail.latest_review_ids[rubric.rubric_key] ? "Supersede review" : "Add review"}</button>
            {action.note}
          </form>
        );
      }}
    </Async>
  );
}

function CaseDetail({ experiment, item }: { experiment: string; item: string }) {
  const load = useLoad(() => get(`/experiments/${experiment}/work-items/${item}`), [experiment, item]);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { heading.current?.focus(); }, [load.data !== undefined]); // eslint-disable-line
  return (
    <section aria-label="Case evidence">
      <Async load={load}>
        {(d: any) => (
          <>
            <h2 ref={heading} tabIndex={-1}>Case {d.case_id} <Badge value={d.state} /></h2>
            <p><Evidence value={d.evidence_class} /> {d.case.critical ? <strong>critical</strong> : null}</p>
            <h3>Input</h3><pre className="json">{d.case.input}</pre>
            {d.case.context && (<><h3>Context</h3><pre className="json">{d.case.context}</pre></>)}
            <h3>Expected</h3><Json value={d.case.expected} />
            <h3>Deterministic results</h3>
            <Table caption="Evaluator results" head={["Metric", "Status", "Score", "Reason"]} empty="Not evaluated yet."
              rows={(d.evaluation ?? []).map((r: any) => [r.metric, <Badge value={r.status} />, num(r.score), r.reason])} />
            <h3>Attempts</h3>
            {d.attempts.length === 0 && <p className="empty">Nothing was dispatched for this case.</p>}
            {d.attempts.map((a: any) => (
              <div className="card" key={a.attempt_id}>
                <p>Attempt {a.attempt_no} <Badge value={a.state} /> {a.error_class ? <Badge value="ERROR" /> : null} {a.error_class}</p>
                <pre className="json">{a.output ?? "(no output)"}</pre>
                <dl>
                  <dt>Usage</dt><dd>{a.usage ? `${a.usage.input_tokens} in / ${a.usage.output_tokens} out (${a.usage.provenance})` : "unknown"}</dd>
                  <dt>Cost</dt><dd>{a.cost_micro === null ? "unknown" : usd(a.cost_micro)} ({a.cost_provenance})</dd>
                  <dt>Latency</dt><dd>{a.latency_ms ?? "—"} ms ({a.latency_provenance})</dd>
                  {a.response_meta?.returned_model && (<><dt>Returned model</dt><dd>{a.response_meta.returned_model} · provider {a.response_meta.serving_provider ?? "unavailable"}</dd></>)}
                  {a.reconciliation && (<><dt>Review of attempt</dt><dd>{a.reconciliation.resolution}: {a.reconciliation.reason}</dd></>)}
                </dl>
                <AttemptActions experiment={experiment} attempt={a} reload={load.reload} />
              </div>
            ))}
            <h3>Human reviews</h3>
            <Table caption="Review history" head={["When", "Reviewer", "Verdict", "Score", "Rationale", "Supersedes"]} empty="No review yet."
              rows={d.reviews.map((r: any) => [when(r.created_at), `${r.actor} (${r.role})`, <Badge value={r.verdict} />, r.score ?? "—", r.rationale, short(r.predecessor_id)])} />
            <ReviewForm detail={d} reload={load.reload} />
          </>
        )}
      </Async>
    </section>
  );
}

function Cases({ id }: { id: string }) {
  const [filter, setFilter] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState("");
  const query = new URLSearchParams({ limit: "15", offset: String(offset), ...(filter ? { status: filter } : {}), ...(search ? { q: search } : {}) });
  const load = useLoad(() => get(`/experiments/${id}/cases?${query}`), [id, query.toString()],
    (d: any) => (d.cases.some((c: any) => ["PENDING", "IN_FLIGHT"].includes(c.state)) ? 2000 : null));
  return (
    <>
      <section>
        <div className="row">
          <Field label="Result or state">
            <select value={filter} onChange={(e) => { setFilter(e.target.value); setOffset(0); }}>
              <option value="">Any</option>{["PASS", "FAIL", "TARGET_ERROR", "MISSING", "EVALUATOR_ERROR", "AMBIGUOUS", "BUDGET_BLOCKED", "CANCELLED", "PENDING"].map((s) => <option key={s}>{s}</option>)}
            </select>
          </Field>
          <Field label="Case id contains"><input value={search} onChange={(e) => { setSearch(e.target.value); setOffset(0); }} /></Field>
        </div>
        <Async load={load}>
          {(data: any) => (
            <>
              <Table caption="Cases" head={["Case", "State", "Results", "Attempts", ""]}
                empty={filter || search ? "No case matches the filter." : "No case evidence yet."}
                rows={data.cases.map((c: any) => [c.case_id, <Badge value={c.state} />,
                  <>{(c.evaluation ?? []).filter((r: any) => r.status !== "N/A").map((r: any) => <div key={r.metric}>{r.metric} <Badge value={r.status} /></div>)}</>,
                  c.attempts.length, <button onClick={() => setSelected(c.work_item_id)}>Open {c.case_id}</button>])} />
              <Pager offset={offset} limit={15} total={data.total} onChange={setOffset} />
            </>
          )}
        </Async>
      </section>
      {selected && <CaseDetail key={selected} experiment={id} item={selected} />}
    </>
  );
}

function Traces({ id }: { id: string }) {
  const [offset, setOffset] = useState(0);
  const load = useLoad(() => get(`/experiments/${id}/telemetry?limit=50&offset=${offset}`), [id, offset]);
  return (
    <section>
      <Async load={load}>
        {(t: any) => (
          <>
            <h2>Local trace evidence</h2>
            <p>Export: <Badge value={t.export.overall} /> {t.availability === "missing" ? <span className="muted">No local trace evidence.</span> : null} {t.langfuse_url ? <a href={t.langfuse_url} rel="noreferrer noopener" target="_blank">Open in Langfuse</a> : <span className="muted">No external trace link. Case evidence stays available here.</span>}</p>
            <Table caption="Observations" head={["Name", "Kind", "Level", "Status", "Started", "Attributes"]} empty="No observation recorded."
              rows={t.observations.map((o: any) => [o.name, o.kind, o.level, o.status ?? "—", when(o.start_time), <details><summary>Show</summary><Json value={o.attributes} /></details>])} />
            <p className="pager"><button disabled={!offset} onClick={() => setOffset(offset - 50)}>Previous</button><button disabled={t.observations.length < 50} onClick={() => setOffset(offset + 50)}>Next</button></p>
          </>
        )}
      </Async>
    </section>
  );
}

function Judge({ id }: { id: string }) {
  const owner = useOwner();
  const action = useAction();
  const rubrics = useLoad(() => get("/rubrics"), []);
  const targets = useLoad(() => get("/targets"), []);
  const configs = useLoad(async () => (owner ? ((await get("/judge-configs?limit=100")) as any).configs : []), [owner]);
  const [config, setConfig] = useState("");
  const frozen = ((configs.data as any[]) ?? []).filter((c) => c.state === "FROZEN" && c.content.mode === "single");
  const runs = useLoad(() => get(`/experiments/${id}/judge-runs`), [id], (d: any) => (d.runs.some((r: any) => ["QUEUED", "RUNNING"].includes(r.state)) ? 1500 : null));
  const [form, setForm] = useState({ rubric: "", judge: "mock", cap: 100000, perturbation: "none" });
  const [approval, setApproval] = useState("");
  const profile = () => (form.judge === "mock" ? { adapter: "mock-judge", default: "high" } : (targets.data as any).targets.find((t: any) => t.id === form.judge).profile);
  const rubric = form.rubric || (rubrics.data as any)?.rubrics[0]?.id;
  return (
    <>
      <section>
        <h2>Advisory judge</h2>
        <p className="muted">Opinions only. They never change a deterministic result, a baseline or a gate.</p>
        {owner && (
          <form onSubmit={(e) => { e.preventDefault(); void action.run(async () => { await post("/judge-runs", { experiment_id: id, cap_micro_usd: form.cap, ...(config ? { judge_config_id: config } : { rubric_id: rubric, profile: profile(), perturbation: form.perturbation }), ...(approval ? { approval_id: approval } : {}) });
            setApproval(""); runs.reload(); return "Judge run queued for the worker."; }); }}>
            <div className="row">
              <Field label="Frozen configuration" hint="Needed for held-out evaluation.">
                <select value={config} onChange={(e) => { setConfig(e.target.value); setApproval(""); }}>
                  <option value="">None (exploratory)</option>
                  {frozen.map((c) => <option key={c.id} value={c.id}>{c.key} v{c.version}</option>)}
                </select>
              </Field>
              {!config && <><Field label="Rubric"><select value={rubric ?? ""} onChange={(e) => setForm({ ...form, rubric: e.target.value })}>{((rubrics.data as any)?.rubrics ?? []).map((r: any) => <option key={r.id} value={r.id}>{r.rubric_key} v{r.version}</option>)}</select></Field>
              <Field label="Judge">
                <select value={form.judge} onChange={(e) => setForm({ ...form, judge: e.target.value })}>
                  <option value="mock">Scripted mock judge</option>
                  {((targets.data as any)?.targets ?? []).filter((t: any) => t.mode === "llm").map((t: any) => <option key={t.id} value={t.id}>{t.target_key} v{t.version}</option>)}
                </select>
              </Field>
              <Field label="Output shown to judge" hint="Padded output tests verbosity bias."><select value={form.perturbation} onChange={(e) => setForm({ ...form, perturbation: e.target.value })}><option value="none">As produced</option><option value="verbose">Padded with filler</option></select></Field></>}
              <Field label="Cap (micro-USD)"><input type="number" min={1} value={form.cap} onChange={(e) => setForm({ ...form, cap: Number(e.target.value) })} /></Field>
              <Field label="Approval id" hint="Needed for a real-provider judge."><input value={approval} onChange={(e) => setApproval(e.target.value.trim())} /></Field>
              <button type="button" disabled={action.busy || !rubric || !!config || form.judge === "mock"}
                onClick={() => void action.run(async () => { const a: any = await post("/budget-approvals/judge", { experiment_id: id, rubric_id: rubric, profile: profile(), cap_micro_usd: form.cap, reason: "approved in the workspace", confirm: "approve-budget" }); setApproval(a.id); return "Judge budget approved. It can be used once."; })}>Approve judge budget</button>
              <button className="primary" disabled={action.busy || (!rubric && !config)}>Run judge</button>
            </div>
            {!rubric && <p className="empty">Create a rubric in <a href="#/settings">Settings</a> first.</p>}
          </form>
        )}
        {action.note}
      </section>
      <Async load={runs}>
        {(data: any) => (
          <>
            {data.hidden_until_labelled > 0 && <p className="stale">{data.hidden_until_labelled} judge run(s) hidden until you finish your blind labels (<a href="#/calibration">calibration</a> or <a href="#/pairs">pairwise</a>).</p>}
            {!data.runs.length && !data.hidden_until_labelled && <p className="empty">No judge run for this experiment.</p>}
            {data.runs.map((r: any) => (
              <section key={r.id}>
                <h3>{r.rubric.key} v{r.rubric.version} · {r.model ?? r.adapter}{r.pair_experiment_id ? " · pairwise against " + r.pair_experiment_id.slice(0, 12) : ""} <Badge value={r.state} /></h3>
                <p><span className="badge">{r.exploratory ? "Exploratory, not frozen" : `Frozen configuration ${r.config_checksum.slice(0, 12)}`}</span> <Evidence value={r.evidence_class} /> {r.pair_experiment_id ? `Answered ${r.coverage.scored} of ${r.coverage.attempted} calls.` : `Scored ${r.coverage.scored} of ${r.coverage.attempted}; ${r.coverage.passing} at or above ${r.rubric.pass_score}.`} Spent {usd(r.budget.spent_micro)}, held {usd(r.budget.held_micro)}, overrun {usd(r.budget.overrun_micro)} of {usd(r.budget.cap_micro)}.</p>
                {owner && ["QUEUED", "RUNNING"].includes(r.state) && <button onClick={() => void action.run(async () => { await post(`/judge-runs/${r.id}/cancel`, {}); runs.reload(); })}>Cancel judge run</button>}
                <Table caption="Judge results" head={["Case", "Status", r.pair_experiment_id ? "Order and choice" : "Score", "Rationale", "Evidence"]}
                  rows={r.results.map((x: any) => [x.case_id, <Badge value={x.status} />, r.pair_experiment_id ? `${x.swapped ? "B first" : "A first"}: ${x.preference ?? "—"}` : x.score ?? "—", x.rationale ?? "—", (x.evidence_refs ?? []).join(", ")])} />
              </section>
            ))}
          </>
        )}
      </Async>
    </>
  );
}

export function ExperimentDetail({ id, tab }: { id: string; tab: string }) {
  const load = useLoad(
    async () => {
      const [view, report] = await Promise.all([get(`/experiments/${id}`), get(`/experiments/${id}/report?limit=100`)]);
      return { view, report };
    },
    [id],
    (d: any) => (ACTIVE.includes(d.report.job.state) ? 1500 : null),
  );
  return (
    <Async load={load}>
      {({ view, report }: any) => (
        <>
          <h1>{view.manifest.name}</h1>
          <p><code>{id}</code> · <Evidence value={report.evidence_class} /></p>
          <div className="tabs" role="navigation" aria-label="Experiment sections">
            {["summary", "cases", "traces", "judge"].map((t) => <a key={t} href={`#/experiments/${id}/${t}`} aria-current={tab === t ? "page" : undefined}>{t}</a>)}
          </div>
          {tab === "summary" && <Summary id={id} report={report} manifest={view.manifest} reload={load.reload} />}
          {tab === "cases" && <Cases id={id} />}
          {tab === "traces" && <Traces id={id} />}
          {tab === "judge" && <Judge id={id} />}
        </>
      )}
    </Async>
  );
}
