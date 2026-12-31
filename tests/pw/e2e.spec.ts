import { test, expect } from "@playwright/test";
import { spawn, ChildProcess } from "node:child_process";
import * as fs from "node:fs";
import * as path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));

type HarnessInfo = {
  lan_url: string;
  docs_url: string;
  sub_url: string;
  xray_sub_url: string;
  config_dir: string;
};

const SAMPLE_AWG_CONF = `[Interface]
PrivateKey = cHJpdmF0ZQ==
Address = 10.8.1.2/32
DNS = 1.1.1.1
Jc = 4
Jmin = 40
Jmax = 70
S1 = 15
S2 = 25
H1 = 1111111
H2 = 2222222
H3 = 3333333
H4 = 4444444

[Peer]
PublicKey = cHVibGlj
Endpoint = 203.0.113.1:51820
AllowedIPs = 0.0.0.0/0
`;

const HOOKED_AWG_CONF = SAMPLE_AWG_CONF.replace("[Interface]\n", "[Interface]\nPostUp = /bin/sh -c id\n");
const VLESS_LINK =
  "vless://11111111-2222-3333-4444-555555555555@nl.example:443?type=tcp&security=reality&pbk=PUBKEY&sid=abcd&sni=www.microsoft.com#Amsterdam";
const HY2_LINK =
  "hy2://secret@hy2.example:8443/?sni=hy2.example&obfs=salamander&obfs-password=obkey#Tokyo";

let proc: ChildProcess | undefined;
let harness: HarnessInfo;

async function startHarness(): Promise<HarnessInfo> {
  const script = path.resolve(HERE, "lan_harness.py");
  const child = spawn("python3", [script], { stdio: ["pipe", "pipe", "pipe"] });
  proc = child;
  return new Promise<HarnessInfo>((resolve, reject) => {
    let stderr = "";
    let stdoutBuf = "";
    child.stderr?.on("data", (chunk) => {
      stderr += String(chunk);
    });
    child.stdout?.on("data", (chunk) => {
      stdoutBuf += String(chunk);
      const nl = stdoutBuf.indexOf("\n");
      if (nl !== -1) {
        try {
          resolve(JSON.parse(stdoutBuf.slice(0, nl)) as HarnessInfo);
        } catch (err) {
          reject(new Error(`Failed to parse harness output: ${stdoutBuf} (${err})`));
        }
      }
    });
    child.on("exit", (code) => {
      reject(new Error(`Harness exited early (${code}): ${stderr}`));
    });
  });
}

test.beforeAll(async () => {
  harness = await startHarness();
});

test.afterAll(async () => {
  if (!proc) return;
  proc.stdin?.end();
  proc.kill("SIGTERM");
  await new Promise<void>((resolve) => {
    proc?.once("exit", () => resolve());
    setTimeout(resolve, 2000);
  });
});

