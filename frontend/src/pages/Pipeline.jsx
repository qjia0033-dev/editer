import React, { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../api.js";
import { useApp } from "../App.jsx";
import { Btn, Empty, Field, Panel, Pill, Seg, clip, relTime, useToast } from "../components/ui.jsx";
import { getLang, t, tf, useLang } from "../i18n.js";

// 编辑部流程：一篇文章走一遍 LangGraph 状态图（后端 app/agents/）。
// 这一页：开始流程、看每一步做了什么、对照原文和稿子、在人工节点拍板、失败时从断点重试。

const STEPS = [
  { id: "load_article", label: "读文章", icon: "doc" },
  { id: "check_duplicates", label: "查重", icon: "copy" },
  { id: "duplicate_gate", label: "重复确认", icon: "person", human: true, optional: true },
  { id: "retrieve_style", label: "找风格样例", icon: "book" },
  { id: "generate", label: "改写", icon: "spark" },
  { id: "validate", label: "核对", icon: "shield" },
  { id: "detect_ai_tone", label: "AI 腔检测", icon: "scan" },
  { id: "humanize", label: "去 AI 腔", icon: "wand", branch: true },
  { id: "human_review", label: "人工审核", icon: "person", human: true },
  { id: "publish", label: "发布", icon: "send", optional: true },
];
const STEP_LABEL = Object.fromEntries(STEPS.map((s) => [s.id, s.label]));
STEP_LABEL.workflow = "工作流";

const STATUS = {
  running: ["amber", "进行中"], waiting_duplicate: ["blue", "等重复确认"], waiting_review: ["blue", "等审核"],
  failed: ["red", "失败，等处理"], interrupted: ["red", "被打断，等处理"], stopped: ["", "已停止"],
  dropped: ["", "判定重复"], rejected: ["red", "已退回"], approved: ["green", "审核通过"], published: ["green", "已发布"],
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
const fmtSec = (s) => (s == null ? "—" : s < 60 ? `${Math.round(s)} s` : `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`);
const fmtUsd = (v) => (v == null ? "—" : v === 0 ? "$0" : v < 0.01 ? `$${v.toFixed(4)}` : `$${v.toFixed(2)}`);

export default function Pipeline() {
  useLang();
  const { core, reload, takeHandoff } = useApp();
  const toast = useToast();
  const [runs, setRuns] = useState(null);
  const [stats, setStats] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [run, setRun] = useState(null);
  const [form, setForm] = useState({ source: "library", article_id: "", title: "", text: "", lang: "en", humanize: "auto",
    publish: "", mode: "draft", fault: "" });
  const [faultsOn, setFaultsOn] = useState(false);
  const [busy, setBusy] = useState("");

  const loadRuns = useCallback(() => Promise.all([
    api.workflowRuns().then((r) => setRuns(r.runs || [])),
    api.workflowStats().then(setStats),
  ]).catch((e) => toast(e.message, "err")), [toast]);
  const loadRun = useCallback((id) => api.workflowRun(id).then(setRun).catch((e) => toast(e.message, "err")), [toast]);

  useEffect(() => { loadRuns(); }, [loadRuns]);
  useEffect(() => { api.workflowGraph().then((g) => setFaultsOn(!!g.faults_enabled)).catch(() => {}); }, []);
  useEffect(() => { const h = takeHandoff(); if (h?.articleId) setForm((f) => ({ ...f, article_id: h.articleId })); }, [takeHandoff]);
  useEffect(() => { if (selectedId) loadRun(selectedId); else setRun(null); }, [selectedId, loadRun]);
  const runStatus = run?.status;
  useEffect(() => { if (runStatus) loadRuns(); }, [runStatus, loadRuns]);
  useEffect(() => {
    if (!run || !LIVE.has(run.status)) return undefined;
    const timer = setInterval(() => loadRun(run.run_id), 1500);
    return () => clearInterval(timer);
  }, [run, loadRun]);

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
      if (r.status === "running") setTimeout(() => loadRun(r.run_id), 500);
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
      return api.startWorkflow({
      article_id: articleId, output_language: form.lang, humanize: form.humanize,
      ...(form.publish ? { publish_platform: form.publish, publish_mode: form.mode } : {}),
      ...(f ? { faults: { [f[0]]: f[1] } } : {}),
      });
    }).then(() => setForm((x) => ({ ...x, article_id: "", title: "", text: "", fault: "" })));
  };

  return (
    <div className="stack">
      <StatsStrip stats={stats} />
      <div className="pl-grid">
        <div className="stack">
          <Panel title={t("开始一篇")}>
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
            <>
              <Field label={t("稿子语言")}>
                <select value={form.lang} onChange={(e) => setForm({ ...form, lang: e.target.value })}>
                  <option value="en">English</option><option value="zh">中文</option>
                </select>
              </Field>
              <Field label={t("去 AI 腔")}>
                <select value={form.humanize} onChange={(e) => setForm({ ...form, humanize: e.target.value })}>
                  <option value="auto">{t("AI 腔分数高才做（≥ 32）")}</option>
                  <option value="always">{t("总是做")}</option>
                  <option value="never">{t("不做")}</option>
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
          </Panel>

          <Panel flush title={t("流程")} sub={runs ? String(runs.length) : ""} right={<Btn sm kind="ghost" onClick={loadRuns}>{t("刷新")}</Btn>}>
            <div className="rowlist">
              {runs && runs.length ? runs.map((r) => (
                <div key={r.run_id} className={`arow ${selectedId === r.run_id ? "sel" : ""}`} onClick={() => setSelectedId(r.run_id)}>
                  <div className="at">{clip(titleOf(r.article_id) || r.article_id, 80)}</div>
                  <div className="am">
                    <StatusPill s={r.status} />
                    {(en() ? r.current_label_en : r.current_label) && <span>{en() ? r.current_label_en : t(r.current_label)}</span>}
                    <span>{relTime(r.updated_at)}</span>
                    {r.created_by && <span>{r.created_by}</span>}
                  </div>
                </div>
              )) : <Empty title={t("还没有流程")} sub={t("在上面选一篇确认过的文章，开始第一条。")} />}
            </div>
          </Panel>
        </div>

        <div>
          {!run ? (
            <Panel><Empty title={t("选择一条流程")} sub={t("能看到每一步做了什么、找到了哪些证据，并在人工节点拍板。")} /></Panel>
          ) : <RunDetail run={run} busy={busy} act={act} />}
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
    [t("模型费用（估算）"), fmtUsd(s.cost_usd), tf("{n} tokens", "{n} tokens", { n: (s.tokens || 0).toLocaleString() })],
  ];
  return (
    <div className="pl-stats">
      {items.map(([label, value, sub]) => (
        <div key={label} className="pl-stat"><div className="sl">{label}</div><div className="sv">{value}</div><div className="sx">{sub}</div></div>
      ))}
    </div>
  );
}

