const gallery = document.querySelector(".gallery-tabs");
const tabs = [...gallery.querySelectorAll("button")];
const panels = [...document.querySelectorAll(".plate")];

function selectTab(tab) {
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
  }
  button.hidden = false;
  button.addEventListener("click", enlarge);
  image.addEventListener("click", enlarge);
});
viewer.querySelector("button").addEventListener("click", () => viewer.close());
viewer.addEventListener("click", (event) => { if (event.target === viewer) viewer.close(); });