test.describe("LAN / QR Web Import UI", () => {
  test("hides dead clipboard button over non-HTTPS LAN, imports VLESS and Hysteria2", async ({ page }) => {
    // Simulate non-HTTPS phone LAN context where navigator.clipboard is absent.
    await page.addInitScript(() => {
      Object.defineProperty(navigator, "clipboard", { value: undefined, configurable: true });
    });

    await page.goto(harness.lan_url);
    await expect(page.locator(".notice")).toContainText("local Wi-Fi");
    await expect(page.locator("#pasteBtn")).toBeHidden();
    await expect(page.locator("#pasteHint")).toBeVisible();

    // Mobile-safe file input accept list (no photo-only triggers).
    const accept = await page.locator("#fileInput").getAttribute("accept");
    expect(accept).toBe("text/plain,application/json,.conf,.txt,.json");

    // Import VLESS link.
    await page.fill("#raw", VLESS_LINK);
    await expect(page.locator("#inspectStatus")).toContainText("Detected: VLESS REALITY");
    await page.fill("#cfgName", "pwvless");
    await page.click("#submitBtn");
    await expect(page.locator("#resultStatus")).toContainText('Config "pwvless" sent to device');
    expect(fs.existsSync(path.join(harness.config_dir, "pwvless.vless"))).toBe(true);

    // Import Hysteria2 link.
    await page.fill("#raw", HY2_LINK);
    await expect(page.locator("#inspectStatus")).toContainText("Detected: Hysteria2 OBFS");
    await page.fill("#cfgName", "pwhy2");
    await page.click("#submitBtn");
    await expect(page.locator("#resultStatus")).toContainText('Config "pwhy2" sent to device');
    expect(fs.existsSync(path.join(harness.config_dir, "pwhy2.hy2"))).toBe(true);
  });

  test("imports base64 (VLESS + Hysteria2) and Xray JSON subscriptions", async ({ page }) => {
    await page.goto(harness.lan_url);

    // Base64 mixed VLESS + Hysteria2 subscription.
    await page.fill("#raw", harness.sub_url);
    await expect(page.locator("#inspectStatus")).toContainText("Detected: Subscription, 2 servers");
    await expect(page.locator("#serverWrap")).toBeVisible();
    await page.selectOption("#serverSelect", "Tokyo HY2");
    await page.fill("#cfgName", "pwsub");
    await page.click("#submitBtn");
    await expect(page.locator("#resultStatus")).toContainText('Config "pwsub" sent to device');

    const stored = JSON.parse(fs.readFileSync(path.join(harness.config_dir, "pwsub.subscription"), "utf-8"));
    expect(stored.server).toBe("Tokyo HY2");
    expect(stored.link).toContain("hy2://");

    // Xray JSON subscription (Marzneshin format).
    await page.fill("#raw", harness.xray_sub_url);
    await expect(page.locator("#inspectStatus")).toContainText("Detected: Subscription, 1 servers");
    await expect(page.locator("#serverSelect")).toHaveValue("Frankfurt Xray");
    await page.fill("#cfgName", "pwxray");
    await page.click("#submitBtn");
    await expect(page.locator("#resultStatus")).toContainText('Config "pwxray" sent to device');
  });

  test("disambiguates colliding file names, protects overwrites, and blocks AWG root hooks", async ({ page }) => {
    await page.goto(harness.lan_url);

    // Upload two .conf files with identical first 12 characters.
    await page.setInputFiles("#fileInput", {
      name: "amneziawg-server-01.conf",
      mimeType: "text/plain",
      buffer: Buffer.from(SAMPLE_AWG_CONF, "utf-8"),
    });
    await expect(page.locator("#inspectStatus")).toContainText("Detected: AWG");
    await expect(page.locator("#mtuWrap")).toBeVisible();
    await expect(page.locator("#fixMtu")).toBeChecked();
    const firstName = await page.inputValue("#cfgName");
    expect(firstName.length).toBeLessThanOrEqual(12);
    await page.click("#submitBtn");
    await expect(page.locator("#resultStatus")).toContainText(`Config "${firstName}" sent to device`);

    await page.setInputFiles("#fileInput", {
      name: "amneziawg-server-02.conf",
      mimeType: "text/plain",
      buffer: Buffer.from(SAMPLE_AWG_CONF, "utf-8"),
    });
    await expect(page.locator("#inspectStatus")).toContainText("Detected: AWG");
    const secondName = await page.inputValue("#cfgName");
    expect(secondName).not.toBe(firstName);
    expect(secondName.length).toBeLessThanOrEqual(12);

    // Force collision with firstName without checking overwrite -> rejected & reveals checkbox.
    await page.fill("#cfgName", firstName);
    await page.click("#submitBtn");
    await expect(page.locator("#resultStatus")).toContainText("already exists");
    await expect(page.locator("#overwriteWrap")).toBeVisible();

    // Check overwrite and retry -> succeeds.
    await page.check("#overwriteCheck");
    await page.click("#submitBtn");
    await expect(page.locator("#resultStatus")).toContainText(`Config "${firstName}" sent to device`);

    // AWG config with PostUp root hook is refused over LAN.
    await page.fill("#raw", HOOKED_AWG_CONF);
    await expect(page.locator("#inspectStatus")).toContainText("PostUp");
    await expect(page.locator("#submitBtn")).toBeDisabled();
  });
});

