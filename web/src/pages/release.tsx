import { useState } from "react";
import { get, post, request } from "../api";
import { useContext } from "react";
import { User, useOwner } from "../main";
import { Async, Badge, Confirm, Field, Json, Pager, short, Table, useAction, useLoad, when } from "../ui";

const useFinished = () => useLoad(async () => {
  const data: any = await get("/experiments?limit=100");
  return data.experiments.filter((e: any) => ["COMPLETED", "CANCELLED", "INTERRUPTED", "FAILED"].includes(e.state));
}, []);

const RunSelect = ({ runs, value, onChange, label }: { runs: any[]; value: string; onChange: (v: string) => void; label: string }) => (
  <Field label={label}>
    <select value={value} onChange={(e) => onChange(e.target.value)} required>
      <option value="">Choose…</option>
      {runs.map((r) => <option key={r.id} value={r.id}>{r.name} · {r.target} · {short(r.id)}</option>)}
    </select>
  </Field>
);

export function Baselines() {
  const owner = useOwner();
  const me = useContext(User);
  const action = useAction();
  const load = useLoad(() => get("/baselines"), []);
  const runs = useFinished();
  const [form, setForm] = useState({ scope_key: "", experiment_id: "", purpose: "test-fixture-setup", reason: "" });
  const current = (load.data as any)?.approvals.find((a: any) => a.scope_key === form.scope_key && a.current);
  return (
    <>
      <h1>Baselines</h1>
      <section>
        <Async load={load}>
          {(data: any) => (
            <Table caption="Baseline history" head={["Scope", "Revision", "Run", "Purpose", "Approved by", "Reason", "Evidence digest", "When"]}
              empty="No baseline. A run never approves itself: choose a completed run below and approve it explicitly."
              rows={data.approvals.map((a: any) => [<>{a.scope_key} {a.current ? <Badge value="CURRENT" /> : null}</>, a.revision, <a href={`#/experiments/${a.experiment_id}`}>{short(a.experiment_id)}</a>, a.purpose, a.actor, a.reason, <code>{short(a.evidence_digest)}</code>, when(a.approved_at)])} />
          )}
        </Async>
      </section>
      {owner && (
        <section>
          <h2>Approve a baseline</h2>
          <div className="row">
            <Field label="Scope"><input value={form.scope_key} onChange={(e) => setForm({ ...form, scope_key: e.target.value })} /></Field>
            <RunSelect label="Completed run" runs={(runs.data as any[]) ?? []} value={form.experiment_id} onChange={(v) => setForm({ ...form, experiment_id: v })} />
            <Field label="Purpose">
              <select value={form.purpose} onChange={(e) => setForm({ ...form, purpose: e.target.value })}>
                <option value="test-fixture-setup">Test fixture setup</option><option value="release-baseline">Release baseline</option>
              </select>
            </Field>
          </div>
          <Field label="Rationale"><textarea value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} /></Field>
          <Confirm trigger="Approve baseline…" title="Approve this exact run as the baseline?" confirmLabel="Approve baseline"
            disabled={!form.scope_key || !form.experiment_id || form.reason.length < 3}
            onConfirm={() => void action.run(async () => {
              await post("/baselines", { ...form, actor: me.actor, confirm: "approve-baseline", expected_predecessor_id: current?.approval_id ?? null });
              load.reload(); return "Baseline approved.";
            })}>
            <dl>
              <dt>Scope</dt><dd>{form.scope_key}</dd><dt>Run</dt><dd>{form.experiment_id}</dd><dt>Actor</dt><dd>{me.actor}</dd>
              <dt>Replaces</dt><dd>{current ? `revision ${current.revision}` : "nothing (first approval)"}</dd><dt>Reason</dt><dd>{form.reason}</dd>
            </dl>
          </Confirm>
          {action.note}
        </section>
      )}
    </>
  );
}

