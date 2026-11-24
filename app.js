/* ==========================================================================
   OBSCURA MK I — scroll cinematic engine

   The technique is a canvas image-sequence scrub, not WebGL. Each scrub chapter
   is a tall scroll runway; its visible stage is pinned, and the runway's scroll
   progress selects a frame. Frames are preloaded up front so that scrolling is
   pure `drawImage` — no decode stalls, no network during the performance.

   Scrub smoothing is a lerp toward the target frame *index*, and the canvas is
   repainted only when the integer frame actually changes.
   ========================================================================== */

(() => {
  "use strict";

  const REDUCED = window.matchMedia("(prefers-reduced-motion: reduce)");
  const MOBILE = window.matchMedia("(max-width: 767px)");

  const FRAME_COUNT = 150;
  const FRAMES = {
    orbit: (i) => `frames/orbit/frame_${pad(i)}.jpg`,
    explode: (i) => `frames/explode/frame_${pad(i)}.jpg`,
    macro: (i) => `frames/macro/frame_${pad(i)}.jpg`,
  };
  function pad(n) {
    return String(n).padStart(4, "0");
  }

  const canvas = document.getElementById("canvas");
  const stage = document.querySelector(".stage");
  const loader = document.getElementById("loader");
  const loaderBar = document.getElementById("loaderBar");
  const loaderPct = document.getElementById("loaderPct");

  const images = { orbit: [], explode: [], macro: [] };
  let ctx = null;
  let dpr = 1;
  let vw = 0;
  let vh = 0;

  /* ------------------------------------------------------------------ *
   * fallback: <768px or prefers-reduced-motion swaps the scrub for video
   * ------------------------------------------------------------------ */
  function useFallback() {
    return MOBILE.matches || REDUCED.matches;
  }

  function enterFallback() {
    document.body.classList.add("is-fallback");
    document.body.classList.remove("is-locked");
    loader.classList.add("is-done");
    document.querySelectorAll(".chapter__video").forEach((v) => {
      v.preload = "metadata";
      const p = v.play();
      if (p && p.catch) p.catch(() => {});
    });
    revealAll();
  }

  /* ------------------------------------------------------------------ *
   * preload — every frame, before scroll unlocks
   * ------------------------------------------------------------------ */
  function loadFrame(src) {
    return new Promise((resolve) => {
      const img = new Image();
      img.decoding = "async";
      img.onload = () => resolve(img);
      img.onerror = () => resolve(null); // a missing frame must not hang the loader
      img.src = src;
    });
  }

  async function preloadAll() {
    const jobs = [];
    for (const key of Object.keys(FRAMES)) {
      images[key] = new Array(FRAME_COUNT).fill(null);
      for (let i = 1; i <= FRAME_COUNT; i++) {
        jobs.push(
          loadFrame(FRAMES[key](i)).then((img) => {
            if (img) images[key][i - 1] = img;
            loaded++;
            onProgress();
          })
        );
      }
    }
    let loaded = 0;
    const total = Object.keys(FRAMES).length * FRAME_COUNT;
    let lastPct = -1;

    function onProgress() {
      const pct = Math.min(100, Math.round((loaded / total) * 100));
      if (pct === lastPct) return;
      lastPct = pct;
      loaderBar.style.width = pct + "%";
      loaderPct.textContent = String(pct);
    }

    await Promise.all(jobs);
  }

  /* ------------------------------------------------------------------ *
   * canvas sizing — cover-fit maths, device-pixel correct
   * ------------------------------------------------------------------ */
  function resize() {
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    vw = canvas.clientWidth;
    vh = canvas.clientHeight;
    canvas.width = Math.round(vw * dpr);
    canvas.height = Math.round(vh * dpr);

    // Every image in a sequence shares dimensions, so one cover-fit scale
    // computed from the first loaded frame is valid for the whole sequence.
    dirty = true;
  }

  function pickFrame(key, index) {
    const seq = images[key];
    if (!seq) return null;
    const i = Math.max(0, Math.min(FRAME_COUNT - 1, index));
    if (seq[i]) return seq[i];
    // walk outward so a single failed frame degrades to a neighbour
    for (let d = 1; d < FRAME_COUNT; d++) {
      if (seq[i - d]) return seq[i - d];
      if (seq[i + d]) return seq[i + d];
    }
    return null;
  }

  /**
   * Draw one frame with CSS `object-fit: cover` semantics, computed per frame
   * so a sequence whose frames differ slightly in aspect never letterboxes.
   */
  function drawCover(img) {
    if (!img) return;
    const iw = img.naturalWidth || img.width;
    const ih = img.naturalHeight || img.height;
    if (!iw || !ih) return;

    const cw = canvas.width;
    const ch = canvas.height;
    const scale = Math.max(cw / iw, ch / ih);
    const dw = iw * scale;
    const dh = ih * scale;
    const dx = (cw - dw) / 2;
    const dy = (ch - dh) / 2;

    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, cw, ch);
    ctx.drawImage(img, dx, dy, dw, dh);
  }

  /* ------------------------------------------------------------------ *
   * chapters — scroll progress to frame index
   * ------------------------------------------------------------------ */
  const chapters = [];

  function setupChapters() {
    document.querySelectorAll(".chapter[data-seq]").forEach((el) => {
      const stageEl = el.querySelector(".chapter__stage");
      chapters.push({
        el,
        stageEl,
        seq: el.dataset.seq,
        reverse: el.dataset.reverse === "true",
        // smoothing state
        target: 0,
        current: 0,
        lastDrawn: -1,
      });
    });
  }

  function progressOf(chapter) {
    const rect = chapter.el.getBoundingClientRect();
    const runway = rect.height - window.innerHeight;
    if (runway <= 0) return 0;
    // progress through the runway, clamped: 0 when the stage first pins,
    // 1 when it unpins
    return Math.min(1, Math.max(0, -rect.top / runway));
  }

  /* ------------------------------------------------------------------ *
   * copy reveals that ride the same scroll position
   * ------------------------------------------------------------------ */
  const heroTitle = document.getElementById("heroTitle");
  const heroLetters = document.querySelector(".hero__letters");
  const heroSubEl = document.getElementById("heroSub");
  const scrollHint = document.getElementById("scrollHint");
  const spectral = document.getElementById("spectral");
  const shade = document.getElementById("shade");
  const callouts = Array.from(document.querySelectorAll(".callout"));
  const reassemblyLine = document.getElementById("reassemblyLine");
  const macroNote = document.querySelector(".macro__note");
  const macroEngrave = document.getElementById("macroEngrave");
  const manifestoLines = Array.from(document.querySelectorAll(".manifesto__line"));
  const manifestoFoot = document.querySelector(".manifesto__foot");
  const spectralRays = buildSpectralRays();
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

  /** Build the spectral fan once: seven slivers leaving the prism's exit point,
   *  fanned over ~30 degrees. Generated rather than hand-written so the angles
   *  stay evenly spaced if the count changes. */
  function buildSpectralRays() {
    if (!spectral) return [];
    // anchor the fan on the prism's screen position in the explosion framing
    spectral.style.setProperty("--flare-x", "48.2%");
    spectral.style.setProperty("--flare-y", "32.2%");
    const COLORS = [
      "rgba(196, 32, 44, 0.85)",
      "rgba(228, 108, 24, 0.82)",
      "rgba(244, 208, 62, 0.78)",
      "rgba(104, 216, 132, 0.70)",
      "rgba(64, 148, 240, 0.76)",
      "rgba(96, 90, 226, 0.72)",
      "rgba(158, 84, 226, 0.68)",
    ];
    const rays = [];
    COLORS.forEach((color, i) => {
      const el = document.createElement("div");
      el.className = "spectral__ray";
      const spread = 34;                        // total fan, degrees
      const start = -16;                        // fan opening direction
      const angle = start + (spread * i) / (COLORS.length - 1);
      el.style.background =
        `linear-gradient(to right, ${color} 0%, ` +
        color.replace(/,\s*[\d.]+\)$/, ", 0)") +
        " 100%)";
      el.style.opacity = String(0.9 - Math.abs(i - 3) * 0.09);
      el.dataset.angle = String(angle);
      spectral.appendChild(el);
      rays.push(el);
    });
    return rays;
  }

  const heroChapter = document.getElementById("hero");
  const explodeChapter = document.getElementById("explosion");
  const reassemblyChapter = document.getElementById("reassembly");
  const macroChapter = document.getElementById("macro");

  function updateHeroCopy() {
    if (!heroChapter) return;
    const p = progressOf({ el: heroChapter });
    // letters start wide and tightened-down, then bloom apart as you leave
    const spread = 0.06 + p * 0.30;
    const fade = Math.max(0, 1 - p * 1.5);
    heroLetters.style.letterSpacing = spread + "em";
    heroLetters.style.textIndent = spread + "em";
    heroLetters.style.opacity = String(0.18 + fade * 0.82);
    if (heroSubEl) heroSubEl.style.opacity = String(Math.min(1, p * 3.2) * 0.85);
    if (scrollHint) scrollHint.style.opacity = String(Math.max(0, 1 - p * 5));
    if (heroTitle) heroTitle.style.transform = `translateY(${p * -3}vh)`;
  }

  function updateCallouts() {
    if (!explodeChapter) return;
    const p = progressOf({ el: explodeChapter });
    // each callout owns a slice of the explosion
    const thresholds = [0.26, 0.40, 0.54, 0.68];
    callouts.forEach((c, i) => {
      c.classList.toggle("is-in", p > thresholds[i]);
    });

    // the fan grows out of the prism as it clears the barrel, and breathes
    const t = Math.min(1, Math.max(0, (p - 0.5) / 0.34));
    if (spectral) spectral.style.opacity = String(t * 0.95);
    if (t > 0.01) {
      const beat = reduceMotion.matches ? 0 : Math.sin(p * 26) * 0.02;
      spectralRays.forEach((el, i) => {
        const angle = Number(el.dataset.angle) + beat * (i + 1) * 0.5;
        const len = 0.35 + t * (0.85 + (i % 3) * 0.08);
        el.style.transform = `rotate(${angle}deg) scaleX(${len})`;
      });
    }
  }

  function updateReassemblyCopy() {
    if (!reassemblyChapter) return;
    const p = progressOf({ el: reassemblyChapter });
    if (reassemblyLine) reassemblyLine.classList.toggle("is-in", p > 0.55);
  }

  function updateMacroCopy() {
    if (!macroChapter) return;
    const p = progressOf({ el: macroChapter });
    if (macroNote) macroNote.classList.toggle("is-in", p > 0.12);
    if (macroEngrave) macroEngrave.classList.toggle("is-in", p > 0.72);
  }

  /** Fade the photographic layer out once the story is over.
   *
   *  Specs and CTA are reading chapters: they are set in plain type, and the
   *  macro frame behind them is the *subject* of the previous chapter, not the
   *  backdrop for these. Ramping a black scrim keeps that decision explicit and
   *  reversible, instead of hiding text over a photograph and hoping. */
  function updateShade() {
    if (!shade) return;
    const specs = document.getElementById("specs");
    if (!specs) return;
    const rect = specs.getBoundingClientRect();
    // start fading as the specs chapter enters, fully dark by its midpoint
    const enter = 1 - Math.min(1, Math.max(0, rect.top / (window.innerHeight * 0.9)));
    shade.style.opacity = String(Math.min(1, enter * 1.15));
  }

  /* ------------------------------------------------------------------ *
   * reveal on intersection (manifesto, specs, cta)
   * ------------------------------------------------------------------ */
  function setupReveals() {
    const io = new IntersectionObserver(
      (entries) => {
        entries.forEach((e) => {
          if (e.isIntersecting) {
            e.target.classList.add("is-in");
            io.unobserve(e.target);
          }
        });
      },
      { threshold: 0.35, rootMargin: "0px 0px -8% 0px" }
    );
    document.querySelectorAll(".reveal").forEach((el) => io.observe(el));

    // the manifesto lines reveal one by one on their own observer, so a short
    // viewport still steps through them instead of dropping them in at once
    manifestoLines.forEach((line) => io.observe(line));
    if (manifestoFoot) io.observe(manifestoFoot);
  }

  function revealAll() {
    document.querySelectorAll(".reveal, .manifesto__line, .manifesto__foot")
      .forEach((el) => el.classList.add("is-in"));
  }

  /* ------------------------------------------------------------------ *
   * the render loop — one rAF, repaint only on frame change
   * ------------------------------------------------------------------ */
  let dirty = true;
  let running = false;
  let activeKeys = new Set();

  function frame() {
    if (!running) return;

    // which sequence is on screen right now?
    let active = null;
    for (const ch of chapters) {
      const rect = ch.el.getBoundingClientRect();
      const visible = rect.bottom > 0 && rect.top < window.innerHeight;
      if (visible) {
        active = ch;
        break;
      }
    }

    if (active) {
      active.target = progressOf(active);
      // lerp toward the target index: this is what makes the scrub feel weighted
      const targetIndex = (active.reverse ? 1 - active.target : active.target) * (FRAME_COUNT - 1);
      active.current += (targetIndex - active.current) * 0.14;
      const idx = Math.round(active.current);
      if (idx !== active.lastDrawn) {
        drawCover(pickFrame(active.seq, idx));
        active.lastDrawn = idx;
        dirty = false;
      }
    } else if (dirty) {
      // parked between chapters: hold the last frame, do not clear
      dirty = false;
    }

    updateHeroCopy();
    updateCallouts();
    updateReassemblyCopy();
    updateMacroCopy();
    updateShade();

    requestAnimationFrame(frame);
  }

  /* ------------------------------------------------------------------ *
   * smooth scroll (Lenis) + anchor scrolling
   * ------------------------------------------------------------------ */
  let lenis = null;

  function setupScroll() {
    if (typeof window.Lenis === "function") {
      lenis = new window.Lenis({
        duration: 1.15,
        easing: (t) => Math.min(1, 1.001 - Math.pow(2, -10 * t)),
        smoothWheel: true,
        wheelMultiplier: 1,
        touchMultiplier: 1.6,
      });
      window.__lenis = lenis;   // exposed for deterministic scrolling in tests
      lenis.on("scroll", () => { dirty = true; });
      const raf = (time) => {
        lenis.raf(time);
        requestAnimationFrame(raf);
      };
      requestAnimationFrame(raf);
    }

    document.querySelectorAll("[data-scroll-to]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = document.querySelector(btn.dataset.scrollTo);
        if (!target) return;
        if (lenis) lenis.scrollTo(target, { offset: 0 });
        else target.scrollIntoView({ behavior: "smooth" });
      });
    });
  }

  /* ------------------------------------------------------------------ *
   * CTA form — this is a fiction, so it says so rather than pretending
   * ------------------------------------------------------------------ */
  function setupForm() {
    const form = document.getElementById("ctaForm");
    const status = document.getElementById("ctaStatus");
    const input = document.getElementById("email");
    if (!form || !status || !input) return;

    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const value = input.value.trim();
      const valid = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(value);
      status.textContent = valid
        ? "Recorded. You will hear from us once, when a unit is finished."
        : "That address does not look right.";
      status.classList.add("is-in");
      if (valid) {
        input.value = "";
        input.blur();
      }
    });
  }

  /* ------------------------------------------------------------------ *
   * boot
   * ------------------------------------------------------------------ */
  async function boot() {
    if (useFallback()) {
      enterFallback();
      setupReveals();
      return;
    }

    document.body.classList.add("is-locked");
    ctx = canvas.getContext("2d", { alpha: false });
    resize();
    window.addEventListener("resize", resize, { passive: true });

    await preloadAll();

    loaderBar.style.width = "100%";
    loaderPct.textContent = "100";

    // one clean frame under the loader before it lifts, so the reveal is not
    // a flash of empty canvas
    drawCover(pickFrame("orbit", 0));
    stage.classList.add("is-live");

    setTimeout(() => {
      loader.classList.add("is-done");
      document.body.classList.remove("is-locked");
      if (lenis) lenis.start();
    }, 420);

    setupChapters();
    setupReveals();
    setupScroll();
    setupForm();

    running = true;
    requestAnimationFrame(frame);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
