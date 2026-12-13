import React, { useEffect, useMemo, useRef, useState } from "react";
import { api, downloadFile } from "../api.js";
import { useApp } from "../App.jsx";
import { Btn, Empty, Field, Icon, num, relTime, useToast } from "../components/ui.jsx";
import { t, tf } from "../i18n.js";
import { CurrentCheck, RevisionNotice } from "./Desk.jsx";
import "./Review.css";

const DEMO = import.meta.env.MODE === "demo";
// A review is still owned by its workflow after a decision has been claimed,
// including a restart or failure between claiming and recording it.
const OPEN_RUNS = new Set(["waiting_review", "waiting_duplicate", "running", "interrupted", "failed"]);

function category(draft) {
  if (draft.status !== "draft") return draft.status;
  return draft.submitted === false ? "inbox" : "pending";
}

function ExportName({name}){
  const dot=name.lastIndexOf(".");
  const hasExt=dot>0 && dot<name.length-1;
  return <span className="ed-filename" title={name}>
    <span>{hasExt?name.slice(0,dot):name}</span>{hasExt && <span>{name.slice(dot)}</span>}
  </span>;
}

function Download({ url, name, children }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  async function download() {
    setBusy(true);
    try { await downloadFile(url, name); }
    catch (e) { toast(e.message, "err"); }
    finally { setBusy(false); }
  }
  return <Btn sm busy={busy} onClick={download}><Icon.down />{children}</Btn>;
}

