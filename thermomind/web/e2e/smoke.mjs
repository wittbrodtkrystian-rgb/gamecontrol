// Smoke test E2E: uruchamia agenta w trybie DEMO (osobny katalog danych), serwuje zbudowany web/dist,
// przechodzi przez wszystkie strony na desktopie i telefonie, zbiera błędy konsoli i robi zrzuty ekranu.
// Użycie: npm run build && npm run e2e   (THERMOMIND_PYTHON — opcjonalna ścieżka do Pythona z agentem)
import { spawn } from "node:child_process";
import http from "node:http";
import { mkdirSync, mkdtempSync, rmSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const here = dirname(fileURLToPath(import.meta.url));
const web = resolve(here, "..");
const agentDir = resolve(web, "../agent");
const py = process.env.THERMOMIND_PYTHON ?? join(agentDir, process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python");
const port = 18765 + Math.floor(Math.random() * 1000);
const base = `http://127.0.0.1:${port}`;
const out = resolve(web, "test-results/e2e");
mkdirSync(out, { recursive: true });
const dataDir = mkdtempSync(join(tmpdir(), "tm-e2e-"));

const agent = spawn(py, ["-m", "thermomind_agent", "--demo", "--port", String(port), "--data-dir", dataDir, "--web-dist", resolve(web, "dist"), "--log-level", "warning"], { cwd: agentDir, stdio: ["ignore", "pipe", "pipe"] });
let agentLog = "";
agent.stdout.on("data", (d) => (agentLog += d));
agent.stderr.on("data", (d) => (agentLog += d));

const failures = [];
const check = (cond, msg) => { if (!cond) failures.push(msg); console.log(`${cond ? "  ok " : "  FAIL"} ${msg}`); };

async function waitHealthy() {
  for (let i = 0; i < 100; i++) {
    try { if ((await fetch(`${base}/api/health`)).ok) return; } catch { /* jeszcze nie słucha */ }
    await new Promise((r) => setTimeout(r, 200));
  }
  throw new Error(`Agent nie wystartował:\n${agentLog}`);
}

const ROUTES = ["/", "/doctor", "/blackbox", "/gaming", "/gaming?tab=lab", "/health", "/audio", "/remote", "/settings"];

try {
  await waitHealthy();
  // Bezpieczeństwo: API bez tokenu musi odmówić
  check((await fetch(`${base}/api/status`)).status === 401, "API bez tokenu → 401");
  // fetch() nie pozwala zmienić nagłówka Host — używamy node:http (ochrona przed DNS rebinding)
  const hostStatus = await new Promise((res, rej) => http.get({ host: "127.0.0.1", port, path: "/api/health", headers: { Host: "evil.example" } }, (r) => (r.resume(), res(r.statusCode))).on("error", rej));
  check(hostStatus === 403, "obcy nagłówek Host → 403");

  const browser = await chromium.launch();
  for (const vp of [{ name: "desktop", viewport: { width: 1440, height: 900 } }, { name: "mobile", viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true }]) {
    console.log(`\n[${vp.name}]`);
    const ctx = await browser.newContext({ locale: "pl-PL", viewport: vp.viewport, isMobile: vp.isMobile, hasTouch: vp.hasTouch, deviceScaleFactor: 1 });
    const page = await ctx.newPage();
    const errors = [];
    page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
    page.on("pageerror", (e) => errors.push(String(e)));

    await page.goto(base + "/");
    await page.waitForSelector("text=TRYB DEMO", { timeout: 10000 });
    check(true, "znacznik TRYB DEMO widoczny");
    await page.waitForTimeout(3500); // kilka próbek telemetrii
    check(await page.locator("text=AMD Ryzen 7 7800X3D (DEMO)").count() > 0, "dashboard pokazuje dane z adaptera DEMO");

    if (vp.name === "desktop") {
      // dostosowanie pulpitu: ukrycie i przywrócenie widżetu
      await page.getByRole("button", { name: "Dostosuj" }).click();
      await page.getByRole("button", { name: "Ukryj widżet" }).first().click();
      check(await page.locator("text=Ukryte widżety").count() === 1, "ukrycie widżetu");
      await page.getByRole("button", { name: "Przywróć układ" }).click();
      await page.getByRole("button", { name: "Gotowe" }).click();
      // Gaming Lab → scenariusz mikroprzycięć → AI Doctor
      await page.goto(base + "/gaming?tab=lab");
      await page.getByRole("button", { name: "Uruchom scenariusz" }).nth(2).click();
      await page.waitForTimeout(500);
      check(await page.locator("text=Aktywny").count() > 0, "scenariusz demo uruchomiony");
      await page.waitForTimeout(8000);
      await page.goto(base + "/doctor");
      await page.waitForSelector("article", { timeout: 15000 }).catch(() => null);
      check(await page.locator("article").count() > 0, "AI Doctor zwraca diagnozy dla scenariusza");
      // Black Box: ręczny incydent
      await page.goto(base + "/blackbox");
      await page.getByPlaceholder(/Opis/).fill("test e2e");
      await page.getByRole("button", { name: "Zapisz incydent" }).first().click();
      await page.waitForSelector("text=Raport incydentu", { timeout: 10000 }).catch(() => null);
      check(await page.locator("text=Raport incydentu").count() > 0, "incydent zapisany z raportem");
      // przełączenie języka
      await page.goto(base + "/settings");
      await page.getByRole("radio", { name: "English" }).click();
      check(await page.locator("h1", { hasText: "Settings" }).count() === 1, "przełączenie języka na EN");
      await page.getByRole("radio", { name: "Polski" }).click();
    }

    for (const r of ROUTES) {
      await page.goto(base + r);
      await page.waitForTimeout(r === "/" ? 2500 : 1200);
      const name = `${vp.name}-${r === "/" ? "dashboard" : r.slice(1).replace(/[?=/]/g, "-")}.png`;
      await page.screenshot({ path: join(out, name), fullPage: true });
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      check(overflow <= 1, `${r}: brak poziomego przewijania (${overflow}px)`);
    }
    for (const th of ["dark", "light"]) {
      await page.goto(base + "/");
      await page.evaluate((t) => localStorage.setItem("tm.theme", t), th);
      await page.reload();
      await page.waitForTimeout(2500);
      await page.screenshot({ path: join(out, `${vp.name}-dashboard-${th}.png`), fullPage: true });
    }
    await page.evaluate(() => localStorage.setItem("tm.theme", "glass"));
    check(errors.length === 0, `brak błędów konsoli${errors.length ? ": " + errors.slice(0, 5).join(" | ") : ""}`);
    await ctx.close();
  }
  await browser.close();
} catch (e) {
  failures.push(String(e));
  console.error(e);
} finally {
  agent.kill("SIGINT");
  await new Promise((r) => setTimeout(r, 1500));
  rmSync(dataDir, { recursive: true, force: true });
}

console.log(`\nZrzuty ekranu: ${out}`);
if (failures.length) {
  console.error(`\n${failures.length} niepowodzeń:\n - ${failures.join("\n - ")}`);
  process.exit(1);
}
console.log("\nSmoke test: OK");
