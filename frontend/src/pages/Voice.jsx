import React, { useEffect, useState } from "react";
import { api } from "../api.js";
import { useApp } from "../App.jsx";
import { Btn, Empty, Field, Loading, Panel, Pill, clip, num, useToast } from "../components/ui.jsx";
import { getLang, t, tf, useLang } from "../i18n.js";

const READY = { strong: "green", ok: "amber", weak: "amber", none: "red" };

export default function Voice() {
  const { core } = useApp();
  const toast = useToast();
  const [voices, setVoices] = useState(null);
  const [selected, setSelected] = useState(null);
  const [detail, setDetail] = useState(null);
  const [form, setForm] = useState({ url: "", name: "", max: 25 });
  const [busy, setBusy] = useState(false);

  const lang = useLang();   // 品牌声音文案由后端按语言返回
  const load = React.useCallback(async () => {
    try { const r = await api.brandVoices(getLang()); setVoices(r.voices || []); }
    catch (e) { toast(e.message, "err"); setVoices([]); }
  }, [toast, lang]);
  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    if (!voices?.length) return;
    if (!selected || !voices.some((v) => v.id === selected)) setSelected(voices[0].id);
  }, [voices, selected]);

  useEffect(() => {
    if (!selected) { setDetail(null); return; }
    let alive = true;
    api.styleLibrary(selected).then((d) => alive && setDetail(d)).catch(() => alive && setDetail(null));
    return () => { alive = false; };
  }, [selected]);

  async function ingest() {
    if (!form.url.trim()) return toast("请填写 RSS / 文章地址", "err");
    setBusy(true);
    try {
      const r = await api.ingestStyle({ url: form.url.trim(), name: form.name.trim() || null, max_results: Number(form.max) || 25 });
      toast(tf("已导入 {n} 篇样本", "Imported {n} samples", { n: r.ingested ?? r.count ?? 0 }), "ok");
      setForm({ url: "", name: "", max: 25 });
      await load();
    } catch (e) { toast(e.message, "err"); }
    setBusy(false);
  }

  const v = voices?.find((x) => x.id === selected) || null;

  return (
    <div className="stack">
      <div>
        <p className="sm muted" style={{ margin: 0, lineHeight: 1.65, maxWidth: 800 }}>
          {t("导入你满意的代表作，系统会确定性地蒸馏出可读的写作身份：句长节奏、标点习惯、高频词、开头方式、语气。 改写时只学语气与节奏，绝不借用样本里的事实。")}
        </p>
      </div>

      <div className="split">
        <div className="stack">
          <Panel title={t("声音列表")} sub={voices ? String(voices.length) : ""} flush>
            {voices === null && <div style={{ padding: 16 }}><Loading /></div>}
            {voices?.length === 0 && <Empty title={t("还没有品牌声音")} sub={t("用右侧的导入功能加入你的代表作。")} />}
            {voices?.map((x) => (
              <div key={x.id} className={`arow ${selected === x.id ? "sel" : ""}`} onClick={() => setSelected(x.id)}>
                <div className="at">{x.name}</div>
                <div className="am">
                  <span>{x.sample_count} 篇样本</span>
                  <Pill kind={READY[x.readiness?.level] || ""}>{x.readiness?.label_zh || x.readiness?.label}</Pill>
                  <span>{x.version}</span>
                </div>
              </div>
            ))}
          </Panel>

          <Panel title={t("导入代表作")}>
            <Field label={t("RSS 地址或网站")} hint={t("会抓取该来源的文章作为风格样本，只学写法不学事实。")}>
              <input type="url" value={form.url} onChange={(e) => setForm({ ...form, url: e.target.value })} placeholder="https://example.com/feed" />
            </Field>
            <Field label={t("声音名称（选填）")}>
              <input type="text" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder={t("留空自动识别")} />
            </Field>
            <Field label={t("最多导入篇数")}>
              <input type="number" min="1" max="100" value={form.max} onChange={(e) => setForm({ ...form, max: e.target.value })} />
            </Field>
            <Btn block kind="primary" busy={busy} onClick={ingest}>{busy ? t("导入中…") : t("导入样本")}</Btn>
          </Panel>
        </div>

        <div className="stack">
          {!v ? <Panel><Empty title={t("选择一套品牌声音")} sub={t("左侧列表点开查看写作身份与样本。")} /></Panel> : (
            <>
              <Panel title={v.name} sub={v.version} right={<Pill kind={READY[v.readiness?.level] || ""}>{v.readiness?.label_zh}</Pill>}>
                <div className="kv"><span className="k">{t("用途")}</span><span className="v">{v.purpose}</span></div>
                <div className="kv"><span className="k">{t("样本数")}</span><span className="v">{v.sample_count}</span></div>
                <div className="kv"><span className="k">{t("默认读者")}</span><span className="v">{v.default_audience || t("未设定")}</span></div>
                <div className="kv"><span className="k">{t("默认语气")}</span><span className="v">{v.default_tone?.name || v.default_tone_id || "—"}</span></div>
                {v.readiness?.hint && <div className="sm faint" style={{ marginTop: 8 }}>{v.readiness.hint}</div>}
                {v.default_tone?.guidance && (
                  <>
                    <div className="divider" />
                    <div className="sm" style={{ fontWeight: 640, marginBottom: 5 }}>{t("语气说明")}</div>
                    <div className="sm faint" style={{ lineHeight: 1.75 }}>{v.default_tone.guidance}</div>
                  </>
                )}
              </Panel>

              {detail?.profile && (
                <Panel title={t("声音画像")} sub={t("从样本确定性蒸馏")}>
                  <div className="sm faint" style={{ lineHeight: 1.75, marginBottom: 10 }}>{detail.profile_summary}</div>
                  <div className="kv"><span className="k">{t("平均句长")}</span><span className="v">{detail.profile.avg_sentence_length}</span></div>
                  <div className="kv"><span className="k">{t("平均段长")}</span><span className="v">{detail.profile.avg_paragraph_length}</span></div>
                  <div className="kv"><span className="k">{t("语言")}</span><span className="v">{detail.profile.language_hint}</span></div>
                  <div className="kv"><span className="k">{t("语气")}</span><span className="v">{detail.profile.tone_summary}</span></div>
                  {!!(detail.profile.common_terms || []).length && (
                    <div style={{ marginTop: 8 }}>
                      <div className="sm" style={{ fontWeight: 640, marginBottom: 5 }}>{t("高频词")}</div>
                      <div>{detail.profile.common_terms.slice(0, 20).map((w, i) => <span className="tag" key={i}>{typeof w === "string" ? w : w.term || w[0]}</span>)}</div>
                    </div>
                  )}
                  {!!(detail.profile.opening_patterns || []).length && (
                    <div style={{ marginTop: 8 }}>
                      <div className="sm" style={{ fontWeight: 640, marginBottom: 5 }}>{t("常见开头")}</div>
                      <ul className="sm faint" style={{ margin: "0 0 0 16px", lineHeight: 1.7 }}>
                        {detail.profile.opening_patterns.slice(0, 5).map((x, i) => <li key={i}>{typeof x === "string" ? x : JSON.stringify(x)}</li>)}
                      </ul>
                    </div>
                  )}
                </Panel>
              )}

              {(!!(v.do_rules || []).length || !!(v.dont_rules || []).length) && (
                <Panel title={t("写作规则")}>
                  <div className="two">
                    <div>
                      <div className="sm" style={{ fontWeight: 640, color: "var(--green)", marginBottom: 6 }}>Do</div>
                      <ul className="sm" style={{ margin: "0 0 0 16px", lineHeight: 1.8, color: "var(--text-2)" }}>
                        {(v.do_rules || []).map((r, i) => <li key={i}>{r}</li>)}
                      </ul>
                    </div>
                    <div>
                      <div className="sm" style={{ fontWeight: 640, color: "var(--red)", marginBottom: 6 }}>Don't</div>
                      <ul className="sm" style={{ margin: "0 0 0 16px", lineHeight: 1.8, color: "var(--text-2)" }}>
                        {(v.dont_rules || []).map((r, i) => <li key={i}>{r}</li>)}
                      </ul>
                    </div>
                  </div>
                  {!!(v.vocabulary_prefer || []).length && (
                    <>
                      <div className="divider" />
                      <div className="sm" style={{ fontWeight: 640, marginBottom: 6 }}>{t("高频词")}</div>
                      <div>{v.vocabulary_prefer.map((w, i) => <span className="tag" key={i}>{w}</span>)}</div>
                    </>
                  )}
                </Panel>
              )}

              <Panel title={t("样本")} sub={detail ? String((detail.items || []).length) : ""} flush>
                {!detail ? <div style={{ padding: 16 }}><Loading /></div> : (
                  <div className="rowlist">
                    {(detail.items || []).map((d) => (
                      <div className="arow" key={d.id} style={{ cursor: "default" }}>
                        <div className="at">{clip(d.title || t("(无标题)"), 88)}</div>
                        <div className="am"><span>{num(d.chunks || 0)} 块</span>{d.url && <a href={d.url} target="_blank" rel="noopener noreferrer">{t("原文 ↗")}</a>}</div>
                        <div className="ax">{clip(d.summary || "", 160)}</div>
                      </div>
                    ))}
                  </div>
                )}
              </Panel>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
