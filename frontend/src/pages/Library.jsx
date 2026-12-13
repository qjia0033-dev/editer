import React, { useEffect, useMemo, useRef, useState } from "react";
import { api, runJob } from "../api.js";
import { useApp } from "../App.jsx";
import { Btn, Empty, Icon, Loading, clip, num, relTime, useToast } from "../components/ui.jsx";
import { t, tf, useLang } from "../i18n.js";
import { filterArticles } from "../libraryFilter.js";
import { Cover } from "./Desk.jsx";
import "./Library.css";

const DEMO = import.meta.env.MODE === "demo";
const DEFAULTS = { search: "", source: "", status: "all", rewritten: "all", drafted: "all" };

function FilterGroup({ name, label, options, value, onChange }) {
  return (
    <div className="library-facet" data-filter={name} role="group" aria-label={label}>
      <h3>{label}</h3>
      <div className="facet-options">
        {options.map(([id, text, count]) =>
          <button key={id} type="button" aria-pressed={value === id}
            onClick={() => onChange(name, id === value ? DEFAULTS[name] : id)}>
            <i aria-hidden="true">{value === id && <svg viewBox="0 0 16 16"><path d="M3 8l3.5 3.5L13 5" /></svg>}</i>
            <span>{text}</span><small aria-hidden="true">{num(count)}</small>
          </button>)}
      </div>
    </div>
  );
}

function sourceState(a) {
  return a.status === "ignored" ? t("已忽略") : a.status === "new" ? t("待处理") : t("已确认");
}

function articleTime(value, lang) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(lang === "zh" ? "zh-CN" : "en-GB", {
    month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23"
  });
}

