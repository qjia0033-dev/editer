import React from "react";
import { Btn, Empty, Icon, Panel, Pill, clip } from "./ui.jsx";
import { getLang, t, tf } from "../i18n.js";

const RISK = { low: ["green", "低"], medium: ["amber", "中"], high: ["red", "高"] };
const CONF = { high: "高", medium: "中", low: "低" };

/** 规则名是界面文案，跟界面语言走；后端两种都给了。
 （命中句的 why / suggestion 跟**文本**语言走，因为它们引用的是原句。）*/
function ruleLabel(x) {
  return getLang() === "en" ? (x.rule_label_en || x.label_en || x.rule_label || x.label) : (x.rule_label || x.label);
}

/** 删除类建议不自动执行——删句子是编辑的判断，不是脚本的。

 判据只看建议本身怎么写：规则层没跑模型时不会带 suggestion_source，
 拿它当条件会漏判（真出过这个 bug）。*/
export function isDeleteSuggestion(hit) {
  if (!hit) return false;
  if (hit.suggestion_source === "model") return false;
  return /^\s*(删掉|删除|直接删|这句没有新信息|把原文里的|Delete|DELETE)/.test(hit.suggestion || "");
}

/** 把命中句的建议应用回原文。返回新文本与实际应用条数。 */
export function applyHits(result, text, index) {
  const hits = result?.hits || [];
  const list = index < 0 ? hits : [hits[index]].filter(Boolean);
  let out = text;
  let applied = 0;
  for (const h of list) {
    if (!h?.quote || !h.suggestion || isDeleteSuggestion(h)) continue;
    if (out.includes(h.quote)) { out = out.replace(h.quote, h.suggestion); applied++; }
  }
  return { text: out, applied };
}

export function DetectorMetrics({ result, compact }) {
  const o = result.overall || {};
  const [riskKind, riskLabel] = RISK[o.risk_level] || ["", o.risk_level || "—"];
  const riskText = RISK[o.risk_level] ? t(riskLabel) : riskLabel;
  const natKind = o.naturalness_pct >= 68 ? "var(--green)" : o.naturalness_pct >= 40 ? "var(--amber)" : "var(--red)";
  const aiKind = o.ai_pattern_score >= 60 ? "var(--red)" : o.ai_pattern_score >= 32 ? "var(--amber)" : "var(--green)";
  return (
    <div className={compact ? "metrics compact" : "metrics"}>
      <div className="metric">
        <div className="ml">{t("AI 腔指纹分")}</div>
        <div className="mv" style={{ color: aiKind }}>{o.ai_pattern_score}%</div>
        <div className="meter"><i style={{ width: `${o.ai_pattern_score}%`, background: aiKind }} /></div>
        {!compact && <div className="ms">{t("越低越像真人写的")}</div>}
      </div>
      <div className="metric">
        <div className="ml">{t("自然度")}</div>
        <div className="mv">{o.naturalness_pct}%</div>
        <div className="meter"><i style={{ width: `${o.naturalness_pct}%`, background: natKind }} /></div>
        {!compact && <div className="ms">{t("规则层综合")}</div>}
      </div>
      <div className="metric">
        <div className="ml">{t("风险等级")}</div>
        <div style={{ margin: compact ? "6px 0 4px" : "10px 0 9px" }}><Pill kind={riskKind}>{riskText}</Pill></div>
        <div className="ms">{clip(o.verdict || "", compact ? 46 : 90)}</div>
      </div>
      <div className="metric">
        <div className="ml">{t("可信度")}</div>
        <div style={{ fontSize: compact ? 15 : 23, fontWeight: 700, margin: compact ? "5px 0 4px" : "8px 0 7px" }}>
          {CONF[o.confidence] ? t(CONF[o.confidence]) : (o.confidence || "—")}
        </div>
        <div className="ms">{clip(o.confidence_reason || "", compact ? 40 : 80)}</div>
      </div>
    </div>
  );
}

