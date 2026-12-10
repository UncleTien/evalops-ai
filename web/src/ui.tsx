import { cloneElement, ReactElement, ReactNode, useCallback, useEffect, useId, useRef, useState } from "react";
import { ApiError } from "./api";

const MESSAGES: Record<string, string> = {
  owner_required: "Only the owner may do this.",
  network_unreachable: "The server cannot be reached.",
  budget_approval_required: "This run needs an owner budget approval first.",
  budget_approval_stale_estimate: "The estimate changed since approval. Approve the new estimate.",
  budget_approval_scope_mismatch: "The approval covers a different configuration.",
  review_conflict: "Someone else reviewed this case. Reload, read their review and confirm again.",
  predecessor_conflict: "The baseline changed meanwhile. Reload before approving.",
  incompatible_comparison: "These runs are not comparable.",
  judge_config_not_frozen: "Freeze this judge configuration before running it.",
  judge_config_superseded: "A newer version of this configuration is frozen. Use that one.",
  judge_config_drift: "The code that runs the judge changed since this version. Create and freeze a new version.",
  judge_config_checksum_mismatch: "The configuration changed since you read it. Reload and check it again.",
  held_out_requires_frozen_judge_config: "Held-out labels open only for a run of a frozen judge configuration.",
  held_out_labels_seen_before_freeze: "Labels for these held-out cases were shown before this configuration was frozen.",
  split_differs_from_frozen_config: "The frozen configuration decides the split.",
  held_out_owner_only: "Only the owner reads held-out labels.",
};

export const explain = (error: unknown) =>
  error instanceof ApiError
    ? `${MESSAGES[error.code] ?? error.code} (${error.status || "offline"})` +
      (error.issues.length ? `: ${error.issues.map((i) => `${i.code}${i.field ? ` ${i.field}` : ""}${i.row ? ` row ${i.row}` : ""}`).join(", ")}` : "")
    : String(error);

/** Loading, error and stale are distinct. After a failed refresh the last data stays visible and is marked stale. */
export function useLoad<T>(loader: () => Promise<T>, deps: unknown[], pollMs?: (data: T) => number | null) {
  const [state, setState] = useState<{ data?: T; error?: unknown; loading: boolean }>({ loading: true });
  const current = useRef(0);
  const reload = useCallback(async () => {
    const ticket = ++current.current;
    try {
      const data = await loader();
      if (ticket === current.current) setState({ data, loading: false });
    } catch (error) {
      if (ticket === current.current) setState((old) => ({ data: old.data, error, loading: false }));
    }
  }, deps); // eslint-disable-line
  useEffect(() => {
    setState({ loading: true });
    void reload();
    return () => {
      current.current++;
    };
  }, [reload]);
  useEffect(() => {
    if (!pollMs || !state.data) return;
    const wait = pollMs(state.data);
    if (!wait) return;
    const timer = setTimeout(() => void reload(), wait);
    return () => clearTimeout(timer);
  }, [state, reload]); // eslint-disable-line
  return { ...state, reload };
}

export function Async<T>({ load, children }: { load: { data?: T; error?: unknown; loading: boolean; reload: () => void }; children: (data: T) => ReactNode }) {
  if (load.loading && !load.data) return <p className="muted" role="status">Loading…</p>;
  if (!load.data)
    return (
      <div className="error" role="alert">
        {explain(load.error)}{" "}
        {load.error instanceof ApiError && load.error.status === 404 ? null : <button onClick={load.reload}>Retry</button>}
      </div>
    );
  return (
    <>
      {load.error ? (
        <div className="stale" role="status">
          Showing earlier data. Refresh failed: {explain(load.error)} <button onClick={load.reload}>Retry</button>
        </div>
      ) : null}
      {children(load.data)}
    </>
  );
}

/** Runs one action at a time, keeps the form on failure and announces the outcome. */
export function useAction() {
  const [state, setState] = useState<{ busy: boolean; error?: string; done?: string }>({ busy: false });
  const run = async (work: () => Promise<string | void>) => {
    if (state.busy) return;
    setState({ busy: true });
    try {
      const done = await work();
      setState({ busy: false, done: done ?? undefined });
    } catch (error) {
      setState({ busy: false, error: explain(error) });
    }
  };
  const note = (
    <div aria-live="polite">
      {state.busy && <p className="muted">Working…</p>}
      {state.error && <p className="error" role="alert">{state.error}</p>}
      {state.done && <p className="success" role="status">{state.done}</p>}
    </div>
  );
  return { run, busy: state.busy, note };
}

