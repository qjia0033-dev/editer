import { filterArticles } from "../src/libraryFilter.js";
import { sets, articles } from "./articles.js";

const $ = id => document.getElementById(id);
const names = {manual: "逐条选稿", filter: "可用筛选器"};
const practice = articles([
  ["本地晨报", true, "首批早餐摊位下周营业"],
  ["本地晨报", false, "社区花店试行周末送花服务"],
  ["南方早报", false, "旧城街市调整开放时间"],
]);
let trial, order, active;

function show(id) {
  for (const screen of document.querySelectorAll("main > section")) screen.hidden = screen.id !== id;
  $(id).querySelector("h1").focus({preventScroll:true});
  window.scrollTo(0, 0);
}

// 全部内容来自固定的虚构来稿。每篇保留同一行号，筛选时仅隐藏，保留原有勾选。
function render(rows) {
  return rows.map(a => `<label class="row" data-id="${a.id}">
    <input type="checkbox" value="${a.id}"><span class="title">${a.title}</span>
    <span class="source">${a.source}</span><span class="state">${a.has_rewrite?"已改写":"未改写"}</span>
  </label>`).join("");
}
function checked(id) {
  return Array.from($(id).querySelectorAll("input:checked"), box => Number(box.value));
}

$("examples").innerHTML = render(practice);
$("examples").onchange = () => {
  const marks = checked("examples");
  $("hint").textContent = !marks.length ? "点整行就能选中，再点一次取消。"
    : marks.length === 1 && marks.includes(2) ? "选对了。准备好就可以开始。" : "请再核对来源和改写状态。";
};

function setup() {
  const random = crypto.getRandomValues(new Uint8Array(17));
  const conditions = random[0];
  const modes = conditions & 1 ? ["manual", "filter"] : ["filter", "manual"];
  const groups = conditions & 2 ? ["A", "B"] : ["B", "A"];
  order = modes.map((mode,i)=>({mode, set:groups[i]}));
  trial = {
    schema:"newsroom-selection-v1",
    trial_id:Array.from(random.slice(1), b=>b.toString(16).padStart(2,"0")).join(""),
    rounds:[],
  };
  begin();
}

function apply() {
  const {items} = active;
  const source = $("source").value;
  const rewritten = $("rewritten").value;
  if (source || rewritten !== "all") active.filterUsed = true;
  const matching = new Set(filterArticles(items, {source, rewritten}).map(a => a.id));
  for (const row of $("list").children) row.hidden = !matching.has(Number(row.dataset.id));
  $("empty").hidden = matching.size > 0;
  const selected = checked("list");
  const hidden = selected.filter(i => !matching.has(i)).length;
  $("count").textContent = "已选 " + selected.length + " 篇";
  $("hidden").textContent = hidden ? "含 " + hidden + " 篇已隐藏的稿件" : "当前显示 " + matching.size + " 篇";
  $("submit").disabled = !selected.length;
}
function clear() {
  $("source").value = "";
  $("rewritten").value = "all";
  apply();
}

function begin() {
  const index = trial.rounds.length;
  const {mode,set} = order[index];
  const {source,rows} = sets[set];
  active = {mode, set, items:articles(rows), filterUsed:false, hiddenCount:0};
  $("number").textContent = "第" + (index ? "二" : "一") + "轮　/　" + names[mode];
  $("prompt").textContent = "选出《" + source + "》所有未改写的稿件";
  $("filters").hidden = mode === "manual";
  $("source").replaceChildren(new Option("全部来源",""), ...Array.from(
    new Set(active.items.map(a=>a.source)), name=>new Option(name,name)
  ));
  $("list").innerHTML = render(active.items);
  clear();
  show("exercise");
  active.start = performance.now();
  const tick = () => {
    const sec = Math.floor((performance.now()-active.start)/1000);
    $("clock").textContent = [Math.floor(sec/60), sec%60].map(n=>String(n).padStart(2,"0")).join(":");
  };
  tick();
  active.interval = setInterval(tick, 250);
}
document.addEventListener("visibilitychange", () => {
  if (active && document.hidden) active.hiddenCount++;
});

function submit() {
  const finish = performance.now();
  if (!active) return;
  clearInterval(active.interval);
  const selected = checked("list");
  const {mode, set, items, start, filterUsed, hiddenCount} = active;
  const target = items.filter(a=>a.source===sets[set].source && !a.has_rewrite);
  const correct = target.filter(a=>selected.includes(a.id)).length;
  trial.rounds.push({
    mode, set, elapsed_ms:Math.ceil(finish-start), selected,
    correct, missed:target.length-correct, incorrect:selected.length-correct,
    filter_used:filterUsed, hidden_count:hiddenCount,
  });
  active = null;
  if (trial.rounds.length === 1) {
    $("next").textContent = order[1].mode === "filter"
      ? "下一轮是另一组来稿，你可以按来源和改写状态筛选。"
      : "下一轮是另一组来稿，请逐条查看并勾选。";
    show("between");
  } else results();
}

const seconds = ms => (ms / 1000).toFixed(3) + " 秒";
function results() {
  const {rounds} = trial;
  const manual = rounds.find(r=>r.mode==="manual");
  const assisted = rounds.find(r=>r.mode==="filter");
  const difference = manual.elapsed_ms - assisted.elapsed_ms;
  const issues = [];
  if (rounds.some(r=>r.incorrect || r.missed)) issues.push("选稿有遗漏或误选");
  if (rounds.some(r=>r.hidden_count)) issues.push("计时中切到了后台");
  if (!assisted.filter_used) issues.push("没有实际使用筛选器");
  $("comparison").textContent = issues.length
    ? issues.join("，") + "。这次只记录结果，不比较快慢。"
    : "两轮都选对了。" + (difference === 0
      ? "两轮用时相同。"
      : "这次用筛选器比逐条选稿" + (difference>0?"少用":"多用") + seconds(Math.abs(difference)) + "。");
  $("scores").innerHTML = rounds.map((r,i)=>`<tr><th scope="row">${i+1}. ${names[r.mode]}</th>
    <td>${seconds(r.elapsed_ms)}</td><td>${r.correct}</td><td>${r.missed}</td><td>${r.incorrect}</td></tr>`).join("");
  $("detail").textContent = (assisted.filter_used ? "使用了筛选器" : "未使用筛选器")
    + (rounds.some(r=>r.hidden_count)
      ? "。第一轮切到后台 " + rounds[0].hidden_count + " 次，第二轮 " + rounds[1].hidden_count + " 次。期间持续计时。"
      : "。两轮都在前台完成。");
  $("editor").checked = $("first").checked = false;
  show("results");
}

function download() {
  const data = {...trial, self_report_editor:$("editor").checked, first_attempt:$("first").checked};
  const file = new Blob([JSON.stringify(data,null,2)], {type:"application/json"});
  const link = document.createElement("a");
  link.href = URL.createObjectURL(file);
  link.download = "newsroom-" + trial.trial_id + ".json";
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href), 30000);
}

$("start").onclick = setup;
$("resume").onclick = begin;
$("source").onchange = $("rewritten").onchange = $("list").onchange = apply;
$("clear").onclick = clear;
$("submit").onclick = submit;
$("download").onclick = download;
$("restart").onclick = () => location.reload();
if (location.protocol === "file:") document.querySelector("nav").hidden = true;
