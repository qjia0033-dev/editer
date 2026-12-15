import { examples } from "../frontend/src/demo/data.js";
import { formats } from "../frontend/src/demo/StyleBook.js";
import { matchStyle, compose } from "../frontend/src/demo/StyleMatch.js";

// The standalone file embeds each cover photo only once.
for (const img of document.querySelectorAll("[data-print-photo]")) {
  const original = document.querySelector('[data-photo="' + img.dataset.printPhoto + '"]');
  img.src = original.src;
}

function prepareReader() {
  const byId = id => document.getElementById(id);
  const stories = ["night","repair"].map(id => examples.find(example => example.id === id));
  const selected = stories.map(item => new Set(formats[item.id].facts.map(([key]) => key)));
  const choices = byId("extras");
  const links = document.querySelectorAll(".cover-link, .cover .read, #edit-example");
  let story, style;
  function draft() {
    const output = compose(stories[story].id, style, [...selected[story]]);
    byId("draft-body").textContent = output.content;
    const flags = formats[stories[story].id].facts.map(([key]) => Number(selected[story].has(key))).join("");
    const path = story ? "write/repair/" + style : style === "brief" ? "write" : "write/" + style;
    for (const link of links) link.hash = flags.includes("0") ? path + "?keep=" + flags : path;
  }

  function showReader(current, button) {
    const fresh = current !== story;
    story = current;
    style = button.dataset.style;
    const item = stories[story];
    const [reference] = matchStyle(item.full_text, style);
    byId("original-title").textContent = item.title;
    byId("raw-copy").textContent = item.full_text;
    byId("genre").textContent = button.textContent;
    byId("ref-copy").textContent = reference.text;
    if (fresh) {
      const labels = formats[item.id].facts.map(([key]) => {
        const label = document.createElement("label");
        const box = document.createElement("input");
        box.type = "checkbox";
        box.checked = selected[story].has(key);
        box.addEventListener("change", () => {
          if (box.checked) selected[story].add(key);
          else selected[story].delete(key);
          draft();
          reveal(byId("draft-body"), 0, 4);
        });
        label.append(box, key);
        return label;
      });
      choices.replaceChildren(...labels);
    }
    draft();
    if (fresh) reveal(byId("original-title"), 0, 6);
    if (!byId("proof-panel").hidden) {
      reveal(byId("ref-copy"), 0, 6);
      reveal(byId("draft-body"), 50, 6);
    }
  }
  return showReader;
}
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
const ease = "cubic-bezier(.2,.75,.15,1)";

function reveal(node, delay = 0, distance = 15) {
  if (reduceMotion.matches) return;
  node.animate([
    {opacity: 0, transform: "translateY(" + distance + "px)"},
    {opacity: 1, transform: "none"}
  ], {duration: 430, delay, easing: ease, fill: "backwards"});
}