const TONE: Record<string, string> = {
  FROZEN: "good", DRAFT: "info", SUPERSEDED: "warn",
  PASS: "good", COMPLETED: "good", COMPLETE: "good", SETTLED: "good", CONFIRMED: "good", SCORED: "good", usable: "good", in_use: "info",
  FAIL: "bad", FAILED: "bad", TARGET_ERROR: "bad", EVALUATOR_ERROR: "bad", ERROR: "bad", INTERRUPTED: "bad",
  INCONCLUSIVE: "warn", PARTIAL: "warn", PAUSED: "warn", CANCELLED: "warn", AMBIGUOUS: "warn", MISSING: "warn",
  BUDGET_BLOCKED: "warn", TIMEOUT: "warn", REFUSED: "warn", INVALID_OUTPUT: "warn", RUNNING: "info", QUEUED: "info",
};

export const Badge = ({ value }: { value: string | null | undefined }) => (
  <span className={`badge ${TONE[value ?? ""] ?? ""}`}>{value ?? "—"}</span>
);

export const EVIDENCE: Record<string, string> = {
  "mock-simulated": "Mock experiment (not model quality)",
  "http-fixture-synthetic": "HTTP fixture (synthetic)",
  "http-evaluation-only": "External application (cost unknown)",
  "llm-fixture-synthetic": "Model gateway fixture (synthetic)",
  "llm-real-inference": "Real model inference",
};

export const Evidence = ({ value }: { value: string }) => (
  <span className={`evidence ${value === "llm-real-inference" ? "real" : ""}`}>{EVIDENCE[value] ?? value}</span>
);

export const usd = (micro: number | null | undefined) => (micro === null || micro === undefined ? "unknown" : `$${(micro / 1_000_000).toFixed(6)}`);
export const when = (value?: string | null) => (value ? new Date(value).toLocaleString() : "—");
export const short = (value?: string | null) => (value ? value.slice(0, 12) : "—");
export const num = (value: number | null | undefined, digits = 3) => (value === null || value === undefined ? "—" : value.toFixed(digits));

export function Table({ caption, head, rows, empty }: { caption: string; head: string[]; rows: ReactNode[][]; empty?: ReactNode }) {
  if (!rows.length) return <div className="empty">{empty ?? "Nothing here yet."}</div>;
  return (
    <div className="scroll">
      <table>
        <caption className="sr">{caption}</caption>
        <thead>
          <tr>{head.map((h) => <th key={h} scope="col">{h}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>{row.map((cell, j) => <td key={j}>{cell}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Pager({ offset, limit, total, onChange }: { offset: number; limit: number; total: number; onChange: (o: number) => void }) {
  if (total <= limit) return <p className="muted">{total} total</p>;
  return (
    <p className="pager">
      <button disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - limit))}>Previous</button>
      <span>{offset + 1}–{Math.min(offset + limit, total)} of {total}</span>
      <button disabled={offset + limit >= total} onClick={() => onChange(offset + limit)}>Next</button>
    </p>
  );
}

/** The control's accessible name is exactly the label. A hint is its description, not part of the name. */
export function Field({ label, children, hint }: { label: string; children: ReactElement<{ id?: string; "aria-describedby"?: string }>; hint?: string }) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {cloneElement(children, { id, "aria-describedby": hint ? `${id}-hint` : undefined })}
      {hint && <small id={`${id}-hint`}>{hint}</small>}
    </div>
  );
}

/** A protected action states exactly what will happen. The native dialog traps and returns focus. */
export function Confirm({ trigger, title, children, onConfirm, confirmLabel = "Confirm", disabled }: {
  trigger: string; title: string; children: ReactNode; onConfirm: () => void; confirmLabel?: string; disabled?: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  return (
    <>
      <button type="button" disabled={disabled} onClick={() => dialog.current?.showModal()}>{trigger}</button>
      <dialog ref={dialog} aria-label={title}>
        <h3>{title}</h3>
        {children}
        <p className="actions">
          <button type="button" onClick={() => dialog.current?.close()}>Back</button>
          <button type="button" className="primary" onClick={() => { dialog.current?.close(); onConfirm(); }}>{confirmLabel}</button>
        </p>
      </dialog>
    </>
  );
}

export const Json = ({ value }: { value: unknown }) => <pre className="json">{JSON.stringify(value, null, 2)}</pre>;
