// Takes screenshots of the LabLend web UI with headless Microsoft Edge (or Chrome)
// through the Chrome DevTools Protocol. No extra packages: Node 22+ only.
//
// Usage (PowerShell, stack running locally):
//   $env:DEMO_PASSWORD = "<demo password from .env>"
//   node scripts/ui-screenshots.mjs [BASE_URL] [OUT_DIR]
// Defaults: http://localhost:8000  docs/screenshots
import { spawn } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const BASE = process.argv[2] || "http://localhost:8000";
const OUT = process.argv[3] || "docs/screenshots";
const PASSWORD = process.env.DEMO_PASSWORD;
if (!PASSWORD) { console.error("Set DEMO_PASSWORD first (see .env)."); process.exit(1); }

const browsers = [
  "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  "C:/Program Files/Microsoft/Edge/Application/msedge.exe",
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
];
const exe = process.env.BROWSER || browsers.find(existsSync);
if (!exe) { console.error("No Edge or Chrome found; set BROWSER to its path."); process.exit(1); }

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const port = 9333;
const profile = mkdtempSync(join(tmpdir(), "lablend-shots-"));
const proc = spawn(exe, [`--headless=new`, `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`,
  "--no-first-run", "--hide-scrollbars", "--force-color-profile=srgb", "about:blank"], { stdio: "ignore" });

// ---- minimal CDP client ---------------------------------------------------------
let ws, nextId = 1;
const pending = new Map(), waiters = [];
async function connect() {
  for (let i = 0; i < 50; i++) {
    try {
      const pages = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
      const page = pages.find((p) => p.type === "page");
      if (page) {
        ws = new WebSocket(page.webSocketDebuggerUrl);
        await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
        ws.onmessage = ({ data }) => {
          const msg = JSON.parse(data);
          if (msg.id && pending.has(msg.id)) {
            const { resolve, reject } = pending.get(msg.id); pending.delete(msg.id);
            msg.error ? reject(new Error(msg.error.message)) : resolve(msg.result);
          } else if (msg.method) {
            for (const w of waiters.filter((w) => w.method === msg.method)) { waiters.splice(waiters.indexOf(w), 1); w.resolve(msg.params); }
          }
        };
        return;
      }
    } catch { /* browser still starting */ }
    await sleep(200);
  }
  throw new Error("Could not connect to the browser");
}
const send = (method, params = {}) => new Promise((resolve, reject) => {
  const id = nextId++; pending.set(id, { resolve, reject }); ws.send(JSON.stringify({ id, method, params }));
});
const once = (method) => new Promise((resolve) => waiters.push({ method, resolve }));
const evaluate = async (expression) => (await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true })).result.value;

async function go(path, settle = 1400) {
  const loaded = once("Page.loadEventFired");
  await send("Page.navigate", { url: path.startsWith("http") ? path : BASE + path });
  await loaded;
  await sleep(settle);              // let entrance animations finish
}
async function viewport(width, height, mobile = false) {
  await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile });
}
async function shot(name, { full = true, width = 1366, height = 860 } = {}) {
  await viewport(width, height, width < 600);
  if (full) {
    // Show everything that would appear while scrolling (scroll reveals, drawn icons).
    await evaluate(`document.querySelectorAll(".reveal,.step,.art").forEach(e => e.classList.add("in"))`);
    await sleep(1800);
    const { cssContentSize } = await send("Page.getLayoutMetrics");
    await viewport(width, Math.ceil(Math.max(height, cssContentSize.height)), width < 600);
    await sleep(250);
  }
  const { data } = await send("Page.captureScreenshot", { format: "png" });
  writeFileSync(join(OUT, `${name}.png`), Buffer.from(data, "base64"));
  await viewport(width, height, width < 600);
  console.log(`saved ${name}.png`);
}
async function login(email) {
  await send("Network.clearBrowserCookies");
  await go("/login", 300);
  const done = once("Page.loadEventFired");
  await evaluate(`(() => { const f = document.querySelector('form[action="/login"]');
    f.email.value = ${JSON.stringify(email)}; f.password.value = ${JSON.stringify(PASSWORD)}; f.submit(); })()`);
  await done;
}

// ---- the tour ----------------------------------------------------------------------
try {
  mkdirSync(OUT, { recursive: true });
  await connect();
  await send("Page.enable"); await send("Runtime.enable"); await send("Network.enable");
  await viewport(1366, 860);

  await go("/login", 4200);
  await shot("01-login", { full: false });

  await login("nour@lablend.test");
  await go("/equipment");
  await shot("02-equipment-list");
  await shot("02b-equipment-list-mobile", { width: 390, height: 844 });

  await go("/equipment?q=oscilloscope", 300);
  const scope = await evaluate(`document.querySelector(".card:not(.hide) h3 a")?.getAttribute("href")`);
  const tomorrow = await evaluate(`(() => { const d = new Date(Date.now() + 864e5); return d.toISOString().slice(0, 10); })()`);
  await go(`${scope}?start=${tomorrow}T10:00&end=${tomorrow}T12:00`);
  await shot("03-detail-unavailable");

  await go("/equipment?q=arduino", 300);
  const kit = await evaluate(`document.querySelector(".card:not(.hide) h3 a")?.getAttribute("href")`);
  await go(kit, 2000);
  await shot("04-detail-available-history");

  await go("/bookings");
  await evaluate(`(() => { const d = document.querySelector("details.return-panel"); if (d) { d.open = true; d.classList.add("opened"); } })()`);
  await sleep(500);
  await shot("05-my-bookings");

  await go("/tokens");
  await shot("06-api-tokens");

  await go("/assistant");
  await shot("08-assistant");

  // Optional: one real question to the agent (needs a model key on the server), so the
  // screenshot shows its tool calls. Set ASSISTANT_PROMPT to enable; it starts a new chat.
  if (process.env.ASSISTANT_PROMPT) {
    const reset = await evaluate(`!!document.querySelector('form[action="/assistant/reset"]')`);
    if (reset) {
      const done = once("Page.loadEventFired");
      await evaluate(`document.querySelector('form[action="/assistant/reset"]').submit()`);
      await done;
    }
    const answered = once("Page.loadEventFired");
    await evaluate(`(() => { const f = document.querySelector('form.chat-form');
      f.message.value = ${JSON.stringify(process.env.ASSISTANT_PROMPT)}; f.submit(); })()`);
    await answered;
    await sleep(1400);
    await shot("09-assistant-run");
  }

  await login("tech@lablend.test");
  await go("/tech", 1800);
  await shot("07-technician-dashboard");
} catch (err) {
  console.error("Screenshot tour failed:", err.message);
  process.exitCode = 1;
} finally {
  ws?.close();
  proc.kill();
  await sleep(500);
  try { rmSync(profile, { recursive: true, force: true }); } catch { /* profile still locked */ }
}
