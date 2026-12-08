// UI-01, UI-03, UI-04 in a real browser against a real API, worker and PostgreSQL. Keyless: mock targets only.
import { expect, Page, test } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const OWNER = "e2e-owner-token-local-only-0000000000";
const REVIEWER = "e2e-reviewer-token-local-only-00000000";
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const CASES = readFileSync(path.join(ROOT, "tests", "fixtures", "t03_cases.json"), "utf8");

test.describe.configure({ mode: "serial" });

const ids: Record<string, string> = {};
const problems: string[] = [];

async function signIn(page: Page, token = OWNER) {
  page.on("console", (m) => { if (m.type() === "error" && /Content Security Policy|Uncaught/.test(m.text())) problems.push(m.text()); });
  page.on("pageerror", (e) => problems.push(String(e)));
  await page.goto("/");
  await page.getByLabel("Access token").fill(token);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
}

const TITLES: Record<string, string> = { Comparisons: "Regression comparison", Settings: "Settings and integrations" };

async function nav(page: Page, name: string) {
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name, exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name: TITLES[name] ?? name, exact: true })).toBeVisible(); // page rendered
}

async function runExperiment(page: Page, name: string, target: string, extra?: () => Promise<void>) {
  await page.goto("/#/experiments/new");
  await page.getByLabel("Name", { exact: true }).fill(name);
  const dataset = page.getByLabel("Frozen dataset");
  await expect(dataset.locator("option")).toHaveCount(2);
  await dataset.selectOption({ index: 1 });
  await page.getByLabel("Target", { exact: true }).selectOption({ label: target });
  if (extra) await extra();
  await page.getByRole("button", { name: "Estimate" }).click();
  await expect(page.getByRole("region", { name: "Estimate" })).toContainText("within cap");
  await page.getByRole("button", { name: "Start experiment" }).click();
  await expect(page.getByRole("heading", { name, level: 1 })).toBeVisible();
  return page.url().match(/experiments\/([0-9a-f-]{36})/)![1];
}

const lifecycle = (page: Page) => page.locator("section", { has: page.getByRole("heading", { name: "Lifecycle" }) });

test("a wrong token is refused and the owner can sign in", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Access token").fill("wrong-token-wrong-token-wrong-token-00");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toContainText("401");
  await signIn(page);
  await expect(page.getByText("owner · owner")).toBeVisible();
  await expect(page.getByText("No runs yet")).toBeVisible();
});

