import { FormEvent, useState } from "react";
import { get, post } from "../api";
import { useOwner } from "../main";
import { Async, Badge, Confirm, Field, Json, Pager, short, Table, useAction, useLoad, when } from "../ui";

function Versions({ datasetKey, onOpen }: { datasetKey: string; onOpen: (id: string) => void }) {
  const load = useLoad(() => get(`/datasets/${encodeURIComponent(datasetKey)}`), [datasetKey]);
  return (
    <Async load={load}>
      {(data: any) => (
        <Table caption={`Versions of ${datasetKey}`} head={["Version", "State", "Checksum", "Created", ""]}
          rows={data.versions.map((v: any) => [v.version, <Badge value={v.state} />, <code title={v.checksum}>{short(v.checksum)}</code>, when(v.created_at), <button onClick={() => onOpen(v.id)}>Inspect</button>])} />
      )}
    </Async>
  );
}

function Version({ id, onChanged }: { id: string; onChanged: () => void }) {
  const owner = useOwner();
  const action = useAction();
  const load = useLoad(() => get(`/dataset-versions/${id}`), [id]);
  const [offset, setOffset] = useState(0);
  return (
    <section aria-label="Dataset version">
      <Async load={load}>
        {(v: any) => (
          <>
            <h2>{v.dataset_key} version {v.version} <Badge value={v.state} /></h2>
            <dl>
              <dt>Checksum</dt><dd><code>{v.checksum}</code></dd>
              <dt>Integrity</dt><dd>{v.erased?.length ? `content erased for ${v.erased.join(", ")}: not usable for new work` : v.integrity_verified ? "verified" : "MISMATCH"}</dd>
              <dt>Cases</dt><dd>{v.manifest.cases.length}</dd>
            </dl>
            {v.state === "DRAFT" && owner && (
              <p className="actions">
                <Confirm trigger="Freeze version" title="Freeze this exact content?" confirmLabel="Freeze"
                  onConfirm={() => action.run(async () => { await post(`/dataset-versions/${v.id}/freeze`, { expected_checksum: v.checksum }); load.reload(); onChanged(); return "Frozen. The content can no longer change."; })}>
                  <p>{v.dataset_key} version {v.version}</p><p><code>{v.checksum}</code></p>
                </Confirm>
              </p>
            )}
            {action.note}
            <Table caption="Cases" head={["Case", "Type", "Input", "Expected", "Critical"]}
              rows={v.manifest.cases.slice(offset, offset + 10).map((c: any) => [c.id, c.task_type, c.input, <code>{JSON.stringify(c.expected.answers ?? c.expected.value)}</code>, c.critical ? "yes" : ""])} />
            <Pager offset={offset} limit={10} total={v.manifest.cases.length} onChange={setOffset} />
          </>
        )}
      </Async>
    </section>
  );
}

function Import({ onDone }: { onDone: (versionId: string) => void }) {
  const action = useAction();
  const [form, setForm] = useState({ dataset_key: "", title: "", format: "json", content: "" });
  const [preview, setPreview] = useState<any>(null);
  const change = (patch: Partial<typeof form>) => { setForm({ ...form, ...patch }); setPreview(null); };
  const send = (mode: "preview" | "commit") =>
    action.run(async () => {
      const result: any = await post("/datasets/imports", { ...form, mode });
      setPreview(result);
      if (mode === "commit") { onDone(result.version.id); return `Draft version ${result.version.version} created.`; }
      return "Preview only. Nothing was stored.";
    });
  return (
    <section>
      <h2>Import</h2>
      <form onSubmit={(e: FormEvent) => { e.preventDefault(); void send("preview"); }}>
        <div className="row">
          <Field label="Dataset key"><input required value={form.dataset_key} onChange={(e) => change({ dataset_key: e.target.value })} /></Field>
          <Field label="Title"><input required value={form.title} onChange={(e) => change({ title: e.target.value })} /></Field>
          <Field label="Format">
            <select value={form.format} onChange={(e) => change({ format: e.target.value })}><option>json</option><option>jsonl</option><option>csv</option></select>
          </Field>
          <Field label="File">
            <input type="file" accept=".json,.jsonl,.csv" onChange={(e) => { const file = e.target.files?.[0]; if (file) void file.text().then((content) => change({ content })); }} />
          </Field>
        </div>
        <Field label="Content"><textarea required value={form.content} onChange={(e) => change({ content: e.target.value })} /></Field>
        <p className="actions">
          <button disabled={action.busy}>Preview</button>
          <button type="button" className="primary" disabled={action.busy || !preview?.valid} onClick={() => void send("commit")}>Create draft</button>
        </p>
      </form>
      {action.note}
      {preview && (
        <dl>
          <dt>Cases</dt><dd>{preview.case_count}</dd>
          <dt>Checksum</dt><dd><code>{preview.checksum}</code></dd>
          <dt>Warnings</dt><dd>{preview.warnings.length ? <Json value={preview.warnings} /> : "none"}</dd>
        </dl>
      )}
    </section>
  );
}

export function Datasets() {
  const owner = useOwner();
  const load = useLoad(() => get("/datasets?limit=100"), []);
  const [selected, setSelected] = useState<string>("");
  const [version, setVersion] = useState<string>("");
  const [stamp, setStamp] = useState(0);
  return (
    <>
      <h1>Datasets</h1>
      <section>
        <Async load={load}>
          {(data: any) => (
            <Table caption="Datasets" head={["Dataset", "Latest version", "Created", ""]} empty="No dataset yet. Import one below."
              rows={data.datasets.map((d: any) => [d.dataset_key, d.latest_version, when(d.created_at), <button onClick={() => { setSelected(d.dataset_key); setVersion(""); }}>Versions</button>])} />
          )}
        </Async>
        {selected && <Versions key={`${selected}-${stamp}`} datasetKey={selected} onOpen={setVersion} />}
      </section>
      {version && <Version key={version} id={version} onChanged={() => setStamp(stamp + 1)} />}
      {owner && <Import onDone={(id) => { setVersion(id); load.reload(); setStamp(stamp + 1); }} />}
    </>
  );
}

