import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  workers: 1,
  fullyParallel: false,
  timeout: 60_000,
  reporter: [["list"], ["json", { outputFile: "test-results/e2e.json" }]],
  outputDir: "test-results/artifacts",
  use: { baseURL: "http://127.0.0.1:8765", channel: "chrome", trace: "retain-on-failure" },
  webServer: { command: "../.venv/bin/python e2e/serve.py", url: "http://127.0.0.1:8765/", reuseExistingServer: false, timeout: 120_000 },
});
