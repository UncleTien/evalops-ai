// Every page of the workspace in a real browser, wide and narrow: it renders, does not overflow sideways, raises no
// script error and gives each control a name. Runs after the other journeys so that the pages hold data.
import { expect, Page, test } from "@playwright/test";
import { mkdirSync } from "node:fs";

const OWNER = "e2e-owner-token-local-only-0000000000";
const SHOTS = process.env.EVALOPS_SHOTS_DIR ?? "test-results/visual";

test.describe.configure({ mode: "serial" });
const problems: string[] = [];

async function signIn(page: Page) {
  page.on("console", (m) => { if (m.type() === "error" && !/status of (401|403|404|409|422)/.test(m.text())) problems.push(`${page.url()} ${m.text()}`); });
  page.on("pageerror", (e) => problems.push(`${page.url()} ${String(e)}`));
  await page.goto("/");
  await page.getByLabel("Access token").fill(OWNER);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
}

async function audit(page: Page, label: string) {
  await expect(page.locator("main h1")).toBeVisible();
  await page.waitForLoadState("networkidle");
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect.soft(overflow, `${label} overflows sideways`).toBeLessThanOrEqual(1);
  const unnamed = await page.evaluate(() => {
    const name = (e: Element) => (e.getAttribute("aria-label") || e.getAttribute("aria-labelledby") || (e as HTMLElement).innerText || e.getAttribute("title") || "").trim();
    const bad: string[] = [];
    document.querySelectorAll("button, a[href]").forEach((e) => { if (!name(e) && !e.querySelector("img[alt]")) bad.push(e.outerHTML.slice(0, 100)); });
    document.querySelectorAll("input:not([type=hidden]), select, textarea").forEach((e) => {
      const id = e.getAttribute("id");
      const labelled = e.getAttribute("aria-label") || e.getAttribute("aria-labelledby") || e.closest("label") || (id && document.querySelector(`label[for="${id}"]`));
      if (!labelled) bad.push(e.outerHTML.slice(0, 100));
    });
    document.querySelectorAll("img:not([alt])").forEach((e) => bad.push(e.outerHTML.slice(0, 100)));
    return bad;
  });
  expect.soft(unnamed, `${label} has controls without a name`).toEqual([]);
  await expect(page.locator("main"), `${label} is blank`).toHaveText(/[\s\S]{21,}/);
}

test("every page renders wide and narrow without overflow, script errors or unnamed controls", async ({ page }) => {
  mkdirSync(SHOTS, { recursive: true });
  await signIn(page);
  const links = await page.getByRole("navigation", { name: "Main" }).getByRole("link").evaluateAll((a) => a.map((x) => ({ name: (x as HTMLElement).innerText.trim(), href: x.getAttribute("href")! })));
  expect(links.length).toBeGreaterThan(8);
  const hashes = links.map((l) => l.href);
  await page.goto("/#/experiments");
  const detail = await page.locator("main a[href*='#/experiments/']:not([href$='/new'])").first().getAttribute("href");
  expect(detail, "the experiment list links to a detail page").toMatch(/#\/experiments\/[0-9a-f-]{36}/);
  hashes.push(detail!);
  for (const [w, h] of [[1280, 800], [390, 800]]) {
    await page.setViewportSize({ width: w, height: h });
    for (const hash of hashes) {
      await page.goto(`/${hash}`);
      const label = `${hash} @${w}`;
      await expect(page.locator("main h1")).toBeVisible();
      await page.waitForLoadState("networkidle");
      await page.screenshot({ path: `${SHOTS}/${w}-${hash.replace(/[^a-z0-9]+/gi, "_")}.png`, fullPage: true });
      await audit(page, label);
    }
  }
  expect(problems).toEqual([]);
});

test("empty and error states: an unknown route and an unknown experiment say so", async ({ page }) => {
  await signIn(page);
  for (const hash of ["#/no-such-page", "#/experiments/00000000-0000-0000-0000-000000000000"]) {
    await page.goto(`/${hash}`);
    await page.waitForLoadState("networkidle");
    await expect(page.locator("main")).toContainText(/not found|no such|unknown|404|does not exist|could not/i);
    if (hash.includes("experiments/")) await expect(page.getByRole("button", { name: "Retry" })).toHaveCount(0); // a missing record is not retryable
    await page.screenshot({ path: `${SHOTS}/state-${hash.replace(/[^a-z0-9]+/gi, "_")}.png`, fullPage: true });
  }
});