export function DetectorDimensions({ result }) {
  const dims = result.dimensions || [];
  if (!dims.length) return null;
  const hitCount = dims.filter((d) => d.hits).length;
  return (
    <Panel title={t("九项检测维度")} sub={tf("{a}/{b} 命中", "{a}/{b} hit", { a: hitCount, b: dims.length })}>
      {dims.map((d) => (
        <div className="dimrow" key={d.rule}>
          <span>{ruleLabel(d)}</span>
          <Pill kind={d.hits >= 3 ? "red" : d.hits ? "amber" : "green"}>{d.hits}</Pill>
        </div>
      ))}
    </Panel>
  );
}

export function DetectorHits({ result, onApply, onApplyAll }) {
  const hits = result.hits || [];
  if (!hits.length) {
    return (
      <Panel title={t("命中的句子")}>
        <Empty title={t("没有命中任何 AI 腔特征")} sub={t("规则层跑完九个维度都没有命中。")} />
      </Panel>
    );
  }
  const appliable = hits.some((h) => h.quote && h.suggestion && !isDeleteSuggestion(h));
  return (
    <Panel
      title={t("命中的句子")}
      sub={String(hits.length)}
      right={onApplyAll && appliable ? <Btn sm onClick={onApplyAll}>{t("应用全部建议")}</Btn> : null}
    >
      {hits.map((h, i) => {
        const del = isDeleteSuggestion(h);
        return (
          <div className="hit" key={i}>
            <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
              <Pill kind={h.severity === "high" ? "red" : "amber"}>{ruleLabel(h)}</Pill>
              {h.suggestion_source === "model" && <Pill>{t("模型建议")}</Pill>}
            </div>
            {h.quote && <div className="hq">“{h.quote}”</div>}
            <div className="hw"><b>{t("为什么像 AI：")}</b>{h.why_model || h.why}</div>
            {h.suggestion && (
              <div className={del ? "fix warn" : "fix"}>
                <span style={{ flex: "none", marginTop: 1 }}>{del ? <Icon.trash /> : <Icon.arrow />}</span>
                <div style={{ flex: 1 }}>
                  <div className="ft">{del ? t("建议删掉") : t("可直接替换")}</div>
                  <div className="fb">{h.suggestion}</div>
                  {h.suggestion_alt && <div className="fb faint" style={{ marginTop: 4 }}>备选：{h.suggestion_alt}</div>}
                  {del
                    ? <div className="fb faint" style={{ marginTop: 4 }}>{t("删除类建议不自动执行，需人工确认。")}</div>
                    : onApply && h.quote && <a style={{ fontSize: 12, fontWeight: 600, display: "inline-block", marginTop: 6 }} onClick={() => onApply(i)}>{t("应用这条")}</a>}
                </div>
              </div>
            )}
          </div>
        );
      })}
    </Panel>
  );
}

export function DetectorSignals({ result }) {
  const s = result.signals || {};
  const m = result.model_layer || {};
  const layer = m.status === "ok" ? tf("已启用（{m}）", "on ({m})", { m: result.model || "" })
    : m.status === "skipped" ? t("本次未启用")
    : tf("不可用 — {r}", "unavailable — {r}", { r: m.reason || "" });
  const cells = [
    [t("句子数"), s.sentence_count],
    [t("平均句长"), s.avg_sentence_length],
    [t("句长突发性"), s.burstiness],
    [t("事实句占比"), `${Math.round((s.fact_sentence_ratio || 0) * 100)}%`],
    [t("连接词密度"), s.connector_density],
    [t("词汇多样性"), s.ttr],
  ];
  return (
    <Panel title={t("文本信号")} sub={t("本地计算，可复核")}>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(120px,1fr))", gap: 18 }}>
        {cells.map(([k, v]) => (
          <div key={k}>
            <div className="xs faint">{k}</div>
            <div style={{ fontSize: 19, fontWeight: 700, marginTop: 3 }}>{v}</div>
          </div>
        ))}
      </div>
      <div className="divider" />
      <div className="xs faint" style={{ lineHeight: 1.7 }}>
        {result.disclaimer}
        <br />引擎：{result.engine} · 模型建议层：{layer}
      </div>
    </Panel>
  );
}

export function DetectorFull({ result, onApply, onApplyAll }) {
  return (
    <div className="stack">
      <div className="split"><DetectorDimensions result={result} /><DetectorHits result={result} onApply={onApply} onApplyAll={onApplyAll} /></div>
      <DetectorSignals result={result} />
    </div>
  );
}
