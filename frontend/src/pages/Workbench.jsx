import React, { useEffect, useState } from "react";
import { api, runJob } from "../api.js";
import { useApp } from "../App.jsx";
import { Btn, Empty, Field, Icon, Loading, Notice, Panel, Pill, chars, clip, num, relTime, useToast } from "../components/ui.jsx";
import { DetectorHits, DetectorMetrics, applyHits } from "../components/detector.jsx";
import { t, tf } from "../i18n.js";

// 第一项是发给后端的 length 参数值，**不能翻译**；第二项才是界面标签。
export const LENGTHS = [
  ["300字以内", "简讯 · 约 300 字"],
  ["600-900 中文字符", "短文 · 600–900 字"],
  ["1200-1600 中文字符", "长文 · 1200–1600 字"],
];

/** 文章状态标签：草稿 > 已改写 > 已确认 > 已忽略 > 待处理 */
export function ArticlePill({ a }) {
  if (a.in_draft) return <Pill kind="violet">{t("已入草稿")}</Pill>;
  if (a.has_rewrite) return <Pill kind="violet">{t("已改写")}</Pill>;
  if (a.status === "saved") return <Pill kind="green">{t("已确认")}</Pill>;
  if (a.status === "ignored") return <Pill>{t("已忽略")}</Pill>;
  return <Pill kind="blue">{t("待处理")}</Pill>;
}

