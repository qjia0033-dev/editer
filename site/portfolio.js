const gallery = document.querySelector(".gallery-tabs");
const tabs = [...gallery.querySelectorAll("button")];
const panels = [...document.querySelectorAll(".plate")];
const nextStep = document.querySelector(".next-step");

function selectTab(tab) {
  const next = tabs[tabs.indexOf(tab) + 1];
  nextStep.textContent = next ? "下一步，" + next.textContent + " →" : "看林悦最终的标题 ↓";
  tabs.forEach((button) => {
    const selected = button === tab;
    button.setAttribute("aria-selected", String(selected));
    button.tabIndex = selected ? 0 : -1;
    document.getElementById(button.dataset.panel).hidden = !selected;
  });
}

gallery.setAttribute("role", "tablist");
tabs.forEach((tab, index) => {
  const id = tab.dataset.panel;
  tab.id = "tab-" + id;
  tab.setAttribute("role", "tab");
  tab.setAttribute("aria-controls", id);
  const panel = document.getElementById(id);
  panel.setAttribute("role", "tabpanel");
  panel.setAttribute("aria-labelledby", tab.id);
  tab.addEventListener("click", () => selectTab(tab));
  tab.addEventListener("keydown", (event) => {
    const keys = { ArrowRight: (index + 1) % tabs.length, ArrowLeft: (index + tabs.length - 1) % tabs.length, Home: 0, End: tabs.length - 1 };
    if (!(event.key in keys)) return;
    event.preventDefault();
    const next = tabs[keys[event.key]];
    selectTab(next);
    next.focus();
  });
});
selectTab(tabs[0]);
gallery.hidden = false;
nextStep.hidden = false;
nextStep.addEventListener("click", () => {
  const next = tabs.findIndex((tab) => tab.getAttribute("aria-selected") === "true") + 1;
  if (next === tabs.length) {
    location.hash = "headline";
    return;
  }
  selectTab(tabs[next]);
  tabs[next].focus({ preventScroll: true });
  gallery.scrollIntoView({ block: "start" });
});

const viewer = document.getElementById("viewer");
const fullImage = viewer.querySelector("img");
const title = viewer.querySelector("b");
panels.forEach((panel) => {
  const button = panel.querySelector(".enlarge");
  const image = panel.querySelector("img");
  function enlarge() {
    fullImage.src = image.src;
    fullImage.alt = image.alt;
    title.textContent = panel.querySelector("h3").textContent;
    viewer.showModal();
    viewer.querySelector(".viewer-image").scrollTo(0, 0);
  }
  button.hidden = false;
  button.addEventListener("click", enlarge);
  image.addEventListener("click", enlarge);
});
viewer.querySelector("button").addEventListener("click", () => viewer.close());
viewer.addEventListener("click", (event) => { if (event.target === viewer) viewer.close(); });

const choices = document.querySelectorAll(".proof button");
const explanations = document.querySelectorAll(".proof p");
choices.forEach((choice) => {
  choice.addEventListener("click", () => {
    choices.forEach((button) => button.setAttribute("aria-pressed", String(button === choice)));
    explanations.forEach((note) => { note.hidden = note.id !== choice.dataset.note; });
  });
});
const rounds = document.querySelectorAll(".rounds button");
function showRound(round) {
  rounds.forEach((button) => button.setAttribute("aria-pressed", String(button === round)));
  for (const key of ["p50", "p95", "info"]) {
    document.getElementById(key).textContent = round.dataset[key];
  }
}
rounds.forEach((round) => round.addEventListener("click", () => showRound(round)));
showRound(document.querySelector('.rounds button[aria-pressed="true"]'));

const resume = document.getElementById("resume");
const outcome = document.getElementById("outcome");
resume.addEventListener("click", () => {
  const complete = outcome.hidden;
  outcome.hidden = !complete;
  document.getElementById("attempt").textContent = complete ? "尝试 5 次，已成功" : "尝试 3 次，均超时";
  document.getElementById("stage").textContent = complete ? "数字核对完成，等待审稿" : "暂停，等待重试";
  resume.textContent = complete ? "重新回放" : "从改写处重试";
});
