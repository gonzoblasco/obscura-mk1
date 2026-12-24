/**
 * Headless verification of the OBSCURA scroll cinematic.
 *
 * Checks the things that silently break in a scrub site:
 *   1. the loader reaches 100% and actually unlocks scroll
 *   2. each scrub chapter paints a *different* frame as it scrolls
 *   3. reassembly runs the explosion sequence backwards
 *   4. callouts appear, then the spectral flare
 *   5. zero console errors / failed requests
 *   6. the reduced-motion and mobile fallback swaps to video
 *
 * Usage: node verify.mjs [baseUrl]
 */
import { chromium } from "playwright";
import { mkdirSync } from "node:fs";

const BASE = process.argv[2] || "http://127.0.0.1:4173";
const SHOTS = "assets/verify";
mkdirSync(SHOTS, { recursive: true });

let failures = 0;
const ok = (name, cond, detail = "") => {
  console.log(`${cond ? "PASS" : "FAIL"}  ${name}${detail ? "  " + detail : ""}`);
  if (!cond) failures++;
};

/** Read the integer frame the canvas is currently showing.
 *  The engine stores it on the chapter object, but a black-box check is more
 *  honest: hash the canvas pixels and compare across scroll positions. */
async function canvasHash(page) {
  return page.evaluate(() => {
    const c = document.getElementById("canvas");
    const ctx = c.getContext("2d");
    const { data } = ctx.getImageData(0, 0, c.width, c.height);
    let h = 2166136261;
    for (let i = 0; i < data.length; i += 4096) {
      h ^= data[i];
      h = Math.imul(h, 16777619);
    }
    return h >>> 0;
  });
}

/**
 * Scroll, then wait until the painted frame stops changing.
 *
 * A fixed timeout is a guess, and a guess fails exactly when the machine is
 * busy — which is when CI runs. Waiting on the observable condition (the canvas
 * hash is stable across two samples) makes the suite deterministic instead of
 * usually-green.
 */
async function scrollTo(page, y) {
  await page.evaluate((target) => {
    if (window.__lenis) window.__lenis.scrollTo(target, { immediate: true });
    else window.scrollTo(0, target);
  }, y);

  let prev = -1;
  let stable = 0;
  for (let i = 0; i < 40; i++) {
    await page.waitForTimeout(90);
    const h = await canvasHash(page);
    if (h === prev) {
      stable++;
      if (stable >= 2) return;      // two consecutive identical samples
    } else {
      stable = 0;
      prev = h;
    }
  }
}

const browser = await chromium.launch();

