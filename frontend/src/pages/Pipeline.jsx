import React, { useCallback, useEffect, useMemo, useState } from "react";
import Desk, { Cover } from "./Desk.jsx";
import { api } from "../api.js";
import { useApp } from "../App.jsx";
import { Btn, Empty, Field, Panel, Pill, Seg, clip, relTime, useToast } from "../components/ui.jsx";
import { getLang, t, tf, useLang } from "../i18n.js";

// 编辑部流程：一篇文章走一遍 LangGraph 状态图（后端 app/agents/）。
// 这一页：开始流程、看每一步做了什么、对照原文和稿子、在人工节点拍板、失败时从断点重试。

const DEMO = import.meta.env.MODE === "demo";
const STEPS = [
  { id: "load_article", label: "读文章", icon: "doc" },
  { id: "check_duplicates", label: "查重", icon: "copy" },
  { id: "duplicate_gate", label: "重复确认", icon: "person", human: true, optional: true },
  { id: "retrieve_style", label: DEMO ? "参考写法" : "找风格样例", icon: "book" },
  { id: "generate", label: "改写", icon: "spark" },
  { id: "validate", label: "核对", icon: "shield" },
  { id: "human_review", label: "人工审核", icon: "person", human: true },
  { id: "publish", label: "发布", icon: "send", optional: true },
];
const STEP_LABEL = Object.fromEntries(STEPS.map((s) => [s.id, s.label]));
STEP_LABEL.workflow = "工作流";

const STATUS = {
  running: ["amber", "进行中"], waiting_duplicate: ["blue", DEMO ? "疑似重复" : "等重复确认"], waiting_review: ["blue", "等审核"],
  failed: ["red", DEMO ? "模拟超时" : "失败，等处理"], interrupted: ["red", "被打断，等处理"], stopped: ["", "已停止"],
  dropped: ["", "判定重复"], rejected: ["red", "已退回"], approved: ["green", "审核通过"], published: ["green", DEMO ? "已导出" : "已发布"],
};
const KIND = { error: "red", retry: "amber", flag: "amber", decision: "blue", done: "green" };
const LIVE = new Set(["running"]);
const StatusPill = ({ s }) => { const [k, l] = STATUS[s] || ["", s]; return <Pill kind={k}>{t(l)}</Pill>; };

// 演示用的故障（后端 WORKFLOW_FAULTS=on 时才显示）：每一种都走真实代码路径
const FAULTS = [
  ["llm_timeout", 2, "模型超时 2 次（自动重试后成功）"],
  ["llm_timeout", 5, "模型超时 5 次（重试用完，停下等人）"],
  ["bad_json", 1, "模型乱回 1 次（后端打回重做后成功）"],
  ["bad_json", 2, "模型连续乱回 2 次（停下等人）"],
  ["empty_retrieval", true, "风格样例检索为空"],
  ["publish_fail", 1, "发布失败 1 次（自动重试）"],
];

const en = () => getLang() === "en";
const msg = (e) => (en() && e.message_en) || e.message;
const fmtSec = (s) => {
  if (s == null) return "—";
  const sec = Math.round(s);
  return (sec >= 60 ? tf("{m} 分 ", "{m} min ", {m: Math.floor(sec/60)}) : "") + tf("{s} 秒", "{s} s", {s: sec % 60});
};
const fmtUsd = (v) => (v == null ? "—" : v === 0 ? "$0" : v < 0.01 ? `$${v.toFixed(4)}` : `$${v.toFixed(2)}`);

