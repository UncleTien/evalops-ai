// UI-02 in fixture mode: both external target kinds, a pinned prompt, budget approval, separate cohorts and gates.
// The stand-ins are synthetic. Nothing here is evidence about a real model or application.
import { expect, Page, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const OWNER = "e2e-owner-token-local-only-0000000000";
const FIXTURE = "http://127.0.0.1:8766";
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const CASES = readFileSync(path.join(ROOT, "tests", "fixtures", "t03_cases.json"), "utf8");
const auth = { Authorization: `Bearer ${OWNER}` };

test.describe.configure({ mode: "serial" });
const runs: Record<string, string> = {};

async function signIn(page: Page) {
  await page.goto("/");
  await page.getByLabel("Access token").fill(OWNER);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
}

async function saveTarget(page: Page, key: string, mode: string, profile: unknown) {
  await page.goto("/#/targets");
  await expect(page.getByRole("heading", { level: 1, name: "Targets" })).toBeVisible();
  await page.getByLabel("Target key").fill(key);
  await page.getByLabel("Mode", { exact: true }).selectOption(mode);
  await page.getByLabel("Profile (JSON)").fill(JSON.stringify(profile));
  await page.getByRole("button", { name: "Save version" }).click();
  await expect(page.getByText(new RegExp(`Saved ${key} version \\d+\\.`))).toBeVisible();
}

async function approvedRun(page: Page, name: string, target: RegExp, prompt?: string) {
  await page.goto("/#/experiments/new");
  await page.getByLabel("Name", { exact: true }).fill(name);
  const dataset = page.getByLabel("Frozen dataset");
  await expect(dataset.locator("option", { hasText: "targets-set" })).toHaveCount(1);
  await dataset.selectOption({ label: (await dataset.locator("option", { hasText: "targets-set" }).innerText()) });
  const select = page.getByLabel("Target", { exact: true });
  await expect(select.locator("option", { hasText: target })).toHaveCount(1);
  await select.selectOption({ label: await select.locator("option", { hasText: target }).innerText() });
  if (prompt) await page.getByLabel("Prompt snapshot").selectOption({ label: prompt });
  await page.getByRole("button", { name: "Estimate" }).click();
  await expect(page.getByRole("region", { name: "Estimate" })).toContainText("within cap");
  // Without an approval the server refuses, whatever the interface shows.
  await page.getByRole("button", { name: "Start experiment" }).click();
  await expect(page.getByRole("alert")).toContainText("needs an owner budget approval");
  await page.getByRole("button", { name: "Approve this budget" }).click();
  await page.getByRole("dialog").getByLabel("Reason").fill("Local fixture run.");
  await page.getByRole("dialog").getByRole("button", { name: "Approve" }).click();
  await expect(page.getByText("The approval id was filled in.")).toBeVisible();
  await page.getByRole("button", { name: "Estimate" }).click();
  await page.getByRole("button", { name: "Start experiment" }).click();
  await expect(page.getByRole("heading", { name, level: 1 })).toBeVisible();
  const lifecycle = page.locator("section", { has: page.getByRole("heading", { name: "Lifecycle" }) });
  await expect(lifecycle).toContainText("COMPLETE", { timeout: 40_000 });
  return page.url().match(/experiments\/([0-9a-f-]{36})/)![1];
}

test("prepare a frozen dataset, targets and a prompt", async ({ page, request }) => {
  const imported = await request.post("/v1/datasets/imports", { headers: auth, data: { dataset_key: "targets-set", title: "Targets fixture", format: "json", content: CASES, mode: "commit" } });
  const version = (await imported.json()).version;
  await request.post(`/v1/dataset-versions/${version.id}/freeze`, { headers: auth, data: { expected_checksum: version.checksum } });
  await signIn(page);
  for (const revision of ["1", "2"]) {
    await saveTarget(page, `app-r${revision}`, "http", {
      adapter: "external-http", adapter_version: "1", target_id: "fixture-app", revision, endpoint: `${FIXTURE}/app/v${revision}`, budget_mode: "fixture-accounted",
    });
  }
  for (const name of ["a", "b"]) {
    await saveTarget(page, `model-${name}`, "llm", {
      adapter: "llm-gateway", adapter_version: "1", provider: "openrouter", model: `fixture/model-${name}`, endpoint: `${FIXTURE}/chat/completions`, credential_alias: "FIXTURE", temperature: 0,
      pricing: { version: "fixture-price", source: "https://example.test/pricing", verified_on: "2026-12-08", input_usd_per_million_tokens: "0.5", output_usd_per_million_tokens: "1.5" },
    });
  }
  await page.getByRole("row", { name: /model-a/ }).getByRole("button", { name: "Validate" }).click();
  await expect(page.getByText("No request was sent to the target.")).toBeVisible();
  await page.goto("/#/prompts");
  await page.getByLabel("Prompt id").fill("targets-prompt");
  await page.getByLabel("Template", { exact: true }).fill("{input}");
  await page.getByRole("button", { name: "Save version" }).click();
  await expect(page.getByText("Version saved.")).toBeVisible();
});

test("application revisions run through the interface with approval", async ({ page }) => {
  await signIn(page);
  runs.app1 = await approvedRun(page, "app revision 1", /app-r1/);
  runs.app2 = await approvedRun(page, "app revision 2", /app-r2/);
  await expect(page.getByText("HTTP fixture (synthetic)")).toBeVisible();
});

test("model configurations run through the interface with a pinned prompt", async ({ page }) => {
  await signIn(page);
  runs.modelA = await approvedRun(page, "model a", /model-a/, "targets-prompt v1");
  runs.modelB = await approvedRun(page, "model b", /model-b/, "targets-prompt v1");
  await expect(page.getByText("Model gateway fixture (synthetic)")).toBeVisible();
  await page.getByRole("link", { name: "cases" }).click();
  await page.getByRole("button", { name: /^Open qa/ }).first().click();
  const detail = page.getByRole("region", { name: "Case evidence" });
  await expect(detail).toContainText("LoopbackFixture");
  await expect(detail).toContainText("REPORTED");
});

test("model and application cohorts stay apart and an incompatible pair is refused", async ({ page, request }) => {
  await signIn(page);
  await page.goto("/#/analytics");
  await expect(page.getByRole("heading", { name: /model cohort/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: /application cohort/ })).toBeVisible();
  await page.goto("/#/analytics");
  await page.getByLabel("Cohort kind").selectOption("application");
  await expect(page.getByRole("heading", { name: /model cohort/ })).toHaveCount(0);

  for (const [scope, run] of [["app-scope", runs.app1], ["model-scope", runs.modelA]]) {
    const approved = await request.post("/v1/baselines", { headers: auth, data: { scope_key: scope, experiment_id: run, actor: "owner", reason: "fixture baseline", purpose: "test-fixture-setup", confirm: "approve-baseline" } });
    expect(approved.status()).toBe(201);
  }
  await request.post("/v1/gate-policies", { headers: auth, data: { schema_version: "1", policy_key: "targets-gate", version: 1, kind: "fixture", description: "no critical regression", required_metrics: ["exact-match"], compatibility: { allowed_changed_axes: ["target"] }, rules: [{ id: "critical", type: "no_critical_regression" }] } });

  const choose = async (baseline: RegExp, candidate: string) => {
    await page.goto("/#/comparisons");
    await expect(page.getByRole("heading", { level: 1, name: "Regression comparison" })).toBeVisible();
    const select = page.getByLabel("Approved baseline");
    await expect(select.locator("option", { hasText: baseline })).toHaveCount(1);
    await select.selectOption({ label: await select.locator("option", { hasText: baseline }).innerText() });
    await page.getByLabel("Candidate run").selectOption({ value: candidate });
    await page.getByLabel("Policy", { exact: true }).selectOption("targets-gate@1");
    await page.getByRole("button", { name: "Compare" }).click();
  };
  for (const [scope, candidate] of [[/app-scope/, runs.app2], [/model-scope/, runs.modelB]] as [RegExp, string][]) {
    await choose(scope, candidate);
    await expect(page.getByRole("heading", { name: /Compatibility/ })).toContainText("PASS");
    await expect(page.getByRole("table", { name: "Case changes for exact-match" })).toContainText("regressed");
  }
  await choose(/app-scope/, runs.modelB); // across modes
  await expect(page.getByText(/Not comparable: .*target_mode/)).toBeVisible();
  await page.goto("/#/gates");
  await expect(page.getByRole("heading", { level: 1, name: "Quality gates" })).toBeVisible();
  const select = page.getByLabel("Approved baseline");
  await expect(select.locator("option", { hasText: "app-scope" })).toHaveCount(1);
  await select.selectOption({ label: await select.locator("option", { hasText: "app-scope" }).innerText() });
  await page.getByLabel("Candidate run").selectOption({ value: runs.modelB });
  await page.getByLabel("Policy", { exact: true }).selectOption("targets-gate@1");
  await page.getByRole("button", { name: "Evaluate gate" }).click();
  await expect(page.getByRole("alert")).toContainText("not comparable");
});

test("approvals and the audit trail are visible to the owner and hold no secret", async ({ page }) => {
  await signIn(page);
  await page.goto("/#/settings");
  await expect(page.getByRole("table", { name: "Budget approvals" })).toContainText("usable");
  await expect(page.getByRole("table", { name: "Audit events" })).toContainText("owner (owner)");
  await expect(page.getByText("credential aliases: FIXTURE")).toBeVisible();
  expect(await page.content()).not.toContain("e2e-fixture-credential-not-real");
});
