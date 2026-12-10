import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  workers: 1,
  fullyParallel: false,
  timeout: 60_000,
  reporter: [["list"], ["json", { outputFile: "test-results/e2e.json" }]],
  outputDir: "test-results/artifacts",
  use: { baseURL: "http://127.0.0.1:8765", channel: "chrome", trace: "retain-on-failure" },
  // One shared database per run: the target journeys start after the clean-state journeys.
  projects: [
    { name: "workspace", testMatch: "workspace.spec.ts" },
    { name: "targets", testMatch: "targets.spec.ts", dependencies: ["workspace"] },
    { name: "analysis", testMatch: "analysis.spec.ts", dependencies: ["targets"] },
    { name: "visual", testMatch: "visual.spec.ts", dependencies: ["analysis"] },
  ],
  webServer: { command: "../.venv/bin/python e2e/serve.py", url: "http://127.0.0.1:8765/", reuseExistingServer: false, timeout: 120_000 },
});
