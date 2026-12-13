import React, { useEffect, useState } from "react";
import { api, runJob } from "../api.js";
import { useApp } from "../App.jsx";
import { Btn, Empty, Field, Loading, Notice, Panel, Pill, Stat, clip, num, relTime, useToast } from "../components/ui.jsx";
import { getLang, t, tf } from "../i18n.js";
import "./Sources.css";

const HEALTH = { healthy: ["green", "健康"], warning: ["amber", "警告"], failing: ["red", "失败"], unknown: ["", "未采集"] };

export default function Sources() {
  const [tab, setTab] = useState("feeds");
  return (
    <div className="stack">
      <div className="tabs">
        <button className={tab === "feeds" ? "active" : ""} onClick={() => setTab("feeds")}>{t("RSS 订阅源")}</button>
        <button className={tab === "web" ? "active" : ""} onClick={() => setTab("web")}>{t("全网搜索")}</button>
      </div>
      {tab === "feeds" ? <Feeds /> : <WebSearch />}
    </div>
  );
}

function SourceStyle({ source, onClose, onSaved, onImport }) {
  const modal = React.useRef(null);
  const [library, setLibrary] = useState(source.style_library || "");
  const [instruction, setInstruction] = useState(source.instruction || "");
  const [voices, setVoices] = useState(null);
  const [loadError, setLoadError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const bound = !!(source.style_library || source.instruction);
  const missing = voices && library && !voices.some(v => v.id === library);
  const changed = library !== (source.style_library || "") || instruction.trim() !== (source.instruction || "");

  useEffect(() => {
    const dialog = modal.current;
    dialog.showModal();
    // 载入风格库时，避免键盘焦点落在「解除绑定」上。
    dialog.querySelector("h2").focus();
    return () => dialog.close();
  }, []);

  useEffect(() => {
    let active = true;
    setLoadError("");
    api.brandVoices(getLang()).then(({ voices }) => {
      if (active) setVoices(voices.filter(v => v.id !== "__all__"));
    }).catch(e => { if (active) setLoadError(e.message); });
    return () => { active = false; };
  }, [attempt]);

  async function save(clear = false) {
    if (saving) return;
    setSaving(true);
    setError("");
    try {
      const result = await api.setSourceStyle({
        source: source.name,
        style_library: clear ? null : library || null,
        instruction: clear ? null : instruction.trim() || null,
      });
      onSaved(result.source);
    } catch (e) {
      setError(e.message);
      setSaving(false);
    }
  }

  return <dialog ref={modal} className="feed-style" aria-labelledby="feed-style-title"
    onCancel={event => { event.preventDefault(); if (!saving) onClose(); }}>
    <h2 id="feed-style-title" tabIndex={-1}>{tf("绑定风格", "Bind style")}</h2>
    <p className="feed-style-name">{source.name}</p>
    <p>{tf("此来源的来稿会沿用这些设置，改写时仍可单独调整。",
      "New drafts from this feed use these defaults. You can change them for one story.")}</p>
    {loadError ? <div className="feed-style-error" role="alert">
      {loadError} <Btn sm onClick={() => setAttempt(n => n + 1)}>{tf("重试", "Retry")}</Btn>
    </div> : !voices ? <Loading text={tf("正在读取风格库…", "Loading styles…")} /> : <>
      <div className="field">
        <label htmlFor="feed-style-library">{tf("默认风格库", "Default style library")}</label>
        <select id="feed-style-library" value={library} disabled={saving || (!voices.length && !library)}
          onChange={e => setLibrary(e.target.value)}>
          <option value="">{voices.length ? tf("跨库匹配", "Match across libraries") : tf("未指定风格库", "No library selected")}</option>
          {missing && <option disabled value={library}>{library} · {tf("不可用", "Unavailable")}</option>}
          {voices.map(v => <option key={v.id} value={v.id}>{v.name}</option>)}
        </select>
        {missing && <p className="feed-style-error" role="alert">{tf("原风格库已不可用，请重新选择。", "Select a library to replace the unavailable one.")}</p>}
        {!voices.length && <div className="feed-style-empty">
          <span>{tf("还没有范文，可先保存写作要求。", "No samples yet. You can still save writing instructions.")}</span>
          <Btn sm disabled={saving} onClick={onImport}>{tf("去风格库导入", "Import samples")}</Btn>
        </div>}
      </div>
      <div className="field">
        <label htmlFor="feed-style-instruction">{tf("默认写作要求", "Default writing instructions")}</label>
        <textarea id="feed-style-instruction" rows={4} maxLength={2000} disabled={saving}
          placeholder={tf("例如，先写当季营收，再写同比变化。", "For example, lead with quarterly revenue, then compare it with last year.")}
          value={instruction} onChange={e => setInstruction(e.target.value)} />
        <div className="hint">{instruction.length} / 2000</div>
      </div>
    </>}
    {error && <p className="feed-style-error" role="alert">{error}</p>}
    <div className="feed-style-actions">
      {bound && <Btn kind="ghost" disabled={saving} onClick={() => save(true)}
        title={tf("清除来源的风格和默认写作要求", "Clear the default library and writing instructions")}>
        {tf("解除绑定", "Unbind")}
      </Btn>}
      <Btn onClick={onClose} disabled={saving}>{t("取消")}</Btn>
      <Btn kind="primary" busy={saving} disabled={!voices || !!missing || !changed} onClick={() => save()}>{t("保存")}</Btn>
    </div>
  </dialog>;
}

function Feeds() {
  const { reload, trackJob, navigate } = useApp();
  const toast = useToast();
  const [data, setData] = useState(null);
  const [sourceError, setSourceError] = useState("");
  const [add, setAdd] = useState({ url: "", name: "" });
  const [busy, setBusy] = useState("");
  const [disc, setDisc] = useState({ q: "", results: null, busy: false });
  const [editing, setEditing] = useState(null);

  function styleSaved(source) {
    // 清空设置时服务端会移除对应字段，只沿用旧条目的采集状态。
    setData(prev => ({...prev, sources: prev.sources.map(row =>
      row.name === source.name ? {...source, health: row.health} : row)}));
    setEditing(null);
    toast(source.style_library || source.instruction
      ? tf("已保存来源的写作设置", "Feed defaults saved")
      : tf("已解除绑定", "Feed defaults cleared"), "ok");
  }

  const load = React.useCallback(async () => {
    setSourceError("");
    try { setData(await api.sources()); } catch (e) { setSourceError(e.message); }
  }, []);
  useEffect(() => { load(); }, [load]);

  async function ingest(name) {
    setBusy(name || "all");
    try {
      const r = await runJob("/jobs/ingest", name ? { source: name } : {}, trackJob);
      const fails = (r.sources || []).filter((x) => x && x.ok === false);
      toast(tf("采集完成：新增 {n} 篇", "Ingested {n} new", { n: r.ingested || 0 })
        + (fails.length ? tf("，{n} 个来源失败", ", {n} source(s) failed", { n: fails.length }) : ""), fails.length ? "err" : "ok");
      await Promise.all([load(), reload()]);
    } catch (e) { toast(e.message, "err"); }
    setBusy("");
  }

  async function addSource() {
    if (!add.url.trim()) return toast("请填写地址", "err");
    setBusy("add");
    try {
      await api.addSource({ url: add.url.trim(), name: add.name.trim() || null, max_results: 25 });
      toast("已添加来源", "ok"); setAdd({ url: "", name: "" }); await load();
    } catch (e) { toast(e.message, "err"); }
    setBusy("");
  }

  async function discover() {
    if (!disc.q.trim()) return toast("请填写主题", "err");
    setDisc((d) => ({ ...d, busy: true }));
    try {
      const r = await api.searchSources({ query: disc.q.trim(), limit: 8, max_results: 25 });
      setDisc((d) => ({ ...d, busy: false, results: r }));
      if (r.web_error) toast(r.web_error, "err");
    } catch (e) { setDisc((d) => ({ ...d, busy: false })); toast(e.message, "err"); }
  }

  if (sourceError) return <Panel>
    <div role="alert" className="feed-style-error">
      {sourceError} <Btn sm onClick={load}>{tf("重试", "Retry")}</Btn>
    </div>
  </Panel>;
  if (!data) return <Panel><Loading /></Panel>;
  const ss = data.health_summary || {};
  const list = data.sources || [];

  return (
    <div className="stack">
      <div className="stats">
        <Stat label={t("来源总数")} value={num(ss.total || list.length)} sub="" />
        <Stat label={t("健康")} value={num(ss.healthy || 0)} sub="" />
        <Stat label={t("警告")} value={num(ss.warning || 0)} sub="" />
        <Stat label={t("失败")} value={num(ss.failing || 0)} sub="" />
      </div>

      <div className="split-wide">
        <Panel title={t("订阅来源")} sub={String(list.length)} flush
          right={<Btn sm busy={busy === "all"} onClick={() => ingest(null)}>{t("全部采集")}</Btn>}>
          {list.length ? (
            <ul className="feed-list">
                {list.map((s) => {
                  const h = s.health || {};
                  const [kind, label] = HEALTH[h.status] || ["", h.status || "—"];
                  return (
                    <li key={s.url}>
                      <div className="feed-details">
                        <div className="feed-heading">
                          <strong>{s.name || s.url}</strong>
                          <Pill kind={kind}>{HEALTH[h.status] ? t(label) : label}</Pill>
                        </div>
                        <div className="feed-address mono" title={s.url}>{s.url}</div>
                        <div className="feed-status">
                          {h.last_fetch_at && <span>{t("最近采集")} {relTime(h.last_fetch_at)}</span>}
                          {h.last_count != null && <span>{tf("{n} 篇", "{n} items", { n: h.last_count })}</span>}
                          {h.consecutive_failures > 0 && <span>{tf("连续失败 {n} 次", "{n} consecutive failures", { n: h.consecutive_failures })}</span>}
                        </div>
                        {h.last_error && <div className="feed-style-error">{clip(h.last_error, 80)}</div>}
                        {(s.style_library || s.instruction) && <div className="feed-default" title={s.instruction || ""}>
                          <strong>{s.style_library || tf("跨库匹配", "Across libraries")}</strong>
                          {s.instruction && <span>{s.instruction}</span>}
                        </div>}
                      </div>
                      <div className="feed-actions">
                        <Btn sm disabled={!!busy} onClick={() => setEditing(s)} aria-haspopup="dialog">
                          {tf("绑定风格", "Bind style")}
                        </Btn>
                        <Btn sm disabled={!!busy} busy={busy === (s.name || s.url)} onClick={() => ingest(s.name || s.url)}>{t("采集")}</Btn>
                      </div>
                    </li>
                  );
                })}
            </ul>
          ) : <Empty title={t("还没有来源")} sub={t("右侧添加 RSS 源，或用「发现来源」。")} />}
        </Panel>
        {editing && <SourceStyle source={editing} onClose={() => setEditing(null)} onSaved={styleSaved}
          onImport={() => navigate("voice")} />}

        <div className="stack">
          <Panel title={t("添加来源")}>
            <Field label={t("RSS / 网站地址")} hint={tf("填写网站地址后，系统会自动查找公开的订阅源。", "Enter a website to find its public feeds.")}>
              <input type="url" value={add.url} onChange={(e) => setAdd({ ...add, url: e.target.value })} placeholder="https://example.com/feed" />
            </Field>
            <Field label={t("名称（选填）")}>
              <input type="text" value={add.name} onChange={(e) => setAdd({ ...add, name: e.target.value })} placeholder={t("留空自动识别")} />
            </Field>
            <Btn block kind="primary" busy={busy === "add"} onClick={addSource}>{t("添加来源")}</Btn>
          </Panel>

          <Panel title={t("发现来源")}>
            <Field label={t("主题关键词")} hint={t("优先查找公开 RSS，并补充常用行业来源。")}>
              <input type="text" value={disc.q} onChange={(e) => setDisc({ ...disc, q: e.target.value })}
                onKeyDown={(e) => e.key === "Enter" && discover()} placeholder={t("例如：电动汽车")} />
            </Field>
            <Btn block busy={disc.busy} onClick={discover}>{t("查找")}</Btn>
            {disc.results && (
              <div style={{ marginTop: 12 }}>
                {(disc.results.sources || []).length ? (disc.results.sources || []).map((c) => (
                  <div className="evid" key={c.url}>
                    <div className="sm" style={{ fontWeight: 620 }}>{c.name || c.title}</div>
                    <div className="xs faint mono">{clip(c.url, 60)}</div>
                    <div style={{ marginTop: 5 }}>
                      {c.exists ? <Pill kind="green">{t("已存在")}</Pill> : (
                        <Btn sm onClick={async () => {
                          try { await api.addSource({ url: c.url, name: c.name || null, max_results: 25 }); toast("已添加", "ok"); await load(); }
                          catch (e) { toast(e.message, "err"); }
                        }}>{t("加入来源")}</Btn>
                      )}
                    </div>
                  </div>
                )) : <Empty title={t("没有找到候选来源")} />}
              </div>
            )}
          </Panel>
        </div>
      </div>
    </div>
  );
}

function WebSearch() {
  const { reload, navigate } = useApp();
  const toast = useToast();
  const [cfg, setCfg] = useState(null);
  const [q, setQ] = useState({ query: "", topic: "general", max: 10 });
  const [results, setResults] = useState(null);
  const [picked, setPicked] = useState(() => new Set());
  const [busy, setBusy] = useState("");
  const [feed, setFeed] = useState({ url: "", results: null });

  useEffect(() => { api.searchSettings().then(setCfg).catch(() => setCfg({ configured: false })); }, []);

  async function search() {
    if (!q.query.trim()) return toast("请输入主题", "err");
    setBusy("search");
    try {
      const r = await api.externalSearch({ query: q.query.trim(), topic: q.topic, max_results: Number(q.max) || 10 });
      setResults(r.results || []); setPicked(new Set());
    } catch (e) { toast(e.message, "err"); }
    setBusy("");
  }

  async function importPicked() {
    const items = (results || []).filter((x) => picked.has(x.url));
    if (!items.length) return toast("请先勾选文章", "err");
    setBusy("import");
    try {
      const r = await api.externalImport({ items: items.map((x) => ({ url: x.url, title: x.title || "", snippet: x.snippet || x.content || "", source: x.source || null, published_at: x.published_at || null })) });
      toast(tf("已导入 {a} 篇，跳过 {b} 篇", "Imported {a}, skipped {b}", { a: r.imported || 0, b: r.skipped || 0 }), "ok");
      await reload();
    } catch (e) { toast(e.message, "err"); }
    setBusy("");
  }

  async function findFeeds() {
    if (!feed.url.trim()) return toast("请输入网站地址", "err");
    setBusy("feed");
    try {
      const r = await api.feedSearch({ url: feed.url.trim() });
      setFeed((f) => ({ ...f, results: r.feeds || [] }));
      if (!(r.feeds || []).length) toast("这个网站没找到 RSS", "err");
    } catch (e) { toast(e.message, "err"); }
    setBusy("");
  }

  return (
    <div className="stack">
      {cfg && !cfg.configured && (
        <Notice kind="warn">
          <div style={{ flex: 1 }}>
            <b>{t("外部文章搜索未配置")}</b>
            <div style={{ marginTop: 3 }}>{tf("按主题搜索需要 Tavily 或 Brave 的接口密钥。按网站查找订阅源无需密钥。", "Topic search needs a Tavily or Brave API key. Finding feeds by site needs no key.")}</div>
          </div>
          <Btn sm kind="primary" onClick={() => navigate("settings")}>{t("去设置")}</Btn>
        </Notice>
      )}

      <div className="split-wide">
        <Panel title={t("搜索外部文章")} right={<Pill kind={cfg?.configured ? "green" : "amber"}>{cfg?.configured ? ({ tavily: "Tavily", brave: "Brave" }[cfg.provider] || cfg.provider) : t("未配置")}</Pill>}>
          <div style={{ display: "flex", gap: 8 }}>
            <input type="search" value={q.query} disabled={!cfg?.configured} onChange={(e) => setQ({ ...q, query: e.target.value })}
              onKeyDown={(e) => e.key === "Enter" && search()} placeholder={t("输入主题，如 AI 芯片 / 美联储")} />
            <Btn kind="primary" disabled={!cfg?.configured} busy={busy === "search"} onClick={search}>{t("搜索")}</Btn>
          </div>
          <div style={{ display: "flex", gap: 8, marginTop: 10 }}>
            <select value={q.topic} disabled={!cfg?.configured} onChange={(e) => setQ({ ...q, topic: e.target.value })} style={{ maxWidth: 150 }}>
              <option value="general">{t("综合")}</option><option value="news">{t("新闻")}</option><option value="finance">{t("财经")}</option>
            </select>
            <input type="number" min="1" max="30" value={q.max} disabled={!cfg?.configured} onChange={(e) => setQ({ ...q, max: e.target.value })} style={{ maxWidth: 110 }} />
            {!!(results || []).length && <Btn busy={busy === "import"} onClick={importPicked}>导入选中（{picked.size}）</Btn>}
          </div>

          {results && (
            <div style={{ marginTop: 14 }}>
              {results.length ? results.map((x) => (
                <div className="evid" key={x.url} style={{ display: "flex", gap: 10, alignItems: "flex-start" }}>
                  <input type="checkbox" checked={picked.has(x.url)} style={{ width: "auto", marginTop: 3 }}
                    onChange={(e) => setPicked((p) => { const n = new Set(p); e.target.checked ? n.add(x.url) : n.delete(x.url); return n; })} />
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div className="sm" style={{ fontWeight: 620 }}>{x.title}</div>
                    <div className="xs faint mono">{clip(x.url, 70)}</div>
                    <div className="xs muted" style={{ marginTop: 3, lineHeight: 1.55 }}>{clip(x.snippet || x.content || "", 180)}</div>
                  </div>
                </div>
              )) : <Empty title={t("没有搜到结果")} />}
            </div>
          )}
        </Panel>

        <Panel title={t("按网站找 RSS")} sub={tf("无需密钥", "No key needed")}>
          <Field label={t("网站地址")} hint={tf("使用 Feedsearch 查找公开订阅源。遇到网站验证时，请稍后再试。", "Find public feeds using Feedsearch. If blocked by a verification challenge, try again later.")}>
            <input type="url" value={feed.url} onChange={(e) => setFeed({ ...feed, url: e.target.value })}
              onKeyDown={(e) => e.key === "Enter" && findFeeds()} placeholder="https://example.com" />
          </Field>
          <Btn block busy={busy === "feed"} onClick={findFeeds}>{t("查找 RSS")}</Btn>
          {feed.results && (
            <div style={{ marginTop: 12 }}>
              {feed.results.length ? feed.results.map((f) => (
                <div className="evid" key={f.url}>
                  <div className="sm" style={{ fontWeight: 620 }}>{f.title || f.url}</div>
                  <div className="xs faint mono">{clip(f.url, 60)}</div>
                  <Btn sm style={{ marginTop: 5 }} onClick={async () => {
                    try { await api.addFeed({ url: f.url, name: f.title || null, max_results: 25 }); toast("已加入来源", "ok"); }
                    catch (e) { toast(e.message, "err"); }
                  }}>{t("加入来源")}</Btn>
                </div>
              )) : <Empty title={t("没找到 feed")} />}
            </div>
          )}
        </Panel>
      </div>
    </div>
  );
}