export default function Review() {
  const { core, reload, takeHandoff, dirtyReview } = useApp();
  const [tab, setTab] = useState("all");
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState(null);
  const [files, setFiles] = useState([]);
  const [fileError, setFileError] = useState("");
  const [pendingRuns, setPendingRuns] = useState(null);
  const [workflowError,setWorkflowError] = useState("");
  const {navigate}=useApp();
  useEffect(()=>{
    if(DEMO)return;
    let active=true;
    setPendingRuns(null);
    api.workflowRuns().then(({runs})=>{
      if(!active)return;
      setWorkflowError("");
      const byDraft = new Map();
      for (const run of runs) {
        const id = run.pending?.draft_id || run.draft_id;
        if (id && OPEN_RUNS.has(run.status) && !byDraft.has(id)) byDraft.set(id, run);
      }
      setPendingRuns(byDraft);
    }).catch(e=>{if(active){setPendingRuns(null);setWorkflowError(e.message);}});
    return ()=>{active=false;};
  },[core.drafts]);
  const [busy, setBusy] = useState(false);
  const [unsaved, setUnsaved] = useState({});
  const hasEdits = Object.keys(unsaved).length > 0;
  useEffect(() => {
    if (!hasEdits) return;
    const warn = event => {event.preventDefault(); event.returnValue = true;};
    dirtyReview.current = true;
    window.addEventListener("beforeunload", warn);
    return () => {
      dirtyReview.current = false;
      window.removeEventListener("beforeunload", warn);
    };
  }, [hasEdits, dirtyReview]);
  const stats = core.drafts || {};
  const drafts = stats.drafts || [];
  const tabs = [
    ["all", t("全部"), stats.count],
    ["inbox", t("草稿箱"), stats.unsubmitted],
    ["pending", t("待审核"), stats.pending_review],
    ["approved", t("已通过"), stats.approved],
    ["rejected", t("已驳回"), stats.rejected],
    ["published", DEMO ? "已导出" : t("已发布"), stats.published],
  ];
  const labels = Object.fromEntries(tabs.map(([key, label]) => [key, label]));

  useEffect(() => {
    const h = takeHandoff();
    if (h?.selectedId) setSelectedId(h.selectedId);
    if (h?.tab) setTab(h.tab);
  }, [takeHandoff]);
  useEffect(() => {
    let active = true;
    api.exports().then(({ files }) => {
      if (active) { setFiles(files); setFileError(""); }
    }).catch(e => { if (active) setFileError(e.message); });
    return () => { active = false; };
  }, [core.drafts]);

  const list = useMemo(() => {
    const q = search.trim().toLowerCase();
    return drafts.filter(d => (tab === "all" || tab === category(d)) &&
      (!q || [d.title, d.source, d.content].some(s => s?.toLowerCase().includes(q))))
      .sort((a, b) => String(b.updated_at || "").localeCompare(String(a.updated_at || "")));
  }, [drafts, tab, search]);
  const selected = list.find(d => d.id === selectedId) || list[0];
  const edit = selected && unsaved[selected.id];
  const owner = pendingRuns?.get(selected?.id);

  // 选择其他草稿或筛选时，保留当前页面尚未保存的修改。
  function remember(id, next) {
    setUnsaved(previous => {
      const edits = { ...previous };
      if (next) edits[id] = next;
      else delete edits[id];
      return edits;
    });
  }

  async function refresh(id, nextTab) {
    await reload();
    if (nextTab) {
      setSearch("");
      setTab(nextTab);
    }
    setSelectedId(id);
  }

  return (
    <div className="ed-review">
      {workflowError && <p role="alert">{workflowError} <Btn sm onClick={reload}>{t("刷新")}</Btn></p>}
      <div className="ed-filter" role="group" aria-label={t("草稿")}>
        {tabs.map(([id, name, count]) => (
          <button key={id} type="button" aria-pressed={tab === id} disabled={busy}
            onClick={() => { setTab(id); setSelectedId(null); }}>
            {name}<span>{count ?? 0}</span>
          </button>
        ))}
      </div>
      <div className="ed-columns">
        <div className="ed-index">
          <label className="ed-search">
            <Icon.search size={17} />
            <input type="search" disabled={busy} value={search} onChange={e => setSearch(e.target.value)}
              aria-label={t("搜索标题 / 正文")} placeholder={t("搜索标题 / 正文")} />
          </label>
          <div className="ed-drafts">
            {list.map(d => (
              <button key={d.id} type="button" className="ed-choice" disabled={busy}
                aria-pressed={d.id === selected?.id} onClick={() => setSelectedId(d.id)}>
                <span className="ed-meta">
                  <span>{d.source && t(d.source)}</span><span>{relTime(d.updated_at)}</span>
                </span>
                <b>{d.title || t("(无标题)")}</b>
                <span className="ed-meta">
                  <span className={"ed-state " + category(d)}>{labels[category(d)]}</span>
                  {d.review_score != null && <span>★ {d.review_score}/5</span>}
                  {unsaved[d.id] && <span>{tf("未保存", "Unsaved")}</span>}
                </span>
              </button>
            ))}
          </div>
        </div>

        {selected ? <ReviewEditor key={selected.id} checking={!DEMO && !pendingRuns}
          openRun={owner ? ()=>navigate("pipeline",{runId:owner.run_id}) : null} workflowState={owner?.status}
          draft={selected} label={labels[category(selected)]}
          edit={edit} onChange={next => remember(selected.id, next)} busy={busy} setBusy={setBusy}
          refresh={nextTab => refresh(selected.id, nextTab)} /> :
          <Empty title={search ? t("没有匹配到文章") : t("没有草稿")}
            sub={search ? tf("试试其他关键词。", "Try a different keyword.") :
              tf("在审稿台处理的稿件会出现在这里。", "Drafts from the editorial desk appear here.")} />}
      </div>
      <details className="ed-files">
        <summary>{t("导出文件")}　{files.length}</summary>
        {fileError ? <div role="alert">{fileError}</div> : files.length ? files.map(f => (
          <div key={f.name} className="ed-file">
            <ExportName name={f.name}/><small>{(f.size / 1024).toFixed(1)} KB</small>
            <Download url={f.url} name={f.name}>{t("下载")}</Download>
          </div>
        )) : <p>{t("还没有导出文件")}</p>}
      </details>
    </div>
  );
}

// The list omits current_check. Only request the selected, saved revision,
// and ignore an in-flight response if the selection or revision changes.
function SavedCheck({ draft, onConflict }) {
  const [detail,setDetail]=useState(null);
  const [error,setError]=useState("");
  const [attempt,setAttempt]=useState(0);
  const {id,edit_count:revision}=draft;
  useEffect(()=>{
    let active=true;
    setError("");
    api.draft(id).then(latest=>{
      if (!active) return;
      if (latest.edit_count!==revision) onConflict(true);
      else setDetail(latest);
    }).catch(e=>{if(active)setError(e.message);});
    return ()=>{active=false;};
  },[id,revision,onConflict,attempt]);
  if (error) return <p className="ed-reason" role="alert">{error} <Btn sm onClick={()=>setAttempt(n=>n+1)}>{t("刷新")}</Btn></p>;
  if (!detail) return <p role="status">{tf("正在核对当前稿的数字…","Checking the current draft…")}</p>;
  return <CurrentCheck draft={detail}/>;
}

