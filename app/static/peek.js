// The peek pop-up (D-156): a link with data-peek opens its page in a centred dialog, with the value's line boxed, so
// nobody leaves their task to check a source. It closes with Escape, a click outside or the close button; focus stays
// inside while it is open and goes back to the link after. Ctrl, Shift, Cmd and middle clicks still open the link.
(() => {
  const dialog = document.getElementById("peek");
  if (!dialog) return;
  const inner = dialog.querySelector(".peek-in");
  let opener = null;

  // The page viewer (D-163). Zoom is relative to the pop-up's width: 100% fits the width. The page opens at the
  // zoom app/peek.py chose (a wide table zoomed on its boxes), with the boxed line in the middle of the view.
  const MIN = 1;
  const MAX = 4;
  const STEP = 1.25;
  let view = null;
  let page = null;
  let zoom = 1;

  function show(level, x, y) {
    // Zooms to level, keeping the point (x, y) of the view, in pixels from its corner, where it is
    const next = Math.min(MAX, Math.max(MIN, level));
    const ratio = next / zoom;
    const left = (view.scrollLeft + x) * ratio - x;
    const top = (view.scrollTop + y) * ratio - y;
    zoom = next;
    page.style.width = `${zoom * 100}%`;
    view.scrollLeft = left;
    view.scrollTop = top;
    inner.querySelector("[data-zoom-pct]").textContent = `${Math.round(zoom * 100)}%`;
    inner.querySelector('[data-zoom="out"]').disabled = zoom <= MIN;
    inner.querySelector('[data-zoom="in"]').disabled = zoom >= MAX;
  }
  const middle = () => [view.clientWidth / 2, view.clientHeight / 2];
  const zoomBy = (factor) => show(zoom * factor, ...middle());

  function centre() {
    const x = (parseFloat(page.dataset.fx) / 100) * page.offsetWidth;
    const y = (parseFloat(page.dataset.fy) / 100) * page.offsetHeight;
    view.scrollLeft = Math.max(0, x - view.clientWidth / 2);
    view.scrollTop = Math.max(0, y - view.clientHeight / 2);
  }

  function setUp() {
    view = inner.querySelector(".peek-view");
    page = inner.querySelector(".peek-page");
    if (!view || !page) return;
    zoom = parseFloat(page.dataset.zoomStart) || 1;
    show(zoom, 0, 0);
    const img = page.querySelector("img");
    if (img.complete) centre();
    else img.addEventListener("load", () => { if (page?.contains(img)) centre(); }, { once: true });
    inner.querySelectorAll("[data-zoom]").forEach((b) => b.addEventListener("click", () => {
      if (b.dataset.zoom === "fit") show(1, ...middle()); else zoomBy(b.dataset.zoom === "in" ? STEP : 1 / STEP);
    }));
    // Ctrl and the wheel, or a pinch on a trackpad, zoom around the pointer
    view.addEventListener("wheel", (e) => {
      if (!e.ctrlKey) return;
      e.preventDefault();
      const box = view.getBoundingClientRect();
      show(zoom * Math.exp(-e.deltaY * 0.002), e.clientX - box.left, e.clientY - box.top);
    }, { passive: false });
    // Dragging moves the page
    let drag = null;
    view.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      drag = { x: e.clientX, y: e.clientY, left: view.scrollLeft, top: view.scrollTop };
      view.setPointerCapture(e.pointerId);
      view.classList.add("dragging");
    });
    view.addEventListener("pointermove", (e) => {
      if (!drag) return;
      view.scrollLeft = drag.left - (e.clientX - drag.x);
      view.scrollTop = drag.top - (e.clientY - drag.y);
    });
    const stop = () => { drag = null; view.classList.remove("dragging"); };
    view.addEventListener("pointerup", stop);
    view.addEventListener("pointercancel", stop);
  }

  async function open(link) {
    if (dialog.open) return;
    let html;
    try {
      const response = await fetch(link.dataset.peek, { headers: { Accept: "text/html" } });
      if (!response.ok) throw new Error(String(response.status));
      html = await response.text();
    } catch {
      window.open(link.href, "_blank", "noopener");  // the page itself, if the pop-up can't be shown
      return;
    }
    opener = link;
    inner.innerHTML = html;
    dialog.showModal();
    inner.querySelector("[data-peek-close]").focus();
    setUp();
  }

  document.addEventListener("click", (e) => {
    const link = e.target.closest("a[data-peek]");
    if (!link || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    open(link);
  });
  dialog.addEventListener("click", (e) => {
    // The dialog fills with its inner box, so a click on the dialog itself is a click on the backdrop
    if (e.target === dialog || e.target.closest("[data-peek-close]")) dialog.close();
  });
  dialog.addEventListener("close", () => {
    inner.innerHTML = "";
    view = null;
    page = null;
    if (opener) opener.focus();
    opener = null;
  });
  // + and - zoom, 0 fits the width; the arrow keys move the page once it has focus
  dialog.addEventListener("keydown", (e) => {
    if (!view || !page || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === "+" || e.key === "=") { e.preventDefault(); zoomBy(STEP); }
    else if (e.key === "-" || e.key === "_") { e.preventDefault(); zoomBy(1 / STEP); }
    else if (e.key === "0") { e.preventDefault(); show(1, ...middle()); }
  });
  // Tab and Shift+Tab go round the pop-up's own controls
  dialog.addEventListener("keydown", (e) => {
    if (e.key !== "Tab") return;
    const stops = [...dialog.querySelectorAll("a[href], button, [tabindex]:not([tabindex='-1'])")];
    if (!stops.length) return;
    const first = stops[0];
    const last = stops[stops.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  });
})();
