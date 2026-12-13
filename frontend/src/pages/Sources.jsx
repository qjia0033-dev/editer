import React, { useEffect, useState } from "react";
import { api, runJob } from "../api.js";
import { useApp } from "../App.jsx";
import { Btn, Empty, Field, Loading, Notice, Panel, Pill, Stat, clip, num, relTime, useToast } from "../components/ui.jsx";
import { t, tf } from "../i18n.js";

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

function Feeds() {
  const { reload, trackJob, navigate } = useApp();
  const toast = useToast();
  const [data, setData] = useState(null);
  const [add, setAdd] = useState({ url: "", name: "" });
  const [busy, setBusy] = useState("");
  const [disc, setDisc] = useState({ q: "", results: null, busy: false });

  const load = React.useCallback(async () => {
    try { setData(await api.sources()); } catch (e) { toast(e.message, "err"); setData({ sources: [] }); }
  }, [toast]);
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
            <table className="tbl">
              <thead><tr><th>{t("来源")}</th><th className="nowrap">{t("健康")}</th><th className="nowrap">{t("最近采集")}</th><th className="nowrap">{t("失败")}</th><th /></tr></thead>
              <tbody>
                {list.map((s) => {
                  const h = s.health || {};
                  const [kind, label] = HEALTH[h.status] || ["", h.status || "—"];
                  return (
                    <tr key={s.url}>
                      <td>
                        <div className="ttl">{s.name || s.url}</div>
                        <div className="meta mono">{clip(s.url, 62)}</div>
                        {h.last_error && <div className="meta" style={{ color: "var(--red)" }}>{clip(h.last_error, 80)}</div>}
                      </td>
                      <td className="nowrap"><Pill kind={kind}>{HEALTH[h.status] ? t(label) : label}</Pill></td>
                      <td className="nowrap meta">{relTime(h.last_success_at || h.last_fetch_at)}{h.last_count != null && <><br />{tf("{n} 篇", "{n} items", { n: h.last_count })}</>}</td>
                      <td className="nowrap meta">{h.consecutive_failures || 0}</td>
                      <td className="nowrap right"><Btn sm busy={busy === (s.name || s.url)} onClick={() => ingest(s.name || s.url)}>{t("采集")}</Btn></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          ) : <Empty title={t("还没有来源")} sub={t("右侧添加 RSS 源，或用「发现来源」。")} />}
        </Panel>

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