function ReviewEditor({ draft, label, edit, openRun, workflowState, checking, onChange, busy, setBusy, refresh }) {
  const toast = useToast();
  const [dialog, setDialog] = useState(null);
  const [stale, setStale] = useState(false);
  const revision = draft.edit_count ?? 0;
  const conflict = !DEMO && (stale || (edit && edit.baseRevision !== revision));
  const published = draft.status === "published";
  const approved = draft.status === "approved";
  const title = edit?.title ?? draft.title ?? "";
  const content = edit?.content ?? draft.content ?? "";
  const edited = !DEMO && (revision > 0 || !!edit);
  const quality = edited ? {} : draft.quality || {};
  const suggestion = DEMO && !published && draft.suggestion && title !== draft.suggestion;
  const update = next => onChange(next.title === draft.title && next.content === draft.content ? null :
    {...next,...(!DEMO && {baseRevision:edit?.baseRevision ?? revision})});
  const controlsBlocked = !!edit || busy || conflict;

  async function reloadLatest() {
    if (busy) return;
    setBusy("reload");
    try {
      await refresh("all");
      onChange(null);
      setStale(false);
      setDialog(null);
    } finally { setBusy(false); }
  }

  async function act(type, call, message, nextTab) {
    setBusy(type);
    try {
      await call();
      await refresh(nextTab);
      if (type === "save") onChange(null);
      toast(message, "ok");
    } catch (e) {
      if (!DEMO && type==="save" && e.status===409) setStale(true);
      else toast(e.message, "err");
    } finally { setBusy(false); }
  }

  return (
    <article className="ed-sheet">
      <div className="ed-toolbar">
        <span className={"ed-state " + category(draft)}>{label}</span>
        {draft.source_url && <a href={draft.source_url} target="_blank" rel="noopener noreferrer">{t("原文 ↗")}</a>}
        <div className="ed-actions">
          {openRun && <Btn sm kind="primary" disabled={controlsBlocked} onClick={openRun}>{tf("在审稿台核对","Review in desk")}</Btn>}
          {!published && <>
            <Btn sm disabled={controlsBlocked} onClick={() => setDialog("review")}>{t("评分 / 备注")}</Btn>
            {!openRun && draft.status !== "rejected" && <Btn sm disabled={checking || controlsBlocked} onClick={() => setDialog("reject")}>{t("驳回")}</Btn>}
            {!openRun && category(draft) === "inbox" && <Btn sm kind="primary" disabled={checking || controlsBlocked} busy={busy === "submit"}
              onClick={() => act("submit", () => api.submitDraft(draft.id), t("已送审"), "pending")}>{t("送审")}</Btn>}
            {!openRun && !approved && <Btn sm kind={category(draft) === "inbox" ? "" : "primary"} disabled={checking || controlsBlocked || (DEMO && draft.title_issue)}
              onClick={() => setDialog("approve")}>{t("通过")}</Btn>}
            {!openRun && approved && <Btn sm kind="primary" busy={busy === "publish"} disabled={checking || controlsBlocked}
              onClick={() => act("publish", () => api.publishDraft(draft.id),
                DEMO ? "已生成下载文件" : t("已发布并导出"), "published")}>
              <Icon.down />{DEMO ? "生成下载文件" : t("发布并导出")}</Btn>}
          </>}
          {published && !DEMO && <Btn sm disabled={controlsBlocked} onClick={() => setDialog("review")}>{t("评分 / 备注")}</Btn>}
          {draft.publish?.json_url && <Download url={draft.publish.json_url}>JSON</Download>}
          {draft.publish?.csv_url && <Download url={draft.publish.csv_url}>CSV</Download>}
        </div>
      </div>

      <div className="ed-paper">
        {["failed","interrupted"].includes(workflowState) &&
          <p role="status">{tf("这篇稿件的流程已暂停。请回到审稿台从断点重试。","This workflow paused. Return to the desk to retry from the checkpoint.")}</p>}
        {workflowState==="running" &&
          <p role="status">{tf("流程仍在运行，请在审稿台查看进度。","Processing continues. Check progress in the desk.")}</p>}
        {!DEMO && conflict && !dialog && <RevisionNotice reload={reloadLatest} busy={busy} editing={!!edit}/>}
        <div className="ed-meta">
          {draft.source && <span>{t(draft.source)}</span>}
          <span>{num(content.length)} {t("字")}</span>
          {draft.review_score != null && <span>{t("评分")} {draft.review_score}/5</span>}
          {quality.fact_anchor_count > 0 && <span>{t("事实锚点")} {quality.fact_anchor_count}</span>}
          {quality.dropped_numbers?.length > 0 && <span>{tf("未写入数字", "Omitted figures")} {quality.dropped_numbers.length}</span>}
          {quality.strict_self_check_passed && <span>{t("自检通过")}</span>}
        </div>
        {DEMO && !edit && draft.title_issue && <p className="ed-reason">{draft.proof.explanation} 请先修改标题。</p>}
        {DEMO && !edit && revision>0 && <CurrentCheck draft={draft}/>}
        {!DEMO && !conflict && !edit && revision>0 &&
          <SavedCheck key={revision} draft={draft} onConflict={setStale}/>}
        {published ? <><h2>{title}</h2><p className="ed-body">{content}</p></> : <>
          <div className="ed-headline" data-value={title + " "}>
            <textarea rows={1} aria-label={t("标题")} placeholder={t("标题")} readOnly={!!busy} value={title}
              onChange={e => update({ title: e.target.value.replace(/[\n\r]/g, ""), content })} />
          </div>
          <textarea className="ed-body" rows={4} aria-label={t("正文")} placeholder={t("正文")} readOnly={!!busy}
            value={content} onChange={e => update({ title, content: e.target.value })} />
          <div className="ed-save">
            {edit && <span>{approved ? tf("保存后需重新审核", "Saving requires another review") : t("请先保存修改")}</span>}
            {suggestion && <Btn sm disabled={!!busy} onClick={() => update({ title: draft.suggestion, content })}>采用建议标题</Btn>}
            {edit && <Btn sm disabled={!!busy} onClick={() => onChange(null)}>{tf("撤销修改", "Discard edits")}</Btn>}
            <Btn sm kind={edit ? "primary" : ""} disabled={!edit || conflict || !title.trim() || !content.trim() || !!busy}
              busy={busy === "save"} onClick={() => act("save", () => api.updateDraft(draft.id, { title, content, ...(!DEMO && {expected_revision:edit.baseRevision}) }),
                t("已保存"), draft.submitted === false ? "inbox" : "pending")}><Icon.save />{t("保存编辑")}</Btn>
          </div>
        </>}
        {draft.status === "rejected" && draft.reject_reason && <p className="ed-reason">{t("驳回原因")}　{draft.reject_reason}</p>}
        {draft.review_note && draft.review_note !== draft.reject_reason && <p>{t("审核备注")}　{draft.review_note}</p>}
        {DEMO && draft.original && <blockquote><b>{t("原文")}</b>{draft.original}</blockquote>}
        <DetailField label={edited ? tf("初稿事实锚点","Initial fact anchors") : t("事实锚点")} value={draft.fact_map} />
        <DetailField label={edited ? tf("初稿编辑提示","Initial editorial notes") : t("编辑提示")} value={draft.editorial_review_notes} />
        <DetailField label={edited ? tf("初稿未写入的事实","Initial omitted facts") : t("未写入的事实")} value={draft.fact_guardrail_notes} />
        <History draft={draft} />
      </div>
      {dialog && <ReviewDialog kind={dialog} draft={draft} conflict={conflict} onConflict={setStale} onReload={reloadLatest}
        onClose={() => setDialog(null)}
        onDone={async nextTab => { await refresh(nextTab); setDialog(null); }} />}
    </article>
  );
}

