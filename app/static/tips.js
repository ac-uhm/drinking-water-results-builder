// The app's one hover label (design brief, section 3), for every element with data-tip. It is drawn in a layer above
// the page, so no table, panel or scrolling box can cut it off, and long labels wrap. data-tip-at picks the side
// (start, end, below, left or right; above by default); a label that would leave the window moves back inside it.
// Without scripts, the CSS label in shared.css shows instead.
(() => {
  document.documentElement.classList.add("tips-on");
  const tip = document.createElement("div");
  tip.className = "tip";
  tip.setAttribute("role", "tooltip");
  tip.hidden = true;
  let current = null;
  const GAP = 8;
  const EDGE = 8;

  function hide() {
    tip.hidden = true;
    current = null;
  }

  function show(el) {
    const text = el.getAttribute("data-tip");
    if (!text) { hide(); return; }
    current = el;
    // Inside an open dialog the label goes into the dialog, which sits above the page
    (el.closest("dialog[open]") || document.body).appendChild(tip);
    tip.textContent = text;
    tip.hidden = false;
    const r = el.getBoundingClientRect();
    const t = tip.getBoundingClientRect();
    const at = el.getAttribute("data-tip-at") || "";
    let x = r.left + r.width / 2 - t.width / 2;
    let y = r.top - GAP - t.height;
    if (at === "start") x = r.left;
    if (at === "end") x = r.right - t.width;
    if (at === "below") y = r.bottom + GAP;
    if (at === "left" || at === "right") {
      y = r.top + r.height / 2 - t.height / 2;
      x = at === "left" ? r.left - GAP - t.width : r.right + GAP;
      if (x < EDGE) x = r.right + GAP;  // no room on the left: the other side
      if (x + t.width > window.innerWidth - EDGE) x = r.left - GAP - t.width;
    }
    if (y < EDGE) y = r.bottom + GAP;  // no room above: below
    if (y + t.height > window.innerHeight - EDGE) y = r.top - GAP - t.height;
    x = Math.min(Math.max(EDGE, x), window.innerWidth - t.width - EDGE);
    y = Math.min(Math.max(EDGE, y), window.innerHeight - t.height - EDGE);
    tip.style.left = `${Math.round(x)}px`;
    tip.style.top = `${Math.round(y)}px`;
  }

  document.addEventListener("pointerover", (e) => {
    const el = e.target.closest("[data-tip]");
    if (el === current) return;
    if (el) show(el); else hide();
  });
  document.addEventListener("focusin", (e) => {
    const el = e.target.closest("[data-tip]");
    if (el && el.matches(":focus-visible")) show(el);
  });
  document.addEventListener("focusout", hide);
  document.addEventListener("pointerdown", hide);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") hide(); });
  document.documentElement.addEventListener("pointerleave", hide);
  window.addEventListener("scroll", hide, true);
  window.addEventListener("resize", hide);
})();
