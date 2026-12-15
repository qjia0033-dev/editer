import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { api, getToken, setToken } from "./api.js";
import { Btn, Field, Logo, Notice, ToastHost } from "./components/ui.jsx";
import Library from "./pages/Library.jsx";
import Voice from "./pages/Voice.jsx";
import Sources from "./pages/Sources.jsx";
import Review from "./pages/Review.jsx";
import Settings from "./pages/Settings.jsx";
import Pipeline from "./pages/Pipeline.jsx";
import Write from "./pages/Write.jsx";
import { getLang, setLang, t, tf, useLang } from "./i18n.js";
import { useInteractionGuard } from "./components/InteractionGuard.jsx";
import "./shell.css";

const DEMO = import.meta.env.MODE === "demo";
const DEMO_WRITES = DEMO && new Map([
  ["write/paste", { paste: true }],
  ["write/compare", { compare: true }],
  ["write/faq", { style: "faq" }],
  ["write/business", { style: "business" }],
  ...["brief", "business", "faq"].map(style => [
    "write/repair/" + style, { articleId: "repair", style, bindOnOpen: true },
  ]),
]);
// Only the two example checkboxes are shareable. No article text is passed in URLs.
function incomingDraft(route) {
  if (!DEMO) return;
  const [path, query] = route.split("?");
  const preset = path === "write" ? {} : DEMO_WRITES.get(path);
  if (!preset) return;
  if (!query) return preset;
  const keep = new URLSearchParams(query).get("keep");
  if (/^[01]{2}$/.test(keep)) return { ...preset, keep };
}

const NAV = [
  { id: "write", zh: "改写台", en: "Rewrite", page: Write },
  { id: "library", zh: "文章库", en: "Library", page: Library },
  { id: "sources", zh: "来源管理", en: "Sources", page: Sources, sub: "RSS 订阅源与全网搜索", demo: DEMO && "给每个来源选好写法，新稿就会自动沿用。" },
  { id: "voice", zh: "风格库", en: "House style", page: Voice, sub: "放几篇编辑部的代表作，改写时按它们的写法来", demo: DEMO && "选一篇来稿，或粘贴自己的文字。" },
  { id: "pipeline", zh: "审稿台", en: "Desk", page: Pipeline },
  { id: "review", zh: "审核发布", en: "Review & publish", page: Review, sub: "草稿箱、待审、通过与导出", demo: DEMO && "编辑、审核并导出文件。" },
  { id: "settings", zh: "设置", en: "Settings", page: Settings, sub: "写作模型、外部搜索与用量", demo: DEMO && "演示说明与数据管理。" },
];

function Wordmark() {
  return <span className="newsroom-wordmark"><Logo />Newsroom AI</span>;
}

function ThemePicker({ visible }) {
  const [mode, setMode] = useState("light");
  useEffect(() => {
    const media = matchMedia("(prefers-color-scheme: dark)");
    const apply = () => {
      document.documentElement.dataset.theme = mode === "system" ? (media.matches ? "dark" : "light") : mode;
    };
    apply();
    if (mode === "system") media.addEventListener("change", apply);
    return () => {
      media.removeEventListener("change", apply);
      delete document.documentElement.dataset.theme;
    };
  }, [mode]);
  if (!visible) return null;
  return (
    <label className="theme-picker">
      {tf("外观", "Theme")}
      <select value={mode} onChange={e => setMode(e.target.value)}>
        <option value="light">{tf("浅色", "Light")}</option>
        <option value="dark">{tf("深色", "Dark")}</option>
        <option value="system">{tf("跟随系统", "System")}</option>
      </select>
    </label>
  );
}

