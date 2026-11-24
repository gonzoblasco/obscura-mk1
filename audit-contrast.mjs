/**
 * Real contrast audit.
 *
 * For every text node it measures the *actual* rendered backdrop — not the
 * assumed #050505 — by hiding all glyphs and screenshotting each element's box.
 * Over photography that distinction matters: the manifesto is set on top of a
 * lit brass camera, so its effective background is far brighter than the page.
 *
 * Reports WCAG 2.1 ratios plus the measured font size, and fails on:
 *   - ratio < 4.5 for body text, < 3.0 for large text (>= 24px, or >= 18.66px bold)
 *   - font size below 10px, which no tracked-out caps should ever be
 *
 * Usage: node audit-contrast.mjs [url]
 */
import { chromium } from "playwright";

const BASE = process.argv[2] || "http://127.0.0.1:4173";
const LARGE_PX = 24;
const LARGE_BOLD_PX = 18.66;

const srgbToLinear = (c) => {
  const s = c / 255;
  return s <= 0.04045 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
};
const relLum = ([r, g, b]) =>
  0.2126 * srgbToLinear(r) + 0.7152 * srgbToLinear(g) + 0.0722 * srgbToLinear(b);
const ratio = (l1, l2) => {
  const a = Math.max(l1, l2);
  const b = Math.min(l1, l2);
  return (a + 0.05) / (b + 0.05);
};

const parseRGB = (s) => {
  const m = s.match(/rgba?\(([^)]+)\)/);
  if (!m) return null;
  const p = m[1].split(/[,\s/]+/).filter(Boolean).map(Number);
  return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
};

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
await page.goto(BASE + "/index.html", { waitUntil: "load" });

// unlock: the loader must lift before anything is measurable
await page.waitForFunction(
  () => !document.body.classList.contains("is-locked"),
  { timeout: 180000 }
);
await page.waitForTimeout(900);

// Collect every visible text element on the page, chapter by chapter, because
// scrub copy changes opacity as you scroll and a hidden element cannot be
// audited meaningfully.
const targets = await page.evaluate(() => {
  const sel = [
    ".topbar__wordmark", ".topbar__overline", ".topbar__cta",
    ".hero__overline", ".hero__title", ".hero__sub", ".scroll-hint",
    ".manifesto__label", ".manifesto__line", ".manifesto__foot",
    ".explode__caption .overline", ".explode__caption .display",
    ".callout__text", ".reassembly__overline", ".reassembly__line",
    ".macro__copy .overline", ".macro__note", ".macro__engrave",
    ".chapter--specs .overline", ".specs__title", ".specs dt", ".specs dd",
    ".chapter--cta .overline", ".cta__title", ".cta__input",
    ".cta__submit", ".cta__fine", ".footer span",
  ];
  const out = [];
  for (const s of sel) {
    document.querySelectorAll(s).forEach((el, i) => {
      const cs = getComputedStyle(el);
      const txt = (el.textContent || "").trim().slice(0, 34);
      if (!txt) return;
      out.push({
        // tag the element so later lookups are unambiguous valid selectors
        sel: s + (i ? `[${i}]` : ""),
        idx: i,
        base: s,
        text: txt,
        color: cs.color,
        fontSize: parseFloat(cs.fontSize),
        fontWeight: cs.fontWeight,
        letterSpacing: cs.letterSpacing,
      });
    });
  }
  return out;
});

// Bring each chapter into view so its sticky stage is actually painted.
const chapterOffsets = await page.evaluate(() => {
  const map = {};
  document.querySelectorAll("main section[id]").forEach((s) => {
    map[s.id] = s.getBoundingClientRect().top + window.scrollY;
  });
  return map;
});

const sectionFor = (sel) => {
  if (/topbar|loader/.test(sel)) return null;
  if (/hero/.test(sel)) return "hero";
  if (/manifesto/.test(sel)) return "manifesto";
  if (/callout|explode/.test(sel)) return "explosion";
  if (/reassembly/.test(sel)) return "reassembly";
  if (/macro/.test(sel)) return "macro";
  if (/specs/.test(sel)) return "specs";
  if (/cta|footer/.test(sel)) return "cta";
  return null;
};

// scroll position per chapter: mid-scrub for the pinned ones so callouts and
// the flare are at their steady state
// scroll offset, in viewport heights *inside the chapter*, at which each
// chapter's copy is at its steady state
const scrollPlan = {
  hero: 0.15,
  manifesto: 0.35,
  explosion: 1.9,
  reassembly: 1.6,
  macro: 1.9,
  specs: 0.1,
  cta: 0.1,
};

let failures = 0;
let checks = 0;
const rows = [];

