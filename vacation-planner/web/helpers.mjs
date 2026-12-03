// Native popovers escape scroll containers and modal clipping; place them in
// viewport coordinates rather than guessing which direction each label faces.
export function installHelpers() {
  let active, pinned = false;
  const control = node => node?.closest?.(".help-toggle");
  function position() {
    if (!active) return;
    const { button, tip } = active;
    if (!button.isConnected || !tip.matches(":popover-open")) { hide(); return; }
    const v = window.visualViewport;
    const left = v?.offsetLeft ?? 0, top = v?.offsetTop ?? 0;
    const width = v?.width ?? document.documentElement.clientWidth, height = v?.height ?? innerHeight;
    const r = button.getBoundingClientRect(), gap = 8;
    tip.style.maxWidth = `min(19rem, ${Math.max(1,width-2*gap)}px)`;
    tip.style.maxHeight = `${Math.max(1,height-2*gap)}px`;
    const w = tip.offsetWidth, h = tip.offsetHeight;
    const clamp = (n,lo,hi) => Math.max(lo,Math.min(n,hi));
    tip.style.left = `${clamp(r.left+(r.width-w)/2,left+gap,left+width-w-gap)}px`;
    tip.style.top = `${clamp(r.top-h-gap >= top+gap ? r.top-h-gap : r.bottom+gap,top+gap,top+height-h-gap)}px`;
  }
  function hide() {
    if (!active) return;
    active.button.setAttribute("aria-expanded","false");
    active.tip.hidePopover(); active = null; pinned = false;
  }
  function show(button) {
    if (active?.button === button) return;
    hide();
    const tip = document.getElementById(button.getAttribute("aria-describedby"));
    active = {button,tip}; tip.showPopover(); button.setAttribute("aria-expanded","true"); position();
  }
  document.addEventListener("pointerover", ev => {
    const b = control(ev.target);
    if (ev.pointerType === "mouse" && b && !pinned) show(b);
  });
  let leaveTimer;
  document.addEventListener("pointerout", ev => {
    if (ev.pointerType === "mouse" && !pinned && active && active.button.parentElement.contains(ev.target)) {
      clearTimeout(leaveTimer);
      leaveTimer = setTimeout(() => {
        if (active && !pinned && !active.tip.matches(":hover") && !active.button.matches(":hover,:focus-visible")) hide();
      },180);
    }
  });
  document.addEventListener("focusin", ev => { const b = control(ev.target); if (b) show(b); else hide(); });
  document.addEventListener("click", ev => {
    const b = control(ev.target);
    if (b) {
      if (active?.button === b && pinned) hide();
      else { show(b); pinned = true; }
    } else if (!active?.tip.contains(ev.target)) hide();
  });
  document.addEventListener("keydown", ev => {
    if (ev.key === "Escape" && active) { ev.preventDefault(); hide(); }
  });
  window.addEventListener("resize", position);
  document.addEventListener("scroll",position,true);
  window.visualViewport?.addEventListener("resize",position);
  window.visualViewport?.addEventListener("scroll",position);
}

// A brief, polite status line for outcomes that need no action. Expects an
// empty `<div id="toast" class="toast" role="status">` in the page.
let toastTimer;
export function toast(message) {
  const el = document.getElementById("toast");
  el.textContent = message;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.textContent = ""; }, 7000);
}