export default function Pipeline() {
  const lang = useLang();
  const { core, reload, takeHandoff } = useApp();
  const toast = useToast();
  const [inQueue, setInQueue] = useState(false);
  const [runs, setRuns] = useState(null);
  const [stats, setStats] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [run, setRun] = useState(null);
  const [form, setForm] = useState({ source: "library", article_id: "", title: "", text: "", lang: "",
    publish: "", mode: "draft", fault: "" });
  const [styleSource, setStyleSource] = useState(null);
  const [editedInstruction, setEditedInstruction] = useState(null);
  const instruction = editedInstruction ?? (styleSource
    ? t("参考下述结构。稿件中的事实、数字和引语只取自本次来稿。") + "\n\n" + (lang === "en" ? styleSource.style_note_en : styleSource.style_note)
    : "");
  const [faultsOn, setFaultsOn] = useState(false);
  const [busy, setBusy] = useState("");

  const loadRuns = useCallback(() => Promise.all([
    api.workflowRuns().then((r) => setRuns(r.runs || [])),
    !DEMO && api.workflowStats().then(setStats),
  ]).catch((e) => toast(e.message, "err")), [toast]);



  useEffect(() => { api.workflowGraph().then((g) => setFaultsOn(!!g.faults_enabled)).catch(() => {}); }, []);
  useEffect(() => {
    const handoff = takeHandoff();
    if (DEMO && handoff?.articleId) {
      act("start", () => api.startWorkflow({article_id:handoff.articleId}));
      return;
    }
    loadRuns();
    if (handoff?.runId) setSelectedId(handoff.runId);
    if (handoff?.articleId) {
      setForm((f) => ({ ...f, article_id: handoff.articleId })); setInQueue(true);
    }
    if (handoff?.styleSource) {setStyleSource(handoff.styleSource); setInQueue(true);}
  }, [takeHandoff, loadRuns]);
  useEffect(() => {
    if (!runs?.length) return;
    setSelectedId(id => id ?? runs.find(x => x.status.startsWith("waiting"))?.run_id ?? runs[0].run_id);
  }, [runs]);

  const runStatus = run?.status;
  useEffect(() => {
    if (!selectedId || busy || inQueue) return;
    let active = true, timer;
    async function fetchRun() {
      try {
        const data = await api.workflowRun(selectedId);
        if (!active) return;
        setRun(data);
        if (LIVE.has(data.status)) timer = setTimeout(fetchRun, 1500);
        if (LIVE.has(runStatus) && !LIVE.has(data.status)) {
          await Promise.all([loadRuns(), reload()]);
        }
      } catch (e) {
        if (active) {toast(e.message,"err"); setInQueue(true);}
      }
    }
    fetchRun();
    return () => {active=false; clearTimeout(timer);};
  }, [selectedId, busy, inQueue, loadRuns, reload, toast, runStatus]);
  useEffect(() => {
    document.querySelector("main.content")?.scrollTo(0,0);
  },[selectedId,inQueue]);

  // 能开始流程的：没被忽略、还没有草稿、没有没走完的流程、也没被判定重复（新采集的也行，开始时自动确认）
  const busyArticles = useMemo(() => new Set((runs || [])
    .filter((r) => ["running", "waiting_duplicate", "waiting_review", "failed", "interrupted", "dropped"].includes(r.status))
    .map((r) => r.article_id)), [runs]);
  const candidates = useMemo(() => (core.articles?.articles || [])
    .filter((a) => a.status !== "ignored" && !a.has_rewrite && !busyArticles.has(a.id))
    .sort((a, b) => (a.status === "saved" ? 0 : 1) - (b.status === "saved" ? 0 : 1)), [core.articles, busyArticles]);
  // 从文章库带过来的那篇（比如之前判过重复、现在想重新开始的）不在候选里，也要显示在下拉框里
  const handed = form.article_id && !candidates.some((a) => a.id === form.article_id)
    ? (core.articles?.articles || []).find((a) => a.id === form.article_id) || null : null;
  const titleOf = useCallback((id) => (core.articles?.articles || []).find((x) => x.id === id)?.title || "", [core.articles]);

  async function act(label, fn) {
    setBusy(label);
    try {
      const r = await fn();
      setSelectedId(r.run_id);
      setRun(r);
      setInQueue(false);
      await Promise.all([loadRuns(), reload()]);
    } catch (e) { toast(e.message, "err"); }
    setBusy("");
  }

  const start = () => {
    const f = form.fault !== "" ? FAULTS[Number(form.fault)] : null;
    const picked = candidates.find((a) => a.id === form.article_id);
    return act("start", async () => {
      let articleId = form.article_id;
      if (form.source === "paste") {
        // 粘贴来稿（新闻稿、邮件来稿）：先建成一篇已确认的文章，再走同一条流程
        const p = await api.pasteArticle({ text: form.text, title: form.title, url: "" });
        articleId = p.article.id;
      } else if (picked && picked.status === "new") await api.confirm([picked.id]);  // 后端只接已确认的文章
      const run = await api.startWorkflow({
        article_id: articleId, output_language: form.lang || lang,
        ...(instruction.trim() ? { instruction: instruction.trim() } : {}),
        ...(form.publish ? { publish_platform: form.publish, publish_mode: form.mode } : {}),
        ...(f ? { faults: { [f[0]]: f[1] } } : {}),
      });
      setForm((x) => ({ ...x, article_id: "", title: "", text: "", fault: "" }));
      setStyleSource(null);
      setEditedInstruction(null);
      return run;
    });
  };

  const selectedIndex = (runs || []).findIndex(r => r.run_id === selectedId);
  const openRun = id => { setSelectedId(id); setInQueue(false); };
  if (!inQueue && runs?.length) {
    if (!run || run.run_id !== selectedId) return <div className="desk-loading" role="status">{tf("正在打开来稿…","Opening story…")}</div>;
    const state = run.state || {};
    return <Desk key={run.run_id} run={run} busy={busy} act={act} position={selectedIndex}
      count={runs.length} onQueue={()=>setInQueue(true)} onStep={i=>openRun(runs[i].run_id)}>
      {!DEMO && <><Graph run={run} st={state}/><Evidence st={state} metrics={run.metrics} /></>}
      <Timeline events={run.events || []}/>
    </Desk>;
  }
  if (!runs && DEMO) return <div className="desk-loading" role="status">正在打开来稿…</div>;
  return (
    <div className="desk-queue">
      <div className="queue-heading"><h1>{tf("来稿队列","Story queue")}</h1>
        <span>{runs?.length}</span>
        {!DEMO && <Btn sm onClick={()=>Promise.all([loadRuns(),reload()])}>{t("刷新")}</Btn>}
      </div>
      {!DEMO && <details className="desk-stats"><summary>{tf("流程概览","Workflow report")}</summary><StatsStrip stats={stats} /></details>}
      <div className="queue-layout">
          {!DEMO && <Panel title={t("开始一篇")}>
            <div style={{ marginBottom: 12 }}>
              <Seg value={form.source} onChange={(v) => setForm({ ...form, source: v })}
                options={[["library", t("从文章库选")], ["paste", t("粘贴来稿")]]} />
            </div>
            {form.source === "library" ? (
              <Field label={t("文章")}>
                <select value={form.article_id} onChange={(e) => setForm({ ...form, article_id: e.target.value })}>
                  <option value="">{candidates.length ? t("选一篇") : t("没有可用的文章")}</option>
                  {handed && <option value={handed.id}>{handed.possible_duplicate_of?.length ? "⚠ " : ""}{clip(handed.title, 70)}</option>}
                  {candidates.map((a) => <option key={a.id} value={a.id}>{a.possible_duplicate_of?.length ? "⚠ " : ""}{clip(a.title, 70)}</option>)}
                </select>
              </Field>
            ) : (
              <>
                <Field label={t("标题")}><input type="text" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></Field>
                <Field label={t("正文")} hint={t("新闻稿、邮件来稿都可以；不用再贴进公网 AI。")}>
                  <textarea value={form.text} onChange={(e) => setForm({ ...form, text: e.target.value })} style={{ minHeight: 140 }} />
                </Field>
              </>
            )}
            {styleSource && (
              <div className="field style-instruction">
                <label htmlFor="style-instruction">{t("写作提示")}</label>
                <div className="style-instruction-source">{styleSource.title}</div>
                <textarea id="style-instruction" rows={5} maxLength={2000} value={instruction}
                  onChange={(e) => setEditedInstruction(e.target.value)} />
                <button type="button" className="reading-action" onClick={() => { setStyleSource(null); setEditedInstruction(null); }}>
                  {t("清除提示")}
                </button>
              </div>
            )}
            <>
              <Field label={t("稿子语言")}>
                <select value={form.lang || lang} onChange={(e) => setForm({ ...form, lang: e.target.value })}>
                  <option value="zh">{t("中文")}</option><option value="en">{t("英文")}</option>
                </select>
              </Field>
              <Field label={t("审核通过后")}>
                <select value={form.publish} onChange={(e) => setForm({ ...form, publish: e.target.value })}>
                  <option value="">{t("只走到审核通过")}</option>
                  <option value="website">{t("发到 WordPress")}</option>
                </select>
              </Field>
            </>
            {form.publish && (
              <Field label={t("发布方式")}>
                <select value={form.mode} onChange={(e) => setForm({ ...form, mode: e.target.value })}>
                  <option value="draft">{t("存成 WordPress 草稿")}</option>
                  <option value="publish">{t("直接发布")}</option>
                </select>
              </Field>
            )}
            {faultsOn && (
              <Field label={t("演示：制造一个故障")} hint={t("服务端开了 WORKFLOW_FAULTS，平时不会出现")}>
                <select value={form.fault} onChange={(e) => setForm({ ...form, fault: e.target.value })}>
                  <option value="">{t("不制造故障")}</option>
                  {FAULTS.map((f, i) => <option key={i} value={i}>{t(f[2])}</option>)}
                </select>
              </Field>
            )}
            <Btn kind="primary" block disabled={form.source === "paste" ? form.text.trim().length < 200 : !form.article_id}
              busy={busy === "start"} onClick={start}>{t("开始流程")}</Btn>
          </Panel>}

          <div className="queue-stories">
            {runs && runs.length ? runs.map((r, index) => (
              <button type="button" key={r.run_id} className="run-choice"
                aria-current={selectedId===r.run_id?"true":undefined} onClick={()=>openRun(r.run_id)}>
                <span className="queue-id">{String(index+1).padStart(2,"0")}</span>
                {DEMO && <Cover id={r.article_id} small />}
                <span className="queue-item">
                  <b>{clip(titleOf(r.article_id) || r.article_id, 100)}</b>
                  <span><StatusPill s={r.status} /> {en()?r.current_label_en:r.current_label} · {relTime(r.updated_at)} {r.created_by}</span>
                </span>
                <span aria-hidden="true">→</span>
              </button>
            )) : <Empty title={tf("还没有来稿","No stories yet")} sub={tf("从文章库选择一篇，或粘贴来稿。","Choose a story from your library or paste a new one.")} />}
          </div>
        </div>
    </div>
  );
}