test.describe("Landing Pages (EN & RU)", () => {
  for (const variant of [
    { name: "EN", path: "/", copyDone: "Copied!", disclaimerText: "does not encourage any violation" },
    { name: "RU", path: "/ru/", copyDone: "Скопировано!", disclaimerText: "не призывает к нарушению законов" },
  ]) {
    test(`${variant.name} landing renders cleanly on desktop & mobile without overflow`, async ({ page }) => {
      const consoleErrors: string[] = [];
      page.on("pageerror", (err) => consoleErrors.push(err.message));

      await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
      const hasH264 = await page.evaluate(() =>
        Boolean(document.createElement("video").canPlayType('video/mp4; codecs="avc1.42E01E"')),
      );

      for (const viewport of [
        { width: 1280, height: 800 },
        { width: 320, height: 660 },
        { width: 390, height: 844 },
      ]) {
        await page.setViewportSize(viewport);
        await page.goto(`${harness.docs_url}${variant.path}`);

        // No horizontal overflow on mobile or desktop.
        const overflow = await page.evaluate(
          () => document.documentElement.scrollWidth > window.innerWidth,
        );
        expect(overflow, `${variant.name} overflow at ${viewport.width}px`).toBe(false);

        await expect(page.locator("h1")).toContainText("Steam Deck");
        await expect(page.locator("h1")).toContainText("Steam Machine");
        await expect(page.locator("h1")).toContainText("SteamOS");
        await expect(page.locator(".lead")).toContainText("AmneziaWG");
        await expect(page.locator(".lead")).toContainText("VLESS");
        await expect(page.locator(".lead")).toContainText("Hysteria2");
        await expect(page.locator(".disclaimer")).toContainText(variant.disclaimerText);
        if (hasH264) {
          await expect(page.locator("#installVideo")).toHaveAttribute("controls", "");
          await expect(page.locator("#installVideo")).toHaveAttribute("src", /konsole\.mp4$/);
          await expect(page.locator("#installVideo track[default]")).toHaveAttribute("srclang", variant.name.toLowerCase());
          await page.locator(".play").click();
          const player = page.locator("dialog");
          await expect(player).toBeVisible();
          for (const [index, id] of ["demo", "machine", "phone"].entries()) {
            await player.locator("select").selectOption({ index });
            const clip = player.locator("#" + id + "Video");
            await expect(clip).toBeVisible();
            await expect(clip).toHaveAttribute("controls", "");
            await expect.poll(() => clip.evaluate((v: HTMLVideoElement) => v.currentTime)).toBeGreaterThan(0);
          }
          await page.keyboard.press("Escape");
          await expect(player).not.toBeVisible();
          await expect(player.locator("#phoneVideo")).toHaveJSProperty("paused", true);
        }
        await expect(page.locator('a[href*="decky.xyz"]')).toHaveCount(0);
      }

      // Copy button works and shows feedback.
      const copyBtn = page.locator(".cmd-box button");
      await copyBtn.click();
      await expect(copyBtn).toHaveText(variant.copyDone);

      const clipboard = () => page.evaluate(() => navigator.clipboard.readText());
      const command = await clipboard();
      expect(command).toMatch(/^curl -fsSL https:\/\/raw\.githubusercontent\.com\/MrWaip\/vpn-deck\/[a-f0-9]{40}\/install\.sh \| bash$/);
      await page.locator('[aria-controls="decky"]').click();
      await expect(page.locator("#desktop")).toBeHidden();
      await page.locator(".zip-box button").click();
      await expect.poll(clipboard).toBe("https://github.com/MrWaip/vpn-deck/releases/latest/download/vpn-deck.zip");

      await page.route("**/media/*.mp4", (route) => route.fulfill({ status: 404 }));
      await page.goto(harness.docs_url + variant.path);
      await expect(page.locator("#desktop img.demo")).toHaveAttribute("src", /konsole\.gif$/);
      await page.locator(".play").click();
      await expect(page.locator("dialog img.demo:visible")).toHaveAttribute("src", /demo\.gif$/);
      await page.locator("dialog select").selectOption({ index: 1 });
      await expect(page.locator("dialog img.demo:visible")).toHaveAttribute("src", /machine\.gif$/);
      expect(consoleErrors).toEqual([]);
    });
  }
});
