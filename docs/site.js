const ru = document.documentElement.lang === "ru";

for (const box of document.querySelectorAll(".box")) {
  const button = box.querySelector("button");
  const code = box.querySelector("code");
  const feedback = box.querySelector(".feedback");
  const label = button.textContent;
  let reset;
  button.hidden = false;
  button.addEventListener("click", async () => {
    clearTimeout(reset);
    feedback.textContent = "";
    let copied = false;
    try {
      await navigator.clipboard.writeText(code.textContent);
      copied = true;
    } catch {
      const details = code.closest("details");
      if (details) details.open = true;
      const selection = window.getSelection();
      selection.selectAllChildren(code);
      try {
        copied = document.execCommand("copy");
      } catch {
        // Keep the text selected for the browser's Copy action.
      }
      if (copied) selection.removeAllRanges();
      if (copied && details) details.open = false;
    }
    if (copied) {
      button.textContent = ru ? "Скопировано!" : "Copied!";
      reset = setTimeout(() => { button.textContent = label; }, 2500);
    } else {
      feedback.textContent = ru
        ? "Текст выделен. Выберите «Копировать» в меню браузера."
        : "Text selected. Choose Copy in your browser’s menu.";
    }
  });
}

for (const video of document.querySelectorAll("video")) {
  const fallback = () => {
    if (!video.isConnected) return;
    if (video.dataset.gif) {
      const image = new Image();
      image.className = "demo";
      image.hidden = video.hidden;
      image.alt = video.getAttribute("aria-label");
      image.src = video.dataset.gif;
      video.replaceWith(image);
    } else {
      video.hidden = true;
    }
  };
  if (video.error) fallback();
  else video.addEventListener("error", fallback, { once: true });
  video.addEventListener("play", () => {
    for (const other of document.querySelectorAll("video")) {
      if (other !== video) other.pause();
    }
  });
}
const methods = document.querySelector(".methods");
methods.hidden = false;
function showMethod(id) {
  for (const button of methods.querySelectorAll("button")) {
    const guide = document.getElementById(button.getAttribute("aria-controls"));
    guide.hidden = guide.id !== id;
    button.setAttribute("aria-pressed", String(!guide.hidden));
    if (guide.hidden) guide.querySelector("video")?.pause();
  }
}
methods.addEventListener("click", event => {
  const button = event.target.closest("button");
  if (button) showMethod(button.getAttribute("aria-controls"));
});
showMethod(location.hash === "#decky" ? "decky" : "desktop");

const player = document.querySelector("dialog");
const picker = player.querySelector("select");
function showDemo() {
  player.querySelectorAll(".demo").forEach((item, index) => {
    item.hidden = index !== picker.selectedIndex;
    if (item.hidden) item.pause?.();
    else item.play?.().catch(() => {});
  });
}
picker.addEventListener("change", showDemo);
document.querySelector(".play").addEventListener("click", event => {
  if (!player.showModal) return;
  event.preventDefault();
  player.showModal();
  showDemo();
});
player.querySelector("button").addEventListener("click", () => player.close());
player.addEventListener("close", () => {
  for (const video of player.querySelectorAll("video")) video.pause();
});