const TEMPLATES: Record<string, unknown> = {
  mock: { adapter: "scripted-mock", adapter_version: "1", scenario: { default: [{ kind: "correct" }] } },
  http: { adapter: "external-http", adapter_version: "1", target_id: "my-app", revision: "1", endpoint: "https://app.example.test/evaluate", request_field: "input", output_field: "output" },
  llm: { adapter: "llm-gateway", adapter_version: "1", provider: "openrouter", model: "vendor/model", credential_alias: "OPENROUTER", temperature: 0, pricing: { version: "snapshot-1", source: "https://openrouter.ai/api/v1/models", verified_on: "2026-01-01", input_usd_per_million_tokens: "1", output_usd_per_million_tokens: "1" } },
};

export function Targets() {
  const owner = useOwner();
  const action = useAction();
  const load = useLoad(() => get("/targets"), []);
  const [key, setKey] = useState("");
  const [mode, setMode] = useState("mock");
  const [profile, setProfile] = useState(JSON.stringify(TEMPLATES.mock, null, 2));
  const parsed = () => JSON.parse(profile);
  const check = (m: string, p: any) =>
    action.run(async () => {
      if (m === "http") await post(`/targets/${encodeURIComponent(p.target_id)}/validate`, p);
      else await post("/llm-targets/validate", p);
      return "Allowed by the server's destination, model and credential policy. No request was sent to the target.";
    });
  return (
    <>
      <h1>Targets</h1>
      <section>
        <Async load={load}>
          {(data: any) => (
            <Table caption="Saved targets" head={["Target", "Version", "Mode", "Checksum", "Profile", ""]} empty="No saved target. Experiments can also use the built-in mock presets."
              rows={data.targets.map((t: any) => [t.target_key, t.version, t.mode, <code>{short(t.checksum)}</code>, <details><summary>Show</summary><Json value={t.profile} /></details>,
                owner && t.mode !== "mock" ? <button onClick={() => void check(t.mode, t.profile)}>Validate</button> : null])} />
          )}
        </Async>
        {action.note}
      </section>
      {owner && (
        <section>
          <h2>New target version</h2>
          <form onSubmit={(e) => { e.preventDefault(); void action.run(async () => { const made: any = await post("/targets", { target_key: key, mode, profile: parsed() }); load.reload(); return `Saved ${made.target_key} version ${made.version}.`; }); }}>
            <div className="row">
              <Field label="Target key"><input required value={key} onChange={(e) => setKey(e.target.value)} /></Field>
              <Field label="Mode">
                <select value={mode} onChange={(e) => { setMode(e.target.value); setProfile(JSON.stringify(TEMPLATES[e.target.value], null, 2)); }}>
                  <option value="mock">Mock</option><option value="http">HTTP application</option><option value="llm">Model gateway</option>
                </select>
              </Field>
            </div>
            <Field label="Profile (JSON)" hint="Secret references only. Credential values stay in the server environment. Validating a real endpoint resolves its DNS name.">
              <textarea value={profile} onChange={(e) => setProfile(e.target.value)} />
            </Field>
            <button className="primary" disabled={action.busy}>Save version</button>
          </form>
        </section>
      )}
    </>
  );
}

export function Prompts() {
  const owner = useOwner();
  const action = useAction();
  const load = useLoad(() => get("/prompts"), []);
  const [form, setForm] = useState({ prompt_id: "", version: "1", system: "", template: "{input}" });
  const [sample, setSample] = useState("What is the capital of France?");
  const [preview, setPreview] = useState<any>(null);
  return (
    <>
      <h1>Prompts</h1>
      <section>
        <Async load={load}>
          {(data: any) => (
            <Table caption="Prompt versions" head={["Prompt", "Version", "Template", "System", "Checksum", ""]} empty="No saved prompt version."
              rows={data.prompts.map((p: any) => [p.prompt_id, p.version, <code>{p.template}</code>, p.system ?? "—", <code>{short(p.checksum)}</code>,
                <button onClick={() => void action.run(async () => { setPreview(await post(`/prompt-versions/${p.id}/preview`, { input: sample })); })}>Preview</button>])} />
          )}
        </Async>
        <Field label="Sample input for preview"><input value={sample} onChange={(e) => setSample(e.target.value)} /></Field>
        {preview && <Json value={preview} />}
      </section>
      {owner && (
        <section>
          <h2>New immutable version</h2>
          <form onSubmit={(e) => { e.preventDefault(); void action.run(async () => { await post("/prompts", { ...form, system: form.system || null }); load.reload(); return "Version saved."; }); }}>
            <div className="row">
              <Field label="Prompt id"><input required value={form.prompt_id} onChange={(e) => setForm({ ...form, prompt_id: e.target.value })} /></Field>
              <Field label="Version"><input required value={form.version} onChange={(e) => setForm({ ...form, version: e.target.value })} /></Field>
            </div>
            <Field label="System message" hint="Used by model targets only."><input value={form.system} onChange={(e) => setForm({ ...form, system: e.target.value })} /></Field>
            <Field label="Template" hint="Variables: {input} and {context}."><textarea value={form.template} onChange={(e) => setForm({ ...form, template: e.target.value })} /></Field>
            <button className="primary" disabled={action.busy}>Save version</button>
          </form>
        </section>
      )}
      {action.note}
    </>
  );
}
