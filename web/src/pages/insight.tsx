import { useState } from "react";
import { get, post } from "../api";
import { useOwner } from "../main";
import { Async, Badge, Confirm, Evidence, Field, Json, num, Pager, short, Table, usd, useAction, useLoad, when } from "../ui";

const runLink = (id: string, label?: string) => <a href={`#/experiments/${id}`}>{label ?? short(id)}</a>;

export function Overview() {
  const load = useLoad(() => get("/overview"), []);
  return (
    <>
      <h1>Overview</h1>
      <Async load={load}>
        {(data: any) => (
          <>
            <div className="cards">
              <div className="card"><div className="muted">Datasets</div><div className="stat">{data.datasets}</div></div>
              <div className="card"><div className="muted">Completed runs</div><div className="stat">{data.experiment_states.COMPLETED ?? 0}</div></div>
              <div className="card"><div className="muted">Active or paused</div><div className="stat">{(data.experiment_states.QUEUED ?? 0) + (data.experiment_states.RUNNING ?? 0) + (data.experiment_states.PAUSED ?? 0)}</div></div>
              <div className="card"><div className="muted">Baseline approvals</div><div className="stat">{data.baselines}</div></div>
            </div>
            <section>
              <h2>Recent runs</h2>
              <Table caption="Recent runs" head={["Run", "State", "Coverage", "Target", "Evidence", "Created"]}
                empty={<>No runs yet. <a href="#/datasets">Import a dataset</a>, then <a href="#/experiments/new">create an experiment</a>.</>}
                rows={data.recent.map((r: any) => [runLink(r.id, r.name), <Badge value={r.state} />, <Badge value={r.completion} />, r.target, <Evidence value={r.evidence_class} />, when(r.created_at)])} />
            </section>
            <section>
              <h2>Recent gate verdicts</h2>
              <Table caption="Gate verdicts" head={["Report", "Verdict", "Release eligible", "Candidate", "Created"]}
                empty="No gate has been evaluated."
                rows={data.gates.map((g: any) => [<a href={`#/gates/${g.id}`}>{short(g.id)}</a>, <Badge value={g.verdict} />, g.release_eligible ? "yes" : "no", runLink(g.candidate_experiment_id), when(g.created_at)])} />
            </section>
          </>
        )}
      </Async>
    </>
  );
}

export function Analytics() {
  const load = useLoad(() => get("/analytics"), []);
  const [mode, setMode] = useState("");
  return (
    <>
      <h1>Analytics</h1>
      <p className="muted">Descriptive figures from stored evidence. Only runs inside one cohort are comparable.</p>
      <div className="row">
        <Field label="Cohort kind">
          <select value={mode} onChange={(e) => setMode(e.target.value)}>
            <option value="">All</option><option value="mock">Mock</option><option value="model">Model</option><option value="application">Application</option>
          </select>
        </Field>
      </div>
      <Async load={load}>
        {(data: any) => {
          const cohorts = data.cohorts.filter((c: any) => !mode || c.kind === mode);
          if (!cohorts.length) return <div className="empty">No comparable cohort yet. Complete a run first.</div>;
          return (
            <>
              {cohorts.map((c: any) => (
                <section key={c.cohort_id}>
                  <h2>{c.kind} cohort · {c.dataset} <span className="muted">({c.cohort_id})</span></h2>
                  <p><Evidence value={c.evidence_class} /></p>
                  <Table caption={`Cohort ${c.cohort_id}`}
                    head={["Run", "Target", "Quality (mean / coverage)", "Median latency", "Simulated", "Provider reported", "Computed estimate", "Reconciled", "Unknown (held)", "Invoiced"]}
                    rows={c.runs.map((r: any) => [
                      runLink(r.id, r.name), r.target,
                      <>{Object.entries<any>(r.metrics).map(([name, m]) => <div key={name}>{name}: {num(m.mean)} / {num(m.coverage, 2)}</div>)}</>,
                      r.latency.median_ms === null ? "—" : `${r.latency.median_ms} ms (${r.latency.provenance})`,
                      r.cost.simulated_micro === null ? "—" : usd(r.cost.simulated_micro),
                      r.cost.provider_reported_micro === null ? "—" : usd(r.cost.provider_reported_micro),
                      r.cost.computed_estimate_micro === null ? "—" : usd(r.cost.computed_estimate_micro),
                      r.cost.reconciled_micro === null ? "—" : usd(r.cost.reconciled_micro),
                      usd(r.cost.unknown_held_micro), usd(r.cost.actual_invoiced_micro),
                    ])} />
                </section>
              ))}
              <p className="muted">{data.note} Window: the {data.window} most recent completed runs.</p>
            </>
          );
        }}
      </Async>
    </>
  );
}

