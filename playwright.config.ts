import { defineConfig } from "@playwright/test";
import * as fs from "node:fs";

const macChrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const executablePath = process.env.PW_CHROME_PATH || (fs.existsSync(macChrome) ? macChrome : undefined);

export default defineConfig({
  testDir: "./tests/pw",
  timeout: 30_000,
  retries: 0,
  workers: 1,
  use: {
    headless: true,
    launchOptions: executablePath ? { executablePath } : {},
  },
});
