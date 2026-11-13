import React, { useState } from "react";
import { api, runJob } from "../api.js";
import { useApp } from "../App.jsx";
import { Btn, Field, Icon, Loading, Notice, Panel, Seg, Switch, chars, num, useToast } from "../components/ui.jsx";
import { DetectorFull, DetectorMetrics, applyHits } from "../components/detector.jsx";
import { LENGTHS, RewriteMeta, VoiceFields } from "./Workbench.jsx";
import { getLang, t, tf } from "../i18n.js";

// 英文稿按词数算篇幅（LENGTHS 是中文字数，用在英文稿上会被当成字符数）。auto = 跟着原文定。
const LENGTHS_EN = [
  ["auto", "跟原文差不多长"],
  ["150-250 words", "简讯 · 150–250 词"],
  ["400-600 words", "短文 · 400–600 词"],
  ["800-1100 words", "长文 · 800–1,100 词"],
];
const lengthsFor = (lang) => (lang === "en" ? LENGTHS_EN : LENGTHS);

// 中文原文原样存着，渲染时才 t()
const TABS = [
  ["article", "文章改写", "把整篇文章重写一遍，保留全部事实，不写成摘要"],
  ["human", "人话改写", "翻译打散 → 顺句 → 去 AI 腔，三步管线"],
  ["translate", "翻译打散", "逐句往返翻译打散 AI 句式，再轻度顺句"],
  ["detect", "自研检测", "九维规则引擎 + 编辑模型逐句建议"],
];

