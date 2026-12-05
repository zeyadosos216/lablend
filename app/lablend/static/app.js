// LabLend UI behaviour: toasts, staggered entrances, loading buttons, count-up
// numbers, photo drop zone with preview, copy-to-clipboard and print.
// Progressive enhancement only: every page still works with JavaScript off.
(() => {
  "use strict";
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // Staggered entrance: give each child of .stagger its position as --i.
  document.querySelectorAll(".stagger").forEach((list) => {
    [...list.children].forEach((child, i) => child.style.setProperty("--i", Math.min(i, 14)));
  });

  // Toasts: auto-dismiss after 6 s (paused while hovered), or on the close button.
  const dismiss = (toast) => {
    if (toast.classList.contains("leaving")) return;
    toast.classList.add("leaving");
    toast.addEventListener("animationend", () => toast.remove(), { once: true });
    if (reduceMotion) toast.remove();
  };
  document.querySelectorAll(".toast").forEach((toast) => {
    let remaining = 6000, started = Date.now(), timer = setTimeout(() => dismiss(toast), remaining);
    toast.addEventListener("mouseenter", () => { clearTimeout(timer); remaining -= Date.now() - started; });
    toast.addEventListener("mouseleave", () => { started = Date.now(); timer = setTimeout(() => dismiss(toast), Math.max(remaining, 800)); });
    toast.querySelector(".toast-close")?.addEventListener("click", () => dismiss(toast));
  });

  // Show a spinner on the button that submitted a form (prevents double submits).
  document.addEventListener("submit", (event) => {
    const form = event.target;
    if (form.hasAttribute("data-no-loading")) return;
    const button = event.submitter || form.querySelector("button");
    if (!button) return;
    if (button.classList.contains("loading")) { event.preventDefault(); return; }
    button.classList.add("loading");
    button.setAttribute("aria-busy", "true");
  });
  // Restore buttons when the page is shown again from the back/forward cache.
  window.addEventListener("pageshow", (e) => {
    if (e.persisted) document.querySelectorAll("button.loading").forEach((b) => b.classList.remove("loading"));
  });

  // Count-up animation for dashboard numbers.
  document.querySelectorAll("[data-count]").forEach((el) => {
    const target = parseInt(el.dataset.count, 10) || 0;
    if (reduceMotion || target === 0) return;
    const duration = 900, start = performance.now();
    const step = (now) => {
      const t = Math.min((now - start) / duration, 1);
      el.textContent = Math.round(target * (1 - Math.pow(1 - t, 3)));
      if (t < 1) requestAnimationFrame(step);
    };
    el.textContent = "0";
    requestAnimationFrame(step);
  });

  // Photo drop zone: highlight while dragging, show a preview of the chosen image.
  document.querySelectorAll(".dropzone").forEach((zone) => {
    const input = zone.querySelector("input[type=file]");
    const text = zone.querySelector(".dz-text");
    ["dragenter", "dragover"].forEach((type) => zone.addEventListener(type, (e) => { e.preventDefault(); zone.classList.add("over"); }));
    ["dragleave", "drop"].forEach((type) => zone.addEventListener(type, () => zone.classList.remove("over")));
    zone.addEventListener("drop", (e) => {
      e.preventDefault();
      if (e.dataTransfer?.files?.length) { input.files = e.dataTransfer.files; input.dispatchEvent(new Event("change")); }
    });
    input.addEventListener("change", () => {
      const file = input.files?.[0];
      zone.querySelector("img.preview")?.remove();
      if (!file) { text.hidden = false; return; }
      const img = document.createElement("img");
      img.className = "preview";
      img.alt = "Preview of " + file.name;
      img.src = URL.createObjectURL(file);
      text.hidden = true;
      zone.appendChild(img);
    });
  });

  // Copy-to-clipboard buttons: <button data-copy="#selector">.
  document.querySelectorAll("[data-copy]").forEach((button) => {
    button.addEventListener("click", async () => {
      const source = document.querySelector(button.dataset.copy);
      const label = button.querySelector("span");
      try {
        await navigator.clipboard.writeText(source.textContent.trim());
        if (label) label.textContent = "Copied!";
      } catch {
        window.getSelection().selectAllChildren(source);   // fallback: select it for Ctrl+C
        if (label) label.textContent = "Press Ctrl+C";
      }
      setTimeout(() => { if (label) label.textContent = "Copy"; }, 2000);
    });
  });

  // Print buttons (QR label).
  document.querySelectorAll("[data-print]").forEach((b) => b.addEventListener("click", () => window.print()));
})();