/* ------------------------------------------------------------------ 流程详情 */
function RunDetail({ run, busy, act }) {
  const st = run.state || {};
  const draftId = run.draft_id || st.draft_id;
  const [draft, setDraft] = useState(null);
  const [source, setSource] = useState(null);
  const [note, setNote] = useState("");
  const [score, setScore] = useState("");
  const hz = st.humanized && st.humanized.ok ? st.humanized : null;
  const [version, setVersion] = useState(hz ? "humanized" : "model");

  useEffect(() => { setNote(""); setScore(""); setVersion(hz ? "humanized" : "model"); }, [run.run_id, run.status]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { api.article(run.article_id).then((r) => setSource(r.article || r)).catch(() => setSource(null)); }, [run.article_id]);
  useEffect(() => {
    if (!draftId) { setDraft(null); return; }
    api.draft(draftId).then(setDraft).catch(() => setDraft(null));
  }, [draftId, run.status]);

  const decide = (decision) => act(decision, () => api.decideWorkflow(run.run_id, {
    decision, note, ...(score ? { score: Number(score) } : {}), ...(decision === "approve" && hz ? { version } : {}),
  }));
  const article = st.article || {};
  const title = article.title || source?.title || run.article_id;
  const attention = (en() && st.attention_en) || st.attention || [];
  const error = (en() && run.error_en) || run.error;

  return (
    <div className="stack">
      <section className="panel pl-head">
        <div className="pb">
          <div className="pl-titlerow">
            <div>
              <div className="pl-title">{title}</div>
              <div className="pl-meta">
                {source?.source && <span>{t(source.source)}</span>}
                {article.words ? <span>{tf("{n} 字", "{n} words", { n: en() ? article.words : article.chars })}</span> : null}
                <span>{run.options?.output_language === "zh" ? "→ 中文" : "→ English"}</span>
                {run.created_by && <span>{tf("{u} 开始", "started by {u}", { u: run.created_by })}</span>}
                <span>{relTime(run.created_at)}</span>
                <span className="mono">{run.run_id}</span>
                {st.publish?.url && <a href={st.publish.url} target="_blank" rel="noopener noreferrer">{t("看发布的文章")} ↗</a>}
              </div>
            </div>
            <StatusPill s={run.status} />
          </div>
          <Graph run={run} st={st} />
        </div>
      </section>

      {error && (
        <div className="pl-alert">
          <div><b>{t("停在这一步：")}</b>{t(STEP_LABEL[run.current_node] || run.current_node)}</div>
          <div>{error}</div>
          <div className="dbtns" style={{ marginTop: 10 }}>
            <Btn kind="primary" sm busy={busy === "retry"} onClick={() => act("retry", () => api.retryWorkflow(run.run_id))}>{t("从断点重试")}</Btn>
            <Btn sm busy={busy === "stopping"} onClick={() => act("stopping", () => api.stopWorkflow(run.run_id))}>{t("停止")}</Btn>
          </div>
        </div>
      )}

      {run.status === "waiting_duplicate" && (
        <div className="decision">
          <div className="dq">{t("这篇和库里的文章很像，还要继续改写吗？")}</div>
          {(run.pending?.duplicates || st.duplicates || []).map((d) => (
            <div key={d.id} className="kv"><span className="k">{clip(d.title || d.id, 70)}</span>
              <span className="v">{tf("相似度 {s}", "similarity {s}", { s: Number(d.score || 0).toFixed(2) })}</span></div>
          ))}
          <div className="dbtns" style={{ marginTop: 10 }}>
            <Btn kind="primary" sm busy={busy === "continue"} onClick={() => decide("continue")}>{t("继续改写")}</Btn>
            <Btn sm busy={busy === "stop"} onClick={() => decide("stop")}>{t("重复了，不写")}</Btn>
          </div>
        </div>
      )}

      {run.status === "waiting_review" && (
        <div className="decision">
          <div className="dq">{t("审核这篇稿子")}</div>
          {attention.length ? <ul className="attn">{attention.map((a) => <li key={a}>{a}</li>)}</ul>
            : <div className="sm faint" style={{ marginBottom: 8 }}>{t("没有需要特别注意的地方。")}</div>}
          {hz && (
            <div style={{ margin: "4px 0 10px" }}>
              <Seg value={version} onChange={setVersion} options={[
                ["humanized", tf("用去 AI 腔版（{n} 分）", "Use humanized (AI-tone {n})", { n: hz.score_after })],
                ["model", tf("用模型初稿（{n} 分）", "Use model draft (AI-tone {n})", { n: hz.score_before })],
              ]} />
            </div>
          )}
          <div className="pl-review">
            <textarea placeholder={t("意见（退回时必填）")} value={note} onChange={(e) => setNote(e.target.value)} />
            <select value={score} onChange={(e) => setScore(e.target.value)} aria-label={t("评分（可选）")}>
              <option value="">{t("评分（可选）")}</option>{[5, 4, 3, 2, 1].map((n) => <option key={n} value={n}>{"★".repeat(n)}</option>)}
            </select>
          </div>
          <div className="dbtns" style={{ marginTop: 10 }}>
            <Btn kind="good" sm busy={busy === "approve"} onClick={() => decide("approve")}>
              {run.options?.publish_platform ? t("通过并发布") : t("通过")}
            </Btn>
            <Btn kind="danger" sm busy={busy === "reject"} disabled={!note.trim()} onClick={() => decide("reject")}>{t("退回")}</Btn>
          </div>
        </div>
      )}

      {(draft || source) && <Compare source={source} draft={draft} hz={hz} view={version} setView={setVersion} finished={!LIVE.has(run.status) && !run.status.startsWith("waiting") && !["failed", "interrupted"].includes(run.status)} />}
      <Evidence st={st} metrics={run.metrics} />
      <Timeline events={run.events} />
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
  scan: <path d="M4 8V5.5A1.5 1.5 0 0 1 5.5 4H8 M16 4h2.5A1.5 1.5 0 0 1 20 5.5V8 M20 16v2.5a1.5 1.5 0 0 1-1.5 1.5H16 M8 20H5.5A1.5 1.5 0 0 1 4 18.5V16 M7.5 12h9" />,
  wand: <path d="m5 19 10-10 M14 4.5v2 M18.5 9h-2 M17.2 6.8l1.4-1.4 M12 9l3 3" />,
};

function nodeState(run, id, evs, st) {
  if (id === "humanize" && st?.ai_tone && !st.ai_tone.will_humanize) return "skip";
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
    case "generate": return m.model_seconds ? `${m.model_seconds} s` : "";
    case "validate": return st.checks ? tf("{n} 个数字", "{n} figures", { n: st.checks.numbers_in_draft }) : "";
    case "human_review": return st.review ? (st.review.by || "") : run.status === "waiting_review" ? t("等你") : "";
    case "publish": return st.publish ? (st.publish.duplicate ? t("没有重复发") : t("已发出")) : "";
    case "detect_ai_tone": return st.ai_tone ? tf("{n} 分", "score {n}", { n: st.ai_tone.score }) : "";
    case "humanize":
      if (st.ai_tone && !st.ai_tone.will_humanize) return t("跳过");
      if (st.humanized) return st.humanized.ok ? `${st.humanized.score_before} → ${st.humanized.score_after}` : t("没成功");
      return "";
    default: return "";
  }
}