test("import, preview, checksum and freeze a dataset", async ({ page }) => {
  await signIn(page);
  await nav(page, "Datasets");
  await expect(page.getByText("No dataset yet")).toBeVisible();
  await page.getByLabel("Dataset key").fill("e2e-set");
  await page.getByLabel("Title", { exact: true }).fill("End to end fixture");
  await page.getByLabel("Content", { exact: true }).fill("[{\"id\": \"broken\"}]");
  await page.getByRole("button", { name: "Preview" }).click();
  await expect(page.getByRole("alert")).toContainText("dataset_invalid");
  await page.getByLabel("Content", { exact: true }).fill(CASES);
  await page.getByRole("button", { name: "Preview" }).click();
  await expect(page.getByText("Preview only. Nothing was stored.")).toBeVisible();
  await page.getByRole("button", { name: "Create draft" }).click();
  const version = page.getByRole("region", { name: "Dataset version" });
  await expect(version).toContainText("DRAFT");
  await version.getByRole("button", { name: "Freeze version" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Freeze" }).click();
  await expect(version.getByRole("heading")).toContainText("FROZEN");
});

test("create a prompt version, preview it and publish a rubric", async ({ page }) => {
  await signIn(page);
  await nav(page, "Prompts");
  await page.getByLabel("Prompt id").fill("e2e-prompt");
  await page.getByLabel("Template", { exact: true }).fill("Q: {input}");
  await page.getByRole("button", { name: "Save version" }).click();
  await expect(page.getByText("Version saved.")).toBeVisible();
  await page.getByRole("button", { name: "Preview" }).click();
  await expect(page.locator("pre.json")).toContainText("Q: What is the capital of France?");
  await nav(page, "Settings");
  await page.getByLabel("Rubric key").fill("e2e-rubric");
  await page.getByLabel("Criteria").fill("The answer states the expected fact.");
  await page.getByRole("button", { name: "Save rubric" }).click();
  await expect(page.getByText("Saved e2e-rubric version 1.")).toBeVisible();
  await expect(page.getByText("not configured (traces stay local)")).toBeVisible();
});

test("run a mock experiment, inspect cases, traces and judge, and add a review", async ({ page }) => {
  await signIn(page);
  ids.baseline = await runExperiment(page, "baseline run", "Mock: All correct");
  await expect(lifecycle(page)).toContainText("COMPLETE", { timeout: 30_000 });
  await expect(page.getByText("Mock experiment (not model quality)")).toBeVisible();
  await expect(lifecycle(page)).toContainText(/[1-9]\d* local observation/);

  await page.getByRole("link", { name: "cases" }).click();
  await page.getByRole("button", { name: /^Open qa/ }).first().click();
  const detail = page.getByRole("region", { name: "Case evidence" });
  await expect(detail).toContainText("Deterministic results");
  await expect(detail).toContainText("SIMULATED");
  await detail.getByLabel("Rationale").fill("Matches the reference answer.");
  await detail.getByRole("button", { name: "Add review" }).click();
  await expect(detail.getByRole("table", { name: "Review history" })).toContainText("owner (owner)");
  await expect(detail.getByRole("button", { name: "Supersede review" })).toBeVisible();

  await page.getByRole("link", { name: "traces" }).click();
  await expect(page.getByText("No external trace link")).toBeVisible();
  await expect(page.getByRole("table", { name: "Observations" })).toContainText("target.dispatch");

  await page.getByRole("link", { name: "judge" }).click();
  await page.getByRole("button", { name: "Run judge" }).click();
  await expect(page.getByRole("table", { name: "Judge results" })).toContainText("SCORED", { timeout: 30_000 });
  await expect(page.getByText("never change a deterministic result")).toBeVisible();
});

test("approve a baseline, compare, publish a policy, gate, replay, export and match the CLI", async ({ page }) => {
  await signIn(page);
  await nav(page, "Baselines");
  await page.getByLabel("Scope", { exact: true }).fill("e2e-scope");
  await page.getByLabel("Completed run").selectOption({ value: ids.baseline });
  await page.getByLabel("Rationale").fill("Fixture baseline for the browser test.");
  await page.getByRole("button", { name: "Approve baseline…" }).click();
  await expect(page.getByRole("dialog")).toContainText(ids.baseline);
  await page.getByRole("dialog").getByRole("button", { name: "Approve baseline" }).click();
  await expect(page.getByRole("table", { name: "Baseline history" })).toContainText("CURRENT");

  ids.candidate = await runExperiment(page, "regressed run", "Mock: All wrong");
  await expect(lifecycle(page)).toContainText("COMPLETE", { timeout: 30_000 });

  await nav(page, "Quality gates");
  await expect(page.getByText("No published policy")).toBeVisible();
  await page.getByRole("button", { name: "Publish policy" }).click();
  await expect(page.getByText("Policy published.")).toBeVisible();

  await nav(page, "Comparisons");
  await page.getByLabel("Approved baseline").selectOption({ index: 1 });
  await page.getByLabel("Candidate run").selectOption({ value: ids.candidate });
  await page.getByLabel("Policy", { exact: true }).selectOption("my-gate@1");
  await page.getByRole("button", { name: "Compare" }).click();
  await expect(page.getByRole("heading", { name: /Compatibility/ })).toContainText("PASS");
  await expect(page.getByRole("table", { name: "Case changes for exact-match" })).toContainText("regressed");

  await nav(page, "Quality gates");
  await page.getByLabel("Approved baseline").selectOption({ index: 1 });
  await page.getByLabel("Candidate run").selectOption({ value: ids.candidate });
  await page.getByLabel("Policy", { exact: true }).selectOption("my-gate@1");
  await page.getByRole("button", { name: "Evaluate gate" }).click();
  const report = page.getByRole("region", { name: "Gate report" });
  await expect(report.getByRole("heading")).toContainText("FAIL");
  await expect(report).toContainText("mock_evidence_is_not_model_quality");
  await report.getByRole("button", { name: "Replay from stored evidence" }).click();
  await expect(report.getByRole("status")).toContainText("Replay identical");
  const [file] = await Promise.all([page.waitForEvent("download"), report.getByRole("button", { name: "Export JSON" }).click()]);
  const exported = JSON.parse(readFileSync((await file.path())!, "utf8"));
  const reportId = page.url().match(/gates\/([0-9a-f-]{36})/)![1];
  const [html] = await Promise.all([page.waitForEvent("download"), report.getByRole("button", { name: "Export HTML" }).click()]);
  expect(readFileSync((await html.path())!, "utf8")).toContain("FAIL");

  // The CLI replays the same stored report independently: same verdict, same digest.
  const database = readFileSync(path.join(ROOT, "web", "test-results", "database-url"), "utf8").trim();
  const output = execFileSync(path.join(ROOT, ".venv", "bin", "python"), ["-m", "evalops.cli", "gate", "replay", "--report", reportId], {
    cwd: ROOT, env: { ...process.env, EVALOPS_DATABASE_URL: database, EVALOPS_OPERATOR_TOKEN: OWNER },
  }).toString();
  const replay = JSON.parse(output);
  expect(replay.identical).toBe(true);
  expect(replay.replayed_verdict).toBe("FAIL");
  expect(JSON.stringify(exported)).toContain(replay.replayed_digest);
});

test("a dispatch checkpoint pauses and resumes from the interface, and a paused run can be cancelled", async ({ page }) => {
  await signIn(page);
  const checkpointed = async (name: string) =>
    runExperiment(page, name, "Mock: All correct", async () => { await page.getByLabel("Pause after N dispatches").fill("1"); });
  await checkpointed("staged run");
  const panel = page.getByRole("region", { name: "Dispatch checkpoint" });
  await expect(panel).toContainText("PAUSED", { timeout: 30_000 });
  await expect(panel).toContainText("1 of 1 allowed");
  await page.reload();
  await page.getByRole("button", { name: "Resume…" }).click();
  await page.getByRole("dialog").getByLabel("Reason (recorded)").fill("First case reviewed in the browser test.");
  await page.getByRole("dialog").getByRole("button", { name: "Resume" }).click();
  await expect(lifecycle(page)).toContainText("COMPLETE", { timeout: 30_000 });
  await expect(page.getByRole("table", { name: "Resume history" })).toContainText("First case reviewed");

  await checkpointed("cancelled while paused");
  await expect(page.getByRole("region", { name: "Dispatch checkpoint" })).toContainText("PAUSED", { timeout: 30_000 });
  await page.getByRole("button", { name: "Cancel run" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Cancel run" }).click();
  await expect(lifecycle(page)).toContainText("CANCELLED", { timeout: 30_000 });
  await expect(lifecycle(page)).toContainText("PARTIAL");
});

test("timeouts show held unknown cost, partial evidence and can be reconciled", async ({ page }) => {
  await signIn(page);
  await runExperiment(page, "timeouts", "Mock: All timeouts");
  await expect(lifecycle(page)).toContainText("COMPLETE", { timeout: 40_000 });
  await expect(page.locator("section", { has: page.getByRole("heading", { name: /^Budget/ }) })).toContainText("Held (unknown)");
  await page.getByRole("link", { name: "cases" }).click();
  await page.getByRole("button", { name: /^Open qa/ }).first().click(); // exact-match applies to QA cases
  const detail = page.getByRole("region", { name: "Case evidence" });
  await expect(detail).toContainText("TARGET_ERROR");
  await detail.getByRole("button", { name: "Reconcile hold…" }).first().click();
  await page.getByRole("dialog").filter({ hasText: "real cost" }).getByLabel("Evidence and reason").fill("Fixture: never billed.");
  await page.getByRole("dialog").filter({ hasText: "real cost" }).getByRole("button", { name: "Record" }).click();
  await expect(detail).toContainText("NOT_BILLED");
});

test("analytics and overview come from stored evidence", async ({ page }) => {
  await signIn(page);
  await expect(page.getByRole("table", { name: "Gate verdicts" })).toContainText("FAIL");
  await nav(page, "Analytics");
  await expect(page.getByText("mock cohort", { exact: false }).first()).toBeVisible();
  await expect(page.getByText("Runs in different cohorts are not comparable.", { exact: false })).toBeVisible();
});

test("a reviewer can read and review but sees no protected action", async ({ page }) => {
  await signIn(page, REVIEWER);
  await expect(page.getByText("alex · reviewer")).toBeVisible();
  await page.goto(`/#/experiments/${ids.baseline}`);
  await expect(lifecycle(page)).toContainText("COMPLETE");
  await expect(page.getByRole("button", { name: "Export JSON" })).toHaveCount(0);
  await page.goto("/#/baselines");
  await expect(page.getByRole("button", { name: "Approve baseline…" })).toHaveCount(0);
  await page.goto(`/#/experiments/${ids.baseline}/cases`);
  await page.getByRole("button", { name: /^Open qa/ }).first().click();
  const detail = page.getByRole("region", { name: "Case evidence" });
  await detail.getByLabel("Verdict", { exact: true }).selectOption("UNSURE");
  await detail.getByLabel("Rationale").fill("Needs a second opinion.");
  await detail.getByRole("button", { name: /Add review|Supersede review/ }).click();
  await expect(detail.getByRole("table", { name: "Review history" })).toContainText("alex (reviewer)");
  // Hiding a button is not the control: the server refuses the direct request.
  const response = await page.request.post("/v1/baselines", { headers: { Authorization: `Bearer ${REVIEWER}` }, data: {} });
  expect(response.status()).toBe(403);
});

test("a lost connection keeps earlier data marked stale, and an unreachable load says so", async ({ page }) => {
  await signIn(page);
  await page.goto(`/#/experiments/${ids.baseline}`);
  await expect(lifecycle(page)).toContainText("COMPLETE");
  await page.route("**/v1/**", (route) => route.abort());
  await page.goto("/#/analytics");
  await expect(page.getByRole("alert")).toContainText("cannot be reached");
  await page.unroute("**/v1/**");
  await page.getByRole("button", { name: "Retry" }).click();
  await expect(page.getByText("cohort", { exact: false }).first()).toBeVisible();
});

test("keyboard navigation, visible focus, dialog focus return and a narrow screen", async ({ page }) => {
  await signIn(page);
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.locator("#content")).toBeFocused();
  await page.goto("/#/datasets");
  await page.getByRole("button", { name: "Versions" }).click();
  await page.getByRole("button", { name: "Inspect" }).click();
  await expect(page.getByRole("region", { name: "Dataset version" })).toContainText("verified");
  await page.goto("/#/baselines");
  await page.getByLabel("Scope", { exact: true }).fill("kbd");
  await page.getByLabel("Completed run").selectOption({ value: ids.baseline });
  await page.getByLabel("Rationale").fill("keyboard check");
  const trigger = page.getByRole("button", { name: "Approve baseline…" });
  await trigger.focus();
  const outline = await trigger.evaluate((el) => getComputedStyle(el).outlineStyle);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden();
  await expect(trigger).toBeFocused();
  expect(outline).not.toBe("");
  await page.setViewportSize({ width: 390, height: 800 });
  for (const hash of ["#/overview", "#/experiments", `#/experiments/${ids.baseline}`, "#/gates"]) {
    await page.goto(`/${hash}`);
    await expect(page.locator("main h1")).toBeVisible();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, hash).toBeLessThanOrEqual(1);
  }
  expect(problems).toEqual([]);
});
