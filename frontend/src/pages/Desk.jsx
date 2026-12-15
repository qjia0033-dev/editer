import React, { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { useApp } from "../App.jsx";
import { t, tf, useLang } from "../i18n.js";
import { useToast } from "../components/ui.jsx";
import "./Desk.css";
import FigureEvidence from "./FigureEvidence.jsx";
import DeskSplit from "./DeskSplit.jsx";
import {Feedback, LiveHistory} from "./DeskFeedback.jsx";

const DEMO = import.meta.env.MODE === "demo";
const covers = DEMO ? import.meta.glob("../demo/*.jpg", {eager:true, query:"?inline", import:"default"}) : {};
const captions = {
  retail:["商业","零售业","槟城家具门店"], fx:["财经","外汇","吉隆坡外汇柜台"],
  cargo:["商业","物流","夜间货运码头"], books:["商业","零售业","槟城社区书店"]
};
export function Cover({id,small=false}) {
  if (!DEMO) return null;
  const key=api.coverKey(id);
  if(key===null) return null;
  const src=covers["../demo/"+key+".jpg"];
  const caption=captions[key][2];
  if (small) return <img className="story-photo" src={src} alt=""/>;
  return <figure className="story-cover"><img className="story-photo" src={src} alt={caption} /><figcaption>{caption} · AI 示意图</figcaption></figure>;
}
const paths={
  left:"M15 5l-7 7 7 7",right:"M9 5l7 7-7 7",clock:"M12 2a10 10 0 1 0 .01 0M12 6v6l4 2",
  ok:"M12 2a10 10 0 1 0 .01 0M7.5 12l3 3 6-6",tick:"M4 12l5 5L20 6",
  saved:"M7 18H6a5 5 0 0 1-.5-10A7 7 0 0 1 19 9a4.5 4.5 0 0 1-.5 9H17M8 14l3 3 5-6",
  eye:"M2 12s3.8-7 10-7 10 7 10 7-3.8 7-10 7S2 12 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0",
  note:"M3 4h18v13H8l-5 4ZM7 9h10M7 13h6",undo:"M8 4 3 9l5 5M4 9h10a5.5 5.5 0 1 1 0 11h-3",
  close:"M5 5l14 14M5 19 19 5",edit:"M4 16 17 3l4 4-13 13-5 1ZM14 6l4 4",
};
const I=({name})=><svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round"><path d={paths[name]}/></svg>;

function Phrase({text,part,kind=""}) {
  const index=part ? text.indexOf(part) : -1;
  if (index<0) return text;
  return <>{text.slice(0,index)}<mark className={kind}>{part}</mark>{text.slice(index+part.length)}</>;
}
function Figures({text}) {
  return text.split(/(\d[\d,]*(?:\.\d+)?%?)/g).map((piece,i)=>i%2?<mark key={i}>{piece}</mark>:piece);
}

// Only display results tied to the exact saved text. Initial model checks
// remain attached to the workflow and never stand in for an edited version.
export function CurrentCheck({ draft }) {
  const check = draft.current_check;
  const revision = draft.edit_count ?? 0;
  const current = check?.revision === revision;
  const available = current && check.available;
  const warning = !available || check.new.length > 0;
  const figures = values => values.join(tf("、", ", "));
  return (
    <section className="draft-check" aria-live="polite" data-warning={warning}>
      <div className="check-title">
        <strong>{tf("当前稿数字核对", "Current draft figures")}</strong>
        <span>{tf("修订 {n} 次", "{n} edits", { n: revision })}</span>
      </div>
      {!current ? <p>{tf("本版暂无核对结果，请手动核实。", "No results for this revision. Please check it manually.")}</p>
        : !available ? <p>{tf("缺少原文，无法核对数字。请查阅来稿确认。", "Source unavailable. Check the figures against the original material.")}</p>
        : <>
          {warning ? <>
            <p>{tf("以下数字在原文中找不到，请核对出处。", "These figures are not in the source. Verify their origin.")}</p>
            <dl>
              {!!check.title_new.length && <><dt>{tf("标题新增", "New in headline")}</dt><dd>{figures(check.title_new)}</dd></>}
              {!!check.body_new.length && <><dt>{tf("正文新增", "New in body")}</dt><dd>{figures(check.body_new)}</dd></>}
            </dl>
          </> : <p>{tf("未发现原文以外的数字。", "No new figures found.")}</p>}
          {!!check.dropped.length && <p>{tf("原文有、当前稿未写入的数字", "Source figures omitted")}　{figures(check.dropped)}</p>}
          <small>{tf("仅比对数值，时间、单位和对应对象仍需人工确认。", "This compares numbers only. Check dates, units and context manually.")}</small>
        </>}
    </section>
  );
}

export function RevisionNotice({ reload, busy, editing }) {
  return (
    <div className="revision-notice" role="alert">
      <strong>{tf("稿件已更新，本次操作未提交。", "The draft changed. Your action was not submitted.")}</strong>
      <p>{editing
        ? tf("请先复制想保留的文字。重新加载会舍弃当前未保存的修改。", "Copy any edits you want to keep. Reloading discards unsaved changes.")
        : tf("请重新核对最新版本，再决定是否通过或退回。", "Read the latest version before deciding whether to approve or return it.")}</p>
      <button type="button" className="btn outline" disabled={busy} onClick={reload}>
        {tf("重新加载最新版本", "Reload latest version")}
      </button>
    </div>
  );
}

function Sheet({heading,close,children,confirmDiscard}) {
  const dialog=useRef(null);
  useEffect(()=>{
    const el=dialog.current;
    el.showModal();
    return ()=>el.close();
  },[]);
  return <dialog className="desk-sheet" ref={dialog} role={confirmDiscard?"alertdialog":undefined}
    aria-label={heading} onCancel={e=>{e.preventDefault();close();}}>
    <div className="sheet-head"><h2>{heading}</h2><button type="button" aria-label={tf("关闭","Close")} onClick={close}><I name="close"/></button></div>
    {children}
  </dialog>;
}

export default function Desk({run,position,count,busy,act,onStep,onQueue,openSource,children}){
  const lang=useLang(), {navigate}=useApp(), toast=useToast();
  const st=run.state || {}, draftId=run.pending?.draft_id || run.draft_id || st.draft_id;
  const [source,setSource]=useState(null), [draft,setDraft]=useState(null);
  const [loadError,setLoadError]=useState(""),[attempt,setAttempt]=useState(0);
  const [tab,setTab]=useState(openSource || "proof"), [sheet,setSheet]=useState("");
  const [saving,setSaving]=useState(false), [ignored,setIgnored]=useState(false);
  const [edit,setEdit]=useState({}), [undo,setUndo]=useState(null);
  const [note,setNote]=useState(""),[score,setScore]=useState("");
  const [dialogError,setDialogError]=useState("");
  const [conflict,setConflict]=useState(false);
  const aside=useRef(null);
  const notesPane=useRef(null);
  const revision=draft?.edit_count ?? 0;
  const edited=!DEMO && revision>0;
  const [historyOpen, setHistoryOpen]=useState(false);
  const [fresh,setFresh]=useState(false);
  const [preview,setPreview]=useState(false);
  const pending=run.status==="waiting_review", canEdit=pending && draft?.status==="draft";
  const asyncConflict=!DEMO && pending && !!run.pending?.revision_conflict;
  const proof=DEMO && draft?.proof;
  const needsFix=DEMO && draft?.title_issue;
  const warnNumbers=DEMO && draft?.current_check?.new.length>0;
  const accepted=!!(proof && draft.title===draft.suggestion);
  const lock=!!busy || saving;
  const unsaved=(sheet==="edit" || sheet==="discard") &&
    (edit.title!==draft?.title || edit.content!==draft?.content);
  const notes=(lang==="en" && st.attention_en) || st.attention || [];
  const sourceText=source?.full_text || source?.summary || "";
  const story=DEMO && source?.coverKey ? captions[source.coverKey] : null;
  const reference=DEMO && source?.pasted && st.style?.examples?.[0]?.title;
  const error=(lang==="en" && run.error_en) || run.error;
  const headline=draft?.title || source?.title || "";
  const content=draft?.content || sourceText;
  const events=run.events || [];
  const publish=!!run.options?.publish_platform;
  const approve=publish ? (run.options.publish_mode==="draft" ? tf("通过并存入 WordPress 草稿","Approve & create WordPress draft") : t("通过并发布")) : tf("审核通过","Approve");

  useEffect(()=>{
    let active=true;
    setLoadError("");
    // A resumed review can lose a race after a successful HTTP response.
    // Discard the stale undo target, then read the draft before any new decision.
    if (asyncConflict) {
      setDraft(null); setUndo(null); setFresh(false);
      setPreview(false); setTab("proof"); notesPane.current?.scrollTo(0,0);
    }
    const article=api.article(run.article_id).catch(e=>{
      // A saved draft can outlive the article it was based on.
      if (!DEMO && draftId && e.status===404) return {title:tf("原文不可用","Source unavailable")};
      throw e;
    });
    Promise.all([article,draftId?api.draft(draftId):null])
      .then(([a,d])=>{if(active){setSource(a.article || a); setDraft(d);}})
      .catch(e=>{if(active)setLoadError(e.message);});
    return ()=>{active=false;};
  },[run.article_id,draftId,run.status,attempt,asyncConflict]);
  useEffect(()=>{
    setTab(openSource && pending ? openSource : "proof");
    setNote("");setScore("");setSheet("");
  },[run.status,openSource,pending]);
  useEffect(()=>{
    if (openSource && source && window.matchMedia("(max-width: 800px)").matches) {
      aside.current?.scrollIntoView({block:"start"});
    }
  },[openSource,source]);
  useEffect(()=>{
    if(!preview)return;
    const end=e=>{if(e.key==="Escape")setPreview(false);};
    document.addEventListener("keydown",end);
    return ()=>document.removeEventListener("keydown",end);
  },[preview]);
  useEffect(()=>{
    if(!unsaved)return;
    const warn=e=>{e.preventDefault();e.returnValue=true;};
    window.addEventListener("beforeunload",warn);
    return ()=>window.removeEventListener("beforeunload",warn);
  },[unsaved]);

  async function reloadVersion() {
    if (lock) return;
    setDialogError("");
    await act("reload",async()=>{
      try {
        const [latest,currentRun] = await Promise.all([api.draft(draftId),api.workflowRun(run.run_id)]);
        setDraft(latest); setUndo(null); setFresh(false); setConflict(false);
        setSheet(""); setEdit({}); setNote(""); setScore(""); setTab("proof");
        return currentRun;
      } catch(e) {
        if(sheet)setDialogError(e.message);else toast(e.message,"err");
        return run;
      }
    });
  }
  function editStory(){
    if(!canEdit || lock || conflict)return;
    setEdit({title:draft.title,content:draft.content});setDialogError("");setSheet("edit");
  }
  function openReview(action){
    setNote(action==="reject"?"":draft.review_note ?? "");
    setScore(draft.review_score ?? "");
    setSheet(action);
  }
  function closeSheet(){
    if(lock)return;
    if(sheet==="discard")return setSheet("edit");
    setSheet(unsaved?"discard":"");
  }
  function showProof(){
    setIgnored(false);setTab("proof");
    aside.current?.scrollIntoView({block:"nearest"});
  }
  async function save(next,undoing=false) {
    if (!canEdit || lock || conflict) return;
    const title=next.title.trim(), content=next.content.trim();
    if (!title || !content) return setDialogError(tf("请填写标题和正文。","Enter a title and story text."));
    if (title===draft.title && content===draft.content) {setSheet("");return;}
    setSaving(true);
    try {
      const updated=await api.updateDraft(draftId,{
        title, content, ...(!DEMO && { expected_revision: revision }),
      });
      setDraft(DEMO ? await api.draft(draftId) : updated);
      setUndo(undoing?null:{title:draft.title,content:draft.content});
      setSheet("");setIgnored(false);setTab("proof");if(!undoing)setHistoryOpen(true);setFresh(!undoing);
      notesPane.current?.scrollTo(0,0);
      await act("update",()=>api.workflowRun(run.run_id));
    } catch(e) {
      if (!DEMO && e.status===409) {setConflict(true);setDialogError("");setTab("proof");}
      else if(sheet)setDialogError(e.message);
      else toast(e.message,"err");
    }
    finally {setSaving(false);}
  }
  function decide(decision, feedback) {
    if(lock || conflict || (decision==="approve" && needsFix))return;
    return act(decision,async()=>{
      let r;
      const reviewing=decision==="approve" || decision==="reject";
      try {
        r=await api.decideWorkflow(run.run_id,{
          decision, ...feedback,
          ...(!DEMO && reviewing && { expected_revision: revision }),
        });
      } catch(e) {
        if (!DEMO && reviewing && e.status===409) {
          setConflict(true); setDialogError(""); setTab("proof"); return run;
        }
        if (sheet) {setDialogError(e.message); return run;}
        throw e;
      }
      setSheet("");return r;
    });
  }
  useEffect(()=>setDialogError(""),[sheet]);
  const toDraft=()=>navigate("review",{selectedId:draftId,tab:draft.status==="draft"?"pending":draft.status});
  const toPrevious=undo || (accepted?{title:draft.initial_title,content:draft.content}:null);
  const evidence=draft?.current_check?.evidence;
  const hasEvidence=!!evidence?.groups.length && draft.current_check.revision===revision && !conflict;
  const displayFigures=tab==="figures" && hasEvidence && !preview;
  const displaySource=tab==="source" && !preview;
  const sourceLabel=tf("原文","Source");
  const showIssue=canEdit && needsFix && !ignored;
  const reviewLabel=pending ? tf("核对建议","Checks") : tf("处理状态","Status");
  const statusText={approved:tf("审核通过","Approved"),published:DEMO?"已导出":t("已发布"),
    rejected:t("已退回"),dropped:t("判定重复"),stopped:t("已停止"),running:t("进行中")}[run.status];

  function actionPanel() {
    if (!DEMO && conflict) return <RevisionNotice busy={lock} reload={reloadVersion} />;
    if (run.status==="failed" || run.status==="interrupted") return <>
      <h2><I name="clock"/>{tf("流程暂停","Workflow paused")}</h2>
      <p>{error || tf("流程未完成，可以从断点继续。","The workflow stopped before completion. Resume it from the last checkpoint.")}</p>
      <div className="desk-actions">
        <button className="solid" disabled={lock} onClick={()=>act("retry",()=>api.retryWorkflow(run.run_id))}>{t("从断点重试")}</button>
        <button disabled={lock} onClick={()=>act("stop",()=>api.stopWorkflow(run.run_id))}>{t("停止")}</button>
      </div>
    </>;
    if (run.status==="waiting_duplicate") return <>
      <h2>{tf("疑似重复报道","Possible duplicate")}</h2>
      <p>{tf("请对照旧稿，确认这次是否有新消息。","Check the previous story for new information.")}</p>
      {(run.pending?.duplicates || st.duplicates || []).map(d=><blockquote key={d.id}>{d.title || d.id}<small>{tf("相似度 {s}","Similarity {s}",{s:Number(d.score).toFixed(2)})}</small></blockquote>)}
      <div className="desk-actions"><button className="solid" disabled={lock} onClick={()=>decide("continue")}>{t("继续改写")}</button>
      <button disabled={lock} onClick={()=>decide("stop")}>{t("重复了，不写")}</button></div>
    </>;
    if (!pending) return <>
      <h2>{["approved","published"].includes(run.status)&&<I name="ok"/>}{statusText || run.status}</h2>
      {run.status==="running" && <p>{lang==="en"?run.current_label_en:run.current_label}</p>}
      {draft?.reject_reason && <p>{draft.reject_reason}</p>}
      {st.publish?.url && <a href={st.publish.url} target="_blank" rel="noopener noreferrer">{t("看发布的文章")} ↗</a>}
      {draft && run.status!=="running" && <div className="desk-actions">
        <button className="solid" onClick={toDraft}>{DEMO?({approved:"前往导出",rejected:"修改草稿",published:"查看文件"})[run.status] || t("查看草稿"):t("查看草稿")}</button>
      </div>}
    </>;
    if (!DEMO && draft && draft.status!=="draft") return <>
      <h2>{tf("稿件已处理","Draft already reviewed")}</h2>
      <p>{tf("这篇稿件已有审核结果。请停止此流程，再到「审核发布」查看稿件。","This draft has a decision. Stop this workflow, then open Review & publish.")}</p>
      <div className="desk-actions">
        <button className="solid" disabled={lock} onClick={()=>act("stop",()=>api.stopWorkflow(run.run_id))}>{tf("停止此流程","Stop this workflow")}</button>
      </div>
    </>;
    if(!canEdit) return <p>{tf("请刷新并检查最新的草稿状态。","Refresh and check the current draft status.")}</p>;
    if (showIssue) return <>
      <h2><I name="clock"/>{proof.issue}</h2>
      <p>{proof.explanation}</p>
      <h3>原文依据</h3>
      <blockquote><Phrase text={sourceText.split("。")[0]+"。"} part={proof.evidence}/></blockquote>
      <h3>建议标题</h3><strong className="proposed">{draft.suggestion}</strong>
      <div className="desk-actions">
        <button className="solid" disabled={lock} onClick={()=>save({title:draft.suggestion,content:draft.content})}><I name="tick"/>采用建议</button>
        <button disabled={lock} onClick={()=>setIgnored(true)}>忽略</button>
      </div>
    </>;
    if(needsFix && ignored) return <>
      <h2>已隐藏建议</h2><p>开店时间仍需核实。请手动修改标题后再通过。</p>
      <div className="desk-actions"><button className="solid" onClick={editStory}>修改标题</button><button onClick={()=>setIgnored(false)}>恢复建议</button></div>
    </>;
    if (toPrevious) {
      const titleChanged=toPrevious.title!==draft.title;
      return <>
        <h2 className={fresh?"done just-saved":"done"} onAnimationEnd={()=>setFresh(false)}><I name="ok"/>{titleChanged ? tf("标题已修改","Headline updated") : tf("正文已修改","Story updated")}</h2>
        <Feedback key={draft.updated_at} fresh={fresh}>{accepted?"已采用建议，等待你审核。":tf("已保存修改，请对照原文复核。","Changes saved. Please check against the source.")}</Feedback>
        {titleChanged && <>
          <h3>{tf("原标题","Previous headline")}</h3>
          <div className="old-title"><Phrase text={toPrevious.title} part={proof?.problem} kind="removed"/></div>
          <h3>{tf("修改后","Revised headline")}</h3>
          <strong className="proposed"><Phrase text={draft.title} part={proof?.correct} kind="added"/></strong>
        </>}
        <div className="desk-actions"><button disabled={lock} onClick={()=>save(toPrevious,true)}><I name="undo"/>{tf("撤销修改","Undo edit")}</button></div>
      </>;
    }
    return <>
      {!edited && <>
        <h2>{tf("请核对稿件","Check the draft")}</h2>
        {notes.map((v,i)=><p key={i}>{v}</p>)}
        {draft.editorial_review_notes && <p>{draft.editorial_review_notes}</p>}
        {draft.fact_map && <><h3>{t("事实锚点")}</h3><p>{draft.fact_map}</p></>}
      </>}
      {DEMO && <div className="desk-actions"><button className="outline" onClick={editStory}><I name="edit"/>{tf("修改草稿","Edit draft")}</button></div>}
    </>;
  }
return <div className={"desk"+(preview?" previewing":"")}>
    <div className="desk-bar">
      {preview ? <button onClick={()=>setPreview(false)}><I name="left"/>{tf("退出预览","Close preview")}</button> : <>
        <div className="desk-pager">
          <button disabled={lock} onClick={onQueue}><I name="left"/>{tf("来稿队列","Story queue")}</button>
          <i/>
          <button aria-label={tf("上一篇","Previous story")} disabled={lock||position<=0} onClick={()=>onStep(position-1)}><I name="left"/></button>
          <span>{position+1} / {count}</span>
          <button aria-label={tf("下一篇","Next story")} disabled={lock||position<0||position===count-1} onClick={()=>onStep(position+1)}><I name="right"/></button>
        </div>
        <div className="desk-options">
          {draft && <span role="status" className="desk-saved"><I name="saved"/>{saving?tf("保存中…","Saving…"):t("已保存")}</span>}
          <button disabled={lock||!source} className="outline" onClick={()=>{setFresh(false);setPreview(true);}}><I name="eye"/>{tf("预览","Preview")}</button>
          {canEdit && <>
            <i/>
            <button className="outline" disabled={lock||conflict} onClick={()=>openReview("reject")}>{tf("退回修改","Return")}</button>
            <button className="solid" disabled={lock||conflict||needsFix} title={needsFix?"请先修改标题中的开店时间":approve} onClick={()=>DEMO && !warnNumbers?decide("approve"):openReview("approve")}>{approve}</button>
          </>}
        </div>
      </>}
    </div>
    {loadError ? <div className="desk-loading">{loadError} <button onClick={()=>setAttempt(n=>n+1)}>{t("刷新")}</button></div> :
      !source || (draftId && !draft) ? <div className="desk-loading" role="status">{tf("正在加载稿件…","Loading story…")}</div> :
    <DeskSplit preview={preview} revealOn={[run.status,revision,conflict,asyncConflict].join("/")}>
      <article className="desk-article">
        <div className="story-meta">
          {story && <>{story[0]} <span>/</span> {story[1]} <span>·</span></>}{t(source.source || "来稿")}
          {canEdit && !preview && <button className="edit-story" onClick={editStory} disabled={lock||conflict} title={tf("修改草稿","Edit draft")} aria-label={tf("编辑标题和正文","Edit headline and body")}><I name="edit"/></button>}
        </div>
        <h1>
          {canEdit && !preview ? <button className="story-heading" onClick={editStory} aria-label={tf("编辑标题","Edit headline")} disabled={lock||conflict}>
            {displaySource ? <Figures text={headline}/> : showIssue ? <Phrase text={headline} part={proof.problem} kind="problem"/> : headline}
          </button> : headline}
          {!preview && !displaySource && showIssue && <button className="see-note" aria-label="查看开店时间批注" onClick={showProof}><I name="note"/></button>}
        </h1>
        <Cover id={run.article_id}/>
        <div className="story-body">{content.split(/\n\s*\n/).map((v,i)=><p key={i}>{displaySource && draft ? <Figures text={v}/> : v}</p>)}</div>
      </article>
      {!preview && <aside className="desk-notes" ref={aside}>
        <div className="notes-inner" ref={notesPane}>
          <div className="desk-tabs">
            <button aria-pressed={!displaySource && !displayFigures} onClick={()=>setTab("proof")}>{reviewLabel}{showIssue && <span>1</span>}</button>
            <button aria-pressed={displaySource} onClick={()=>{setFresh(false);setTab("source");}}>{sourceLabel}</button>
            {hasEvidence && <button aria-pressed={displayFigures} onClick={()=>{setFresh(false);setTab("figures");}}>{tf("数字出处","Figures")}</button>}
          </div>
          <div className="proof-note" aria-live="polite">
            {displayFigures ? <FigureEvidence key={revision} draft={draft}/> : displaySource ? <>
              <h2>{source.title}</h2>
              {source.url && <a href={source.url} target="_blank" rel="noreferrer">{t("原文链接 ↗")}</a>}
              <p className="source-copy">{sourceText ? <Figures text={sourceText}/> : tf("当前没有可供核对的原文。","No source text available.")}</p>
            </> : <>
              {asyncConflict && !conflict && <div role="alert" className="revision-notice">
                <strong>{tf("上次审核未生效，已重新加载稿件。", "The previous decision was not applied. The draft has been reloaded.")}</strong>
                <p>{lang==="zh" && run.pending.question
                  ? run.pending.question
                  : tf("草稿已被修改，请核对最新内容后再操作。", "The draft changed during review. Check the latest text before deciding again.")}</p>
              </div>}
              {!conflict && draft && (source.pasted || revision>0 || draft.current_check?.available===false || draft.current_check?.new?.length>0)
                && <CurrentCheck draft={draft}/>}
              {actionPanel()}
              {reference && <details className="initial-evidence">
                <summary>参考范文</summary>
                <blockquote>{reference}</blockquote>
              </details>}
              {edited && !conflict && (notes.length>0 || draft.editorial_review_notes || draft.fact_map) &&
                <details className="initial-evidence">
                  <summary>{tf("初稿提示与事实依据","Original draft notes and evidence")}</summary>
                  {notes.map((v,i)=><p key={i}>{v}</p>)}
                  {draft.editorial_review_notes && <p>{draft.editorial_review_notes}</p>}
                  {draft.fact_map && <p>{draft.fact_map}</p>}
                </details>}
            </>}
          </div>
          {canEdit && !DEMO && !conflict && <button className="outline" onClick={editStory}><I name="edit"/>{tf("编辑稿件","Edit story")}</button>}
          {canEdit && DEMO && !showIssue && !needsFix && <button className="quiet-review" disabled={lock} onClick={()=>openReview("rate")}>{t("评分 / 备注")}</button>}
          <div className="desk-log">
            <button className="log-toggle" aria-expanded={historyOpen} onClick={()=>setHistoryOpen(value=>!value)}>
              <I name="clock"/>{tf("处理记录","History")}<I name="right"/>
            </button>
            <LiveHistory events={events} open={historyOpen}>
              {!DEMO && <>
                  {[...(draft?.revision_history || [])].reverse().filter(e=>e.type==="edit").map((e,i)=><p key={i}>{tf("编辑稿件","Edited")} · {e.at?.slice(0,16).replace("T"," ")}<br/>{e.from_title!==e.to_title && <>{e.from_title} → {e.to_title}</>}</p>)}
                  <button className="outline" onClick={()=>setSheet("history")}>{tf("查看流程与初稿核对结果","Workflow & draft checks")}</button>
                </>}
            </LiveHistory>
          </div>
        </div>
      </aside>}
    </DeskSplit>}
    {sheet && <Sheet close={closeSheet} confirmDiscard={sheet==="discard"}
      heading={{edit:tf("修改草稿","Edit draft"),discard:tf("放弃未保存的修改？","Discard unsaved changes?"),
        history:tf("处理记录","History"),reject:tf("退回修改","Return for edits"),approve,rate:t("评分 / 备注")}[sheet]}>
      {dialogError && <p role="alert" className="desk-error">{dialogError}</p>}
      {sheet==="discard" ? <div className="desk-actions">
        <button type="button" onClick={()=>setSheet("")}>{tf("放弃修改","Discard changes")}</button>
        <button type="button" className="solid" autoFocus onClick={closeSheet}>{tf("继续编辑","Keep editing")}</button>
      </div> : sheet==="history" ? <div className="stack">{children}</div> :
      <form onSubmit={async e=>{
        e.preventDefault();
        if (conflict || lock) return;
        if (sheet==="edit") return save(edit);
        if (sheet==="rate") {
          setSaving(true);
          try{
            await api.reviewDraft(draftId,{note,score:score?Number(score):null});
            setDraft(await api.draft(draftId));
            await act("rate",()=>api.workflowRun(run.run_id));
            setSheet("");toast(t("已记录"),"ok");
          } catch(e){setDialogError(e.message);}
          finally{setSaving(false);}
          return;
        }
        decide(sheet,{note:note.trim(),...(score?{score:Number(score)}:{})});
      }}>
        {sheet==="edit" ? <>
          <label>{t("标题")}<input type="text" autoFocus required value={edit.title} onChange={e=>setEdit({...edit,title:e.target.value})}/></label>
          <label>{t("正文")}<textarea rows="9" required value={edit.content} onChange={e=>setEdit({...edit,content:e.target.value})}/></label>
        </> : <>
          {sheet==="approve" && warnNumbers && <CurrentCheck draft={draft}/>}
          {sheet==="approve" && publish && <p>{tf("此操作会将稿件发送到 WordPress。","This sends the story to WordPress.")}</p>}
          <label>{sheet==="reject"?tf("退回原因","Reason for return"):t("备注（可选）")}<textarea autoFocus required={sheet==="reject"} maxLength={2000} value={note} onChange={e=>setNote(e.target.value)}/></label>
          <label>{t("评分（可选）")}<select value={score} onChange={e=>setScore(e.target.value)}>
            <option value="">{t("不评分")}</option>{[5,4,3,2,1].map(n=><option key={n} value={n}>{n} / 5</option>)}
          </select></label>
        </>}
        {!DEMO && conflict && <RevisionNotice busy={lock} reload={reloadVersion} editing={sheet==="edit"}/>}
        <div className="desk-actions">
          <button type="button" disabled={lock} onClick={closeSheet}>{t("取消")}</button>
          <button className="solid" disabled={lock||conflict||(sheet==="reject"&&!note.trim())||(sheet==="edit"&&(!edit.title.trim()||!edit.content.trim()))}>
            {sheet==="edit"?t("保存编辑"):sheet==="approve"?approve:sheet==="reject"?tf("确认退回","Confirm return"):t("确定")}
          </button>
        </div>
      </form>}
    </Sheet>}
  </div>;
}
