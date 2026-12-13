import React, { useEffect, useMemo, useRef, useState } from "react";
import { api, downloadFile } from "../api.js";
import { useApp } from "../App.jsx";
import { Btn, Empty, Field, Icon, num, relTime, useToast } from "../components/ui.jsx";
import { t, tf } from "../i18n.js";
import "./Review.css";

const DEMO = import.meta.env.MODE === "demo";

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
  const { core, reload, takeHandoff } = useApp();
  const [tab, setTab] = useState("all");
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState(null);
  const [files, setFiles] = useState([]);
  const [fileError, setFileError] = useState("");
  const [pendingRuns, setPendingRuns] = useState(DEMO ? {} : null);
  const [workflowError,setWorkflowError] = useState("");
  const {navigate}=useApp();
  useEffect(()=>{
    if(DEMO)return;
    let active=true;
    api.workflowRuns().then(({runs})=>{
      if(!active)return;
      setWorkflowError("");
      setPendingRuns(Object.fromEntries(runs.filter(r=>r.status==="waiting_review")
        .map(r=>[r.pending?.draft_id || r.draft_id,r.run_id])));
    }).catch(e=>{if(active){setPendingRuns(null);setWorkflowError(e.message);}});
    return ()=>{active=false;};
  },[core.drafts]);
  const [busy, setBusy] = useState(false);
  const [unsaved, setUnsaved] = useState({});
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

        {selected ? <ReviewEditor key={selected.id} checking={!pendingRuns && selected.status==="draft"}
          openRun={pendingRuns?.[selected.id] ? ()=>navigate("pipeline",{runId:pendingRuns[selected.id]}) : null} draft={selected} label={labels[category(selected)]}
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

function ReviewEditor({ draft, label, edit, openRun, checking, onChange, busy, setBusy, refresh }) {
  const toast = useToast();
  const [dialog, setDialog] = useState(null);
  const published = draft.status === "published";
  const approved = draft.status === "approved";
  const title = edit?.title ?? draft.title ?? "";
  const content = edit?.content ?? draft.content ?? "";
  const quality = draft.quality || {};
  const suggestion = DEMO && !published && draft.suggestion && title !== draft.suggestion;
  const update = next => onChange(next.title === draft.title && next.content === draft.content ? null : next);
  const controlsBlocked = !!edit || busy;

  async function act(type, call, message, nextTab) {
    setBusy(type);
    try {
      await call();
      await refresh(nextTab);
      if (type === "save") onChange(null);
      toast(message, "ok");
    } catch (e) { toast(e.message, "err"); }
    finally { setBusy(false); }
  }

  return (
    <article className="ed-sheet">
      <div className="ed-toolbar">
        <span className={"ed-state " + category(draft)}>{label}</span>
        {draft.source_url && <a href={draft.source_url} target="_blank" rel="noopener noreferrer">{t("原文 ↗")}</a>}
        <div className="ed-actions">
          {!published && <>
            <Btn sm disabled={controlsBlocked} onClick={() => setDialog("review")}>{t("评分 / 备注")}</Btn>
            {openRun && <Btn sm kind="primary" disabled={controlsBlocked} onClick={openRun}>{tf("在审稿台核对","Review in desk")}</Btn>}
            {!openRun && draft.status !== "rejected" && <Btn sm disabled={checking || controlsBlocked} onClick={() => setDialog("reject")}>{t("驳回")}</Btn>}
            {category(draft) === "inbox" && <Btn sm kind="primary" disabled={controlsBlocked} busy={busy === "submit"}
              onClick={() => act("submit", () => api.submitDraft(draft.id), t("已送审"), "pending")}>{t("送审")}</Btn>}
            {!openRun && !approved && <Btn sm kind={category(draft) === "inbox" ? "" : "primary"} disabled={checking || controlsBlocked || (DEMO && draft.proof && draft.initial_title===draft.title)}
              onClick={() => setDialog("approve")}>{t("通过")}</Btn>}
            {approved && <Btn sm kind="primary" busy={busy === "publish"} disabled={controlsBlocked}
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
        <div className="ed-meta">
          {draft.source && <span>{t(draft.source)}</span>}
          <span>{num(content.length)} {t("字")}</span>
          {draft.review_score != null && <span>{t("评分")} {draft.review_score}/5</span>}
          {quality.fact_anchor_count > 0 && <span>{t("事实锚点")} {quality.fact_anchor_count}</span>}
          {quality.dropped_numbers?.length > 0 && <span>{tf("未写入数字", "Omitted figures")} {quality.dropped_numbers.length}</span>}
          {quality.strict_self_check_passed && <span>{t("自检通过")}</span>}
        </div>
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
            <Btn sm kind={edit ? "primary" : ""} disabled={!edit || !title.trim() || !content.trim() || !!busy}
              busy={busy === "save"} onClick={() => act("save", () => api.updateDraft(draft.id, { title, content }),
                t("已保存"), draft.submitted === false ? "inbox" : "pending")}><Icon.save />{t("保存编辑")}</Btn>
          </div>
        </>}
        {draft.status === "rejected" && draft.reject_reason && <p className="ed-reason">{t("驳回原因")}　{draft.reject_reason}</p>}
        {draft.review_note && draft.review_note !== draft.reject_reason && <p>{t("审核备注")}　{draft.review_note}</p>}
        {DEMO && draft.original && <blockquote><b>{t("原文")}</b>{draft.original}</blockquote>}
        <DetailField label={t("事实锚点")} value={draft.fact_map} />
        <DetailField label={t("编辑提示")} value={draft.editorial_review_notes} />
        <DetailField label={t("未写入的事实")} value={draft.fact_guardrail_notes} />
        <History draft={draft} />
      </div>
      {dialog && <ReviewDialog kind={dialog} draft={draft} onClose={() => setDialog(null)}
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

function ReviewDialog({ kind, draft, onClose, onDone }) {
  const toast = useToast();
  const modal = useRef(null);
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
    if (kind === "reject" && !reason.trim()) return setError(t("请填写驳回原因"));
    setBusy(true);
    try {
      const body = { score: score === "" ? null : Number(score), note };
      if (kind === "review") await api.reviewDraft(draft.id, body);
      else if (kind === "approve") await api.approveDraft(draft.id, body);
      else await api.rejectDraft(draft.id, { reason: reason.trim(), score: body.score });
      await onDone({ approve: "approved", reject: "rejected" }[kind]);
      toast({ review: t("已记录"), approve: t("已通过"), reject: t("已驳回") }[kind], "ok");
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }

  return (
    <dialog ref={modal} className="ed-dialog" aria-labelledby="ed-dialog-title"
      onCancel={e => { e.preventDefault(); if (!busy) onClose(); }}>
      <form onSubmit={submit}>
        <h2 id="ed-dialog-title">{titles[kind]}</h2>
        <p>{draft.title}</p>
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
        <div className="ed-actions">
          <Btn type="button" disabled={busy} onClick={onClose}>{t("取消")}</Btn>
          <Btn type="submit" kind="primary" busy={busy}>{t("确定")}</Btn>
        </div>
      </form>
    </dialog>
  );
}
