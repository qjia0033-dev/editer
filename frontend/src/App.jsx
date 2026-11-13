import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { api, getToken, setToken } from "./api.js";
import { Btn, Field, Icon, Logo, Notice, ToastHost } from "./components/ui.jsx";
import Workbench from "./pages/Workbench.jsx";
import Library from "./pages/Library.jsx";
import Rewrite from "./pages/Rewrite.jsx";
import Detector from "./pages/Detector.jsx";
import Voice from "./pages/Voice.jsx";
import Sources from "./pages/Sources.jsx";
import Review from "./pages/Review.jsx";
import Settings from "./pages/Settings.jsx";
import Matrix from "./pages/Matrix.jsx";
import Pipeline from "./pages/Pipeline.jsx";
import { getLang, setLang, t, tf, useLang } from "./i18n.js";

/** 编辑部（BMI）用到的功能入口。「人话」的文案矩阵、写作工作台、自研检测单独页的代码还在，
 *  只是不在导航里（ALL_PAGES 里留着，别的页面跳过去时仍能打开）。 */
// 模块级常量：中文原文原样存着，渲染时才 t()——否则切语言不会重新求值。
const ALL_PAGES = [
  { id: "pipeline", group: "编辑部", color: "#0B4A7A", zh: "编辑部流程", en: "Editorial Pipeline", icon: Icon.flow, page: Pipeline, sub: "查重 → 找风格样例 → 改写 → 核对 → AI 腔检测（分数高就去 AI 腔）→ 人工审核 → 发布，每一步都看得到" },
  { id: "rewrite", group: "编辑部", color: "#BF5AF2", zh: "AI 改写", en: "AI Rewrite", icon: Icon.spark, page: Rewrite, sub: "粘贴一段文字：改写、人话改写（去 AI 腔）、翻译打散、AI 腔检测" },
  { id: "matrix", group: "创作", color: "#0A84FF", zh: "文案矩阵", en: "Content Matrix", icon: Icon.grid, page: Matrix, sub: "一份素材，按各平台规则写成多个版本" },
  { id: "workbench", group: "创作", color: "#FF9F0A", zh: "写作工作台", en: "Writing Studio", icon: Icon.pen, page: Workbench, sub: "输入来源、改写、检测、送审在这一页完成" },
  { id: "detector", group: "创作", color: "#FF453A", zh: "自研检测", en: "Self Detector", icon: Icon.target, page: Detector, sub: "九维文本质量检测，逐句给出问题和改法" },
  { id: "library", group: "素材", color: "#30B0C7", zh: "文章库", en: "Article Library", icon: Icon.library, page: Library, sub: "所有采集、搜索和粘贴进来的文章" },
  { id: "sources", group: "素材", color: "#34C759", zh: "来源管理", en: "Sources", icon: Icon.db, page: Sources, sub: "RSS 订阅源与全网搜索" },
  { id: "voice", group: "素材", color: "#FF375F", zh: "风格库", en: "House Style", icon: Icon.voice, page: Voice, sub: "放几篇编辑部的代表作，改写时按它们的写法来" },
  { id: "review", group: "发布", color: "#5E5CE6", zh: "审核发布", en: "Review & Publish", icon: Icon.check, page: Review, sub: "草稿箱、待审、通过与导出" },
  { id: "settings", group: "", color: "#8E8E93", zh: "设置", en: "Settings", icon: Icon.gear, page: Settings, sub: "写作模型、外部搜索与用量" },
];
const HIDDEN = new Set(["matrix", "workbench", "detector"]);
const NAV = ALL_PAGES.filter((n) => !HIDDEN.has(n.id));

/** 页面级错误边界：某一页渲染炸了只影响那一页，导航和其它页面照常可用。 */
class PageBoundary extends React.Component {
  constructor(p) { super(p); this.state = { error: null }; }
  static getDerivedStateFromError(error) { return { error }; }
  componentDidUpdate(prev) { if (prev.viewId !== this.props.viewId && this.state.error) this.setState({ error: null }); }
  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="panel"><div className="pb">
        <div className="empty">
          <div className="et">{t("这一页出错了")}</div>
          <div className="es">{String(this.state.error?.message || this.state.error)}</div>
          <div style={{ marginTop: 12 }}>
            <button className="btn" onClick={() => this.setState({ error: null })}>{t("重新加载这一页")}</button>
          </div>
        </div>
      </div></div>
    );
  }
}

/** 后台任务的标题和进度是后端给的中文；英文界面下换成英文。 */
function jobText(s) {
  if (getLang() !== "en" || !s) return s;
  return s
    .replace(/^采集：全部来源$/, "Ingest: all sources")
    .replace(/^采集：(\d+) 个来源$/, "Ingest: $1 sources")
    .replace(/^采集：(.+)$/, "Ingest: $1")
    .replace(/^采集 (.+)$/, "Fetching $1")
    .replace(/^重写中$/, "Rewriting");
}