function Approvals() {
  const owner = useOwner();
  const action = useAction();
  const load = useLoad(() => get("/budget-approvals"), []);
  return (
    <section>
      <h2>Budget approvals</h2>
      {action.note}
      <Async load={load}>
        {(data: any) => (
          <Table caption="Budget approvals" head={["Approval", "Scope", "Cap", "Requests", "By", "Expires", "Status", ""]}
            empty="No spending has been authorized."
            rows={data.approvals.map((a: any) => [
              short(a.id), a.scope, usd(a.cap_micro), a.max_requests, `${a.actor}: ${a.reason}`, when(a.expires_at), <Badge value={a.status} />,
              owner && ["usable", "in_use"].includes(a.status) ? (
                <Confirm trigger="Revoke" title="Revoke this approval?" confirmLabel="Revoke"
                  onConfirm={() => action.run(async () => { await post(`/budget-approvals/${a.id}/revoke`, { reason: "revoked in the workspace" }); load.reload(); return "Revoked. The next dispatch is refused."; })}>
                  <p>No further request will be sent under approval {a.id}.{a.used_by_experiment_id ? ` It is bound to experiment ${a.used_by_experiment_id}, which will stop dispatching.` : ""}</p>
                </Confirm>
              ) : null,
            ])} />
        )}
      </Async>
    </section>
  );
}

function Rubrics() {
  const owner = useOwner();
  const action = useAction();
  const load = useLoad(() => get("/rubrics"), []);
  const [form, setForm] = useState({ rubric_key: "", criteria: "", scale_min: 1, scale_max: 5, pass_score: 4 });
  return (
    <section>
      <h2>Rubrics</h2>
      <Async load={load}>
        {(data: any) => (
          <Table caption="Rubrics" head={["Rubric", "Version", "Criteria", "Scale", "Pass at"]} empty="No rubric yet. Reviews and the judge need one."
            rows={data.rubrics.map((r: any) => [r.rubric_key, r.version, r.criteria, `${r.scale_min}–${r.scale_max}`, r.pass_score])} />
        )}
      </Async>
      {owner && (
        <form onSubmit={(e) => { e.preventDefault(); void action.run(async () => { const made: any = await post("/rubrics", form); load.reload(); return `Saved ${made.rubric_key} version ${made.version}.`; }); }}>
          <h3>New rubric version</h3>
          <Field label="Rubric key"><input required value={form.rubric_key} onChange={(e) => setForm({ ...form, rubric_key: e.target.value })} /></Field>
          <Field label="Criteria"><textarea required value={form.criteria} onChange={(e) => setForm({ ...form, criteria: e.target.value })} /></Field>
          <div className="row">
            {(["scale_min", "scale_max", "pass_score"] as const).map((k) => (
              <Field key={k} label={k.replace("_", " ")}><input type="number" value={form[k]} onChange={(e) => setForm({ ...form, [k]: Number(e.target.value) })} /></Field>
            ))}
          </div>
          <button className="primary" disabled={action.busy}>Save rubric</button>
          {action.note}
        </form>
      )}
    </section>
  );
}