function Masthead({ view, lang, health, user, onLogout }) {
  const { navigate, core } = useApp();
  const [open, setOpen] = useState(null);
  const header = useRef(null);
  const profile = useRef(null);
  const navButton = useRef(null);
  const toggle = (name) => setOpen(prev => prev === name ? null : name);
  const go = id => { setOpen(null); navigate(id); };
  const userLabel = user && (lang === "en" ? user.role : ({ admin: "管理员", reviewer: "审稿人", editor: "编辑" })[user.role] || user.role);
  const profileLabel = DEMO ? "演示菜单" : tf("账户与语言", "Account & language");
  const status = health ? tf("后端正常 · {n} 来源", "Online · {n} sources", { n: health.sources }) : health === false ? t("后端未连接") : t("连接中…");

  useEffect(() => {
    if (!open) return;
    const dismiss = e => { if (!header.current?.contains(e.target)) setOpen(null); };
    const onKey = e => {
      if (e.key !== "Escape") return;
      (open === "nav" ? navButton : profile).current?.focus();
      setOpen(null);
    };
    document.addEventListener("pointerdown", dismiss);
    document.addEventListener("focusin", dismiss);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", dismiss);
      document.removeEventListener("focusin", dismiss);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <header className="newsroom-head" ref={header}>
      <button type="button" className="mast-button nav-toggle" aria-controls="desk-nav" ref={navButton}
        aria-label={open === "nav" ? tf("关闭导航", "Close navigation") : tf("打开导航", "Open navigation")}
        aria-expanded={open === "nav"} onClick={() => toggle("nav")}>
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d={open === "nav" ? "M5 5l14 14M5 19L19 5" : "M3 5h18M3 12h18M3 19h18"} /></svg>
      </button>
      <button type="button" className="mast-home" aria-label="Newsroom AI" onClick={() => go("write")}><Wordmark /></button>
      <nav id="desk-nav" className="desk-nav" aria-label={tf("工作台导航", "Workspace")} data-open={open === "nav"}>
        {NAV.filter(n => n.id !== "settings").map(n => (
          <button type="button" key={n.id} onClick={() => go(n.id)} aria-current={view === n.id ? "page" : undefined}>
            {n[lang]}
            {n.id === "sources" && core.status?.sources?.failing > 0 && <span className="dot bad" title={t("失败")} />}
          </button>
        ))}
      </nav>
      <div className="mast-actions">
        {DEMO ? <span className="mast-mode" title="虚构来稿，刷新重置，不对外发布">演示版</span>
          : <button type="button" className="mast-language" aria-label={t("语言切换")} onClick={() => { setOpen(null); setLang(lang === "zh" ? "en" : "zh"); }}>
            {lang === "zh" ? "EN" : "中文"}
          </button>}
        <button type="button" className="mast-button" aria-current={view === "settings" ? "page" : undefined}
          aria-label={t("设置")} title={t("设置")} onClick={() => go("settings")}>
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M9.5 4.3 10.3 2h3.4l.8 2.3 1.8.8 2.2-1 2.4 2.4-1 2.2.8 1.8 2.3.8v3.4l-2.3.8-.8 1.8 1 2.2-2.4 2.4-2.2-1-1.8.8-.8 2.3h-3.4l-.8-2.3-1.8-.8-2.2 1-2.4-2.4 1-2.2-.8-1.8-2.3-.8v-3.4l2.3-.8.8-1.8-1-2.2 2.4-2.4 2.2 1z" transform="translate(1.2 .3) scale(.9)" />
            <circle cx="12" cy="12" r="3.45" />
          </svg>
        </button>
        <button type="button" className="mast-profile" aria-expanded={open === "profile"} aria-controls="mast-menu"
          aria-label={profileLabel} title={profileLabel} ref={profile} onClick={() => toggle("profile")}>
          {DEMO ? <svg viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" aria-hidden="true">
            <circle cx="12" cy="8" r="4" /><path d="M4.5 20a7.5 6.5 0 0 1 15 0" />
          </svg> : user?.username?.slice(0, 1).toUpperCase() || "N"}
          {!DEMO && <span className={health ? "dot ok" : health === false ? "dot bad" : "dot"} title={status} />}
        </button>
        <div id="mast-menu" className="mast-menu" hidden={open !== "profile"}>
          {DEMO ? <>
            <p>稿件为虚构示例。刷新会重置修改，审核通过不会对外发布。</p>
            <button type="button" onClick={resetDemo}>重置演示</button>
            <a href="https://qjia0033-dev.github.io/newsroom-ai-portfolio/">返回作品集 <span aria-hidden="true">↗</span></a>
          </> : <>
            {user && <strong>{user.username} · {userLabel}</strong>}
            <p>{status}<br />{core.status?.rewrite?.configured ? core.status.rewrite.model : t("模型未配置")}</p>
            <div className="langseg" role="group" aria-label={t("语言切换")}>
              {["zh", "en"].map(code =>
                <button key={code} type="button" aria-pressed={lang === code} className={lang === code ? "active" : ""} onClick={() => setLang(code)}>
                  {code === "zh" ? "中文" : "EN"}
                </button>)}
            </div>
            {user && <button type="button" onClick={onLogout}>{t("退出登录")}</button>}
          </>}
          <ThemePicker visible={open === "profile"} />
        </div>
      </div>
    </header>
  );
}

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

function useCore() {
  const [core, setCore] = useState({ articles: null, drafts: null, status: null });
  const reload = useCallback(async () => {
    const [articles, drafts, status] = await Promise.all([
      api.articles().catch(() => ({ articles: [], count: 0 })),
      api.drafts().catch(() => ({ drafts: [], count: 0 })),
      api.status().catch(() => null),
    ]);
    setCore((c) => ({ ...c, articles, drafts, status }));
  }, []);
  useEffect(() => { reload(); }, [reload]);
  return { core, reload };
}

function clearRouteHash() {
  if (location.hash) history.replaceState(history.state, "", location.href.split("#")[0]);
}

function resetDemo() {
  const draft = incomingDraft(entryRoute());
  if (draft?.bindOnOpen || draft?.keep || draft?.compare || draft?.paste) clearRouteHash();
  location.reload();
}

function entryRoute() {
  if (!DEMO) return location.hash === "#desk" ? "pipeline" : "write";
  const target = location.hash.slice(1);
  if (target === "desk") return "pipeline";
  if (incomingDraft(target)) return target;
  return ["filter","source","figures","voice","sources","review","library"].includes(target) ? target : "write";
}

function Main({ user, onLogout }) {
  const lang = useLang();          // 订阅语言：切换时整棵树重渲染
  const [route, setRoute] = useState(entryRoute);
  const draftPreset = incomingDraft(route);
  const view = draftPreset ? "write" : route === "filter" ? "library" : ["source","figures"].includes(route) ? "pipeline" : route;
  const dirtyReview = useRef(false);
  const canLeave = useCallback(id => id === "review" || !dirtyReview.current ||
    window.confirm(tf("还有未保存的修改。放弃修改并离开？","Discard unsaved draft changes and leave?")), []);
  const [jobs, setJobs] = useState([]);
  const [health, setHealth] = useState(null);
  const { core, reload } = useCore();
  // 跨页面传递（文章库 → 编辑部流程或审核队列）
  const handoff = useRef(null);

  useEffect(() => {
    if (DEMO) return;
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

  useEffect(() => {
    if (!DEMO) return;
    function followHash(event) {
      const next = entryRoute();
      if (!canLeave(next)) {
        history.replaceState(history.state, "", event.oldURL);
        return;
      }
      handoff.current = null;
      setRoute(next);
    }
    window.addEventListener("hashchange", followHash);
    return () => window.removeEventListener("hashchange", followHash);
  }, [canLeave]);

  const navigate = useCallback((id, payload) => {
    if (!canLeave(id)) return;
    handoff.current = payload || null;
    clearRouteHash();
    setRoute(id);
  }, [canLeave]);
  const takeHandoff = useCallback(() => { const v = handoff.current; handoff.current = null; return v; }, []);

  const ctx = useMemo(() => ({ core, reload, trackJob, navigate, takeHandoff, dirtyReview }), [core, reload, trackJob, navigate, takeHandoff]);
  const item = NAV.find((n) => n.id === view) || NAV[0];
  const Page = item.page;
  useEffect(() => {
    document.querySelector(".content")?.scrollTo(0,0);
    window.scrollTo(0,0);
  }, [route]);

  return (
    <ToastHost>
      <AppCtx.Provider value={ctx}>
        <div className={`app newsroom-shell view-${view}${DEMO ? " demo" : ""}`}>
          <Masthead view={view} lang={lang} user={user} health={health} onLogout={onLogout} />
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
            {view !== "pipeline" && view !== "library" && view !== "write" && (
              <header className="section-intro">
                <h1>{item[lang]}</h1>
                <p>{DEMO ? item.demo : t(item.sub)}</p>
              </header>
            )}
            <PageBoundary viewId={route}><Page key={route} initialWrite={draftPreset} filterPreset={route === "filter"} openSource={route === "source" || route === "figures" ? route : null} /></PageBoundary>
          </main>
        </div>
      </AppCtx.Provider>
    </ToastHost>
  );
}

/* ------------------------------------------------------ 登录（后端 AUTH_MODE=on 时才出现） */
export default function App() {
  useInteractionGuard();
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
      setAuth({ checked: true, enabled: false, user: null }); // 后端没连上：照常进界面，账户菜单会显示「后端未连接」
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
        <Wordmark />
        <div className="ls">{t("账号由管理员分配。编辑能改写，审稿人能审核和发布。")}</div>
        {err && <div style={{ marginBottom: 12 }}><Notice kind="err">{err}</Notice></div>}
        <Field label={t("用户名")}><input type="text" autoComplete="username" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} /></Field>
        <Field label={t("密码")}><input type="password" autoComplete="current-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></Field>
        <Btn kind="primary" block busy={busy} disabled={!form.username || !form.password} type="submit">{t("登录")}</Btn>
      </form>
    </div>
  );
}