function mountCover() {
  const figure = document.querySelector(".cover-figure");
  const paper = figure.querySelector(".paper");
  const buttons = [...figure.querySelectorAll("[data-style]")];
  const copies = figure.querySelectorAll(".format-copy > div");
  const pictures = figure.querySelectorAll(".cover-image");
  const links = document.querySelectorAll(".cover-link, .cover .read");
  const marker = figure.querySelector(".active-line");
  const turn = document.getElementById("change-story");
  const showReader = prepareReader();
  const play = document.getElementById("play-edition");
  const ring = play.querySelector(".elapsed");
  const status = document.getElementById("edition-status");
  const edition = document.getElementById("edition");
  const folio = document.getElementById("paper-style");
  const index = document.getElementById("page-index");
  let story = 0;
  let selected = buttons[0];
  let inView = false;
  let running = !reduceMotion.matches;
  let clock;
  let outgoing;

  function positionLine() {
    marker.style.setProperty("--extent", selected.offsetWidth + "px");
    marker.style.setProperty("--offset", selected.offsetLeft + "px");
  }
  new ResizeObserver(positionLine).observe(figure.querySelector(".format-tabs"));
  positionLine();
  showReader(story, selected);

  // Keep the outgoing sheet visible just long enough to reveal the next story.
  function turnPage() {
    outgoing?.remove();
    const front = paper.cloneNode(true);
    front.querySelectorAll("[id]").forEach(node => node.removeAttribute("id"));
    front.classList.add("outgoing");
    front.inert = true;
    front.setAttribute("aria-hidden", "true");
    paper.after(front);
    outgoing = front;
    const fly = front.animate([
      {transform: "perspective(3000px) translate(0,0) rotateY(0)", opacity: 1},
      {transform: "perspective(3000px) translate(-6%,-2%) rotate(-3deg) rotateY(-23deg)", opacity: 1, offset: .4},
      {transform: "perspective(3000px) translate(-14%,-3%) rotate(-5deg) rotateY(-91deg)", opacity: 1}
    ], {duration: 600, easing: "cubic-bezier(.44,.05,.22,1)", fill:"forwards"});
    fly.onfinish = () => {
      front.remove();
      if (outgoing === front) outgoing = null;
    };
    paper.animate([
      {transform: "rotate(5deg) translate(2%,1%) scale(.96)"},
      {transform: "none"}
    ], {duration: 740, easing: ease});
  }

  function display(button, nextStory, announce = false) {
    const changed = story !== nextStory;
    if (!changed && selected === button) return;
    if (changed && !reduceMotion.matches) turnPage();
    selected = button;
    story = nextStory;
    const style = selected.dataset.style;
    const copy = document.getElementById(story ? "repair-" + style : selected.dataset.copy);
    for (const node of copies) node.hidden = node !== copy;
    pictures.forEach((picture, i) => { picture.hidden = i !== story; });
    buttons.forEach(item => item.setAttribute("aria-pressed", String(item === selected)));
    positionLine();
    edition.textContent = story ? "生活版" : "社区版";
    folio.textContent = changed ? "沿用「" + selected.textContent + "」" : selected.textContent;
    index.textContent = story ? "02" : "01";
    showReader(story, selected);
    if (announce) status.textContent = folio.textContent + "，" + copy.innerText;
    if (!changed) {
      reveal(copy.querySelector("h2"), 0, 14);
      reveal(copy.querySelector("p"), 80, 9);
      reveal(folio, 60, 5);
    }
  }

  function stop() {
    running = false;
    clock?.cancel();
    clock = null;
    syncPlayback();
  }

  // Play through the three styles, then show how the last style carries over.
  function queueStep() {
    clock = ring.animate([{strokeDashoffset: 100}, {strokeDashoffset: 0}], {
      duration: 3850, fill: "backwards"
    });
    clock.onfinish = () => {
      if (!running) return;
      const next = buttons[buttons.indexOf(selected) + 1];
      if (!next) {
        display(selected, 1 - story);
        stop();
        return;
      }
      display(next, story);
      queueStep();
    };
  }

  function syncPlayback() {
    play.classList.toggle("playing", running);
    play.title = running ? "暂停演示" : "播放演示";
    play.setAttribute("aria-label", play.title);
    if (!running || !inView || document.hidden) {
      clock?.pause();
    } else if (clock) {
      clock.play();
    } else {
      queueStep();
    }
  }

  const compare = document.getElementById("compare");
  const panel = document.getElementById("proof-panel");
  compare.addEventListener("click", () => {
    stop();
    panel.hidden = !panel.hidden;
    compare.setAttribute("aria-expanded", String(!panel.hidden));
    if (!panel.hidden) {
      reveal(panel, 0, 10);
      document.querySelector(".reader").scrollIntoView({block: "nearest"});
    }
  });
  play.hidden = false;
  play.addEventListener("click", () => {
    if (running) {
      running = false;
      syncPlayback();
      return;
    }
    if (!clock && story && selected === buttons.at(-1)) display(buttons[0], 0);
    running = true;
    syncPlayback();
  });
  buttons.forEach(button => button.addEventListener("click", () => {
    stop();
    display(button, story, true);
  }));
  turn.addEventListener("click", () => {
    stop();
    display(selected, 1 - story, true);
  });
  links.forEach(link => {
    link.addEventListener("focus", stop);
    link.addEventListener("pointerdown", stop);
  });
  reduceMotion.addEventListener("change", stop);
  document.addEventListener("visibilitychange", syncPlayback);
  new IntersectionObserver(([entry]) => {
    inView = entry.intersectionRatio >= .48;
    syncPlayback();
  }, {threshold: [0, .48]}).observe(figure);
  for (const control of [...buttons, turn, compare]) control.disabled = false;
  syncPlayback();
  return {stop, positionLine};
}
const cover = mountCover();

const gallery = document.querySelector(".gallery-tabs");
const tabs = [...gallery.querySelectorAll("button")];
const panels = [...document.querySelectorAll(".plate")];
const nextStep = document.querySelector(".next-step");

