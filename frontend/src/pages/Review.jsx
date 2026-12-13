import React, { useEffect, useMemo, useState } from "react";
import { api, downloadFile } from "../api.js";
import { useApp } from "../App.jsx";
import { Btn, Empty, Field, Modal, Panel, Pill, clip, num, relTime, useToast } from "../components/ui.jsx";
import { t } from "../i18n.js";

const DEMO = import.meta.env.MODE === "demo";
const STATUS = {
  draft: ["amber", "待审核"], approved: ["green", "已通过"],
  rejected: ["red", "已驳回"], published: ["blue", DEMO ? "已导出" : "已发布"],
};
const StatusPill = ({ s }) => { const [k, l] = STATUS[s] || ["", s]; return <Pill kind={k}>{t(l)}</Pill>; };

export default function Review() {
  const { core, reload, takeHandoff } = useApp();
  const toast = useToast();
  const [tab, setTab] = useState(DEMO ? "all" : "pending");
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState(null);
  const [edit, setEdit] = useState({ title: "", content: "" });
  const [exports, setExports] = useState([]);
  const [dialog, setDialog] = useState(null);
  const [busy, setBusy] = useState("");

  useEffect(() => {
    const h = takeHandoff();
    if (h?.selectedId) setSelectedId(h.selectedId);
    if (h?.tab) setTab(h.tab);
  }, [takeHandoff]);

  useEffect(() => { api.exports().then((r) => setExports(r.files || [])).catch(() => {}); }, [core.drafts]);

  const drafts = core.drafts?.drafts || [];
  const stats = core.drafts || {};

  const list = useMemo(() => {
    let xs = drafts;
    if (tab === "inbox") xs = xs.filter((d) => d.status === "draft" && d.submitted === false);
    else if (tab === "pending") xs = xs.filter((d) => d.status === "draft" && d.submitted !== false);
    else if (tab !== "all") xs = xs.filter((d) => d.status === tab);
    if (search) {
      const q = search.toLowerCase();
      xs = xs.filter((d) => `${d.title || ""} ${d.source || ""} ${d.content || ""}`.toLowerCase().includes(q));
    }
    return [...xs].sort((a, b) => String(b.updated_at || "").localeCompare(String(a.updated_at || "")));
  }, [drafts, tab, search]);

  useEffect(() => {
    if (DEMO && drafts.length && !selectedId && list.length) setSelectedId(id=>id ?? list[0].id);
  },[selectedId,list,drafts]);
  const selected = drafts.find((d) => d.id === selectedId) || null;
  useEffect(() => {
    if (selected) setEdit({ title: selected.title || "", content: selected.content || "" });
  }, [selectedId, selected?.updated_at]); // eslint-disable-line react-hooks/exhaustive-deps

  const dirty = selected && (edit.title !== selected.title || edit.content !== selected.content);
  const locked = DEMO && selected?.status === "published";
  const exporting = draft => act(async () => {
    await api.publishDraft(draft.id);
    setSelectedId(draft.id);
    if(DEMO) setTab("published");
  }, DEMO ? "已生成下载文件" : t("已发布并导出"));

  async function act(fn, okMsg) {
    setBusy(okMsg);
    try { await fn(); await reload(); toast(okMsg, "ok"); }
    catch (e) { toast(e.message, "err"); }
    setBusy("");
  }

  const TABS = [
    ["inbox", t("草稿箱"), stats.unsubmitted], ["pending", t("待审核"), stats.pending_review],
    ["approved", t("已通过"), stats.approved], ["rejected", t("已驳回"), stats.rejected],
    ["published", (DEMO ? "已导出" : t("已发布")), stats.published], ["all", t("全部"), stats.count],
  ];
  const approved = drafts.filter((d) => d.status === "approved");
  const published = drafts.filter((d) => d.status === "published");

  return (
    <div className="stack">
      <div className="split review-grid">
        <Panel flush title={t("草稿")} sub={String(list.length)}>
          <div style={{ padding: 14, borderBottom: "1px solid var(--border)", display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
            <div className="seg">
              {TABS.map(([id, label, n]) => (
                <button key={id} className={tab === id ? "active" : ""} onClick={() => {setTab(id);setSelectedId(null);}}>{label} {n || 0}</button>
              ))}
            </div>
            <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t("搜索标题 / 正文")} style={{ maxWidth: 210 }} />
          </div>
          <div className="rowlist">
            {list.length ? list.map((d) => (
              <div key={d.id} className={`arow ${selectedId === d.id ? "sel" : ""}`} onClick={() => setSelectedId(d.id)}>
                <div className="at">{clip(d.title || t("(无标题)"), 80)}</div>
                <div className="am">
                  <span>{t(d.source || "—")}</span><span>{relTime(d.updated_at)}</span>
                  <StatusPill s={d.status} />
                  {d.submitted === false && <Pill>{t("未送审")}</Pill>}
                  {d.review_score != null && <span className="tag">★ {d.review_score}/5</span>}
                </div>
              </div>
            )) : <Empty title={t("没有草稿")} sub={t("编辑部流程里生成的稿子会出现在这里。")} />}
          </div>
        </Panel>

        <Panel title={t("草稿详情")} right={selected ? <StatusPill s={selected.status} /> : null}>
          {!selected ? (
            <Empty title={t("选择一篇草稿")} sub={t("可以直接编辑正文，然后评分、通过、驳回或发布。")} />
          ) : (
            <>
              {DEMO && <div className="reference"><b>原文</b><p>{selected.original}</p>
                {selected.suggestion && !locked && <Btn sm onClick={()=>setEdit({...edit,title:selected.suggestion})}>采用建议标题</Btn>}
              </div>}
              <Field label={t("标题")}><input type="text" aria-label={t("标题")} readOnly={locked} value={edit.title} onChange={(e) => setEdit({ ...edit, title: e.target.value })} /></Field>
              <Field label={t("正文")}><textarea aria-label={t("正文")} readOnly={locked} value={edit.content} onChange={(e) => setEdit({ ...edit, content: e.target.value })} style={{ minHeight: DEMO ? 110 : 240 }} /></Field>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
                {!locked && <><Btn kind="primary" sm disabled={!dirty} busy={busy === t("已保存")} onClick={() => act(async () => { await api.updateDraft(selected.id, edit); if (DEMO) setTab("pending"); }, t("已保存"))}>{t("保存编辑")}</Btn>
                <Btn sm disabled={dirty} onClick={() => setDialog("review")}>{t("评分 / 备注")}</Btn></>}
                {selected.submitted === false && (
                  <Btn kind="primary" sm busy={busy === t("已送审")} onClick={() => act(() => api.submitDraft(selected.id), t("已送审"))}>{t("送审")}</Btn>
                )}
                {selected.status !== "published" && (!DEMO || selected.status!=="approved") && <Btn kind="good" sm disabled={dirty} onClick={() => setDialog("approve")}>{t("通过")}</Btn>}
                {selected.status !== "published" && (!DEMO || selected.status!=="rejected") && <Btn kind="danger" sm disabled={dirty} onClick={() => setDialog("reject")}>{t("驳回")}</Btn>}
                {selected.status === "approved" && (
                  <Btn sm busy={busy === (DEMO ? "已生成下载文件" : t("已发布并导出"))} disabled={dirty} onClick={() => exporting(selected)}>{(DEMO ? "生成下载文件" : t("发布并导出"))}</Btn>
                )}
                {dirty && <span className="sm muted">{t("请先保存修改")}</span>}
                {selected.source_url && <a className="btn ghost sm" href={selected.source_url} target="_blank" rel="noopener noreferrer">{t("原文 ↗")}</a>}
              </div>

              <div className="divider" />
              <div style={{ display: "flex", gap: 7, flexWrap: "wrap", marginBottom: 10 }}>
                {selected.review_score != null && <Pill>★ {selected.review_score}/5</Pill>}
                <span className="tag">{num(selected.quality?.estimated_char_count || 0)} {t("字")}</span>
                {selected.quality?.fact_anchor_count ? <span className="tag">事实锚点 {selected.quality.fact_anchor_count}</span> : null}
                {(selected.quality?.dropped_numbers || []).length ? <Pill kind="amber">未写入数字 {selected.quality.dropped_numbers.length}</Pill> : null}
                {selected.quality?.strict_self_check_passed && <Pill kind="green">{t("自检通过")}</Pill>}
              </div>
              {selected.reject_reason && <div className="kv"><span className="k">{t("驳回原因")}</span><span className="v" style={{ color: "var(--red)" }}>{selected.reject_reason}</span></div>}
              {selected.review_note && <div className="kv"><span className="k">{t("审核备注")}</span><span className="v">{selected.review_note}</span></div>}
              <DetailField label={t("事实锚点")} value={selected.fact_map} />
              <DetailField label={t("编辑提示")} value={selected.editorial_review_notes} />
              <DetailField label={t("未写入的事实")} value={selected.fact_guardrail_notes} />
              {selected.publish && (
                <>
                  <div className="divider" />
                  <div className="sm"><b>{t("导出：")}</b>
                    <a href={selected.publish.json_url} onClick={(e) => { e.preventDefault(); downloadFile(selected.publish.json_url).catch((err) => toast(err.message, "err")); }}>JSON</a>{" · "}
                    <a href={selected.publish.csv_url} onClick={(e) => { e.preventDefault(); downloadFile(selected.publish.csv_url).catch((err) => toast(err.message, "err")); }}>CSV</a>
                  </div>
                </>
              )}
              <History d={selected} />
            </>
          )}
        </Panel>
      </div>

      <div className="split-wide">
        <Panel title={DEMO ? "待导出" : t("待发布（已通过）")} sub={String(approved.length)} flush>
          {approved.length ? (
            <div className="queue">
              {approved.map((d) => (
                <div className="qitem" key={d.id}>
                  <div className="qx"><div className="qt">{d.title}</div>
                    <div className="qm"><span>{t(d.source || "—")}</span><span>{relTime(d.approved_at || d.updated_at)}</span></div></div>
                  <div className="qa">
                    <Btn sm onClick={() => setSelectedId(d.id)}>{t("查看")}</Btn>
                    <Btn kind="primary" sm disabled={dirty && d.id===selectedId} onClick={() => exporting(d)}>{(DEMO ? "生成下载文件" : t("发布并导出"))}</Btn>
                  </div>
                </div>
              ))}
            </div>
          ) : <Empty title={DEMO ? "没有待导出的草稿" : t("没有待发布草稿")} sub={t("审核通过后会出现在这里。")} />}
        </Panel>

        <div className="stack">
          <Panel title={(DEMO ? "已导出" : t("已发布"))} sub={String(published.length)} flush>
            {published.length ? (
              <div className="queue">
                {published.slice(0, 12).map((d) => (
                  <div className="qitem" key={d.id}>
                    <div className="qx"><div className="qt">{d.title}</div><div className="qm"><span>{relTime(d.published_at)}</span></div></div>
                    <div className="qa"><Btn sm onClick={() => setSelectedId(d.id)}>{t("查看")}</Btn></div>
                  </div>
                ))}
              </div>
            ) : <Empty title={DEMO ? "还没有导出记录" : t("还没有发布记录")} />}
          </Panel>
          <Panel title={t("导出文件")} sub={String(exports.length)} flush>
            {exports.length ? (
              <div className="queue">
                {exports.slice(0, 12).map((f) => (
                  <div className="qitem" key={f.name}>
                    <div className="qx"><div className="qt mono">{f.name}</div><div className="qm"><span>{(f.size / 1024).toFixed(1)} KB</span></div></div>
                    <div className="qa"><Btn sm onClick={() => downloadFile(f.url, f.name).catch((err) => toast(err.message, "err"))}>{t("下载")}</Btn></div>
                  </div>
                ))}
              </div>
            ) : <Empty title={t("还没有导出文件")} sub={DEMO ? "通过后，可以在本页生成 CSV 和 JSON 文件。" : t("发布草稿后会在 exports/ 生成 CSV 与 JSON。")} />}
          </Panel>
        </div>
      </div>

      {dialog && selected && (
        <ReviewDialog kind={dialog} draft={selected} onClose={() => setDialog(null)}
          onDone={async () => { if(DEMO && dialog!=="review") setTab(dialog==="approve"?"approved":"rejected"); setDialog(null); await reload(); }} toast={toast} />
      )}
    </div>
  );
}

function DetailField({ label, value }) {
  const v = (value || "").trim();
  if (!v) return null;
  return (
    <details style={{ marginTop: 8 }}>
      <summary className="sm muted" style={{ cursor: "pointer", fontWeight: 560 }}>{label}</summary>
      <div className="sm" style={{ whiteSpace: "pre-wrap", color: "var(--text-2)", marginTop: 6, lineHeight: 1.7 }}>{v}</div>
    </details>
  );
}

function History({ d }) {
  const h = d.revision_history || [];
  if (!h.length) return null;
  const label = { edit: t("编辑"), review: t("评分"), approve: t("通过"), reject: t("驳回"), publish: DEMO ? "导出" : t("发布"), submit: t("送审") };
  return (
    <>
      <div className="divider" />
      <div className="sm" style={{ fontWeight: 640, marginBottom: 6 }}>{t("修订历史")}</div>
      {[...h].reverse().map((e, i) => (
        <div className="kv" key={i}>
          <span className="k">{label[e.type] || e.type}{e.score != null ? ` · ★${e.score}` : ""}{e.change_ratio != null ? ` · Δ ${Math.round(e.change_ratio * 100)}%` : ""}</span>
          <span className="v faint">{relTime(e.at)}</span>
        </div>
      ))}
    </>
  );
}

function ReviewDialog({ kind, draft, onClose, onDone, toast }) {
  const [score, setScore] = useState(draft.review_score ?? "");
  const [note, setNote] = useState(draft.review_note || "");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const titles = { review: t("评分与备注"), approve: t("通过草稿"), reject: t("驳回草稿") };

  async function submit() {
    if (kind === "reject" && !reason.trim()) return toast("请填写驳回原因", "err");
    setBusy(true);
    try {
      const s = score === "" ? null : parseInt(score, 10);
      if (kind === "review") await api.reviewDraft(draft.id, { score: s, note });
      else if (kind === "approve") await api.approveDraft(draft.id, { score: s, note });
      else await api.rejectDraft(draft.id, { reason: reason.trim(), score: s });
      toast({ review: t("已记录"), approve: t("已通过"), reject: t("已驳回") }[kind], "ok");
      onDone();
    } catch (e) { toast(e.message, "err"); }
    setBusy(false);
  }

  return (
    <Modal title={titles[kind]} onClose={onClose}
      footer={<><Btn onClick={onClose}>{t("取消")}</Btn><Btn kind={kind === "reject" ? "danger" : "primary"} busy={busy} onClick={submit}>{t("确定")}</Btn></>}>
      {kind === "reject" && (
        <Field label={t("驳回原因")}>
          <textarea value={reason} onChange={(e) => setReason(e.target.value)} placeholder={t("说明问题，便于修订")} style={{ minHeight: 90 }} />
        </Field>
      )}
      <Field label={t("质量评分（可选）")}>
        <select value={score} onChange={(e) => setScore(e.target.value)}>
          <option value="">{t("不评分")}</option>
          {[5, 4, 3, 2, 1].map((n) => <option key={n} value={n}>{n} / 5</option>)}
        </select>
      </Field>
      {kind !== "reject" && (
        <Field label={t("备注（可选）")}><textarea value={note} onChange={(e) => setNote(e.target.value)} style={{ minHeight: 80 }} /></Field>
      )}
    </Modal>
  );
}