export default function Library({filterPreset}) {
  const { core, reload, trackJob, navigate, takeHandoff } = useApp();
  const toast = useToast();
  const lang = useLang();
  const [f, setF] = useState(() => DEMO && filterPreset ? {...DEFAULTS,...api.filterPreset} : DEFAULTS);
  const [topic, setTopic] = useState("");
  const [rank, setRank] = useState(null);
  const [filtering, setFiltering] = useState(false);
  const [selectedId, setSelectedId] = useState(null);
  const [opened, setOpened] = useState(false);
  const [detail, setDetail] = useState({ loading: false, data: null, error: null });
  const [ingesting, setIngesting] = useState(false);
  const [updating, setUpdating] = useState(false);
  const requestId = useRef(0);
  const pane = useRef(null);
  const results = useRef(null);
  const handoff = useRef(null);

  useEffect(() => {
    const next = takeHandoff();
    if (next?.articleId) handoff.current = next.articleId;
    if (!handoff.current || !core.articles) return;
    const requested=core.articles.articles.find(x => x.id === handoff.current);
    handoff.current=null;
    if (!requested) return;
    setF({...DEFAULTS, status:requested.status === "ignored" ? "ignored" : "all"});
    setSelectedId(requested.id);
    setOpened(true);
  }, [takeHandoff, core.articles]);

  const draftsByArticle = useMemo(() => {
    const index = new Map();
    for (const d of core.drafts?.drafts || []) {
      if (d.article_id && !index.has(d.article_id)) index.set(d.article_id, d);
    }
    return index;
  }, [core.drafts]);

  const all = useMemo(
    () => (core.articles?.articles || []).map(a => ({...a,in_draft:draftsByArticle.has(a.id)})),
    [core.articles, draftsByArticle]
  );
  const order = useMemo(() => rank && new Map(rank.map((id, i) => [id,i])), [rank]);
  const list = useMemo(() => {
    const xs = filterArticles(all, f);
    if (order) return xs.filter(a=>order.has(a.id)).sort((a,b)=>order.get(a.id)-order.get(b.id));
    return xs.sort((a,b) => String(b.published_at || "").localeCompare(String(a.published_at || "")));
  }, [all, f, order]);

  // Show how many items each option would yield with all other filters left in place.
  const facets = useMemo(() => {
    const available = order ? all.filter(a=>order.has(a.id)) : all;
    const bySource = filterArticles(available, {...f, source:""});
    const counts = new Map(all.filter(a=>a.source).map(a=>[a.source,0]));
    bySource.forEach(a=>{ if(a.source) counts.set(a.source, counts.get(a.source)+1); });
    const byRewrite = filterArticles(available, {...f, rewritten:"all"});
    const yes = byRewrite.filter(a=>a.has_rewrite).length;
    return {sources: [...counts], sourceTotal: bySource.length, rewritten: yes, rewriteTotal: byRewrite.length};
  }, [all, f, order]);

  const selected = list.find(a=>a.id === selectedId) || list[0];
  const activeId = selected?.id;
  useEffect(() => {
    if (!activeId) { setOpened(false); setDetail({loading:false,data:null,error:null}); return; }
    let alive = true;
    pane.current?.scrollTo(0,0);
    setDetail({loading:true,data:null,error:null});
    api.article(activeId)
      .then(data=> {if (alive) setDetail({loading:false,data,error:null});})
      .catch(e=> {if (alive) setDetail({loading:false,data:null,error:e.message});});
    return () => { alive = false; };
  }, [activeId]);

  useEffect(()=>{
    if (opened && window.matchMedia("(max-width: 760px)").matches) {
      pane.current?.scrollIntoView({block:"start"});
      pane.current?.focus({preventScroll:true});
    }
  }, [opened,activeId]);

  function choose(name, value) {
    setF(prev=>({...prev,[name]:value}));
    setSelectedId(null);
    setOpened(false);
    results.current?.scrollTo(0,0);
  }
  function clearFilters() {
    requestId.current++;
    setF(DEFAULTS);
    setTopic("");setFiltering(false);setRank(null);
    setSelectedId(null);setOpened(false);
    results.current?.scrollTo(0,0);
  }
  async function ingestAll() {
    setIngesting(true);
    try {
      const r = await runJob("/jobs/ingest", {}, trackJob);
      const fails = (r.sources || []).filter(x=>x && x.ok === false);
      toast(tf("采集完成，新增 {n} 篇", "Ingested {n} new", { n: r.ingested || 0 })
        + (fails.length ? tf("，{n} 个来源失败", ", {n} source(s) failed", { n: fails.length }) : ""), fails.length ? "err" : "ok");
      await reload();
    } catch (e) { toast(e.message, "err"); }
    finally {setIngesting(false);}
  }
  async function runTopicFilter() {
    const version=++requestId.current;
    setFiltering(true);
    try {
      const r = await api.filter({ query: topic, only_new: false, hide_rewritten: false, top_n: 60 });
      if (version!==requestId.current) return;
      const ids = r.candidates.map(x=>x.id);
      setRank(ids);
      setSelectedId(null);
      if (!ids.length) toast(tf("没有匹配到文章","No matches found"), "err");
    } catch(e) {if(version===requestId.current) toast(e.message,"err");}
    finally {if(version===requestId.current) setFiltering(false);}
  }
  async function updateArticle(kind,id,openDesk=false) {
    setUpdating(true);
    try {
      await (kind === "confirm" ? api.confirm([id]) : api.ignore([id]));
      await reload();
      if(openDesk) navigate("pipeline",{articleId:id});
      else {
        toast(kind === "confirm" ? t("已确认") : t("已忽略"), "ok");
        setOpened(false);
      }
    } catch (e) { toast(e.message,"err"); }
    finally {setUpdating(false);}
  }

  const a = detail.data && detail.data.id === activeId ? {...detail.data, ...selected, full_text:detail.data.full_text} : null;
  const draft = draftsByArticle.get(activeId);
  const count = Object.keys(DEFAULTS).filter(k=>f[k]!==DEFAULTS[k]).length + Number(!!rank);
  const advanced=f.status!=="all" || f.drafted!=="all" || !!rank;
  const total=all.filter(x=>f.status==="ignored" ? x.status==="ignored" : x.status!=="ignored").length;
  const resultLabel=tf("{n} 篇","{n} stories",{n:num(list.length)});
  const trial=DEMO && location.protocol!=="file:";
  const loading = !core.articles;

  return (
    <div className="library-page" data-reading={opened}>
      <header className="library-top">
        <h1>{t("文章库")}</h1>
        <span className="library-total">{tf("共 {n} 篇","{n} stories",{n:num(total)})}</span>
        <span className="library-stage">{tf("先选稿，再交给 AI 改写","Choose a story before AI rewriting")}</span>
        <div className="library-search">
          <Icon.search size={19} />
          <input type="search" value={f.search} onChange={e=>choose("search",e.target.value)}
            aria-label={t("搜索标题、来源、摘要")} placeholder={t("搜索标题、来源、摘要")} />
        </div>
        {trial && <a className="library-trial" href="../trial/">
          <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="14" r="8"/><path d="M9 2h6m-3 0v4m0 8 3-3m3-3 2-2"/></svg>
          计时试用
        </a>}
        <Btn className="library-ingest" busy={ingesting} onClick={ingestAll}>
          <Icon.down size={17}/>{ingesting ? t("采集中…") : DEMO ? "采集样例" : t("采集全部")}
        </Btn>
      </header>
      <div className="library-workspace">
        <aside className="library-filters" aria-label={tf("筛选条件","Filters")}>
          <div className="library-row">
            <h2><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M2 6h3m4 0h9M2 14h9m4 0h3"/><circle cx="7" cy="6" r="2"/><circle cx="13" cy="14" r="2"/></svg>
              {tf("筛选","Filters")}</h2>
            <button className="library-clear" type="button" disabled={!count && !topic && !filtering} onClick={clearFilters}>{tf("清空筛选","Clear filters")}</button>
          </div>
          <FilterGroup name="source" label={t("来源")} value={f.source} onChange={choose}
            options={[["",t("全部来源"),facets.sourceTotal], ...facets.sources.map(([name,n])=>[name,t(name),n])]} />
          <FilterGroup name="rewritten" label={tf("改写状态","Rewrite status")} value={f.rewritten} onChange={choose}
            options={[["all",t("全部"),facets.rewriteTotal],["no",t("未改写"),facets.rewriteTotal-facets.rewritten],["yes",t("已改写"),facets.rewritten]]} />
          <details className="library-more">
            <summary>{tf("更多筛选","More filters")}{advanced && <span> · {tf("已应用","Active")}</span>}</summary>
            <label>{tf("来稿状态","Article status")}
              <select value={f.status} onChange={e=>choose("status",e.target.value)}>
                <option value="all">{t("全部状态")}</option><option value="new">{t("待处理")}</option>
                <option value="saved">{t("已确认")}</option><option value="ignored">{t("已忽略")}</option>
              </select>
            </label>
            <label>{t("草稿")}
              <select value={f.drafted} onChange={e=>choose("drafted",e.target.value)}>
                <option value="all">{t("草稿：全部")}</option><option value="yes">{t("已入草稿")}</option><option value="no">{t("未入草稿")}</option>
              </select>
            </label>
            {!DEMO && <>
              <label>{tf("按主题筛选","Filter by topic")}
                <input type="text" value={topic} onChange={e=>{
                  requestId.current++;
                  setTopic(e.target.value);
                  setRank(null);
                  setFiltering(false);
                }} placeholder={t("例如：AI 融资、零售转型")} />
              </label>
              <Btn sm disabled={!topic.trim()} busy={filtering} onClick={runTopicFilter}>{filtering ? t("筛选中…") : t("按相关度排序")}</Btn>
              {rank && <Btn sm kind="ghost" onClick={()=>setRank(null)}>{t("清除智能筛选")}</Btn>}
            </>}
          </details>
        </aside>

        <section className="library-results" aria-label={tf("筛选结果","Results")}>
          <div className="library-row">
            <h2>{count ? tf("筛选结果","Results") : tf("全部来稿","All stories")}
              <span className="library-result-count" role="status">{resultLabel}</span>
            </h2>
            <span className="library-sort">{rank ? tf("按相关度","By relevance") : tf("最新优先","Newest first")}</span>
          </div>
          <div className="library-list" ref={results}>
            {loading ? <Loading/> : list.length ? list.map(x=>(
              <button type="button" key={x.id} className="library-item" aria-current={activeId===x.id?"true":undefined}
                onClick={()=>{setSelectedId(x.id);setOpened(true);}}>
                {DEMO && <Cover id={x.id} small/>}
                <span className="library-meta"><span>{t(x.source || "—")}</span><time dateTime={x.published_at}>{relTime(x.published_at)}</time></span>
                <strong>{x.title || t("(无标题)")}</strong>
                <span className="library-summary">{clip(x.summary || "",130)}</span>
              </button>
            )) : <Empty title={t("没有符合条件的文章")} sub={tf("请调整筛选条件或搜索词。","Change your filters or search terms.")}/>}
          </div>
        </section>

        <article className="library-preview" tabIndex={-1} ref={pane} aria-label={t("文章详情")}>
          <button type="button" className="library-back" onClick={()=>{
            setOpened(false);
            requestAnimationFrame(()=>results.current?.querySelector('[aria-current]')?.focus());
          }}>
            ← {tf("返回列表","Back to results")}
          </button>
          {activeId && detail.loading && <Loading/>}
          {detail.error && <Empty title={t("载入失败")} sub={detail.error}/>}
          {!loading && !activeId && <Empty title={tf("暂无来稿","No stories")} sub={tf("清空筛选后查看其他来稿。","Clear filters to see other stories.")}/>}
          {a && <>
            <div className="library-byline">
              <span>{t(a.source || "—")}</span><time dateTime={a.published_at}>{articleTime(a.published_at,lang)}</time>
              <span className="library-state">{a.has_rewrite?t("已改写"):t("未改写")}</span>
            </div>
            <h2>{a.title || t("(无标题)")}</h2>
            {DEMO && <Cover id={a.id}/>}
            <div className="library-copy">{a.full_text || a.summary || t("（无正文）")}</div>
            <div className="library-info">
              <span>{sourceState(a)}</span><span>{num((a.full_text || "").length)} {t("字符")}</span>
              {a.in_draft && <span>{t("已入草稿")}</span>}
              {a.url && <a href={a.url} target="_blank" rel="noopener noreferrer">{t("原文链接 ↗")}</a>}
            </div>
            <div className="library-actions">
              {!draft && a.status!=="ignored" && <Btn kind="primary" disabled={updating}
                onClick={()=>a.status==="new" ? updateArticle("confirm",a.id,true) : navigate("pipeline",{articleId:a.id})}>
                {DEMO ? "模拟 AI 改写这篇" : tf("送到审稿台","Send to desk")}<Icon.arrow/>
              </Btn>}
              {!draft && a.status!=="ignored" && <span className="library-hint">
                {DEMO ? "只演示这篇，不调用模型" : tf("确认设置并开始流程后才会改写", "Review settings and start the workflow to rewrite")}
              </span>}
              {DEMO && draft && <Btn kind="primary" onClick={()=>navigate("pipeline",{articleId:a.id})}>打开审稿台</Btn>}
              {draft && <Btn onClick={()=>navigate("review",{selectedId:draft.id,tab:draft.status==="draft" ? (draft.submitted===false?"inbox":"pending") : draft.status})}>{t("查看草稿")}</Btn>}
              {a.status==="new" && <Btn disabled={updating} onClick={()=>updateArticle("confirm",a.id)}>{t("确认")}</Btn>}
              {a.status!=="ignored" ? <Btn kind="ghost" disabled={updating} onClick={()=>updateArticle("ignore",a.id)}>{t("忽略")}</Btn>
                : <Btn disabled={updating} onClick={()=>updateArticle("confirm",a.id)}>{t("重新确认")}</Btn>}
            </div>
          </>}
        </article>
      </div>
    </div>
  );
}