export function VoiceFields({ v, set, voices, tones }) {
  return (
    <>
      <Field label={t("品牌声音")} hint={voices.length ? null : t("还没有品牌声音样本，去「品牌声音」导入代表作。")}>
        <select value={v.voiceId} onChange={(e) => set({ voiceId: e.target.value })}>
          <option value="">{t("不套用品牌声音")}</option>
          {voices.map((l) => <option key={l.name} value={l.name}>{l.name}</option>)}
        </select>
      </Field>
      <Field label={t("语气")}>
        <select value={v.toneId} onChange={(e) => set({ toneId: e.target.value })}>
          <option value="">{t("保持原文语气")}</option>
          {tones.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
      </Field>
    </>
  );
}

export default function Workbench() {
  const { core, reload, trackJob, navigate, takeHandoff } = useApp();
  const toast = useToast();
  const [s, setS] = useState(() => ({
    mode: "paste", articleId: null, draftId: null,
    srcTitle: "", srcUrl: "", srcText: "", pickSearch: "",
    title: "", body: "", topic: "", notes: "",
    voiceId: "", toneId: "", lang: "zh", length: LENGTHS[1][0],
    busy: "", detect: null, steps: null, delta: null, meta: null, warnings: [],
  }));
  const set = (patch) => setS((x) => ({ ...x, ...patch }));

  // 从文章库 / 自研检测页带过来的内容
  useEffect(() => {
    const h = takeHandoff();
    if (h) set({ ...h, detect: h.detect || null, steps: null, meta: null, warnings: [] });
  }, [takeHandoff]);

  const draftsByArticle = {};
  (core.drafts?.drafts || []).forEach((d) => { if (d.article_id) draftsByArticle[d.article_id] = d; });
  const articles = (core.articles?.articles || []).map((a) => ({ ...a, in_draft: !!draftsByArticle[a.id] }));

  async function pickArticle(id) {
    try {
      const a = await api.article(id);
      set({
        articleId: id, title: a.title || "", body: a.full_text || a.summary || "",
        srcText: a.full_text || a.summary || "", srcTitle: a.title || "", srcUrl: a.url || "",
        draftId: null, detect: null, steps: null, meta: null, warnings: [],
      });
      toast("已载入工作台", "ok");
    } catch (e) { toast(e.message, "err"); }
  }

  async function doCompose() {
    if (!s.topic.trim()) return toast("请先填写主题", "err");
    set({ busy: "compose" });
    try {
      const r = await runJob("/jobs/compose", {
        topic: s.topic.trim(), notes: s.notes, use_style: !!s.voiceId, style_library: s.voiceId || null,
        structured: { format: "auto", audience: "", angle: "", tone: "", tone_id: s.toneId || "auto", length: s.length, output_language: s.lang },
      }, trackJob);
      const d = await api.draft(r.draft_id);
      set({ busy: "", articleId: r.article_id, draftId: d.id, title: d.title || s.topic, body: d.content || "", detect: null, steps: null, meta: null });
      await reload();
      toast("初稿已生成", "ok");
    } catch (e) { set({ busy: "" }); toast(e.message, "err"); }
  }

  async function doRewrite() {
    const src = (s.mode === "paste" ? s.srcText || s.body : s.body || s.srcText).trim();
    if (chars(src) < 40) return toast("原文太短，至少 40 字", "err");
    set({ busy: "rewrite" });
    try {
      let articleId = s.articleId;
      if (!articleId) {
        const p = await api.pasteArticle({ text: src, title: s.srcTitle || s.title || "", url: s.srcUrl || "" });
        articleId = p.article.id;
      }
      const r = await runJob("/jobs/rewrite", {
        article_id: articleId, use_style: !!s.voiceId, style_top_k: 3, style_library: s.voiceId || null,
        structured: { format: "auto", audience: "", angle: "", tone: "", tone_id: s.toneId || "auto", length: s.length, output_language: s.lang },
      }, trackJob);
      const d = await api.draft(r.draft_id);
      set({
        busy: "", articleId, draftId: d.id, title: d.title || s.title, body: d.content || "",
        meta: { fact_anchors: r.fact_anchors || [], omitted_facts: r.omitted_facts || [], strict_self_check: r.strict_self_check || {}, number_check: r.number_check || {}, length_note: r.length_note || "" },
        detect: null, steps: null, warnings: [],
      });
      await reload();
      toast("改写完成，已生成草稿", "ok");
    } catch (e) {
      set({ busy: "" });
      toast(/已经有重写稿/.test(e.message) ? t("这篇文章已经有草稿了，去「审核发布」查看。") : e.message, "err");
    }
  }

  async function doHumanize() {
    if (chars(s.body) < 40) return toast("正文太短，至少 40 字", "err");
    set({ busy: "humanize" });
    try {
      // 走后台任务：整条管线要串 4-5 次模型调用，同步请求容易被浏览器/代理掐断
      const r = await runJob("/jobs/humanize", {
        text: s.body.trim(), lang: s.lang, mode: "full", translate_direction: "roundtrip",
        keep_terms: true, polish: true, use_style: !!s.voiceId, style_library: s.voiceId || null, tone_id: s.toneId || "",
      }, trackJob);
      set({
        busy: "", body: r.rewritten_text || s.body, steps: r.steps || [], warnings: r.fact_warnings || [],
        delta: { before: r.self_detect_before?.ai_pattern_score, after: r.self_detect_after?.ai_pattern_score },
        detect: null,
      });
      toast("人话处理完成", "ok");
    } catch (e) { set({ busy: "" }); toast(e.message, "err"); }
  }

  async function doDetect() {
    if (chars(s.body) < 20) return toast("正文太短，至少 20 字", "err");
    set({ busy: "detect" });
    try {
      // lang: "auto" —— 检测按文本自身判语言，不跟"输出语言"设置走
      const detect = await api.selfDetect({
        text: s.body.trim(), lang: "auto", voice_id: s.voiceId || null, use_model: true });
      set({ busy: "", detect });
    } catch (e) { set({ busy: "" }); toast(e.message, "err"); }
  }

  async function save(submit) {
    if (!s.body.trim()) return toast("正文不能为空", "err");
    set({ busy: submit ? "submit" : "save" });
    try {
      let draftId = s.draftId;
      if (draftId) {
        await api.updateDraft(draftId, { title: s.title || s.body.slice(0, 40), content: s.body });
      } else {
        const r = await api.saveDraft({ original: s.srcText || s.body, rewritten: s.body, title: s.title, submit: !!submit, article_id: s.articleId });
        draftId = r.draft.id;
        set({ draftId });
      }
      if (submit) await api.submitDraft(draftId);
      await reload();
      set({ busy: "" });
      toast(submit ? t("已送审") : t("已保存到草稿箱"), "ok");
      if (submit) navigate("review", { selectedId: draftId, tab: "pending" });
    } catch (e) { set({ busy: "" }); toast(e.message, "err"); }
  }

  function applyOne(i) {
    const r = applyHits(s.detect, s.body, i);
    if (!r.applied) return toast("正文里找不到这句（可能已被改动）", "err");
    set({ body: r.text, detect: null });
    toast("已应用", "ok");
  }
  function applyAll() {
    const r = applyHits(s.detect, s.body, -1);
    if (!r.applied) return toast("没有可自动应用的建议（删除类需人工确认）", "err");
    set({ body: r.text, detect: null });
    toast(tf("已应用 {n} 条", "Applied {n}", { n: r.applied }), "ok");
  }

  const pickList = articles
    .filter((a) => a.status !== "ignored")
    .filter((a) => !s.pickSearch || (a.title || "").toLowerCase().includes(s.pickSearch.toLowerCase()))
    .sort((a, b) => String(b.published_at || "").localeCompare(String(a.published_at || "")))
    .slice(0, 40);

  return (
    <div className="studio">
      {/* 左：输入来源 */}
      <Panel title={t("输入来源")} sub="Source">
        <div className="modes">
          {[["paste", t("粘贴文章")], ["library", t("文章库")], ["topic", t("主题写作")]].map(([v, l]) => (
            <button key={v} className={s.mode === v ? "active" : ""} onClick={() => set({ mode: v })}>{l}</button>
          ))}
        </div>

        {s.mode === "paste" && (
          <>
            <Field label={t("标题（选填）")}>
              <input type="text" value={s.srcTitle} onChange={(e) => set({ srcTitle: e.target.value })} placeholder={t("原文标题")} />
            </Field>
            <Field label={t("原文链接（选填）")}>
              <input type="url" value={s.srcUrl} onChange={(e) => set({ srcUrl: e.target.value })} placeholder="https://…" />
            </Field>
            <Field label={t("原文内容")}>
              <textarea value={s.srcText} onChange={(e) => set({ srcText: e.target.value })} style={{ minHeight: 190 }}
                placeholder={t("粘贴要改写的文章原文。事实（数字、人名、日期）会被锁定。")} />
              <div className="xs faint" style={{ marginTop: 6 }}>{num(chars(s.srcText))} {t("字")}</div>
            </Field>
            <Btn block onClick={() => {
              if (!s.srcText.trim()) return toast("请先粘贴原文", "err");
              set({ body: s.srcText, title: s.srcTitle || s.title, articleId: null, draftId: null, detect: null, steps: null, meta: null, warnings: [] });
              toast("已载入编辑器", "ok");
            }}>{t("载入编辑器")}</Btn>
            <div className="hint">{t("载入后可直接编辑；「文章改写」会把这段原文作为唯一事实来源。")}</div>
          </>
        )}

        {s.mode === "library" && (
          <>
            <Field>
              <input type="search" value={s.pickSearch} onChange={(e) => set({ pickSearch: e.target.value })} placeholder={t("搜索文章库")} />
            </Field>
            {pickList.length ? (
              <div className="picklist">
                {pickList.map((a) => (
                  <div key={a.id} className={`pick ${s.articleId === a.id ? "sel" : ""}`} onClick={() => pickArticle(a.id)}>
                    <div className="pt">{clip(a.title || t("(无标题)"), 70)}</div>
                    <div className="pm"><span>{a.source || "—"}</span><ArticlePill a={a} /></div>
                  </div>
                ))}
              </div>
            ) : <Empty title={t("文章库是空的")} sub={t("去「来源管理」采集，或用粘贴模式。")} />}
          </>
        )}

        {s.mode === "topic" && (
          <>
            <Field label={t("写作主题")}>
              <input type="text" value={s.topic} onChange={(e) => set({ topic: e.target.value })} placeholder={t("例如：中国咖啡连锁的价格战")} />
            </Field>
            <Field label={t("素材要点")}>
              <textarea value={s.notes} onChange={(e) => set({ notes: e.target.value })} style={{ minHeight: 150 }}
                placeholder={t("把已知事实、数字、引述写在这里。给了素材，模型只能用素材里的事实。")} />
            </Field>
            <Btn block kind="primary" busy={s.busy === "compose"} disabled={!!s.busy} onClick={doCompose}>
              {s.busy === "compose" ? t("生成中…") : t("生成初稿")}
            </Btn>
            <div className="hint">{t("不给素材时，模型会把所有待核实说法列进编辑复核备注，不会伪装成有来源。")}</div>
          </>
        )}
      </Panel>

      {/* 中：文章编辑器 */}
      <div className="stack">
        <Panel title={t("文章编辑器")} sub="Editor" right={<span className="xs faint">{num(chars(s.body))} {t("字")}</span>}>
          <div className="paper">
            <Field label={t("标题")}>
              <input type="text" value={s.title} onChange={(e) => set({ title: e.target.value })} placeholder={t("稿件标题")}
                style={{ fontSize: 15, fontWeight: 650 }} />
            </Field>
            <Field label={t("正文")}>
              <textarea value={s.body} onChange={(e) => set({ body: e.target.value, detect: null })} style={{ minHeight: 330 }}
                placeholder={t("从左侧选来源，或直接在这里写 / 粘贴。改写和检测都作用于这里的正文。")} />
            </Field>
          </div>

          <div className="actions">
            <Btn kind="primary" busy={s.busy === "rewrite"} disabled={!!s.busy} onClick={doRewrite}><Icon.spark size={14} />{s.busy === "rewrite" ? t("改写中…") : t("文章改写")}</Btn>
            <Btn busy={s.busy === "humanize"} disabled={!!s.busy} onClick={doHumanize}><Icon.swap />{s.busy === "humanize" ? t("处理中…") : t("人话处理")}</Btn>
            <Btn busy={s.busy === "detect"} disabled={!!s.busy} onClick={doDetect}><Icon.target size={14} />{s.busy === "detect" ? t("检测中…") : t("自研检测")}</Btn>
            <span className="spacer" />
            <div className="actions-group">
              <Btn kind="good" busy={s.busy === "save"} disabled={!!s.busy} onClick={() => save(false)}><Icon.save />{t("保存草稿")}</Btn>
              <Btn kind="primary" busy={s.busy === "submit"} disabled={!!s.busy} onClick={() => save(true)}><Icon.up />{t("送审")}</Btn>
            </div>
          </div>

          {s.busy === "humanize" && (
            <div style={{ marginTop: 14 }}>
              <Loading text={t("人话处理是三步管线（翻译打散 → 顺句 → 去 AI 腔），每步都要调一次模型；进度见顶部任务条，长文可能要几分钟。")} />
            </div>
          )}

          {!!s.warnings.length && (
            <div style={{ marginTop: 14 }}>
              <Notice kind="warn"><div><b>{t("事实校验提示")}</b><div style={{ marginTop: 4 }}>{s.warnings.map((w, i) => <div key={i}>{w}</div>)}</div></div></Notice>
            </div>
          )}
        </Panel>

        {s.steps && <PipelineSteps steps={s.steps} delta={s.delta} />}
        {s.meta && <RewriteMeta meta={s.meta} />}
      </div>

      {/* 右：品牌声音 + 检测结果 */}
      <div className="stack studio-right">
        <Panel title={t("品牌声音")}>
          <VoiceFields v={s} set={set} voices={core.voices} tones={core.tones} />
          <Field label={t("目标篇幅")} hint={t("只对「文章改写」生效；素材撑不住时会写短，不会凑字数。")}>
            <select value={s.length} onChange={(e) => set({ length: e.target.value })}>
              {LENGTHS.map(([v, l]) => <option key={v} value={v}>{t(l)}</option>)}
            </select>
          </Field>
          <Field label={t("输出语言")}>
            <select value={s.lang} onChange={(e) => set({ lang: e.target.value })}>
              <option value="zh">{t("中文")}</option><option value="en">{t("英文")}</option>
            </select>
          </Field>
        </Panel>

        <Panel title={t("自研检测结果")} right={s.detect ? <Pill kind={s.detect.overall.risk_level === "high" ? "red" : s.detect.overall.risk_level === "medium" ? "amber" : "green"}>{s.detect.overall.ai_pattern_score}%</Pill> : null}>
          {s.detect
            ? <DetectorMetrics result={s.detect} compact />
            : <div className="sm faint">{t("点「自研检测」跑一遍：九个维度、命中句子、为什么像 AI、可直接替换的改法。")}</div>}
        </Panel>

        {s.detect && <DetectorHits result={s.detect} onApply={applyOne} onApplyAll={applyAll} />}
      </div>
    </div>
  );
}

function PipelineSteps({ steps, delta }) {
  return (
    <Panel title={t("人话处理过程")} sub={tf("{n} 步", "{n} steps", { n: steps.length })}>
      {steps.map((x, i) => (
        <div className="evid" key={x.id || i}>
          <div style={{ fontWeight: 640, fontSize: 13 }}>{i + 1}. {x.name} <span className="faint" style={{ fontWeight: 400 }}>{x.detail}</span></div>
          <div className="xs faint" style={{ marginTop: 3 }}>{x.note}</div>
          <div className="xs faint" style={{ marginTop: 3 }}>
            {num(x.chars_before)} → {num(x.chars_after)} {t("字")}{x.findings_used ? tf(" · 按检测命中改了 {n} 处", " · fixed {n} flagged items", { n: x.findings_used }) : ""}
          </div>
        </div>
      ))}
      {delta?.before != null && (
        <div className="kv" style={{ marginTop: 8 }}>
          <span className="k">{t("AI 腔指纹分")}</span>
          <span className="v">{delta.before} → <b style={{ color: delta.after <= delta.before ? "var(--green)" : "var(--amber)" }}>{delta.after}</b></span>
        </div>
      )}
    </Panel>
  );
}

export function RewriteMeta({ meta }) {
  const nc = meta.number_check || {};
  const dropped = nc.dropped || [];
  return (
    <Panel title={t("改写校验")} right={<Pill kind="green">{t("已通过后端校验")}</Pill>}>
      <div className="kv"><span className="k">{t("事实锚点")}</span><span className="v">{(meta.fact_anchors || []).length} 条</span></div>
      <div className="kv">
        <span className="k">{t("数字")}</span>
        <span className="v">原文 {nc.source_count || 0} → 改写 {nc.rewritten_count || 0}{" "}
          {(nc.new || []).length ? <Pill kind="red">新增 {nc.new.length}</Pill> : <Pill kind="green">{t("无编造")}</Pill>}</span>
      </div>
      {!!dropped.length && (
        <div className="kv"><span className="k">{t("因篇幅未写入")}</span><span className="v faint">{dropped.slice(0, 10).join("、")}</span></div>
      )}
      {!!(meta.omitted_facts || []).length && (
        <div style={{ marginTop: 8 }}>
          <div className="sm" style={{ fontWeight: 640 }}>{t("模型声明省略的事实")}</div>
          <ul className="sm faint" style={{ margin: "4px 0 0 16px", lineHeight: 1.7 }}>
            {meta.omitted_facts.slice(0, 6).map((x, i) => <li key={i}>{x}</li>)}
          </ul>
        </div>
      )}
      {meta.length_note && <div className="sm faint" style={{ marginTop: 8, lineHeight: 1.6 }}>{meta.length_note}</div>}
      <div style={{ marginTop: 8 }}>
        {Object.entries(meta.strict_self_check || {}).map(([k, v]) => <span className="tag" key={k}>{k} {v ? "✓" : "✗"}</span>)}
      </div>
      {!!(meta.fact_anchors || []).length && (
        <details style={{ marginTop: 8 }}>
          <summary className="sm" style={{ cursor: "pointer" }}>{t("查看事实锚点")}</summary>
          <ul className="sm faint" style={{ margin: "6px 0 0 16px", lineHeight: 1.7 }}>
            {meta.fact_anchors.slice(0, 24).map((x, i) => <li key={i}>{x}</li>)}
          </ul>
        </details>
      )}
    </Panel>
  );
}
