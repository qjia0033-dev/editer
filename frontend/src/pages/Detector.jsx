import React, { useState } from "react";
import { api } from "../api.js";
import { useApp } from "../App.jsx";
import { Btn, Empty, Field, Loading, Panel, Switch, chars, num, useToast } from "../components/ui.jsx";
import { DetectorFull, DetectorMetrics, applyHits } from "../components/detector.jsx";
import { t, tf } from "../i18n.js";

export default function Detector() {
  const { core, navigate, takeHandoff } = useApp();
  const toast = useToast();
  const [s, setS] = useState(() => ({ text: "", useModel: true, voiceId: "", busy: false, result: null }));
  const set = (p) => setS((x) => ({ ...x, ...p }));

  React.useEffect(() => { const h = takeHandoff(); if (h?.text) set({ text: h.text }); }, [takeHandoff]);

  async function run() {
    const text = s.text.trim();
    if (chars(text) < 20) return toast("文本太短，至少 20 字", "err");
    set({ busy: true });
    try {
      set({ busy: false, result: await api.selfDetect({ text, lang: "auto", voice_id: s.voiceId || null, use_model: s.useModel }) });
    } catch (e) { set({ busy: false }); toast(e.message, "err"); }
  }

  return (
    <div className="stack">
      <div style={{ display: "flex", alignItems: "flex-start", gap: 20 }}>
        <div style={{ flex: 1 }}>
          <p className="sm muted" style={{ margin: 0, lineHeight: 1.65, maxWidth: 820 }}>
            {t("我们自己的规则引擎：句长均匀度、万能开头、空洞总结、三段式排比、套话、未卜先知、车轱辘话、有没有具体事实、无依据升华，共九个维度。 不调用任何第三方检测服务，也不代表任何第三方检测器的结论。")}
          </p>
        </div>
        <Btn onClick={() => navigate("rewrite")}>{t("去 AI 改写")}</Btn>
      </div>

      <div className="split-wide">
        <Panel title={t("待检测文本")} right={<span className="xs faint">{num(chars(s.text))} {t("字")}</span>}>
          <textarea value={s.text} onChange={(e) => set({ text: e.target.value })} style={{ minHeight: 220 }} placeholder={t("粘贴要检测的文本。")} />
          <div className="actions">
            <Btn kind="primary" busy={s.busy} onClick={run}>{s.busy ? t("检测中…") : t("开始检测")}</Btn>
            {s.result && <Btn onClick={() => navigate("workbench", { body: s.text, srcText: s.text, detect: s.result, articleId: null, draftId: null, mode: "paste" })}>{t("送去工作台改写")}</Btn>}
          </div>
          {s.busy && s.useModel && <div style={{ marginTop: 14 }}><Loading text={t("规则层已经算完；正在等编辑模型写替换句。")} /></div>}
        </Panel>

        <div className="stack">
          <Panel title={t("选项")}>
            <Field hint={t("规则引擎在本地算分和证据；模型层只负责把命中句改成可直接替换的句子。关掉就完全离线，毫秒级返回。")}>
              <Switch checked={s.useModel} onChange={(v) => set({ useModel: v })}>{t("启用编辑模型建议层")}</Switch>
            </Field>
            <Field label={t("声音贴合度参照（选填）")}>
              <select value={s.voiceId} onChange={(e) => set({ voiceId: e.target.value })}>
                <option value="">{t("不比对品牌声音")}</option>
                {core.voices.map((l) => <option key={l.name} value={l.name}>{l.name}</option>)}
              </select>
            </Field>
          </Panel>
          {s.result && <Panel><DetectorMetrics result={s.result} compact /></Panel>}
        </div>
      </div>

      {s.result ? (
        <DetectorFull
          result={s.result}
          onApply={(i) => { const r = applyHits(s.result, s.text, i); if (!r.applied) return toast("原文里找不到这句", "err"); set({ text: r.text, result: null }); toast("已应用，可重新检测", "ok"); }}
          onApplyAll={() => { const r = applyHits(s.result, s.text, -1); if (!r.applied) return toast("没有可自动应用的建议（删除类需人工确认）", "err"); set({ text: r.text, result: null }); toast(tf("已应用 {n} 条", "Applied {n}", { n: r.applied }), "ok"); }}
        />
      ) : (
        <Panel><Empty title={t("还没有检测结果")} sub={t("粘贴文本后点「开始检测」。")} /></Panel>
      )}
    </div>
  );
}