function Picker({ onRun, button, busy }: { onRun: (body: any) => void; button: string; busy: boolean }) {
  const baselines = useLoad(() => get("/baselines"), []);
  const policies = useLoad(() => get("/gate-policies"), []);
  const runs = useFinished();
  const [form, setForm] = useState({ baseline: "", candidate: "", policy: "" });
  return (
    <form onSubmit={(e) => { e.preventDefault(); const [policy_key, version] = form.policy.split("@"); onRun({ baseline_approval_id: form.baseline, candidate_experiment_id: form.candidate, policy_key, policy_version: Number(version) }); }}>
      <div className="row">
        <Field label="Approved baseline">
          <select required value={form.baseline} onChange={(e) => setForm({ ...form, baseline: e.target.value })}>
            <option value="">Choose…</option>
            {((baselines.data as any)?.approvals ?? []).map((a: any) => <option key={a.approval_id} value={a.approval_id}>{a.scope_key} r{a.revision}{a.current ? " (current)" : ""}</option>)}
          </select>
        </Field>
        <RunSelect label="Candidate run" runs={(runs.data as any[]) ?? []} value={form.candidate} onChange={(v) => setForm({ ...form, candidate: v })} />
        <Field label="Policy">
          <select required value={form.policy} onChange={(e) => setForm({ ...form, policy: e.target.value })}>
            <option value="">Choose…</option>
            {((policies.data as any)?.policies ?? []).map((p: any) => <option key={`${p.policy_key}@${p.version}`} value={`${p.policy_key}@${p.version}`}>{p.policy_key} v{p.version} ({p.kind})</option>)}
          </select>
        </Field>
        <button className="primary" disabled={busy}>{button}</button>
      </div>
    </form>
  );
}

function Comparison({ result }: { result: any }) {
  const c = result.compatibility;
  return (
    <>
      <section>
        <h2>Compatibility <Badge value={c.compatible ? "PASS" : "FAIL"} /></h2>
        {!c.compatible && <p className="error">Not comparable: {c.failed_checks.join(", ")}. No gate can clear this pair.</p>}
        <p>Changed treatment axes: {c.changed_axes.join(", ") || "none"}</p>
        <Table caption="Compatibility checks" head={["Check", "Kind", "Expected", "Actual", "Result"]}
          rows={c.checks.map((x: any) => [x.id, x.kind, JSON.stringify(x.expected), JSON.stringify(x.actual), <Badge value={x.ok ? "PASS" : "FAIL"} />])} />
      </section>
      {result.comparison && Object.values<any>(result.comparison.metrics).map((m) => (
        <section key={m.metric}>
          <h2>{m.metric}</h2>
          {!m.comparable ? <p className="empty">Not run on both sides.</p> : (
            <>
              <p>Paired delta {m.paired_delta ?? "—"} over {m.n_valid_pairs} valid pair(s); pair coverage {m.pair_coverage ?? "—"}.</p>
              <Table caption={`Case changes for ${m.metric}`} head={["Case", "Critical", "Change", "Baseline", "Candidate", "Reason"]}
                rows={m.pairs.filter((p: any) => p.classification !== "not_applicable").map((p: any) => [p.case_id, p.critical ? "yes" : "", p.classification, p.baseline_status ?? "—", p.candidate_status ?? "—", p.candidate_reason ?? ""])} />
            </>
          )}
        </section>
      ))}
    </>
  );
}

export function Comparisons() {
  const action = useAction();
  const [result, setResult] = useState<any>(null);
  return (
    <>
      <h1>Regression comparison</h1>
      <p className="muted">Read only. Compatibility is checked before any case is compared.</p>
      <section><Picker button="Compare" busy={action.busy} onRun={(body) => { setResult(null); void action.run(async () => { setResult(await post("/comparisons", body)); }); }} />{action.note}</section>
      {result && <Comparison result={result} />}
    </>
  );
}

const POLICY = {
  schema_version: "1", policy_key: "my-gate", version: 1, kind: "fixture", description: "No critical regression",
  required_metrics: ["exact-match"], compatibility: { allowed_changed_axes: ["target"] },
  rules: [{ id: "critical", type: "no_critical_regression" }],
};