function selectTab(tab) {
  const current = tabs.indexOf(tab);
  const next = tabs[current + 1];
  const fresh = tab.getAttribute("aria-selected") !== "true";
  const page = number => String(number).padStart(2, "0");
  document.querySelector(".view-index").textContent = page(current + 1) + " / " + page(tabs.length);
  nextStep.textContent = next ? "下一步，" + next.textContent + " →" : "自己审一篇 ↓";
  tabs.forEach((button) => {
    const selected = button === tab;
    button.setAttribute("aria-selected", String(selected));
    button.tabIndex = selected ? 0 : -1;
    document.getElementById(button.dataset.panel).hidden = !selected;
  });
  if (fresh) {
    reveal(panels[current].querySelector(".frame"));
    reveal(panels[current].querySelector("figcaption"), 60);
  }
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
gallery.hidden = false;
nextStep.hidden = false;
selectTab(tabs[0]);
nextStep.addEventListener("click", () => {
  const next = tabs.findIndex((tab) => tab.getAttribute("aria-selected") === "true") + 1;
  if (next === tabs.length) {
    location.hash = "exercise";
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
    reveal(document.getElementById(choice.dataset.note), 0, 8);
  });
});
const rounds = document.querySelectorAll(".rounds button");
function showRound(round) {
  rounds.forEach((button) => button.setAttribute("aria-pressed", String(button === round)));
  for (const key of ["p50", "p95", "info"]) {
    document.getElementById(key).textContent = round.dataset[key];
  }
}
rounds.forEach((round) => round.addEventListener("click", () => {
  showRound(round);
  reveal(document.querySelector(".measurement"), 0, 8);
}));
showRound(document.querySelector('.rounds button[aria-pressed="true"]'));

const resume = document.getElementById("resume");
const outcome = document.getElementById("outcome");
resume.addEventListener("click", () => {
  const complete = outcome.hidden;
  outcome.hidden = !complete;
  document.getElementById("attempt").textContent = complete ? "尝试 5 次，已成功" : "尝试 3 次，均超时";
  document.getElementById("stage").textContent = complete ? "数字核对完成，等待审稿" : "暂停，等待重试";
  reveal(document.querySelector(".trace"), 0, 8);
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
    reveal(status, 0, 7);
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


// Play each editorial detail when it first comes into view.
const entrances = new IntersectionObserver(entries => {
  for (const entry of entries) {
    if (!entry.isIntersecting) continue;
    const element = entry.target;
    entrances.unobserve(element);
    if (reduceMotion.matches) continue;
    if (element.id === "headline") {
      element.querySelectorAll("path").forEach((path, i) => {
        const length = path.getTotalLength();
        path.animate([
          {strokeDasharray: length, strokeDashoffset: length},
          {strokeDasharray: length, strokeDashoffset: 0}
        ], {duration: 610, delay: 150 + i * 560, easing: ease, fill: "backwards"});
      });
      reveal(element.querySelector("h2"), 440, 20);
    } else if (element.classList.contains("rounds")) {
      element.querySelectorAll("meter").forEach((bar, i) => {
        bar.animate([{transform: "scaleX(0)"}, {transform: "scaleX(1)"}],
          {duration: 650, delay: i * 85, easing: ease, fill: "backwards"});
      });
    } else {
      reveal(element, 0, 22);
    }
  }
}, {rootMargin: "0px 0px -4% 0px"});
document.querySelectorAll(".section h2, #headline, .rounds, .plates, .trial-preview").forEach(node => entrances.observe(node));


// Keep #case separate from the short product introduction. Historic links
// resolve to the same exercise, including sections inside collapsed details.
const casePage = document.getElementById("case");
const frontPage = document.querySelector(".shell");
function route() {
  const id = location.hash.slice(1);
  const target = document.getElementById(id);
  const onCase = Boolean(target && casePage.contains(target));
  casePage.hidden = !onCase;
  frontPage.hidden = onCase;
  if (onCase) {
    cover.stop();
    const exp = target.closest("details");
    if (exp) exp.open = true;
    const focus = target.closest(".plate");
    if (focus) selectTab(tabs.find(tab => tab.dataset.panel === focus.id));
  } else {
    cover.positionLine();
  }
  if (!target || id === "cover" || id === "case" || id === "home") {
    window.scrollTo({top:0, behavior:"instant"});
  } else {
    const section = target.closest(".plate") ? gallery : target;
    section.scrollIntoView({block:"start",behavior:"instant"});
  }
}
window.addEventListener("hashchange", route);
document.querySelectorAll('a[href^="#"]').forEach(link => {
  link.addEventListener("click", event => {
    if (location.hash === link.hash) {
      event.preventDefault();
      route();
    }
  });
});
route();

// Load video only on request. Closing the dialog stops playback.
const walkthrough = document.querySelector('#tour')
const player = walkthrough.querySelector('video')
for (const button of document.querySelectorAll('[data-watch]')) {
  button.addEventListener('click', () => {
    if (!player.getAttribute('src')) player.src = player.dataset.file
    walkthrough.showModal()
    player.play().catch(error => {
      if (error.name !== 'AbortError') {
        const message = document.createElement('p')
        message.setAttribute('role', 'alert')
        message.textContent = '视频未能播放，请检查网络后重新打开。'
        walkthrough.querySelector('[role=alert]')?.remove()
        walkthrough.append(message)
      }
    })
  })
}
player.addEventListener('playing',()=>walkthrough.querySelector('[role=alert]')?.remove())
walkthrough.addEventListener('close', () => player.pause())