function JudgeConfigs() {
  const action = useAction();
  const load = useLoad(() => get("/judge-configs?limit=100"), []);
  const rubrics = useLoad(() => get("/rubrics"), []);
  const targets = useLoad(() => get("/targets"), []);
  const [form, setForm] = useState({ config_key: "", rubric: "", judge: "mock", mode: "single", held_out_percent: 30, split_seed: 20260101 });
  const rubric = form.rubric || (rubrics.data as any)?.rubrics[0]?.id;
  const profile = () => (form.judge !== "mock" ? (targets.data as any).targets.find((t: any) => t.id === form.judge).profile
    : form.mode === "pairwise" ? { adapter: "mock-judge" } : { adapter: "mock-judge", default: "high" });
  return (
    <section>
      <h2>Judge configurations</h2>
      <p className="muted">Freeze a version before held-out evaluation. A frozen version never changes. Freezing controls the order of work; it does not validate the judge.</p>
      <Async load={load}>
        {(data: any) => (
          <Table caption="Judge configurations" head={["Configuration", "State", "Judge", "Checksum", "Frozen", "Snapshot", ""]} empty="No configuration yet. Judge runs without one are exploratory."
            rows={data.configs.map((c: any) => [`${c.key} v${c.version}`,
              <><Badge value={c.state} />{c.problem && c.state !== "SUPERSEDED" ? <div className="error">{c.problem}</div> : null}</>,
              `${c.content.model} · ${c.content.mode} · rubric ${c.content.rubric.key} v${c.content.rubric.version}`,
              short(c.checksum), c.frozen_at ? `${c.frozen_by}, ${when(c.frozen_at)}` : "—",
              <details><summary>Show</summary>{c.content.model_identity.provider_may_change_weights_behind_this_name && <p className="stale">The provider may change the model behind this name. Returned names: {c.returned_models.join(", ") || "none yet"}.</p>}<Json value={c.content} /></details>,
              c.state === "DRAFT" ? (
                <Confirm trigger={`Freeze ${c.key} v${c.version}`} title="Freeze judge configuration" confirmLabel="Freeze"
                  onConfirm={() => void action.run(async () => { await post(`/judge-configs/${c.id}/freeze`, { expected_checksum: c.checksum }); await load.reload(); return `Froze ${c.key} version ${c.version}.`; })}>
                  <p>{c.key} v{c.version} with checksum {short(c.checksum)} becomes immutable. An earlier frozen version of this key is superseded.</p>
                </Confirm>
              ) : "—"])} />
        )}
      </Async>
      <form onSubmit={(e) => { e.preventDefault(); void action.run(async () => {
        const made: any = await post("/judge-configs", { config_key: form.config_key, rubric_id: rubric, mode: form.mode, profile: profile(),
          held_out_percent: form.held_out_percent, split_seed: form.split_seed });
        await load.reload(); return `Saved draft ${made.key} version ${made.version}.`; }); }}>
        <h3>New configuration version</h3>
        <div className="row">
          <Field label="Configuration key"><input required value={form.config_key} onChange={(e) => setForm({ ...form, config_key: e.target.value })} /></Field>
          <Field label="Judge rubric"><select value={rubric ?? ""} onChange={(e) => setForm({ ...form, rubric: e.target.value })}>{((rubrics.data as any)?.rubrics ?? []).map((r: any) => <option key={r.id} value={r.id}>{r.rubric_key} v{r.version}</option>)}</select></Field>
          <Field label="Judge model">
            <select value={form.judge} onChange={(e) => setForm({ ...form, judge: e.target.value })}>
              <option value="mock">Scripted mock judge</option>
              {((targets.data as any)?.targets ?? []).filter((t: any) => t.mode === "llm").map((t: any) => <option key={t.id} value={t.id}>{t.target_key} v{t.version}</option>)}
            </select>
          </Field>
          <Field label="Mode"><select value={form.mode} onChange={(e) => setForm({ ...form, mode: e.target.value })}><option value="single">Score one answer</option><option value="pairwise">Compare two answers</option></select></Field>
          {form.mode === "single" && <>
            <Field label="Held-out share (%)" hint="By source family"><input type="number" min={0} max={100} value={form.held_out_percent} onChange={(e) => setForm({ ...form, held_out_percent: Number(e.target.value) })} /></Field>
            <Field label="Split seed"><input type="number" min={0} value={form.split_seed} onChange={(e) => setForm({ ...form, split_seed: Number(e.target.value) })} /></Field>
          </>}
        </div>
        <button className="primary" disabled={action.busy || !rubric}>Save draft</button>
        {action.note}
      </form>
    </section>
  );
}

function Audit() {
  const [offset, setOffset] = useState(0);
  const load = useLoad(() => get(`/audit-events?limit=20&offset=${offset}`), [offset]);
  return (
    <section>
      <h2>Audit trail</h2>
      <Async load={load}>
        {(data: any) => (
          <>
            <Table caption="Audit events" head={["When", "Actor", "Action", "Subject", "Detail"]}
              rows={data.events.map((e: any) => [when(e.at), `${e.actor} (${e.role})`, e.action, e.subject_id, JSON.stringify(e.detail)])} />
            <Pager offset={offset} limit={20} total={data.total} onChange={setOffset} />
          </>
        )}
      </Async>
    </section>
  );
}

export function Settings() {
  const load = useLoad(() => get("/settings"), []);
  const owner = useOwner();
  return (
    <>
      <h1>Settings and integrations</h1>
      <Async load={load}>
        {(data: any) => {
          const i = data.integrations;
          return (
            <section>
              <h2>Status</h2>
              <dl>
                <dt>Signed in as</dt><dd>{data.actor} ({data.role})</dd>
                <dt>Langfuse export</dt><dd>{!i.langfuse.configured ? "not configured (traces stay local)" : i.langfuse.valid ? `configured for ${i.langfuse.destination}` : `refused: ${i.langfuse.problem}`}</dd>
                <dt>Model gateway</dt><dd>{i.llm.approved_endpoints} approved endpoint(s); models: {i.llm.approved_models.join(", ") || "none"}; credential aliases: {i.llm.credential_aliases.join(", ") || "none"}</dd>
                <dt>HTTP targets</dt><dd>{i.http.approved_endpoints} approved endpoint(s); credential aliases: {i.http.credential_aliases.join(", ") || "none"}</dd>
                <dt>Budget approval</dt><dd>Always required for real inference.{i.budget_approval_required_for_fixtures ? " Also required for local fixtures here." : ""}</dd>
                <dt>Price tables</dt><dd>{data.price_tables.map((t: any) => `${t.version}${t.synthetic ? " (synthetic)" : ""}`).join(", ")}</dd>
              </dl>
              <p className="muted">Secret values are never sent to the browser. Configure them in the server environment.</p>
            </section>
          );
        }}
      </Async>
      <Approvals />
      <Rubrics />
      {owner && <JudgeConfigs />}
      {owner && <Audit />}
    </>
  );
}
