// Analysis journeys (T07 to T11) in a real browser. Setup uses the API, every judgement is made through the interface.
// Targets are the scripted mock and the synthetic RAG reference application: no evidence about any real system.
import { APIRequestContext, expect, Page, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const OWNER = "e2e-owner-token-local-only-0000000000";
const REVIEWER = "e2e-reviewer-token-local-only-00000000";
const SECOND_REVIEWER = "e2e-second-reviewer-token-local-only-0";
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const RAG = path.join(ROOT, "examples", "rag_reference");
const STAGE_LOG = path.join(ROOT, "web", "test-results", "rag-stages.jsonl");
const auth = { Authorization: `Bearer ${OWNER}` };

test.describe.configure({ mode: "serial" });
const ids: Record<string, string> = {};
const problems: string[] = [];

async function api(request: APIRequestContext, url: string, data: unknown, headers: Record<string, string> = {}) {
  const response = await request.post(url, { headers: { ...auth, ...headers }, data: data as object });
  expect(response.ok(), `${url}: ${await response.text()}`).toBeTruthy();
  return response.json();
}

async function frozenDataset(request: APIRequestContext, key: string, content: string) {
  const imported = await api(request, "/v1/datasets/imports", { dataset_key: key, title: key, format: "json", content, mode: "commit" });
  await api(request, `/v1/dataset-versions/${imported.version.id}/freeze`, { expected_checksum: imported.version.checksum });
  return imported.version.id as string;
}

async function finished(request: APIRequestContext, body: unknown) {
  const created = await api(request, "/v1/experiments", body, { "Idempotency-Key": `e2e-${Math.random().toString(36).slice(2)}` });
  await expect.poll(async () => (await (await request.get(`/v1/experiments/${created.id}`, { headers: auth })).json()).job.state, { timeout: 30_000 }).toBe("COMPLETED");
  return created.id as string;
}

async function signIn(page: Page, token = OWNER) {
  page.on("console", (m) => { if (m.type() === "error" && /Content Security Policy|Uncaught/.test(m.text())) problems.push(m.text()); });
  page.on("pageerror", (e) => problems.push(String(e)));
  await page.goto("/");
  await page.getByLabel("Access token").fill(token);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
}

async function open(page: Page, hash: string, heading: string) {
  await page.goto(`/#/${hash}`);
  await expect(page.getByRole("heading", { level: 1, name: heading, exact: true })).toBeVisible();
}

const chooseRun = (page: Page, label: string, id: string) => page.getByLabel(label, { exact: true }).selectOption({ value: id });

test("setup: two repeated mock runs and one application run with stage records", async ({ request }) => {
  const cases = readFileSync(path.join(ROOT, "tests", "fixtures", "t02_cases.json"), "utf8");
  const dataset = await frozenDataset(request, "analysis-set", cases);
  const run = (name: string, scripts: object) => finished(request, {
    name, dataset_version_id: dataset, metrics: ["exact-match"],
    target: { adapter: "scripted-mock", adapter_version: "1", scenario: { default: [{ kind: "correct" }], cases: scripts } },
    execution: { repeats: 3 }, budget: { cap_micro_usd: 1_000_000 },
  });
  const wrong = [{ kind: "incorrect" }];
  const right = [{ kind: "correct" }];
  ids.base = await run("analysis baseline", {});
  ids.cand = await run("analysis candidate", { "qa-a": [wrong, wrong, wrong], "qa-b": [wrong, right, right] });
  const rag = await frozenDataset(request, "analysis-rag", readFileSync(path.join(RAG, "cases.json"), "utf8"));
  const application = {
    name: "analysis rag", dataset_version_id: rag, metrics: ["exact-match"],
    target: { adapter: "external-http", adapter_version: "1", target_id: "rag-reference", revision: "1", endpoint: "http://127.0.0.1:8767/answer", idempotency_header: true, budget_mode: "fixture-accounted" },
    budget: { cap_micro_usd: 1_000_000 },
  };
  // This server requires an owner budget approval for every external target.
  const approval = await api(request, "/v1/budget-approvals", { request: application, reason: "loopback reference application", confirm: "approve-budget" });
  ids.rag = await finished(request, { ...application, budget: { ...application.budget, approval_id: approval.id } });
});

test("stability and paired reports are readable, replayable and exportable", async ({ page }) => {
  await signIn(page);
  await open(page, "analysis", "Analysis");
  await chooseRun(page, "Run", ids.cand);
  await page.getByRole("button", { name: "Create report" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Stability over repeats" })).toBeVisible();
  await expect(page.getByRole("row", { name: /qa-b/ })).toContainText("quality flaky");
  await expect(page.getByRole("row", { name: /qa-b/ })).toContainText("3 of 3");
  await expect(page.getByText("cases with at least two scored repeats")).toBeVisible();
  await expect(page.getByText("Mock evidence")).toBeVisible();
  await page.getByRole("button", { name: "Replay" }).click();
  await expect(page.getByRole("status")).toContainText("identical");
  const downloading = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export JSON" }).click();
  expect((await downloading).suggestedFilename()).toContain("evalops-stability");

  await open(page, "analysis", "Analysis");
  await page.getByLabel("Analysis", { exact: true }).selectOption("paired");
  await chooseRun(page, "Baseline run", ids.base);
  await chooseRun(page, "Candidate run", ids.cand);
  await page.getByRole("button", { name: "Create report" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Paired comparison" })).toBeVisible();
  await expect(page.getByText("Pass to fail")).toBeVisible();
  // The interval belongs to the mean score difference and the page says so, next to the sample it came from.
  await expect(page.getByText("Bootstrap 95% interval of the mean score difference")).toBeVisible();
  await expect(page.getByText("Complete pairs")).toBeVisible();
  await expect(page.getByText(/coverage 1\.000/)).toBeVisible();
  await expect(page.getByText("Wilson 95%").first()).toBeVisible();
});

test("trade-offs show the frontier and why a run is excluded", async ({ page }) => {
  await signIn(page);
  await open(page, "analysis", "Analysis");
  await page.getByLabel("Analysis", { exact: true }).selectOption("pareto");
  for (const name of ["analysis baseline", "analysis candidate", "analysis rag"]) await page.getByRole("checkbox", { name: new RegExp(name) }).check();
  await page.getByRole("button", { name: "Create report" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Trade-offs (Pareto)" })).toBeVisible();
  await expect(page.getByRole("table", { name: "Excluded runs" })).toContainText("incompatible cohort");
  await expect(page.getByRole("table", { name: "Compared runs" })).toContainText("analysis baseline");
  await expect(page.getByText("It does not make a run the best choice")).toBeVisible();
  await expect(page.getByRole("table", { name: "Compared runs" })).toContainText(/dominated by analysis baseline: better on/);
});

test("stage records from the reference application give attributions and abstentions", async ({ page }) => {
  await signIn(page);
  await open(page, "analysis", "Analysis");
  await page.getByLabel("Analysis", { exact: true }).selectOption("diagnosis");
  await chooseRun(page, "Run", ids.rag);
  await page.getByLabel("Stage records (JSON lines)").fill(readFileSync(STAGE_LOG, "utf8"));
  await page.getByRole("button", { name: "Add stage records" }).click();
  await expect(page.getByRole("status")).toContainText("records stored");
  await page.getByLabel("Known fault labels (JSON)").fill(readFileSync(path.join(RAG, "labels.json"), "utf8"));
  await page.getByRole("button", { name: "Create report" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Stage diagnosis" })).toBeVisible();
  await expect(page.getByRole("row", { name: /rag-02/ })).toContainText("retrieval");
  await expect(page.getByRole("row", { name: /rag-07/ })).toContainText("partial trace");
  await expect(page.getByText("5 of 5")).toBeVisible();
  await expect(page.getByText("not a measure of diagnostic accuracy")).toBeVisible();
});

test("a reviewer labels blind and only then sees the judge", async ({ page, request }) => {
  const rubric = await api(request, "/v1/rubrics", { rubric_key: "e2e-calib", criteria: "States the fact.", scale_min: 1, scale_max: 5, pass_score: 4 });
  await signIn(page);
  await open(page, "settings", "Settings and integrations");
  await page.getByLabel("Configuration key").fill("e2e-judge");
  await page.getByLabel("Judge rubric").selectOption({ label: `e2e-calib v${rubric.version}` });
  await page.getByRole("button", { name: "Save draft" }).click();
  const configs = page.getByRole("table", { name: "Judge configurations" });
  await expect(configs.getByRole("row", { name: /e2e-judge v1/ })).toContainText("DRAFT");
  // A draft is not offered for evaluation.
  await page.goto(`/#/experiments/${ids.rag}/judge`);
  await expect(page.getByLabel("Frozen configuration").locator("option")).toHaveCount(1);
  await open(page, "settings", "Settings and integrations");
  await page.getByRole("button", { name: "Freeze e2e-judge v1" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Freeze", exact: true }).click();
  await expect(configs.getByRole("row", { name: /e2e-judge v1/ })).toContainText("FROZEN");
  await page.goto(`/#/experiments/${ids.rag}/judge`);
  await page.getByLabel("Frozen configuration").selectOption({ label: "e2e-judge v1" });
  await page.getByRole("button", { name: "Run judge" }).click();
  await expect(page.getByText(/Frozen configuration [0-9a-f]{12}/)).toBeVisible();
  const judgeRuns = async () => (await (await request.get(`/v1/experiments/${ids.rag}/judge-runs`, { headers: auth })).json()).runs;
  await expect.poll(async () => (await judgeRuns())[0].state, { timeout: 30_000 }).toBe("COMPLETED");
  const run = (await judgeRuns())[0];

  await open(page, "calibration", "Calibration");
  await page.getByLabel("Study name").fill("e2e blind study");
  await chooseRun(page, "Run", ids.rag);
  await chooseRun(page, "Judge run", run.id);
  await page.getByRole("button", { name: "Create study" }).click();
  await expect(page.getByRole("link", { name: "e2e blind study" })).toBeVisible();

  await page.getByRole("button", { name: "Sign out" }).click();
  await signIn(page, REVIEWER);
  await page.goto(`/#/experiments/${ids.rag}/judge`);
  await expect(page.getByText("hidden until you finish")).toBeVisible();
  await open(page, "calibration", "Calibration");
  await expect(page.getByRole("button", { name: "Create study" })).toHaveCount(0);
  await page.getByRole("link", { name: "e2e blind study" }).click();
  for (let done = 0; done < 10; done++) {
    await expect(page.getByText(`${done} of 10 labelled by you.`)).toBeVisible();
    await page.getByLabel("Score").fill("4");
    await page.getByRole("button", { name: "Save label" }).click();
  }
  await expect(page.getByText("Nothing left for you to label")).toBeVisible();
  await page.goto(`/#/experiments/${ids.rag}/judge`);
  await expect(page.getByRole("table", { name: "Judge results" })).toBeVisible();

  await page.getByRole("button", { name: "Sign out" }).click();
  await signIn(page);
  await open(page, "calibration", "Calibration");
  await page.getByRole("link", { name: "e2e blind study" }).click();
  await page.getByLabel("Split").selectOption("all");
  await page.getByRole("button", { name: "Create agreement report" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Judge agreement" })).toBeVisible();
  await expect(page.getByRole("table", { name: "Judge and reviewer agreement" })).toContainText("alex");
  await expect(page.getByText("Judge configuration e2e-judge v1")).toBeVisible();
});

test("feedback is submitted by the owner, decided by the reviewer and proposed as a draft", async ({ page }) => {
  await signIn(page);
  await open(page, "feedback", "Feedback");
  await expect(page.getByText("nothing can be collected")).toBeVisible();
  await page.getByLabel("Policy name").fill("e2e-policy");
  await page.getByLabel("Purpose").fill("Review consented answers in tests.");
  await page.getByLabel("Sample percent").fill("100");
  await page.getByRole("button", { name: "Save policy" }).click();
  await page.getByLabel("Policy", { exact: true }).selectOption({ label: "e2e-policy v1" });
  await page.getByLabel("Source reference").fill("ticket-1");
  await page.getByLabel("Consent reference").fill("consent-1");
  await page.getByLabel("User input").fill("Write to sam@example.org about the room");
  await page.getByLabel("Application output").fill("Room four");
  await page.getByRole("button", { name: "Submit" }).click();
  await expect(page.getByRole("alert")).toContainText("consent_and_rights_required");
  await page.getByRole("checkbox", { name: /I confirm/ }).check();
  await page.getByRole("button", { name: "Submit" }).click();
  await expect(page.getByRole("status").filter({ hasText: "quarantine" })).toContainText("1 redactions");
  await expect(page.getByRole("table", { name: "Feedback items" })).toContainText("[email]");

  await page.getByRole("button", { name: "Sign out" }).click();
  await signIn(page, REVIEWER);
  await open(page, "feedback", "Feedback");
  await expect(page.getByRole("button", { name: "Save policy" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Approve" })).toBeDisabled();
  await page.getByLabel(/Correct answer for/).fill("Room 4");
  await page.getByLabel(/Reason for/).fill("checked against the plan");
  await page.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByRole("table", { name: "Feedback items" })).toContainText("APPROVED");

  await page.getByRole("button", { name: "Sign out" }).click();
  await signIn(page);
  await open(page, "feedback", "Feedback");
  await page.getByRole("table", { name: "Feedback items" }).getByRole("checkbox").check();
  await page.getByLabel("Draft dataset key").fill("e2e-feedback-draft");
  await page.getByLabel("Draft title").fill("Reviewed feedback");
  await page.getByRole("button", { name: "Create draft…" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Create draft" }).click();
  await expect(page.getByRole("status").filter({ hasText: "not frozen" })).toBeVisible();
  await expect(page.getByRole("table", { name: "Feedback items" })).toContainText("PROMOTED");
});

test("an erasure request removes the content and retires the dataset version that held it", async ({ page, request }) => {
  await signIn(page);
  await open(page, "feedback", "Feedback");
  const table = page.getByRole("table", { name: "Feedback items" });
  await table.getByRole("button", { name: "Erase…" }).click();
  await expect(table.getByText("Reaches 1 dataset version(s)")).toBeVisible();
  await page.getByLabel(/Erasure reason for/).fill("the person asked for deletion");
  await page.getByRole("button", { name: "Erase content…" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Erase", exact: true }).click();
  await expect(table).toContainText("EXPIRED");
  await expect(table).toContainText("removed");
  await expect(table).not.toContainText("Room four");

  const datasets = await (await request.get("/v1/datasets", { headers: auth })).json();
  expect(JSON.stringify(datasets)).not.toContain("Room 4");
});

test("people compare two runs blind, a third person settles the dispute and the judge is run in both orders", async ({ page, request }) => {
  await api(request, "/v1/rubrics", { rubric_key: "e2e-pair", criteria: "Answers the question.", scale_min: 1, scale_max: 5, pass_score: 4 });
  await signIn(page);
  await open(page, "pairs", "Pairwise review");
  await page.getByLabel("Study name").fill("e2e pair study");
  await chooseRun(page, "Run A", ids.base);
  await chooseRun(page, "Run B", ids.cand);
  await page.getByRole("checkbox", { name: /e2e-pair v1/ }).check();
  await page.getByLabel("Minimum doubly labelled cases").fill("30");
  await page.getByRole("button", { name: "Create study" }).click();
  const link = page.getByRole("link", { name: "e2e pair study" });
  await expect(link).toBeVisible();
  const href = (await link.getAttribute("href"))!;

  const label = async (done: number, total: number, preference: string) => {
    await expect(page.getByText(`${done} of ${total} labelled by you.`)).toBeVisible();
    await page.getByLabel("Preference").first().selectOption(preference);
    if (preference === "cannot_judge") await page.getByLabel("Comment").fill("outside my knowledge");
    else for (const side of ["left", "right"]) await page.getByLabel(`e2e-pair: ${side} score`).fill("4");
    await page.getByRole("button", { name: "Save label" }).click();
  };
  const items = (await (await request.get("/v1/pair-studies", { headers: auth })).json()).studies[0].items as number;

  await page.getByRole("button", { name: "Sign out" }).click();
  await signIn(page, REVIEWER);
  await page.goto(`/${href}`);
  await expect(page.getByText("Run A is")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Create pairwise report" })).toHaveCount(0);
  for (let done = 0; done < items; done++) await label(done, items, done === 1 ? "cannot_judge" : "tie");
  await expect(page.getByText("Nothing left for you to label")).toBeVisible();

  // The second reviewer disagrees on every case: "left" against the first reviewer's tie.
  await page.getByRole("button", { name: "Sign out" }).click();
  await signIn(page, SECOND_REVIEWER);
  await page.goto(`/${href}`);
  await label(0, items, "left");
  await expect(page.getByText(`1 of ${items} labelled by you.`)).toBeVisible();

  await page.getByRole("button", { name: "Sign out" }).click();
  await signIn(page);
  await page.goto(`/${href}`);
  const adjudication = page.getByRole("region", { name: "Adjudication" });
  await expect(adjudication.getByRole("button", { name: "Record decision" })).toBeVisible();
  await adjudication.getByLabel("Preference").selectOption("tie");
  await adjudication.getByLabel("Reason").fill("both answers are equivalent");
  await adjudication.getByRole("button", { name: "Record decision" }).click();
  await expect(adjudication.getByText("0 case(s) waiting for you.")).toBeVisible();

  await page.getByLabel("Mock behaviour").selectOption("first");
  await page.getByRole("button", { name: "Run simulated judge" }).click();
  await expect(page.getByRole("table", { name: "Pairwise judge runs" })).toContainText("COMPLETED", { timeout: 30_000 });
  const runs = await (await request.get(`/v1/experiments/${ids.base}/judge-runs`, { headers: auth })).json();
  const judged = runs.runs.find((r: { pair_experiment_id: string }) => r.pair_experiment_id === ids.cand);
  await page.getByLabel("Include judge run").selectOption(judged.id);
  await page.getByRole("button", { name: "Show decision history" }).click();
  await expect(page.getByRole("table", { name: "Decision history" })).toContainText("adjudication");
  await page.getByRole("button", { name: "Create pairwise report" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Pairwise review" })).toBeVisible();
  await expect(page.locator("dd .badge").filter({ hasText: "INSUFFICIENT" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Judge in both orders" })).toContainText("simulated judge");
  await expect(page.getByRole("table", { name: "Agreement between reviewers" })).toContainText("alex and sam");
  expect(problems).toEqual([]);
});

test("the study pages fit a narrow screen without errors", async ({ page }) => {
  await signIn(page);
  await page.setViewportSize({ width: 390, height: 800 });
  await open(page, "analysis", "Analysis");
  const first = await page.getByRole("table", { name: "Saved reports" }).getByRole("link").first().getAttribute("href");
  await page.goto("/#/pairs");
  const pair = await page.getByRole("link", { name: "e2e pair study" }).getAttribute("href");
  for (const hash of ["#/analysis", first!, "#/calibration", "#/feedback", "#/pairs", pair!]) {
    await page.goto(`/${hash}`);
    await expect(page.locator("main h1")).toBeVisible();
    await page.waitForLoadState("networkidle");
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, hash).toBeLessThanOrEqual(1);
  }
  expect(problems).toEqual([]);
});