// ─────────────────────────────── desktop scrub ───────────────────────────────
{
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const errors = [];
  const failed = [];
  page.on("console", (m) => {
    if (m.type() === "error") errors.push(m.text());
  });
  page.on("pageerror", (e) => errors.push("pageerror: " + e.message));
  page.on("requestfailed", (r) => failed.push(r.url()));

  await page.goto(BASE + "/index.html", { waitUntil: "load" });

  // 1 — loader
  const unlocked = await page
    .waitForFunction(
      () => document.body.classList.contains("is-locked") === false,
      { timeout: 120000 }
    )
    .then(() => true)
    .catch(() => false);
  ok("loader unlocks scroll", unlocked);

  const pct = await page.textContent("#loaderPct");
  ok("loader reaches 100", pct.trim() === "100", `got "${pct}"`);

  // the loader fades with a 0.9s transition, so `visibility` only flips at the
  // end of it; checking immediately after unlock reports a false failure
  await page.waitForTimeout(1400);
  const loaderHidden = await page.evaluate(
    () => getComputedStyle(document.getElementById("loader")).visibility === "hidden"
  );
  ok("loader is dismissed", loaderHidden);

  await page.exposeFunction("__noop", () => {});
  await page.evaluate(() => {
    // expose Lenis for deterministic scrolling in the harness
    window.__lenis = window.__lenisInstance || null;
  });

  const chapterTop = async (sel) =>
    page.evaluate((s) => {
      const el = document.querySelector(s);
      return el.getBoundingClientRect().top + window.scrollY;
    }, sel);

  const vh = 900;

  // 1b — the pinned stage must actually pin.
  //
  // This is the check that was missing, and its absence is why a broken build
  // passed 20/20: frame changes are computed from getBoundingClientRect, so a
  // stage that scrolls off instead of sticking still reports changing progress
  // and still "scrubs". The visual result is text sliding away mid-chapter,
  // which reads as unreadable text. `position: sticky` silently stops working
  // if ANY ancestor gets overflow or contain, so it needs its own assertion.
  const pinChecks = [];
  for (const [sel, frac] of [
    ["#hero", 0.45],
    ["#explosion", 0.45],
    ["#reassembly", 0.45],
    ["#macro", 0.45],
  ]) {
    const st = await page.evaluate(
      ({ s, f }) => {
        const el = document.querySelector(s);
        const top = el.getBoundingClientRect().top + window.scrollY;
        const span = el.getBoundingClientRect().height - window.innerHeight;
        return { top, span, y: top + span * f };
      },
      { s: sel, f: frac }
    );
    await scrollTo(page, st.y);
    const pinned = await page.evaluate((s) => {
      const stage = document.querySelector(s + " .chapter__stage");
      const r = stage.getBoundingClientRect();
      return { top: Math.round(r.top), pos: getComputedStyle(stage).position };
    }, sel);
    pinChecks.push({ sel, ...pinned });
  }
  for (const p of pinChecks) {
    ok(
      `${p.sel} stage stays pinned`,
      p.pos === "sticky" && Math.abs(p.top) <= 2,
      `position=${p.pos} top=${p.top}`
    );
  }

  // 2 — hero scrubs
  const heroTop = await chapterTop("#hero");
  await scrollTo(page, heroTop);
  const h0 = await canvasHash(page);
  await scrollTo(page, heroTop + vh * 0.8);
  const h1 = await canvasHash(page);
  await scrollTo(page, heroTop + vh * 1.5);
  const h2 = await canvasHash(page);
  ok("hero scrub changes frames", new Set([h0, h1, h2]).size >= 2,
     `hashes ${h0},${h1},${h2}`);
  await page.screenshot({ path: `${SHOTS}/01-hero.png` });

  // 3 — explosion advances in one direction
  const exTop = await chapterTop("#explosion");
  const exSpan = await page.evaluate(() => {
    const el = document.querySelector("#explosion");
    return el.getBoundingClientRect().height - window.innerHeight;
  });
  await scrollTo(page, exTop + exSpan * 0.15);
  const e1 = await canvasHash(page);
  await scrollTo(page, exTop + exSpan * 0.55);
  const e2 = await canvasHash(page);
  await scrollTo(page, exTop + exSpan * 0.92);
  const e3 = await canvasHash(page);
  ok("explosion scrub changes frames", new Set([e1, e2, e3]).size === 3);
  await page.screenshot({ path: `${SHOTS}/02-explosion-mid.png` });

  // 4 — callouts
  const calloutsIn = await page.evaluate(
    () => document.querySelectorAll(".callout.is-in").length
  );
  ok("callouts appear during explosion", calloutsIn >= 3, `${calloutsIn}/4 visible`);

  const spectralOpacity = await page.evaluate(
    () => parseFloat(getComputedStyle(document.getElementById("spectral")).opacity)
  );
  ok("spectral flare appears", spectralOpacity > 0.2, `opacity ${spectralOpacity}`);
  await page.screenshot({ path: `${SHOTS}/03-explosion-late.png` });

  // 5 — reassembly scrubs backwards through the SAME sequence
  const reTop = await chapterTop("#reassembly");
  const reSpan = await page.evaluate(() => {
    const el = document.querySelector("#reassembly");
    return el.getBoundingClientRect().height - window.innerHeight;
  });
  await scrollTo(page, reTop + reSpan * 0.10);
  const r0 = await canvasHash(page);
  await scrollTo(page, reTop + reSpan * 0.55);
  const r1 = await canvasHash(page);
  await scrollTo(page, reTop + reSpan * 0.95);
  const r2 = await canvasHash(page);
  ok("reassembly scrub changes frames", new Set([r0, r1, r2]).size === 3);

  const lineIn = await page.evaluate(
    () => document.querySelector("#reassemblyLine").classList.contains("is-in")
  );
  ok("reassembly line reveals", lineIn);
  await page.screenshot({ path: `${SHOTS}/04-reassembly.png` });

  // 6 — macro
  const macTop = await chapterTop("#macro");
  const macSpan = await page.evaluate(() => {
    const el = document.querySelector("#macro");
    return el.getBoundingClientRect().height - window.innerHeight;
  });
  await scrollTo(page, macTop + macSpan * 0.2);
  const m0 = await canvasHash(page);
  await scrollTo(page, macTop + macSpan * 0.8);
  const m1 = await canvasHash(page);
  ok("macro scrub changes frames", m0 !== m1);
  await page.screenshot({ path: `${SHOTS}/05-macro.png` });

  // 7 — specs + cta reveal
  const ctaTop = await chapterTop("#cta");
  await scrollTo(page, ctaTop);
  const ctaVisible = await page.evaluate(() => {
    const el = document.querySelector(".cta__title");
    return el.classList.contains("is-in");
  });
  ok("CTA title reveals", ctaVisible);
  await page.screenshot({ path: `${SHOTS}/06-cta.png` });

  // 8 — console hygiene
  // 404s on frames are a *render completeness* problem, not a code problem, and
  // are reported separately so the two never get confused
  const frame404 = errors.filter((e) => e.includes("404"));
  const otherErrors = errors.filter((e) => !e.includes("404"));
  ok("no console errors", otherErrors.length === 0, otherErrors.slice(0, 3).join(" | "));
  ok("all frames present on server", frame404.length === 0,
     `${frame404.length} 404(s)`);
  const realFailed = failed.filter((u) => !u.includes("favicon"));
  ok("no failed requests", realFailed.length === 0, realFailed.slice(0, 3).join(" | "));

  await page.close();
}