/* ------------------------------------------------------------------ 顶部概览 */
function StatsStrip({ stats }) {
  const s = stats || {};
  const items = [
    [t("流程"), s.runs ?? "—", tf("{n} 条等人处理", "{n} waiting on people", { n: (s.waiting || 0) + (s.needs_attention || 0) })],
    [t("平均到审核"), fmtSec(s.avg_seconds_to_review), t("从开始到稿子进审核队列")],
    [t("一次通过校验"), s.first_pass_rate == null ? "—" : `${Math.round(s.first_pass_rate * 100)}%`, t("模型第一次输出就合格的比例")],
    [t("自动重试"), s.auto_retries ?? "—", t("临时故障自动恢复的次数")],
    [t("模型费用（估算）"), fmtUsd(s.cost_usd), tf("{n} 个词元", "{n} tokens", { n: (s.tokens || 0).toLocaleString() })],
  ];
  return (
    <div className="pl-stats">
      {items.map(([label, value, sub]) => (
        <div key={label} className="pl-stat"><div className="sl">{label}</div><div className="sv">{value}</div><div className="sx">{sub}</div></div>
      ))}
    </div>
  );
}

/* ------------------------------------------------------------------ 流程图 */
const GLYPH = {
  doc: <path d="M7 3.5h7l4 4V20a.5.5 0 0 1-.5.5h-10A.5.5 0 0 1 7 20Z M14 3.5V8h4 M9.5 12h5M9.5 15.5h5" />,
  copy: <path d="M8 8h11v12H8Z M5 16V4h11" />,
  person: <path d="M12 12a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7Z M5 20c.8-3.5 3.5-5.5 7-5.5s6.2 2 7 5.5" />,
  book: <path d="M5 4.5h6a2 2 0 0 1 2 2V20a1.5 1.5 0 0 0-1.5-1.5H5Z M19 4.5h-6 M19 4.5V18.5h-6.5" />,
  spark: <path d="M12 3.5 13.9 9l5.6 1.9-5.6 1.9L12 18.5 10.1 12.8 4.5 10.9 10.1 9Z" />,
  shield: <path d="M12 3.5 19 6v6c0 4-3 7-7 8.5C8 19 5 16 5 12V6Z M9 12l2 2 4-4" />,
  send: <path d="M4 12 20 4l-5 16-3-7Z M12 13l8-9" />,
};