/* ------------------------------------------------------ 全局共享数据 */
const AppCtx = createContext(null);
export const useApp = () => useContext(AppCtx);

function useCore(lang) {
  const [core, setCore] = useState({ articles: null, drafts: null, status: null, voices: [], tones: [] });
  const reload = useCallback(async () => {
    const [articles, drafts, status] = await Promise.all([
      api.articles().catch(() => ({ articles: [], count: 0 })),
      api.drafts().catch(() => ({ drafts: [], count: 0 })),
      api.status().catch(() => null),
    ]);
    setCore((c) => ({ ...c, articles, drafts, status }));
  }, []);
  const loadRefs = useCallback(async () => {
    const [voices, tones] = await Promise.all([
      api.styleLibraries().catch(() => ({ libraries: [] })),
      api.tonePresets(getLang()).catch(() => ({ presets: [] })),
    ]);
    setCore((c) => ({ ...c, voices: voices.libraries || [], tones: tones.presets || [] }));
  }, []);
  useEffect(() => { reload(); }, [reload]);
  // 语气库文案由后端按语言返回，切语言要重取
  useEffect(() => { loadRefs(); }, [loadRefs, lang]);
  return { core, reload };
}

function Main({ user, onLogout }) {
  const lang = useLang();          // 订阅语言：切换时整棵树重渲染
  const [view, setView] = useState("pipeline");
  const [jobs, setJobs] = useState([]);
  const [health, setHealth] = useState(null);
  const { core, reload } = useCore(lang);
  // 跨页面传递（文章库 → 工作台、检测 → 工作台）
  const handoff = useRef(null);

  useEffect(() => {
    let alive = true;
    const check = () => api.health().then((h) => alive && setHealth(h)).catch(() => alive && setHealth(false));
    check();
    const t = setInterval(check, 30000);
    return () => { alive = false; clearInterval(t); };
  }, []);

  const trackJob = useCallback((job) => {
    setJobs((xs) => {
      const rest = xs.filter((j) => j.id !== job.id);
      const next = [job, ...rest].slice(0, 3);
      if (job.status === "succeeded" || job.status === "failed") {
        setTimeout(() => setJobs((ys) => ys.filter((y) => y.id !== job.id)), 4500);
      }
      return next;
    });
  }, []);

  const navigate = useCallback((id, payload) => { handoff.current = payload || null; setView(id); }, []);
  const takeHandoff = useCallback(() => { const v = handoff.current; handoff.current = null; return v; }, []);

  const ctx = useMemo(() => ({ core, reload, trackJob, navigate, takeHandoff }), [core, reload, trackJob, navigate, takeHandoff]);
  const item = ALL_PAGES.find((n) => n.id === view) || NAV[0];
  const Page = item.page;
  const stats = core.drafts || {};
  const badge = { library: core.articles?.count, review: stats.pending_review, sources: core.status?.sources?.total };

  return (
    <ToastHost>
      <AppCtx.Provider value={ctx}>
        <div className="app">
          <aside className="sidebar">
            <div className="brand">
              <Logo size={30} />
              <div>
                <div className="bt">Newsroom AI</div>
                <div className="bs">{t("给中小企业媒体编辑部")}</div>
              </div>
            </div>
            <nav className="nav">
              {NAV.filter((n) => n.group).map((n, i, list) => {
                const I = n.icon;
                const b = badge[n.id];
                const alert = n.id === "sources" && (core.status?.sources?.failing || 0) > 0;
                const head = i === 0 || list[i - 1].group !== n.group;
                return (
                  <React.Fragment key={n.id}>
                    {head && <div className="nav-group">{t(n.group)}</div>}
                    <button className={view === n.id ? "active" : ""} onClick={() => navigate(n.id)}>
                      <span className="ico" style={{ color: n.color }}><I /></span>
                      <span className="lbl"><span>{lang === "en" ? n.en : n.zh}</span></span>
                      {b ? <span className={alert ? "badge alert" : "badge"}>{b}</span> : null}
                    </button>
                  </React.Fragment>
                );
              })}
            </nav>
            <div className="sidefoot">
              {NAV.filter((n) => !n.group).map((n) => {
                const I = n.icon;
                return (
                  <button key={n.id} className={view === n.id ? "navlink active" : "navlink"} onClick={() => navigate(n.id)}>
                    <span className="ico" style={{ color: n.color }}><I /></span>{lang === "en" ? n.en : n.zh}
                  </button>
                );
              })}
              <div className="sf-row">
                <span className={`dot ${health ? "ok" : health === false ? "bad" : ""}`} />
                <span>{health ? tf("后端正常 · {n} 来源", "Online · {n} sources", { n: health.sources }) : health === false ? t("后端未连接") : t("连接中…")}</span>
              </div>
              {user && (
                <div className="userbox">
                  <span>{user.username} · {user.role}</span>
                  <div className="spacer" style={{ flex: 1 }} />
                  <button className="btn ghost sm" onClick={onLogout}>{t("退出登录")}</button>
                </div>
              )}
              <div className="langseg" role="group" aria-label="language">
                <button className={lang === "zh" ? "active" : ""} onClick={() => setLang("zh")}>中文</button>
                <button className={lang === "en" ? "active" : ""} onClick={() => setLang("en")}>EN</button>
              </div>
            </div>
          </aside>

          <div className="workspace">
            <header className="topbar">
              <span className="tt-ico" style={{ color: item.color }}><item.icon size={26} /></span>
              <div>
                <div className="tt">{lang === "en" ? item.en : item.zh}</div>
                <div className="ts">{t(item.sub)}</div>
              </div>
              <div className="spacer" />
              {core.status?.rewrite?.configured
                ? <span className="pill blue"><span className="dot" style={{ background: "var(--accent)" }} />{core.status.rewrite.model}</span>
                : <span className="pill amber">{t("模型未配置")}</span>}
              <span className={health ? "pill green" : "pill"}><span className={`dot ${health ? "ok" : ""}`} />{health ? t("在线") : t("离线")}</span>
            </header>

            {jobs.length > 0 && (
              <div className="jobstrip">
                {jobs.map((j) => {
                  const p = j.progress || {};
                  const pct = p.percent || (j.status === "succeeded" ? 100 : j.status === "running" ? 45 : 10);
                  return (
                    <div className="jobcard" key={j.id}>
                      <div className="jh">
                        <span>{jobText(j.title || j.type)}</span>
                        <div className="spacer" style={{ flex: 1 }} />
                        <span className={`pill ${j.status === "failed" ? "red" : j.status === "succeeded" ? "green" : "amber"}`}>
                          {{ queued: t("排队"), running: t("进行中"), succeeded: t("完成"), failed: t("失败") }[j.status] || j.status}
                        </span>
                      </div>
                      <div className="jm">{j.status === "failed" ? j.error : jobText(p.message || "")}</div>
                      <div className="jbar"><i style={{ width: `${pct}%` }} /></div>
                    </div>
                  );
                })}
              </div>
            )}

            <main className="content">
              <PageBoundary viewId={view}><Page key={view} /></PageBoundary>
            </main>
          </div>
        </div>
      </AppCtx.Provider>
    </ToastHost>
  );
}