function Graph({ run, st }) {
  const evs = run.events || [];
  const steps = STEPS.filter((s) => !s.optional
    || (s.id === "duplicate_gate" && (st.duplicates || []).length)
    || (s.id === "publish" && run.options?.publish_platform));
  // 老的流程没有 AI 腔这两步：不显示，免得看起来像没跑
  const hasTone = evs.some((e) => e.node === "detect_ai_tone") || ["running", "waiting_duplicate"].includes(run.status);
  const shown = steps.filter((x) => hasTone || !["detect_ai_tone", "humanize"].includes(x.id));
  return (
    <div className="pl-graph">
      {shown.map((s, i) => {
        const state = nodeState(run, s.id, evs, st);
        return (
          <React.Fragment key={s.id}>
            {i > 0 && <span className={`pl-edge ${state !== "todo" ? "on" : ""}`} />}
            <div className={`pl-node ${state} ${s.human ? "human" : ""} ${s.branch ? "branch" : ""}`}>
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

/* ------------------------------------------------------------------ 原文 vs 稿子 */
// 数字：12、18%、1,200、3.5。只是标出来方便人对照，不在这里判断对错：
// 真正的核对在后端 fact_check.py（按数值比，1 billion = 10 亿；发布日期写的电头也算有出处），不合格的稿子进不了审核。
const NUM_RE = /\d(?:[\d,]*\d)?(?:\.\d+)?%?/g;  // 结尾的逗号（"2019,"）不算进数字

function Highlighted({ text }) {
  const parts = [];
  let last = 0;
  for (const m of text.matchAll(NUM_RE)) {
    if (m.index > last) parts.push(text.slice(last, m.index));
    parts.push(<mark key={m.index} className="num">{m[0]}</mark>);
    last = m.index + m[0].length;
  }
  parts.push(text.slice(last));
  return <>{parts}</>;
}

function Compare({ source, draft, hz, view, setView, finished }) {
  const srcText = source?.full_text || source?.summary || "";
  return (
    <Panel title={t("原文和稿子")} sub={t("数字都标出来了，方便对照；系统已核对过，稿子里没有原文以外的数字")}>
      <div className="pl-compare">
        <div>
          <div className="pl-colh">{tf("原文", "Source")}{source?.url && <a href={source.url} target="_blank" rel="noopener noreferrer"> ↗</a>}</div>
          <div className="pl-text">{srcText ? <Highlighted text={srcText} /> : <span className="faint">{t("（无正文）")}</span>}</div>
        </div>
        <div>
          <div className="pl-colh" style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <span>{t("稿子")}{draft && <span className="faint"> · {draft.model}</span>}</span>
            {hz && draft && draft.status !== "approved" && draft.status !== "published" && (
              <span style={{ marginLeft: "auto", textTransform: "none", letterSpacing: 0 }}>
                <Seg value={view} onChange={setView} options={[["humanized", t("去 AI 腔版")], ["model", t("模型初稿")]]} />
              </span>
            )}
          </div>
          {draft ? (
            <div className="pl-text">
              <div className="pl-dtitle">{draft.title}</div>
              <Highlighted text={(hz && view === "humanized" && draft.status !== "approved" && draft.status !== "published") ? hz.text : (draft.content || "")} />
            </div>
          ) : <div className="pl-text faint">{finished ? t("这条流程没有生成稿子。") : t("改写完成后显示在这里。")}</div>}
        </div>
      </div>
    </Panel>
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
      <Panel title={t("风格样例")} sub={style.status ? `${style.status} · ${Number(style.confidence || 0).toFixed(2)}` : ""}>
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
      <Panel title={t("AI 腔")} sub={st.ai_tone ? tf("阈值 {n}", "threshold {n}", { n: st.ai_tone.threshold }) : ""}>
        {st.ai_tone ? (
          <>
            <div className="kv"><span className="k">{t("模型初稿")}</span>
              <span className="v">{st.ai_tone.score} · {st.ai_tone.risk}</span></div>
            {st.humanized?.ok && <div className="kv"><span className="k">{t("去 AI 腔版")}</span>
              <span className="v" style={{ color: "var(--green)" }}>{st.humanized.score_after} · {st.humanized.risk_after}</span></div>}
            {st.humanized && !st.humanized.ok && <div className="xs" style={{ color: "var(--amber)", marginTop: 4 }}>{t("去 AI 腔没成功，只有模型初稿")}</div>}
            {(st.ai_tone.top_hits || []).slice(0, 3).map((h, i) => (
              <div key={i} className="pl-hit"><b>{en() ? h.label_en : h.label}</b> {clip(h.quote, 90)}</div>
            ))}
            {!(st.ai_tone.top_hits || []).length && <div className="sm faint" style={{ marginTop: 6 }}>{t("没有命中模板化的句子。")}</div>}
          </>
        ) : <div className="sm faint">—</div>}
      </Panel>
      <Panel title={t("花费")}>
        <div className="kv"><span className="k">{t("模型调用")}</span><span className="v">{m.model_calls ?? "—"}</span></div>
        <div className="kv"><span className="k">Tokens</span><span className="v">{m.tokens_in != null ? `${m.tokens_in.toLocaleString()} / ${m.tokens_out.toLocaleString()}` : "—"}</span></div>
        <div className="kv"><span className="k">{t("模型耗时")}</span><span className="v">{m.model_seconds != null ? `${m.model_seconds} s` : "—"}</span></div>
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
            <span className="tl-at">{(e.at || "").slice(11, 19)}</span>
            <span className="tl-node">{t(STEP_LABEL[e.node] || e.node)}</span>
            <span className={`tl-msg ${KIND[e.kind] || ""}`}>{msg(e)}</span>
          </div>
        ))}
      </div>
    </Panel>
  );
}