// ─────────────────────────────── reduced motion ───────────────────────────────
{
  const page = await browser.newPage({
    viewport: { width: 1440, height: 900 },
    reducedMotion: "reduce",
  });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(BASE + "/index.html", { waitUntil: "load" });
  await page.waitForTimeout(1500);

  const isFallback = await page.evaluate(() =>
    document.body.classList.contains("is-fallback")
  );
  ok("reduced motion swaps to video", isFallback);

  const videoShown = await page.evaluate(() => {
    const v = document.querySelector(".chapter--hero .chapter__video");
    return v && getComputedStyle(v).display === "block";
  });
  ok("fallback shows the video", videoShown);
  ok("reduced motion: no page errors", errors.length === 0, errors[0] || "");
  await page.screenshot({ path: `${SHOTS}/07-reduced-motion.png` });
  await page.close();
}

// ─────────────────────────────── mobile ───────────────────────────────
{
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(BASE + "/index.html", { waitUntil: "load" });
  await page.waitForTimeout(1500);

  const isFallback = await page.evaluate(() =>
    document.body.classList.contains("is-fallback")
  );
  ok("mobile swaps to video", isFallback);
  ok("mobile: no page errors", errors.length === 0, errors[0] || "");

  // Compare against the layout viewport, not innerWidth: inside a device
  // emulation innerWidth can report the visual viewport's scaled width and
  // produce a phantom overflow that a real phone never shows.
  const overflow = await page.evaluate(() => {
    const layout = document.documentElement.clientWidth;
    return document.documentElement.scrollWidth > layout + 1;
  });
  ok("mobile: no horizontal overflow", !overflow);
  await page.screenshot({ path: `${SHOTS}/08-mobile.png`, fullPage: false });
  await page.close();
}

await browser.close();

console.log(failures === 0 ? "\nALL CHECKS PASSED" : `\n${failures} CHECK(S) FAILED`);
process.exit(failures === 0 ? 0 : 1);
