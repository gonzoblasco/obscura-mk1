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
// Discover every text node that is actually visible, instead of keeping a
// selector list per project. A hardcoded list only audits the page it was
// written for, and silently audits nothing when the markup changes.
const targets = await page.evaluate(() => {
  const out = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const seen = new Set();
  let node;
  while ((node = walker.nextNode())) {
    const text = (node.textContent || "").replace(/\s+/g, " ").trim();
    if (text.length < 2) continue;
    const el = node.parentElement;
    if (!el || seen.has(el)) continue;
    const cs = getComputedStyle(el);
    if (cs.display === "none" || cs.visibility === "hidden") continue;
    const r = el.getBoundingClientRect();
    if (r.width < 4 || r.height < 4) continue;
    seen.add(el);
    out.push({
      base: null,
      idx: null,
      path: (() => {
        const parts = [];
        let n = el;
        while (n && n !== document.body && parts.length < 4) {
          let p = n.tagName.toLowerCase();
          if (n.id) p += "#" + n.id;
          else if (n.className && typeof n.className === "string") {
            const c = n.className.trim().split(/\s+/)[0];
            if (c) p += "." + c;
          }
          parts.unshift(p);
          n = n.parentElement;
        }
        return parts.join(" > ");
      })(),
      text: text.slice(0, 30),
      color: cs.color,
      fontSize: parseFloat(cs.fontSize),
      fontWeight: cs.fontWeight,
      opacity: parseFloat(cs.opacity),
      el,
    });
  }
  return out.map((t, i) => {
    // tag for later lookup; elements are addressed by index in document order
    t.node = i;
    return { ...t, el: undefined };
  });
});

// Tag every visible text element once, so the audit never has to re-derive
// "the Nth text node". Index-based re-lookup was a real bug: scrollIntoView
// changes layout, and the Nth text node after the scroll is not the same node
// as before it, so a measurement could be attributed to the wrong line.
const count = await page.evaluate(() => {
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const seen = new Set();
  let n, i = 0;
  while ((n = walker.nextNode())) {
    const txt = (n.textContent || "").replace(/\s+/g, " ").trim();
    if (txt.length < 2) continue;
    const el = n.parentElement;
    if (!el || seen.has(el)) continue;
    const cs = getComputedStyle(el);
    if (cs.display === "none" || cs.visibility === "hidden") continue;
    const r = el.getBoundingClientRect();
    if (r.width < 4 || r.height < 4) continue;
    seen.add(el);
    el.setAttribute("data-audit-id", String(i++));
  }
  return i;
});

// Scroll the whole document once so that scroll-driven opacity states settle,
// then let the smooth-scroll library stop before measuring anything.
const docHeight = await page.evaluate(() => document.documentElement.scrollHeight);
for (let y = 0; y < docHeight; y += 900) {
  await page.evaluate((v) => {
    if (window.__lenis) window.__lenis.scrollTo(v, { immediate: true });
    else window.scrollTo(0, v);
  }, y);
  await page.waitForTimeout(120);
}
await page.waitForTimeout(600);

let failures = 0;
let checks = 0;
const rows = [];

for (let i = 0; i < count; i++) {
  const sel = `[data-audit-id="${i}"]`;
  const found = await page.evaluate((s) => {
    const el = document.querySelector(s);
    if (!el) return null;
    const cs = getComputedStyle(el);
    if (parseFloat(cs.opacity) < 0.15) return null;
    el.scrollIntoView({ block: "center" });
    return {
      color: cs.color,
      fontSize: parseFloat(cs.fontSize),
      fontWeight: cs.fontWeight,
      text: (el.textContent || "").replace(/\s+/g, " ").trim().slice(0, 30),
      path: el.tagName.toLowerCase() +
        (el.className && typeof el.className === "string" && el.className.trim()
          ? "." + el.className.trim().split(/\s+/).filter(c => !c.startsWith("audit")).join(".")
          : ""),
    };
  }, sel);
  if (!found) continue;

  // let the scroll land, then re-read the box for THIS element only
  await page.waitForTimeout(260);
  const box = await page.evaluate((s) => {
    const el = document.querySelector(s);
    if (!el) return null;
    const r = el.getBoundingClientRect();
    if (r.bottom < 0 || r.top > window.innerHeight) return null;
    if (r.width < 2 || r.height < 2) return null;
    const x = Math.max(0, Math.round(r.left));
    const y = Math.max(0, Math.round(r.top));
    return {
      x, y,
      width: Math.min(Math.round(r.width), window.innerWidth - x),
      height: Math.min(Math.round(r.height), window.innerHeight - y),
    };
  }, sel);
  if (!box || box.width < 2 || box.height < 2) continue;

  await page.addStyleTag({ content: `${sel}, ${sel} * { color: transparent !important; text-shadow: none !important; }` });
  const shot = await page.screenshot({ clip: box });
  await page.addStyleTag({ content: `${sel}, ${sel} * { color: revert !important; text-shadow: revert !important; }` });

  const lum = await page.evaluate(async (b64) => {
    const img = new Image();
    img.src = "data:image/png;base64," + b64;
    await img.decode();
    const c = document.createElement("canvas");
    c.width = img.width; c.height = img.height;
    const ctx = c.getContext("2d");
    ctx.drawImage(img, 0, 0);
    const d = ctx.getImageData(0, 0, c.width, c.height).data;
    const s2l = (v) => { const s = v / 255; return s <= 0.04045 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4); };
    let sum = 0, n = 0; const lums = [];
    for (let k = 0; k < d.length; k += 4) {
      const L = 0.2126 * s2l(d[k]) + 0.7152 * s2l(d[k + 1]) + 0.0722 * s2l(d[k + 2]);
      sum += L; lums.push(L); n++;
    }
    lums.sort((a, b) => a - b);
    return { mean: sum / n, p90: lums[Math.floor(n * 0.9)] };
  }, shot.toString("base64"));

  const fg = parseRGB(found.color);
  const fgLum = relLum([fg.r, fg.g, fg.b]);
  const bgMean = lum.mean;
  const composite = fg.a * fgLum + (1 - fg.a) * bgMean;
  const crVsMean = ratio(composite, bgMean);
  const crVsP90 = ratio(composite, lum.p90);

  const isLarge =
    found.fontSize >= LARGE_PX ||
    (parseFloat(found.fontWeight) >= 700 && found.fontSize >= LARGE_BOLD_PX);
  const required = isLarge ? 3.0 : 4.5;
  const tiny = found.fontSize < 12;

  checks++;
  const pass = crVsMean >= required && !tiny;
  if (!pass) failures++;
  rows.push({
    pass, sel: found.path, px: found.fontSize, ratio: crVsMean, p90: crVsP90,
    required, tiny, text: found.text,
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