function DetailField({ label, value }) {
  return value?.trim() ? <details><summary>{label}</summary><p>{value}</p></details> : null;
}

function History({ draft }) {
  const revisions = draft.revision_history || [];
  if (!revisions.length) return null;
  const labels = {
    edit: t("编辑"), review: t("评分"), approve: t("通过"), reject: t("驳回"),
    publish: DEMO ? "导出" : t("发布"), publish_api: t("发布"), submit: t("送审"),
  };
  return <details>
    <summary>{t("修订历史")}　{revisions.length}</summary>
    {[...revisions].reverse().map((e, i) => (
      <div className="ed-event" key={i}>
        <span>{labels[e.type] || e.type}
          {e.score != null && " · ★ " + e.score}
          {e.change_ratio != null && " · " + Math.round(e.change_ratio * 100) + "%"}
        </span>
        <time>{relTime(e.at)}</time>
      </div>
    ))}
  </details>;
}

function ReviewDialog({ kind, draft, conflict, onConflict, onReload, onClose, onDone }) {
  const toast = useToast();
  const modal = useRef(null);
  const revision = useRef(draft.edit_count ?? 0);
  const [score, setScore] = useState(draft.review_score ?? "");
  const [note, setNote] = useState(draft.review_note || "");
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const titles = { review: t("评分与备注"), approve: t("通过草稿"), reject: t("驳回草稿") };
  useEffect(() => {
    const el = modal.current;
    el.showModal();
    return () => el.close();
  }, []);

  async function submit(event) {
    event.preventDefault();
    if (busy || conflict) return;
    if (kind === "reject" && !reason.trim()) return setError(t("请填写驳回原因"));
    setBusy(true);
    try {
      const body = { score: score === "" ? null : Number(score), note };
      const guard = DEMO ? {} : { expected_revision: revision.current };
      if (kind === "review") await api.reviewDraft(draft.id, body);
      else if (kind === "approve") await api.approveDraft(draft.id, { ...body, ...guard });
      else await api.rejectDraft(draft.id, { reason: reason.trim(), score: body.score, ...guard });
      await onDone({ approve: "approved", reject: "rejected" }[kind]);
      toast({ review: t("已记录"), approve: t("已通过"), reject: t("已驳回") }[kind], "ok");
    } catch (e) {
      if (!DEMO && kind!=="review" && e.status===409) { setError(""); onConflict(true); }
      else setError(e.message);
    } finally { setBusy(false); }
  }

  return (
    <dialog ref={modal} className="ed-dialog" aria-labelledby="ed-dialog-title"
      onCancel={e => { e.preventDefault(); if (!busy) onClose(); }}>
      <form onSubmit={submit}>
        <h2 id="ed-dialog-title">{titles[kind]}</h2>
        <p>{draft.title}</p>
        {DEMO && kind==="approve" && draft.current_check.new.length>0 && <CurrentCheck draft={draft}/>}
        {kind === "reject" && (
          <Field label={t("驳回原因")}>
            <textarea aria-label={t("驳回原因")} value={reason} onChange={e => setReason(e.target.value)}
              placeholder={t("说明问题，便于修订")} />
          </Field>
        )}
        <Field label={t("质量评分（可选）")}>
          <select aria-label={t("质量评分（可选）")} value={score} onChange={e => setScore(e.target.value)}>
            <option value="">{t("不评分")}</option>
            {[5, 4, 3, 2, 1].map(n => <option key={n} value={n}>{n} / 5</option>)}
          </select>
        </Field>
        {kind !== "reject" && <Field label={t("备注（可选）")}>
          <textarea aria-label={t("备注（可选）")} value={note} onChange={e => setNote(e.target.value)} />
        </Field>}
        {error && <p className="ed-reason" role="alert">{error}</p>}
        {!DEMO && conflict && <RevisionNotice busy={busy} reload={async()=>{
          setBusy(true);
          try { await onReload(); } catch(e) { setError(e.message); } finally { setBusy(false); }
        }}/>}
        <div className="ed-actions">
          <Btn type="button" disabled={busy} onClick={onClose}>{t("取消")}</Btn>
          <Btn type="submit" kind="primary" busy={busy} disabled={!!conflict}>{t("确定")}</Btn>
        </div>
      </form>
    </dialog>
  );
}