function nodeState(run, id, evs) {
  if (run.current_node === id) {
    if (run.status === "failed" || run.status === "interrupted") return "bad";
    if (run.status !== "stopped") return "cur";
  }
  if (evs.some((e) => e.node === id && ["done", "decision", "flag"].includes(e.kind))) return "done";
  return "todo";
}

function nodeNote(id, run, st, evs) {
  const m = run.metrics || {};
  const failures = evs.filter((e) => e.node === id && e.kind === "retry").length;
  if (failures) return tf("失败 {n} 次", "{n} failed tr{y}", { n: failures, y: failures === 1 ? "y" : "ies" });
  switch (id) {
    case "load_article": return st.article ? (en() ? `${st.article.words} words` : `${st.article.chars} 字`) : "";
    case "check_duplicates": return st.duplicates ? (st.duplicates.length ? tf("{n} 篇疑似", "{n} flagged", { n: st.duplicates.length }) : t("无重复")) : "";
    case "retrieve_style": return st.style ? (st.style.examples?.length ? tf("{n} 篇样例", "{n} examples", { n: st.style.examples.length }) : t("没找到")) : "";
    case "generate": return m.model_seconds ? tf("{s} 秒", "{s} s", {s: m.model_seconds}) : "";
    case "validate": return st.checks ? tf("{n} 个数字", "{n} figures", { n: st.checks.numbers_in_draft }) : "";
    case "human_review": return st.review ? (st.review.by || "") : run.status === "waiting_review" ? t("等你") : "";
    case "publish": return st.publish ? (st.publish.duplicate ? t("没有重复发") : t("已发出")) : "";
    default: return "";
  }
}