export default function Rewrite() {
  const { core, reload, trackJob, navigate } = useApp();
  const toast = useToast();
  const [s, setS] = useState({
    tab: "article", text: "", busy: false, result: null, kind: "",
    voiceId: "", toneId: "", lang: getLang() === "en" ? "en" : "zh",
    length: getLang() === "en" ? LENGTHS_EN[0][0] : LENGTHS[1][0],
    dir: "roundtrip", keepTerms: true, polish: true, useModel: true,
  });
  const set = (p) => setS((x) => ({ ...x, ...p }));
  const tab = TABS.find((t) => t[0] === s.tab);

  async function run() {
    const text = s.text.trim();
    const min = s.tab === "detect" ? 20 : 40;
    if (chars(text) < min) return toast(tf("文本太短，至少 {n} 字", "Too short — at least {n} characters", { n: min }), "err");
    set({ busy: true });
    try {
      if (s.tab === "detect") {
        set({ busy: false, result: await api.selfDetect({ text, lang: "auto", use_model: s.useModel }), kind: "detect" });
      } else if (s.tab === "article") {
        const p = await api.pasteArticle({ text, title: "", url: "" });
        const r = await runJob("/jobs/rewrite", {
          article_id: p.article.id, use_style: !!s.voiceId, style_top_k: 3, style_library: s.voiceId || null,
          structured: { format: "auto", audience: "", angle: "", tone: "", tone_id: s.toneId || "auto", length: s.length, output_language: s.lang },
        }, trackJob);
        const d = await api.draft(r.draft_id);
        set({
          busy: false, kind: "article",
          result: {
            rewritten_text: d.content || "", draft_id: d.id,
            char_count_before: chars(text), char_count_after: chars(d.content || ""),
            editor_notes: d.editorial_review_notes || "",
            meta: { fact_anchors: r.fact_anchors || [], omitted_facts: r.omitted_facts || [], strict_self_check: r.strict_self_check || {}, number_check: r.number_check || {}, length_note: r.length_note || "" },
            disclaimer: t("已通过后端硬校验：完整文章、事实锚点、strict_self_check 全通过、没有原文以外的数字。"),
          },
        });
        await reload();
      } else {
        const mode = s.tab === "human" ? "full" : "translate";
        // 同上：走后台任务，进度在顶部任务条上可见
        const out = await runJob("/jobs/humanize", {
          text, lang: s.lang, mode, translate_direction: s.dir, keep_terms: s.keepTerms, polish: s.polish,
          use_style: !!s.voiceId, style_library: s.voiceId || null, tone_id: s.toneId || "",
        }, trackJob);
        set({ busy: false, kind: mode, result: out });
      }
    } catch (e) { set({ busy: false }); toast(e.message, "err"); }
  }

  const resultText = s.result ? (s.result.rewritten_text ?? s.result.result_text ?? "") : "";

  return (
    <div className="stack">
      <div style={{ display: "flex", alignItems: "flex-start", gap: 20 }}>
        <div style={{ flex: 1 }}>
          <p className="sm muted" style={{ margin: 0, lineHeight: 1.65, maxWidth: 780 }}>
            {t("编辑手边的工具：粘贴一段文字，选一种处理方式，四种能力可以连着跑。要走查重、审核、发布的整套流程，用「编辑部流程」页的「粘贴来稿」。")}
          </p>
        </div>
      </div>

      <div className="tabs">
        {TABS.map(([id, label]) => (
          <button key={id} className={s.tab === id ? "active" : ""} onClick={() => set({ tab: id, result: null, kind: "" })}>{t(label)}</button>
        ))}
      </div>

      <div className="split-wide">
        <Panel title={t("原文")} sub={getLang() === "en" ? "" : "Input"} right={<span className="xs faint">{num(chars(s.text))} {t("字")}</span>}>
          <textarea value={s.text} onChange={(e) => set({ text: e.target.value })} style={{ minHeight: 230 }} placeholder={t("把文章粘到这里。")} />
          <div className="sm faint" style={{ marginTop: 8 }}>{t(tab[2])}</div>
          <div className="actions">
            <Btn kind="primary" busy={s.busy} onClick={run}>{s.busy ? t("处理中…") : t(tab[1])}</Btn>
            {s.result && s.kind !== "detect" && (
              <>
                {s.result.draft_id && <Btn onClick={() => navigate("review", { selectedId: s.result.draft_id })}>{t("查看草稿")}</Btn>}
                <Btn onClick={async () => {
                  try { await navigator.clipboard.writeText(resultText); toast("已复制", "ok"); }
                  catch { toast("复制失败，请手动选择文本", "err"); }
                }}>{t("复制")}</Btn>
                <Btn kind="ghost" onClick={() => set({ text: resultText, result: null, kind: "" })}>{t("结果作为新原文")}</Btn>
              </>
            )}
          </div>
          {s.busy && (s.tab === "human" || s.tab === "translate") && (
            <div style={{ marginTop: 14 }}><Loading text={t("每步都要调一次模型，进度见顶部任务条，长文可能要几分钟。")} /></div>
          )}
        </Panel>

        <div className="stack">
          <Panel title={t("选项")}>
            {s.tab === "detect" && (
              <Field hint={t("关掉就只跑本地规则引擎：毫秒级返回、零 API 调用。")}>
                <Switch checked={s.useModel} onChange={(v) => set({ useModel: v })}>{t("启用编辑模型建议层")}</Switch>
              </Field>
            )}
            {(s.tab === "translate" || s.tab === "human") && (
              <Field label={t("翻译方向")}>
                <Seg value={s.dir} onChange={(v) => set({ dir: v })}
                  options={[["roundtrip", t("往返")], ["zh2en", t("中→英")], ["en2zh", t("英→中")]]} />
              </Field>
            )}
            {s.tab === "translate" && (
              <>
                <Field><Switch checked={s.keepTerms} onChange={(v) => set({ keepTerms: v })}>{t("保留英文专有名词")}</Switch></Field>
                <Field><Switch checked={s.polish} onChange={(v) => set({ polish: v })}>{t("翻译后做轻度顺句")}</Switch></Field>
              </>
            )}
            {(s.tab === "article" || s.tab === "human") && (
              <VoiceFields v={s} set={set} voices={core.voices} tones={core.tones} />
            )}
            {s.tab === "article" && (
              <>
                <Field label={t("目标篇幅")}>
                  <select value={s.length} onChange={(e) => set({ length: e.target.value })}>
                    {lengthsFor(s.lang).map(([v, l]) => <option key={v} value={v}>{t(l)}</option>)}
                  </select>
                </Field>
                <Field label={t("输出语言")}>
                  <select value={s.lang} onChange={(e) => set({ lang: e.target.value, length: lengthsFor(e.target.value)[e.target.value === "en" ? 0 : 1][0] })}>
                    <option value="zh">{t("中文")}</option><option value="en">{t("英文")}</option>
                  </select>
                </Field>
              </>
            )}
          </Panel>
          {s.result && s.kind === "detect" && <Panel><DetectorMetrics result={s.result} compact /></Panel>}
        </div>
      </div>

      {s.result && s.kind === "detect" && (
        <DetectorFull
          result={s.result}
          onApply={(i) => { const r = applyHits(s.result, s.text, i); if (!r.applied) return toast("原文里找不到这句", "err"); set({ text: r.text, result: null, kind: "" }); toast("已应用", "ok"); }}
          onApplyAll={() => { const r = applyHits(s.result, s.text, -1); if (!r.applied) return toast("没有可自动应用的建议", "err"); set({ text: r.text, result: null, kind: "" }); toast(tf("已应用 {n} 条", "Applied {n}", { n: r.applied }), "ok"); }}
        />
      )}

      {s.result && s.kind !== "detect" && <ResultBlock r={s.result} onEdit={(v) => set({ result: { ...s.result, rewritten_text: v, result_text: v } })} />}
      {s.result?.meta && <RewriteMeta meta={s.result.meta} />}
    </div>
  );
}