function Report({ id }: { id: string }) {
  const action = useAction();
  const load = useLoad(() => get(`/gate-reports/${id}`), [id]);
  const [replay, setReplay] = useState<any>(null);
  const openHtml = () => action.run(async () => {
    const blob = new Blob([await (await request(`/gate-reports/${id}/view`)).text()], { type: "text/html" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = `gate-${id}.html`;
    link.click();
  });
  const saveJson = (data: unknown) => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    link.download = `gate-${id}.json`;
    link.click();
  };
  return (
    <section aria-label="Gate report">
      <Async load={load}>
        {(data: any) => {
          const r = data.report ?? data;
          return (
            <>
              <h2>Report {short(id)} <Badge value={r.verdict} /></h2>
              <dl>
                <dt>Exit code</dt><dd>{r.exit_code}</dd>
                <dt>Release eligible</dt><dd>{r.release_eligible ? "yes" : `no: ${(r.release_blockers ?? []).join(", ")}`}</dd>
                <dt>Report digest</dt><dd><code>{data.report_digest ?? r.report_digest}</code></dd>
                <dt>Policy checksum</dt><dd><code>{r.policy_checksum}</code></dd>
                <dt>Reasons</dt><dd>{(r.reasons ?? []).join("; ")}</dd>
              </dl>
              <Table caption="Rules" head={["Rule", "Type", "Metric", "Status", "Reason"]}
                rows={(r.rules ?? []).map((x: any) => [x.rule_id, x.type, x.metric ?? "—", <Badge value={x.status} />, x.reason_code])} />
              <p className="actions">
                <button onClick={() => void action.run(async () => { setReplay(await post(`/gate-reports/${id}/replay`, {})); })}>Replay from stored evidence</button>
                <button onClick={() => saveJson(data)}>Export JSON</button>
                <button onClick={() => void openHtml()}>Export HTML</button>
              </p>
              {replay && <p role="status" className={replay.identical ? "success" : "error"}>Replay {replay.identical ? "identical" : "DIFFERS"}: {replay.replayed_verdict}, digest {short(replay.replayed_digest)}</p>}
              {action.note}
              <details><summary>Full report</summary><Json value={data} /></details>
            </>
          );
        }}
      </Async>
    </section>
  );
}

export function Gates({ reportId }: { reportId?: string }) {
  const owner = useOwner();
  const action = useAction();
  const [offset, setOffset] = useState(0);
  const policies = useLoad(() => get("/gate-policies"), []);
  const reports = useLoad(() => get(`/gate-reports?limit=10&offset=${offset}`), [offset, reportId]);
  const [draft, setDraft] = useState(JSON.stringify(POLICY, null, 2));
  return (
    <>
      <h1>Quality gates</h1>
      {reportId && <Report key={reportId} id={reportId} />}
      {owner && (
        <section>
          <h2>Evaluate</h2>
          <Picker button="Evaluate gate" busy={action.busy} onRun={(body) => void action.run(async () => { const r: any = await post("/gates/evaluate", body); reports.reload(); location.hash = `#/gates/${r.report_id}`; return `Verdict ${r.verdict}.`; })} />
          {action.note}
        </section>
      )}
      <section>
        <h2>Reports</h2>
        <Async load={reports}>
          {(data: any) => (
            <>
              <Table caption="Gate reports" head={["Report", "Verdict", "Release eligible", "Candidate", "Digest", "When"]} empty="No report yet."
                rows={data.reports.map((r: any) => [<a href={`#/gates/${r.id}`}>{short(r.id)}</a>, <Badge value={r.verdict} />, r.release_eligible ? "yes" : "no", <a href={`#/experiments/${r.candidate_experiment_id}`}>{short(r.candidate_experiment_id)}</a>, <code>{short(r.report_digest)}</code>, when(r.created_at)])} />
              <Pager offset={offset} limit={10} total={data.total} onChange={setOffset} />
            </>
          )}
        </Async>
      </section>
      <section>
        <h2>Policies</h2>
        <Async load={policies}>
          {(data: any) => (
            <Table caption="Policies" head={["Policy", "Version", "Kind", "Checksum", "Definition"]} empty="No published policy. A gate needs one."
              rows={data.policies.map((p: any) => [p.policy_key, p.version, p.kind, <code>{short(p.checksum)}</code>, <details><summary>Show</summary><Json value={p.body} /></details>])} />
          )}
        </Async>
        {owner && (
          <>
            <h3>Publish a version</h3>
            <Field label="Policy JSON" hint="A published version is immutable. Change the version number for a new one.">
              <textarea value={draft} onChange={(e) => setDraft(e.target.value)} />
            </Field>
            <button className="primary" disabled={action.busy}
              onClick={() => void action.run(async () => { await post("/gate-policies", JSON.parse(draft)); policies.reload(); return "Policy published."; })}>Publish policy</button>
          </>
        )}
      </section>
    </>
  );
}
