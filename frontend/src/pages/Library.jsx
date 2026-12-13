import React, { useEffect, useMemo, useState } from "react";
import { api, runJob } from "../api.js";
import { useApp } from "../App.jsx";
import { Btn, Empty, Field, Loading, Panel, Pill, Stat, clip, fmtDate, num, relTime, useToast } from "../components/ui.jsx";
import { t, tf } from "../i18n.js";

function ArticlePill({ a }) {
  if (a.in_draft) return <Pill kind="violet">{t("已入草稿")}</Pill>;
  if (a.has_rewrite) return <Pill kind="violet">{t("已改写")}</Pill>;
  if (a.status === "saved") return <Pill kind="green">{t("已确认")}</Pill>;
  if (a.status === "ignored") return <Pill>{t("已忽略")}</Pill>;
  return <Pill kind="blue">{t("待处理")}</Pill>;
}

const DEMO = import.meta.env.MODE === "demo";
export default function Library() {
  const { core, reload, trackJob, navigate, takeHandoff } = useApp();
  const toast = useToast();
  const [f, setF] = useState({ search: "", source: "", status: "all", rewritten: "all", drafted: "all" });
  const [topic, setTopic] = useState("");
  const [rank, setRank] = useState(null);
  const [filtering, setFiltering] = useState(false);
  const [selectedId, setSelectedId] = useState(null);
  useEffect(()=>{
    const h=takeHandoff();
    if(h?.articleId) {
      setSelectedId(h.articleId);
      if(core.articles?.articles.find(x=>x.id===h.articleId)?.status==="ignored")
        setF(prev=>({...prev,status:"ignored"}));
    }
  },[takeHandoff]);
  const [detail, setDetail] = useState({ loading: false, data: null, error: null });
  const [ingesting, setIngesting] = useState(false);

  const draftsByArticle = useMemo(() => {
    const m = {};
    (core.drafts?.drafts || []).forEach((d) => { if (d.article_id) m[d.article_id] = d; });
    return m;
  }, [core.drafts]);

  const all = useMemo(
    () => (core.articles?.articles || []).map((a) => ({ ...a, in_draft: !!draftsByArticle[a.id] })),
    [core.articles, draftsByArticle]
  );

  const sources = useMemo(() => [...new Set(all.map((a) => a.source).filter(Boolean))].sort(), [all]);

  const list = useMemo(() => {
    let xs = all;
    if (f.source) xs = xs.filter((a) => a.source === f.source);
    if (f.status === "new") xs = xs.filter((a) => a.status === "new");
    else if (f.status === "saved") xs = xs.filter((a) => a.status === "saved");
    else if (f.status === "ignored") xs = xs.filter((a) => a.status === "ignored");
    else xs = xs.filter((a) => a.status !== "ignored");
    if (f.rewritten === "yes") xs = xs.filter((a) => a.has_rewrite);
    else if (f.rewritten === "no") xs = xs.filter((a) => !a.has_rewrite);
    if (f.drafted === "yes") xs = xs.filter((a) => a.in_draft);
    else if (f.drafted === "no") xs = xs.filter((a) => !a.in_draft);
    if (f.search) {
      const q = f.search.toLowerCase();
      xs = xs.filter((a) => `${a.title || ""} ${a.source || ""} ${a.summary || ""}`.toLowerCase().includes(q));
    }
    if (rank?.length) {
      const order = Object.fromEntries(rank.map((id, i) => [id, i]));
      return xs.filter((a) => order[a.id] != null).sort((a, b) => order[a.id] - order[b.id]);
    }
    return [...xs].sort((a, b) => String(b.published_at || "").localeCompare(String(a.published_at || "")));
  }, [all, f, rank]);

  useEffect(() => {
    if (!list.length) { setSelectedId(null); return; }
    setSelectedId(id => list.some(a=>a.id===id) ? id : list[0].id);
  }, [list, selectedId]);

  useEffect(() => {
    if (!selectedId) { setDetail({ loading: false, data: null, error: null }); return; }
    let alive = true;
    setDetail({ loading: true, data: null, error: null });
    api.article(selectedId)
      .then((d) => alive && setDetail({ loading: false, data: d, error: null }))
      .catch((e) => alive && setDetail({ loading: false, data: null, error: e.message }));
    return () => { alive = false; };
  }, [selectedId]);

  const counts = {
    all: all.filter((a) => a.status !== "ignored").length,
    new: all.filter((a) => a.status === "new").length,
    rewritten: all.filter((a) => a.has_rewrite).length,
    drafted: all.filter((a) => a.in_draft).length,
  };

  async function ingestAll() {
    setIngesting(true);
    try {
      const r = await runJob("/jobs/ingest", {}, trackJob);
      const fails = (r.sources || []).filter((x) => x && x.ok === false);
      toast(tf("采集完成：新增 {n} 篇", "Ingested {n} new", { n: r.ingested || 0 })
        + (fails.length ? tf("，{n} 个来源失败", ", {n} source(s) failed", { n: fails.length }) : ""), fails.length ? "err" : "ok");
      await reload();
    } catch (e) { toast(e.message, "err"); }
    setIngesting(false);
  }

  async function runTopicFilter() {
    setFiltering(true);
    try {
      const r = await api.filter({ query: topic, only_new: false, hide_rewritten: false, top_n: 60 });
      const ids = (r.results || []).map((x) => x.id);
      setRank(ids);
      if (!ids.length) toast("没有匹配到文章", "err");
    } catch (e) { toast(e.message, "err"); }
    setFiltering(false);
  }

  async function act(kind, id) {
    try {
      await (kind === "confirm" ? api.confirm([id]) : api.ignore([id]));
      toast(kind === "confirm" ? t("已确认") : t("已忽略"), "ok");
      await reload();
    } catch (e) { toast(e.message, "err"); }
  }

  const a = detail.data && detail.data.id === selectedId ? {...detail.data, status: all.find(x=>x.id===selectedId)?.status} : null;
  const draft = a ? draftsByArticle[a.id] : null;

  return (
    <div className="stack">
      <div style={{ display: "flex", flexWrap:"wrap", alignItems: "flex-start", gap: 20 }}>
        <div style={{ flex: "1 1 220px" }}>
          <p className="sm muted" style={{ margin: 0, lineHeight: 1.65, maxWidth: 780 }}>
            {DEMO ? "选择一篇文章查看全文，也可以采集一篇新的样例。" : t("所有采集、搜索和粘贴进来的文章都在这一页。点开看全文，按来源、状态、是否已改写、是否已入草稿筛选。")}
          </p>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <Btn onClick={() => navigate("sources")}>{t("来源管理")}</Btn>
          <Btn kind="primary" busy={ingesting} onClick={ingestAll}>{ingesting ? t("采集中…") : DEMO ? "采集样例" : t("采集全部")}</Btn>
        </div>
      </div>

      <div className="stats">
        <Stat label={t("文章")} value={num(counts.all)} sub={t("可用素材")} />
        <Stat label={t("待处理")} value={num(counts.new)} sub={t("还没确认")} />
        <Stat label={t("已改写")} value={num(counts.rewritten)} sub={tf("已生成初稿","First drafts created")} />
        <Stat label={t("已入草稿")} value={num(counts.drafted)} sub={tf("前往审核发布查看","See Review & publish")} />
      </div>

      <div className="split">
        <Panel
          title={t("文章列表")} sub={String(list.length)}
          right={rank ? <Btn kind="ghost" sm onClick={() => setRank(null)}>{t("清除智能筛选")}</Btn> : null}
          flush
        >
          <div style={{ padding: 16, borderBottom: "1px solid var(--border)" }}>
            <Field>
              <input type="search" value={f.search} onChange={(e) => setF({ ...f, search: e.target.value })} placeholder={t("搜索标题、来源、摘要")} />
            </Field>
            <div className="row-2" style={{ marginBottom: 8 }}>
              <select value={f.source} onChange={(e) => setF({ ...f, source: e.target.value })}>
                <option value="">{t("全部来源")}</option>{sources.map((x) => <option key={x} value={x}>{x}</option>)}
              </select>
              <select value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
                <option value="all">{t("全部状态")}</option><option value="new">{t("待处理")}</option>
                <option value="saved">{t("已确认")}</option><option value="ignored">{t("已忽略")}</option>
              </select>
            </div>
            <div className="row-2">
              <select value={f.rewritten} onChange={(e) => setF({ ...f, rewritten: e.target.value })}>
                <option value="all">{t("改写：全部")}</option><option value="yes">{t("已改写")}</option><option value="no">{t("未改写")}</option>
              </select>
              <select value={f.drafted} onChange={(e) => setF({ ...f, drafted: e.target.value })}>
                <option value="all">{t("草稿：全部")}</option><option value="yes">{t("已入草稿")}</option><option value="no">{t("未入草稿")}</option>
              </select>
            </div>
            {!DEMO && <details style={{ marginTop: 11 }}>
              <summary className="sm muted" style={{ cursor: "pointer" }}>{t("按主题智能筛选（向量召回）")}</summary>
              <Field>
                <input type="text" value={topic} onChange={(e) => setTopic(e.target.value)} placeholder={t("例如：AI 融资、零售转型")} style={{ marginTop: 8 }} />
              </Field>
              <Btn block sm busy={filtering} onClick={runTopicFilter}>{filtering ? t("筛选中…") : t("按相关度排序")}</Btn>
            </details>}
          </div>
          <div className="rowlist">
            {list.length ? list.map((x) => (
              <div key={x.id} className={`arow ${selectedId === x.id ? "sel" : ""}`} onClick={() => setSelectedId(x.id)}>
                <div className="at">{clip(x.title || t("(无标题)"), 96)}</div>
                <div className="am"><span>{t(x.source || "—")}</span><span>{relTime(x.published_at)}</span><ArticlePill a={x} /></div>
                <div className="ax">{clip(x.summary || "", 150)}</div>
              </div>
            )) : <Empty title={t("没有符合条件的文章")} sub={t("换个筛选条件，或先去来源管理采集。")} />}
          </div>
        </Panel>

        <Panel title={t("文章详情")} right={a ? <ArticlePill a={{ ...a, in_draft: !!draft }} /> : null}>
          {detail.loading && <Loading />}
          {detail.error && <Empty title={t("载入失败")} sub={detail.error} />}
          {!detail.loading && !detail.error && !a && <Empty title={t("选择一篇文章")} sub={t("右侧会显示全文、状态和下一步动作。")} />}
          {a && (
            <>
              <div style={{ fontSize: 20, fontWeight: 740, lineHeight: 1.35, letterSpacing: "-.2px" }}>{a.title || t("(无标题)")}</div>
              <div className="xs faint" style={{ display: "flex", gap: 12, flexWrap: "wrap", margin: "9px 0 14px" }}>
                <span>{t(a.source || "—")}</span><span>{fmtDate(a.published_at)}</span>
                <span>{num((a.full_text || "").length)} {t("字符")}</span>
                {a.url && <a href={a.url} target="_blank" rel="noopener noreferrer">{t("原文链接 ↗")}</a>}
              </div>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 14 }}>
                {!draft && a.status !== "ignored" && (
                  <Btn kind="primary" onClick={async () => {
                    if (a.status === "new") await act("confirm", a.id);
                    navigate("pipeline", { articleId: a.id });
                  }}>{tf("送到审稿台","Send to desk")}</Btn>
                )}
                {a.status === "new" && <Btn kind="good" onClick={() => act("confirm", a.id)}>{t("确认")}</Btn>}
                {DEMO && draft && <Btn kind="primary" onClick={()=>navigate("pipeline",{articleId:a.id})}>打开审稿台</Btn>}
                {draft && <Btn onClick={() => navigate("review", { selectedId: draft.id, tab: draft.status==="draft" ? (draft.submitted===false?"inbox":"pending") : draft.status })}>{t("查看草稿")}</Btn>}
                {a.status !== "ignored"
                  ? <Btn kind="ghost" onClick={() => act("ignore", a.id)}>{t("忽略")}</Btn>
                  : <Btn kind="good" onClick={() => act("confirm", a.id)}>{t("重新确认")}</Btn>}
              </div>
              <div className="orig">{a.full_text || a.summary || t("（无正文）")}</div>
            </>
          )}
        </Panel>
      </div>
    </div>
  );
}
