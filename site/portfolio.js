const gallery = document.querySelector(".gallery-tabs");
const tabs = [...gallery.querySelectorAll("button")];
const panels = [...document.querySelectorAll(".plate")];
const nextStep = document.querySelector(".next-step");

function selectTab(tab) {
  const next = tabs[tabs.indexOf(tab) + 1];
  nextStep.textContent = next ? "下一步，" + next.textContent + " →" : "看修改后的标题 ↓";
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

// Interactive replay of the two-window test. Each window keeps its own revision.
function mountRevisionLab() {
  const byId = id => document.getElementById(id);
  const source = {stores:12, growth:18};
  const changed = {stores:120, growth:12};
  const edit = byId("change-copy");
  const sign = byId("sign-copy");
  const status = byId("lab-status");
  let latest, viewed, conflict, approved;

  function fillWindow(id, draft) {
    byId(id + "-version").textContent = "第 " + draft.version + " 版";
    const value = (key, unit) => {
      const span = document.createElement("span");
      span.textContent = draft[key] + unit;
      if (draft[key] !== source[key]) span.className = "changed";
      return span;
    };
    byId(id + "-copy").replaceChildren("新开 ", value("stores", " 家店"),
      document.createElement("br"), "营收增长 ", value("growth", "%"));
  }

  function render(message) {
    fillWindow("written", latest);
    fillWindow("read", viewed);
    edit.textContent = latest.stores === source.stores ? "改成 120 家、12%" : "改回原稿";
    edit.disabled = sign.disabled = approved;
    sign.textContent = approved ? "已通过" : conflict ? "重新加载" : "审核通过";
    status.classList.toggle("blocked", conflict);
    status.textContent = message;
  }

  function reset() {
    latest = viewed = {...source, version:1};
    conflict = approved = false;
    render("两个窗口都在看第 1 版。");
  }

  edit.addEventListener("click", () => {
    const copy = latest.stores === source.stores ? changed : source;
    latest = {...copy, version:latest.version + 1};
    const note = copy === changed ? "120 家和 12% 在原稿里找不到。" : "已改回原稿，版本号已更新。";
    render(note + (conflict ? "请重新加载。" : "试试从旧窗口签发。"));
  });
  sign.addEventListener("click", () => {
    if (conflict) {
      viewed = latest;
      conflict = false;
      render(viewed.stores !== source.stores
        ? "读到新版了。店数和增幅都变了，试试在编辑窗口改回原稿。"
        : "已读到最新的第 " + viewed.version + " 版，可以重新审核。");
      return;
    }
    if (viewed.version !== latest.version) {
      conflict = true;
      render("审批被拦下。你看到的是第 " + viewed.version + " 版，稿件已更新到第 " + latest.version + " 版。");
      return;
    }
    approved = true;
    render("第 " + viewed.version + " 版已通过。" + (viewed.stores !== source.stores
      ? "版本一致，但数字和原稿不同。编辑签发前仍要核对。" : "店数和增幅与原稿一致。"));
  });
  byId("restart-lab").addEventListener("click", reset);
  reset();
  byId("revision-lab").hidden = false;
}
mountRevisionLab();

const formats = document.querySelectorAll(".format-tabs button");
formats.forEach(button=>button.addEventListener("click",()=>{
  document.querySelectorAll(".cover-link, .cover .read").forEach(link=>{
    link.hash = button.dataset.style === "brief" ? "write" : "write/" + button.dataset.style;
  });
  for (const option of formats) {
    option.setAttribute("aria-pressed",String(option===button));
    document.getElementById(option.dataset.copy).hidden=option!==button;
  }
}));