function ResultBlock({ r, onEdit }) {
  const text = r.rewritten_text ?? r.result_text ?? "";
  const pairs = r.translation?.pairs || r.pairs || [];
  return (
    <Panel title={t("处理结果")} right={<span className="xs faint">{num(r.char_count_before || 0)} → {num(r.char_count_after || 0)} {t("字")}</span>}>
      {!!(r.fact_warnings || []).length && (
        <div style={{ marginBottom: 12 }}>
          <Notice kind="warn"><div><b>{t("事实校验提示")}</b><div style={{ marginTop: 4 }}>{r.fact_warnings.map((w, i) => <div key={i}>{w}</div>)}</div></div></Notice>
        </div>
      )}
      <textarea value={text} onChange={(e) => onEdit(e.target.value)} style={{ minHeight: 260 }} />

      {r.self_detect_before && (
        <div className="kv" style={{ marginTop: 10 }}>
          <span className="k">{t("AI 腔指纹分（处理前 → 后）")}</span>
          <span className="v">{r.self_detect_before.ai_pattern_score} → <b style={{ color: r.self_detect_after.ai_pattern_score <= r.self_detect_before.ai_pattern_score ? "var(--green)" : "var(--amber)" }}>{r.self_detect_after.ai_pattern_score}</b></span>
        </div>
      )}

      {!!(r.steps || []).length && (
        <>
          <div className="divider" />
          <div className="sm" style={{ fontWeight: 640, marginBottom: 6 }}>{t("处理步骤")}</div>
          {r.steps.map((x, i) => (
            <div className="evid" key={i}>
              <div className="sm" style={{ fontWeight: 620 }}>{i + 1}. {x.name} <span className="faint">{x.detail}</span></div>
              <div className="xs faint">{x.note} · {num(x.chars_before)} → {num(x.chars_after)}</div>
            </div>
          ))}
        </>
      )}

      {!!(r.changes || []).length && (
        <>
          <div className="divider" />
          <div className="sm" style={{ fontWeight: 640, marginBottom: 6 }}>代表性修改（{r.changes.length}）</div>
          {r.changes.map((c, i) => (
            <div className="evid" key={i}>
              <div className="sm strike">{c.before}</div>
              <div className="eq" style={{ marginTop: 2 }}>→ {c.after}</div>
              {c.rule && <div className="xs faint" style={{ marginTop: 2 }}>{c.rule}</div>}
            </div>
          ))}
        </>
      )}

      {!!pairs.length && (
        <details style={{ marginTop: 12 }}>
          <summary className="sm" style={{ cursor: "pointer", fontWeight: 640 }}>逐句对照（{pairs.length}）</summary>
          <div style={{ marginTop: 8 }}>
            {pairs.slice(0, 80).map((p, i) => (
              <div className="evid" key={i}>
                <div className="sm faint">{p.source}</div>
                {p.mid && <div className="sm" style={{ color: "var(--accent)" }}>↳ {p.mid}</div>}
                <div className="eq">→ {p.result}</div>
              </div>
            ))}
          </div>
        </details>
      )}

      {r.editor_notes && (
        <>
          <div className="divider" />
          <div className="sm" style={{ fontWeight: 640, marginBottom: 4 }}>{t("请人工复核")}</div>
          <div className="sm faint" style={{ whiteSpace: "pre-wrap", lineHeight: 1.7 }}>{r.editor_notes}</div>
        </>
      )}

      {!!(r.fact_anchors || []).length && (
        <details style={{ marginTop: 10 }}>
          <summary className="sm" style={{ cursor: "pointer" }}>事实锚点（{r.fact_anchors.length}）</summary>
          <ul className="sm faint" style={{ margin: "6px 0 0 16px", lineHeight: 1.7 }}>
            {r.fact_anchors.slice(0, 24).map((x, i) => <li key={i}>{x}</li>)}
          </ul>
        </details>
      )}

      {r.disclaimer && <div className="xs faint" style={{ marginTop: 10, lineHeight: 1.6 }}>{r.disclaimer}</div>}
    </Panel>
  );
}