/* ------------------------------------------------------ 登录（后端 AUTH_MODE=on 时才出现） */
export default function App() {
  useLang();
  const [auth, setAuth] = useState({ checked: false, enabled: false, user: null });

  const check = useCallback(async () => {
    try {
      const st = await api.authStatus();
      if (!st.enabled) { setAuth({ checked: true, enabled: false, user: null }); return; }
      if (!getToken()) { setAuth({ checked: true, enabled: true, user: null }); return; }
      const me = await api.me().catch(() => null);
      setAuth({ checked: true, enabled: true, user: me });
    } catch {
      setAuth({ checked: true, enabled: false, user: null }); // 后端没连上：照常进界面，侧栏会显示「后端未连接」
    }
  }, []);
  useEffect(() => { check(); }, [check]);
  useEffect(() => {
    const onAuth = () => setAuth((a) => (a.enabled ? { ...a, user: null } : a));
    window.addEventListener("auth:required", onAuth);
    return () => window.removeEventListener("auth:required", onAuth);
  }, []);

  if (!auth.checked) return null;
  if (auth.enabled && !auth.user) return <Login onDone={(user) => setAuth({ checked: true, enabled: true, user })} />;
  const logout = async () => { await api.logout().catch(() => {}); setToken(""); setAuth((a) => ({ ...a, user: null })); };
  return <Main user={auth.enabled ? auth.user : null} onLogout={logout} />;
}

function Login({ onDone }) {
  const [form, setForm] = useState({ username: "", password: "" });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(e) {
    e.preventDefault();
    setBusy(true); setErr("");
    try {
      const r = await api.login(form);
      setToken(r.token);
      onDone({ username: r.username, role: r.role });
    } catch (x) { setErr(x.message); }
    setBusy(false);
  }
  return (
    <div className="login-wrap">
      <form className="login-card" onSubmit={submit}>
        <Logo size={34} />
        <div className="lt">Newsroom AI</div>
        <div className="ls">{t("账号由管理员分配。编辑能改写，审稿人能审核和发布。")}</div>
        {err && <div style={{ marginBottom: 12 }}><Notice kind="err">{err}</Notice></div>}
        <Field label={t("用户名")}><input type="text" autoComplete="username" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} /></Field>
        <Field label={t("密码")}><input type="password" autoComplete="current-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></Field>
        <Btn kind="primary" block busy={busy} disabled={!form.username || !form.password} type="submit">{t("登录")}</Btn>
      </form>
    </div>
  );
}
