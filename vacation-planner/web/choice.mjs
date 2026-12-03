let sequence = 0;
// The first action is the safe default, including when Escape dismisses the dialog.
export function choose({ title, description, actions }) {
  const dialog = document.createElement("dialog");
  dialog.className = "choice";
  const id = `choice-${++sequence}`;
  dialog.setAttribute("aria-labelledby", `${id}-title`);
  dialog.setAttribute("aria-describedby", `${id}-detail`);
  const heading = document.createElement("h2"), detail = document.createElement("p");
  heading.id = `${id}-title`; heading.textContent = title;
  detail.id = `${id}-detail`; detail.textContent = description;
  const buttons = document.createElement("div");
  buttons.className = "actions";
  for (const [value, label, destructive] of actions) {
    const button = document.createElement("button");
    button.type = "button"; button.textContent = label;
    if (destructive) button.className = "destructive";
    button.onclick = () => dialog.close(value);
    buttons.append(button);
  }
  dialog.append(heading, detail, buttons);
  document.body.append(dialog);
  return new Promise(resolve => {
    dialog.addEventListener("close", () => {
      dialog.remove();
      resolve(dialog.returnValue || actions[0][0]);
    }, { once: true });
    // Keep Tab on an action, including at the boundary with browser chrome.
    dialog.onkeydown = event => {
      if (event.key !== "Tab") return;
      const [from, to] = event.shiftKey ? [buttons.firstChild, buttons.lastChild] : [buttons.lastChild, buttons.firstChild];
      if (document.activeElement === from) { event.preventDefault(); to.focus(); }
    };
    dialog.showModal();
  });
}
