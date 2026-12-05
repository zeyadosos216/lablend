// LabLend UI behaviour, ported from the Architex site and extended for the app.
// Progressive enhancement: every page works without JavaScript.
{
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;

  /* ---------- header: shrink on scroll + mobile menu ---------- */
  const hdr = $(".site-header");
  const onScroll = () => hdr?.classList.toggle("scrolled", scrollY > 8);
  addEventListener("scroll", onScroll, { passive: true }); onScroll();
  const mb = $(".menu-btn"), nav = $("#nav");
  mb?.addEventListener("click", () => { const o = nav.classList.toggle("open"); mb.setAttribute("aria-expanded", o); });

  /* ---------- reveal on scroll (cards, sections, drawn step icons) ---------- */
  const io = "IntersectionObserver" in window ? new IntersectionObserver(es => {
    es.forEach(en => { if (en.isIntersecting) { en.target.classList.add("in"); io.unobserve(en.target); } });
  }, { rootMargin: "0px 0px -6% 0px", threshold: .06 }) : null;
  $$(".reveal,.step,.pdp-media .art").forEach(el => io ? io.observe(el) : el.classList.add("in"));

  /* ---------- category tabs with sliding ink ---------- */
  const grid = $("[data-grid]"), tabs = $(".tabs"), ink = $(".tab-ink");
  const moveInk = b => { if (!ink || !b) return; ink.style.width = b.offsetWidth + "px"; ink.style.transform = `translateX(${b.offsetLeft}px)`; };
  const animateCards = () => {
    let n = 0;
    $$(".card", grid).forEach(c => { if (c.classList.contains("hide")) return; c.classList.remove("pop"); c.classList.add("in"); void c.offsetWidth; c.style.setProperty("--n", n++); c.classList.add("pop"); });
  };
  if (tabs && grid) {
    const on = () => $(".tab.is-on", tabs);
    moveInk(on()); addEventListener("resize", () => moveInk(on())); document.fonts?.ready.then(() => moveInk(on()));
    tabs.addEventListener("click", e => {
      const b = e.target.closest(".tab"); if (!b) return;
      $$(".tab", tabs).forEach(x => { x.classList.toggle("is-on", x === b); x.setAttribute("aria-pressed", x === b); });
      moveInk(b);
      const f = b.dataset.filter; let shown = 0;
      $$(".card", grid).forEach(c => { const s = f === "all" || c.dataset.cat === f; c.classList.toggle("hide", !s); if (s) shown++; });
      $$("[data-count]").forEach(x => x.textContent = shown);
      const url = new URL(location); f === "all" ? url.searchParams.delete("category") : url.searchParams.set("category", b.textContent.trim().toLowerCase());
      history.replaceState(null, "", url);
      animateCards();
    });
  }

  /* ---------- hero parallax ---------- */
  const art = $(".hero .villa");
  if (art && matchMedia("(hover:hover) and (prefers-reduced-motion:no-preference)").matches) {
    $(".hero").addEventListener("pointermove", e => {
      const r = e.currentTarget.getBoundingClientRect();
      const x = (e.clientX - r.left) / r.width - .5, y = (e.clientY - r.top) / r.height - .5;
      art.style.transform = `translate(${x * -14}px, ${y * -10}px)`;
    });
  }

  /* ---------- toasts: auto-dismiss after 5 s, pause while hovered ---------- */
  const dismiss = t => { if (t.classList.contains("leaving")) return; t.classList.add("leaving"); setTimeout(() => t.remove(), calm ? 0 : 450); };
  $$(".toast").forEach(t => {
    let left = 5000, start = Date.now(), timer = setTimeout(() => dismiss(t), left);
    t.addEventListener("mouseenter", () => { clearTimeout(timer); left -= Date.now() - start; });
    t.addEventListener("mouseleave", () => { start = Date.now(); timer = setTimeout(() => dismiss(t), Math.max(left, 900)); });
    $(".toast-close", t)?.addEventListener("click", () => dismiss(t));
  });

  /* ---------- loading state on submit (also blocks double submits) ---------- */
  document.addEventListener("submit", e => {
    const form = e.target;
    if (form.hasAttribute("data-no-loading")) return;
    const b = e.submitter || $("button", form);
    if (!b) return;
    if (b.classList.contains("loading")) { e.preventDefault(); return; }
    b.classList.add("loading"); b.setAttribute("aria-busy", "true");
  });
  addEventListener("pageshow", e => { if (e.persisted) $$(".loading").forEach(b => b.classList.remove("loading")); });

  /* ---------- count-up numbers on the dashboard ---------- */
  $$("[data-countup]").forEach(el => {
    const target = +el.dataset.countup || 0;
    if (calm || !target) return;
    const run = () => {
      const t0 = performance.now(), dur = 1000;
      const step = now => { const t = Math.min((now - t0) / dur, 1); el.textContent = Math.round(target * (1 - Math.pow(1 - t, 3))); if (t < 1) requestAnimationFrame(step); };
      el.textContent = "0"; requestAnimationFrame(step);
    };
    io ? new IntersectionObserver(([en], o) => { if (en.isIntersecting) { run(); o.disconnect(); } }).observe(el) : run();
  });

  /* ---------- smooth open/close for the "Return item" panel ---------- */
  $$(".return-panel").forEach(d => {
    $("summary", d).addEventListener("click", e => {
      e.preventDefault();
      if (d.open) { d.classList.remove("opened"); setTimeout(() => d.open = false, 420); }
      else { d.open = true; requestAnimationFrame(() => requestAnimationFrame(() => d.classList.add("opened"))); }
    });
  });

  /* ---------- photo drop zone with preview ---------- */
  $$(".dropzone").forEach(zone => {
    const input = $("input[type=file]", zone), text = $(".dz-text", zone);
    ["dragenter", "dragover"].forEach(t => zone.addEventListener(t, e => { e.preventDefault(); zone.classList.add("over"); }));
    ["dragleave", "drop"].forEach(t => zone.addEventListener(t, () => zone.classList.remove("over")));
    zone.addEventListener("drop", e => {
      e.preventDefault();
      if (e.dataTransfer?.files?.length) { input.files = e.dataTransfer.files; input.dispatchEvent(new Event("change")); }
    });
    input.addEventListener("change", () => {
      $("img.preview", zone)?.remove();
      const f = input.files?.[0];
      if (!f) { text.hidden = false; return; }
      const img = Object.assign(document.createElement("img"), { className: "preview", alt: "Preview of " + f.name, src: URL.createObjectURL(f) });
      text.hidden = true; zone.appendChild(img);
    });
  });

  /* ---------- copy to clipboard + print ---------- */
  $$("[data-copy]").forEach(b => b.addEventListener("click", async () => {
    const src = $(b.dataset.copy), label = $("span", b);
    try { await navigator.clipboard.writeText(src.textContent.trim()); if (label) label.textContent = "Copied"; }
    catch { getSelection().selectAllChildren(src); if (label) label.textContent = "Press Ctrl+C"; }
    setTimeout(() => { if (label) label.textContent = "Copy"; }, 2000);
  }));
  $$("[data-print]").forEach(b => b.addEventListener("click", () => print()));

  document.documentElement.classList.remove("no-js");
}
