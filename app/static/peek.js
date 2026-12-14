// The peek pop-up (D-156): a link with data-peek opens its page in a centred dialog, with the value's line boxed, so
// nobody leaves their task to check a source. It closes with Escape, a click outside or the close button; focus stays
// inside while it is open and goes back to the link after. Ctrl, Shift, Cmd and middle clicks still open the link.
(() => {
  const dialog = document.getElementById("peek");
  if (!dialog) return;
  const inner = dialog.querySelector(".peek-in");
  let opener = null;

  // The view scrolls so the boxed line sits in its middle, once the page picture has its size
  function centre() {
    const view = inner.querySelector(".peek-view");
    const page = inner.querySelector(".peek-page");
    if (!view || !page) return;
    const x = (parseFloat(page.dataset.fx) / 100) * page.offsetWidth;
    const y = (parseFloat(page.dataset.fy) / 100) * page.offsetHeight;
    view.scrollLeft = Math.max(0, x - view.clientWidth / 2);
    view.scrollTop = Math.max(0, y - view.clientHeight / 2);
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
    const img = inner.querySelector(".peek-page img");
    if (img) { if (img.complete) centre(); else img.addEventListener("load", centre, { once: true }); }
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
    if (opener) opener.focus();
    opener = null;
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
