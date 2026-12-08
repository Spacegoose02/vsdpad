// Browser checks for the settings page: starts the app with pretend pads, then clicks through it in Chromium.
//   cd next && npm i --no-save playwright && npx playwright install chromium && node --test tests/browser/
// (CI: .github/workflows/settings-page.yml)
"use strict";
const { test, before, after } = require("node:test");
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const fs = require("node:fs"), os = require("node:os"), path = require("node:path");
const { chromium } = require("playwright");

const NEXT = path.resolve(__dirname, "..", "..");
const PORT = 18700 + Math.floor(Math.random() * 200);
const URL = `http://127.0.0.1:${PORT}/`;
const PY = process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");
let app, browser, data, logs = "";

async function waitUp(ms = 30000) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    try { if ((await fetch(URL)).ok) return; } catch (e) { /* not yet */ }
    await new Promise(r => setTimeout(r, 300));
  }
  throw new Error("the app didn't start:\n" + logs);
}

before(async () => {
  data = fs.mkdtempSync(path.join(os.tmpdir(), "vsdpad-browser-"));
  app = spawn(PY, ["run.py", "--simulate", "m18,xl,plus", "--no-tray", "--port", String(PORT), "--data", data], { cwd: NEXT });
  app.stdout.on("data", d => { logs += d; });
  app.stderr.on("data", d => { logs += d; });
  await waitUp();
  browser = await chromium.launch();
});

after(async () => {
  if (browser) await browser.close();
  if (app) app.kill();
  try { fs.rmSync(data, { recursive: true, force: true }); } catch (e) { /* Windows may still hold the log */ }
});

async function open(viewport = { width: 1300, height: 900 }) {
  const page = await browser.newPage({ viewport });
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("console", m => { if (m.type() === "error") errors.push(m.text()); });
  await page.goto(URL, { waitUntil: "networkidle" });
  await page.waitForSelector(".key");
  return { page, errors };
}
const TABS = ["keys", "devices", "profiles", "apps", "plugins", "themes", "settings"];
const state = page => page.evaluate(async () => (await api("/api/state")).config);

test("every tab opens without errors", async () => {
  const { page, errors } = await open();
  for (const t of TABS) {
    await page.click(`#tabs button[data-tab=${t}]`);
    await page.waitForTimeout(250);
    assert.ok(await page.locator("#main *").count() > 3, `${t} tab is empty`);
  }
  assert.deepEqual(errors, []);
  await page.close();
});

test("editing a key marks unsaved, Ctrl+S saves, Undo save brings it back", async () => {
  const { page, errors } = await open();
  await page.click('.key[data-slot="2"]');
  const label = page.locator("#editor label.f:has-text('Label') input").first();
  const before = await label.inputValue();
  await label.fill("Browser test");
  assert.equal(await page.title(), "● VSD Pad");
  assert.ok(await page.locator("#save.dirty").isVisible());
  await page.keyboard.press("Control+s");
  await page.waitForFunction(() => document.title === "VSD Pad");
  let cfg = await state(page);
  assert.equal(cfg.layouts[0].pages[0].keys["2"].label, "Browser test");
  await page.click("#undo");
  await page.waitForTimeout(800);
  cfg = await state(page);
  assert.equal(cfg.layouts[0].pages[0].keys["2"].label, before);
  assert.deepEqual(errors, []);
  await page.close();
});

test("unsaved edits make the browser ask before leaving", async () => {
  const { page } = await open();
  await page.click('.key[data-slot="3"]');
  await page.locator("#editor label.f:has-text('Label') input").first().fill("Not saved");
  const asks = () => page.evaluate(() => {   // what the browser's "Leave site?" question is based on
    const e = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(e);
    return e.defaultPrevented;
  });
  assert.ok(await asks(), "no 'leave page?' question with unsaved edits");
  await page.click("#save");
  await page.waitForFunction(() => document.title === "VSD Pad");
  assert.equal(await asks(), false, "asks even though everything is saved");
  await page.close();
});

test("a ready-made page is added and saves", async () => {
  const { page, errors } = await open();
  const n = (await state(page)).layouts[0].pages.length;
  await page.click("text=Ready-made page");
  await page.click('.tpl-grid .card:has-text("Music") button');
  await page.waitForSelector('.tabchip.sel:has-text("Music")');
  await page.click("#save");
  await page.waitForFunction(() => document.title === "VSD Pad");
  const cfg = await state(page);
  assert.equal(cfg.layouts[0].pages.length, n + 1);
  assert.equal(cfg.layouts[0].pages[n].name, "Music");
  assert.deepEqual(errors, []);
  await page.close();
});

test("the icon picker searches", async () => {
  const { page, errors } = await open();
  await page.click('.key[data-slot="1"]');
  await page.click("text=Choose icon…");
  await page.waitForSelector(".ipick-grid button");
  const all = await page.locator(".ipick-grid button").count();
  await page.fill(".ipick input[type=search]", "microphone");
  await page.waitForTimeout(300);
  const some = await page.locator(".ipick-grid button").count();
  assert.ok(some > 0 && some < all, `search didn't narrow (${all} -> ${some})`);
  await page.keyboard.press("Escape");
  assert.equal(await page.locator(".ipick").count(), 0);
  assert.deepEqual(errors, []);
  await page.close();
});

test("Stream Deck + dials have names", async () => {
  const { page } = await open();
  await page.click('.layoutbar .tabchip:has-text("Stream Deck +")');
  await page.waitForSelector('.rbtn[title="Dial 1: turn left"]');
  await page.click('.rbtn[title="Dial 1: press"]');
  assert.match(await page.locator("#editor h2").first().textContent(), /Dial 1: press/);
  await page.close();
});

test("nothing runs off the screen on a phone", async () => {
  const { page } = await open({ width: 390, height: 844 });
  for (const t of TABS) {
    await page.click(`#tabs button[data-tab=${t}]`);
    await page.waitForTimeout(250);
    const [sw, w] = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
    assert.ok(sw <= w + 1, `${t} tab is ${sw}px wide on a ${w}px screen`);
  }
  await page.close();
});