for (const t of targets) {
  const sec = sectionFor(t.sel);
  if (sec) {
    const off = chapterOffsets[sec];
    if (off === undefined) continue;
    const target = off + (scrollPlan[sec] ?? 0) * 900;
    await page.evaluate((y) => {
      if (window.__lenis) window.__lenis.scrollTo(y, { immediate: true });
      else window.scrollTo(0, y);
    }, target);
    await page.waitForTimeout(900);
  }

  const box = await page.evaluate(({ base, idx }) => {
    const el = document.querySelectorAll(base)[idx];
    if (!el) return null;
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    if (r.width < 2 || r.height < 2) return null;
    if (parseFloat(cs.opacity) < 0.15) return null;
    const x = Math.max(0, Math.round(r.left));
    const y = Math.max(0, Math.round(r.top));
    return {
      x,
      y,
      width: Math.min(Math.round(r.width), 1440 - x),
      height: Math.min(Math.round(r.height), 900 - y),
    };
  }, { base: t.base, idx: t.idx });

  if (!box || box.width < 2 || box.height < 2) continue;

  // hide glyphs, screenshot the true backdrop
  await page.addStyleTag({ content: ".audit-hide, .audit-hide * { color: transparent !important; text-shadow: none !important; }" });
  await page.evaluate(({ base, idx }) =>
    document.querySelectorAll(base)[idx]?.classList.add("audit-hide"),
    { base: t.base, idx: t.idx });
  const shot = await page.screenshot({ clip: box });
  await page.evaluate(({ base, idx }) =>
    document.querySelectorAll(base)[idx]?.classList.remove("audit-hide"),
    { base: t.base, idx: t.idx });

  // mean luminance of the backdrop under the text
  const lum = await page.evaluate(async (b64) => {
    const img = new Image();
    img.src = "data:image/png;base64," + b64;
    await img.decode();
    const c = document.createElement("canvas");
    c.width = img.width;
    c.height = img.height;
    const ctx = c.getContext("2d");
    ctx.drawImage(img, 0, 0);
    const d = ctx.getImageData(0, 0, c.width, c.height).data;
    const s2l = (v) => {
      const s = v / 255;
      return s <= 0.04045 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
    };
    let sum = 0;
    let n = 0;
    const lums = [];
    for (let i = 0; i < d.length; i += 4) {
      const L = 0.2126 * s2l(d[i]) + 0.7152 * s2l(d[i + 1]) + 0.0722 * s2l(d[i + 2]);
      sum += L;
      lums.push(L);
      n++;
    }
    lums.sort((a, b) => a - b);
    return { mean: sum / n, p90: lums[Math.floor(n * 0.9)] };
  }, shot.toString("base64"));

  // effective text colour over that backdrop (alpha-composited)
  const fg = parseRGB(t.color);
  const bgMean = lum.mean;
  // composite: since we measured luminance directly, approximate the composite
  // by blending the text's own luminance with the backdrop's
  const fgLum = relLum([fg.r, fg.g, fg.b]);
  const composite = fg.a * fgLum + (1 - fg.a) * bgMean;
  const crVsMean = ratio(composite, bgMean);
  const crVsP90 = ratio(composite, lum.p90);

  const isLarge =
    t.fontSize >= LARGE_PX ||
    (parseFloat(t.fontWeight) >= 700 && t.fontSize >= LARGE_BOLD_PX);
  const required = isLarge ? 3.0 : 4.5;
  const tiny = t.fontSize < 10;

  checks++;
  const pass = crVsMean >= required && !tiny;
  if (!pass) failures++;
  rows.push({
    pass,
    sel: t.sel,
    px: t.fontSize,
    ratio: crVsMean,
    p90: crVsP90,
    required,
    tiny,
    text: t.text,
  });
}

await browser.close();

rows.sort((a, b) => a.ratio - b.ratio);
const pad = (s, n) => String(s).padEnd(n);
console.log(
  pad("", 3) + pad("ELEMENT", 34) + pad("PX", 6) + pad("RATIO", 8) + pad("WORST", 8) + pad("NEEDS", 7) + "TEXT"
);
for (const r of rows) {
  console.log(
    pad(r.pass ? "ok" : "FAIL", 5) +
      pad(r.sel, 34) +
      pad(r.px.toFixed(1), 6) +
      pad(r.ratio.toFixed(2), 8) +
      pad(r.p90.toFixed(2), 8) +
      pad(r.required.toFixed(1), 7) +
      (r.tiny ? "[TOO SMALL] " : "") +
      r.text
  );
}
console.log(
  `\n${checks - failures}/${checks} pass · ${failures} failing` +
    (rows.some((r) => r.tiny) ? " · some text under 10px" : "")
);
process.exit(failures === 0 ? 0 : 1);