function Graph({ run, st }) {
  const evs = run.events || [];
  const steps = STEPS.filter((s) => !s.optional
    || (s.id === "duplicate_gate" && (st.duplicates || []).length)
    || (s.id === "publish" && run.options?.publish_platform));
  return (
    <div className="pl-graph">
      {steps.map((s, i) => {
        const state = nodeState(run, s.id, evs);
        return (
          <React.Fragment key={s.id}>
            {i > 0 && <span className={`pl-edge ${state !== "todo" ? "on" : ""}`} />}
            <div className={`pl-node ${state} ${s.human ? "human" : ""}`}>
              <span className="pl-ico">
                {state === "done" ? <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round"><path d="m6 12.5 4 4 8-9" /></svg>
                  : state === "bad" ? <b>!</b>
                    : <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">{GLYPH[s.icon]}</svg>}
              </span>
              <span className="pl-lbl">{t(s.label)}</span>
              <span className="pl-sub">{nodeNote(s.id, run, st, evs)}</span>
            </div>
          </React.Fragment>
        );
      })}
    </div>
  );
}

/* ------------------------------------------------------------------ 证据 */
function Evidence({ st, metrics }) {
  const style = st.style || {};
  const checks = st.checks || {};
  const m = metrics || {};
  const dups = st.duplicates || [];
  return (
    <div className="pl-evidence">
      <Panel title={t("查重")}>
        {dups.length ? dups.map((d) => (
          <div key={d.id} className="kv"><span className="k">{clip(d.title || d.id, 40)}</span><span className="v">{Number(d.score || 0).toFixed(2)}</span></div>
        )) : <div className="sm faint">{st.duplicates ? t("库里没有相似的文章。") : "—"}</div>}
      </Panel>
      <Panel title={t("风格样例")} sub={style.status ? `${t(({matched:"已匹配",empty:"未找到样例",disabled:"未启用",no_style_samples:"未找到样例",low_match:"匹配度低"})[style.status] || style.status)} · ${Number(style.confidence || 0).toFixed(2)}` : ""}>
        {(style.examples || []).length ? style.examples.map((e) => (
          <div key={e.article_id} className="kv"><span className="k">{clip(e.title, 40)}</span><span className="v">{Number(e.score || 0).toFixed(2)}</span></div>
        )) : <div className="sm faint">{style.status ? t("没有够像的范文；审核时重点看语气。") : "—"}</div>}
      </Panel>
      <Panel title={t("核对")}>
        {checks.model ? (
          <>
            <div className="kv"><span className="k">{t("数字：原文 / 稿子")}</span><span className="v">{checks.numbers_in_source} / {checks.numbers_in_draft}</span></div>
            <div className="kv"><span className="k">{t("原文以外的数字")}</span><span className="v" style={{ color: "var(--green)" }}>0</span></div>
            <div className="kv"><span className="k">{t("事实锚点")}</span><span className="v">{checks.fact_anchor_count}</span></div>
            <div className="kv"><span className="k">{t("第一次输出")}</span>
              <span className="v" style={{ color: checks.reasked_reason ? "var(--amber)" : "var(--green)" }}>
                {checks.reasked_reason ? t("被打回重做 1 次") : t("直接通过")}</span></div>
            {checks.reasked_reason && <div className="xs faint" style={{ marginTop: 4 }}>{checks.reasked_reason}</div>}
            <div className="pl-chips">{(checks.fact_anchors || []).slice(0, 6).map((a) => <span key={a} className="tag">{clip(a, 40)}</span>)}</div>
          </>
        ) : <div className="sm faint">—</div>}
      </Panel>
      <Panel title={t("花费")}>
        <div className="kv"><span className="k">{t("模型调用")}</span><span className="v">{m.model_calls ?? "—"}</span></div>
        <div className="kv"><span className="k">{t("用量（词元）")}</span><span className="v">{m.tokens_in != null ? `${m.tokens_in.toLocaleString()} / ${m.tokens_out.toLocaleString()}` : "—"}</span></div>
        <div className="kv"><span className="k">{t("模型耗时")}</span><span className="v">{m.model_seconds != null ? tf("{s} 秒", "{s} s", {s: m.model_seconds}) : "—"}</span></div>
        <div className="kv"><span className="k">{t("费用（估算）")}</span><span className="v">{fmtUsd(m.cost_usd)}</span></div>
        <div className="kv"><span className="k">{t("开始到审核")}</span><span className="v">{fmtSec(m.seconds_to_review)}</span></div>
      </Panel>
    </div>
  );
}

/* ------------------------------------------------------------------ 时间线 */
function Timeline({ events }) {
  return (
    <Panel title={t("每一步")} sub={String(events.length)}>
      <div className="timeline">
        {events.map((e) => (
          <div key={e.id} className="tl">
            <span className="tl-at">{DEMO ? e.at : (e.at || "").slice(11, 19)}</span>
            <span className="tl-node">{t(STEP_LABEL[e.node] || e.node)}</span>
            <span className={`tl-msg ${KIND[e.kind] || ""}`}>{msg(e)}</span>
          </div>
        ))}
      </div>
    </Panel>
  );
}
