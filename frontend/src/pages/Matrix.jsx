import React, { useEffect, useMemo, useRef, useState } from "react";
import { api, runJob } from "../api.js";
import { useApp } from "../App.jsx";
import { Btn, Empty, Field, Loading, Notice, chars, useToast } from "../components/ui.jsx";
import { t, tf } from "../i18n.js";
import { PublishBar, usePublishChannels } from "../components/publish.jsx";

/** 文案矩阵：一份素材 → 多个平台的版本。
 *  每个平台按自己的规则写（字数、话题、禁止导流、极限词），写完再查一遍；
 *  事实和数字锁定。编辑可以直接改每一版，改完实时重查。 */

// 平台视觉：只用来区分卡片，规则以后端 /platforms 为准
const LOOK = {
  wechat: { mark: "公", color: "#07C160" }, xiaohongshu: { mark: "小", color: "#FF2442" },
  website: { mark: "官", color: "#0B4A7A" }, linkedin: { mark: "in", color: "#0A66C2" },
  facebook: { mark: "f", color: "#1877F2" }, instagram: { mark: "IG", color: "#D62976" },
  tiktok: { mark: "T", color: "#111111" }, youtube: { mark: "▶", color: "#FF0000" },
  youtube_shorts: { mark: "S", color: "#FF0000" }, x: { mark: "X", color: "#111111" },
  threads: { mark: "@", color: "#111111" }, douyin: { mark: "抖", color: "#111111" },
  weibo: { mark: "微", color: "#E6162D" }, weibo_article: { mark: "文", color: "#E6162D" },
  wechat_channels: { mark: "视", color: "#FA9D3B" }, bilibili: { mark: "B", color: "#00A1D6" },
  shopee_my: { mark: "S", color: "#EE4D2D" }, lazada_my: { mark: "L", color: "#0F146D" },
  tiktok_shop_my: { mark: "店", color: "#111111" }, amazon: { mark: "a", color: "#FF9900" },
  shopify: { mark: "S", color: "#5E8E3E" }, taobao_tmall: { mark: "淘", color: "#FF5000" },
  jd: { mark: "京", color: "#E1251B" }, pdd: { mark: "拼", color: "#E02E24" }, douyin_shop: { mark: "抖", color: "#FE2C55" },
};

// 平台按用途分组，组内顺序跟后端一致
const GROUPS = [
  ["social", "社交"], ["video", "短视频 / 视频"], ["ecommerce", "电商"], ["article", "文章"],
];
const MAX_PLATFORMS = 12;

const ISSUE_LABEL = {
  contact: "导流信息", link: "外部链接", absolute: "绝对化用语", length: "字数", hashtags: "话题数量",
  promo: "促销说法", medical: "医疗功效", my_legal: "马来西亚法规", emoji: "表情符号", language: "语言", chars: "字符",
};

async function copy(text, toast, what) {
  try { await navigator.clipboard.writeText(text); toast(tf("已复制{w}", "Copied {w}", { w: what }), "ok"); }
  catch { toast("复制失败，请手动选择文本", "err"); }
}

export default function Matrix() {
  const { core, trackJob, reload, navigate } = useApp();
  const toast = useToast();
  const [specs, setSpecs] = useState(null);
  const [form, setForm] = useState({ title: "", text: "", platforms: ["wechat", "xiaohongshu"], voiceId: "", toneId: "", requirements: "" });
  const [busy, setBusy] = useState(false);
  const [versions, setVersions] = useState(null);
  const [saving, setSaving] = useState("");
  const [channels] = usePublishChannels();
  const set = (p) => setForm((f) => ({ ...f, ...p }));

  useEffect(() => {
    api.platforms().then((r) => setSpecs(r.platforms || r)).catch((e) => { toast(e.message, "err"); setSpecs([]); });
  }, [toast]);

  function toggle(key) {
    setForm((f) => {
      if (f.platforms.includes(key)) return { ...f, platforms: f.platforms.filter((k) => k !== key) };
      if (f.platforms.length >= MAX_PLATFORMS) { toast(tf("一次最多选 {n} 个平台", "Up to {n} platforms", { n: MAX_PLATFORMS }), "err"); return f; }
      return { ...f, platforms: [...f.platforms, key] };
    });
  }

  async function generate() {
    if (chars(form.text) < 40) return toast("素材太短，至少 40 字", "err");
    if (!form.platforms.length) return toast("至少选一个平台", "err");
    setBusy(true); setVersions(null);
    try {
      const r = await runJob("/jobs/matrix", {
        text: form.text.trim(), title: form.title.trim(), platforms: form.platforms,
        voice_id: form.voiceId || null, tone_id: form.toneId || null, requirements: form.requirements.trim(),
      }, trackJob);
      setVersions(r.versions || []);
      const bad = (r.versions || []).filter((v) => v.error).length;
      toast(bad ? tf("完成，{n} 个平台失败", "Done, {n} failed", { n: bad }) : t("全部平台已生成"), bad ? "err" : "ok");
    } catch (e) { toast(e.message, "err"); }
    setBusy(false);
  }

  function update(i, patch) {
    setVersions((vs) => vs.map((v, k) => (k === i ? { ...v, ...patch } : v)));
  }

  async function save(submit) {
    const ok = (versions || []).filter((v) => !v.error);
    if (!ok.length) return;
    setSaving(submit ? "submit" : "save");
    try {
      const r = await api.saveMatrix({
        source_text: form.text.trim(), source_title: form.title.trim(), submit,
        versions: ok.map((v) => ({ platform: v.platform, title: v.title, body: v.body, hashtags: v.hashtags || [], digest: v.digest || "",
          bullets: v.bullets || [], seo_title: v.seo_title || "", seo_description: v.seo_description || "" })),
      });
      await reload();
      toast(tf(submit ? "已送审 {n} 篇" : "已存为草稿 {n} 篇", submit ? "Submitted {n}" : "Saved {n} drafts", { n: (r.drafts || []).length }), "ok");
      if (submit) navigate("review", { tab: "pending" });
    } catch (e) { toast(e.message, "err"); }
    setSaving("");
  }

  const specMap = useMemo(() => Object.fromEntries((specs || []).map((s) => [s.key, s])), [specs]);
  const chanMap = useMemo(() => Object.fromEntries((channels || []).map((c) => [c.key, c])), [channels]);

  return (
    <div className="mx">
      <section className="mx-input panel">
        <div className="pb">
          <Field label={t("标题（选填）")}>
            <input type="text" value={form.title} onChange={(e) => set({ title: e.target.value })} placeholder={t("素材的标题")} />
          </Field>
          <Field label={t("素材")} hint={tf("{n} 字 · 产品资料、新闻稿、会议纪要都可以。只用这里的事实，数字会逐个核对。", "{n} chars", { n: chars(form.text) })}>
            <textarea value={form.text} onChange={(e) => set({ text: e.target.value })} style={{ minHeight: 220 }}
              placeholder={t("把要改写的素材粘贴到这里")} />
          </Field>

          <div className="field">
            <label>{t("发到哪些平台")}</label>
            {!specs ? <Loading /> : (
              <div className="mx-groups">
                {GROUPS.map(([cat, label]) => {
                  const list = specs.filter((s) => (s.category || "social") === cat);
                  if (!list.length) return null;
                  return (
                    <div key={cat} className="mx-group">
                      <div className="mx-group-h">{t(label)}</div>
                      <div className="mx-chips">
                        {list.map((s) => {
                          const on = form.platforms.includes(s.key);
                          const look = LOOK[s.key] || { mark: s.name.slice(0, 1), color: "#0B4A7A" };
                          return (
                            <button type="button" key={s.key} className={on ? "mx-chip on" : "mx-chip"} onClick={() => toggle(s.key)} aria-pressed={on}
                              title={limitLine(s)}>
                              <span className="mx-mark sm" style={{ background: look.color }}>{look.mark}</span>
                              {shortName(s)}
                              {s.limits_confidence === "low" && <span className="mx-unsure" title={t("这个平台的部分字数规则没找到官方出处")}>{t("待核实")}</span>}
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  );
                })}
                <div className="xs faint">{tf("已选 {n} / 最多 {m} 个 · 把鼠标放在平台上能看到字数规则", "{n} / {m} selected", { n: form.platforms.length, m: MAX_PLATFORMS })}</div>
              </div>
            )}
          </div>

          <div className="row-2">
            <Field label={t("品牌声音")}>
              <select value={form.voiceId} onChange={(e) => set({ voiceId: e.target.value })}>
                <option value="">{t("不套用品牌声音")}</option>
                {core.voices.map((l) => <option key={l.name} value={l.name}>{l.name}</option>)}
              </select>
            </Field>
            <Field label={t("语气")}>
              <select value={form.toneId} onChange={(e) => set({ toneId: e.target.value })}>
                <option value="">{t("按平台默认")}</option>
                {core.tones.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </Field>
          </div>
          <Field label={t("额外要求（选填）")}>
            <input type="text" maxLength={500} value={form.requirements} onChange={(e) => set({ requirements: e.target.value })}
              placeholder={t("例如：突出售后服务；不要提价格")} />
          </Field>
          <Btn kind="primary" block busy={busy} onClick={generate}>
            {busy ? t("生成中…") : tf("生成 {n} 个版本", "Generate {n} versions", { n: form.platforms.length })}
          </Btn>
          {busy && <div style={{ marginTop: 12 }}><Loading text={t("每个平台同时写，进度见顶部任务条。")} /></div>}
        </div>
      </section>

      <section className="mx-out">
        {!versions && !busy && (
          <div className="panel"><Empty title={t("一份素材，多个平台的版本")} sub={t("左边放素材、选平台。每个平台都按自己的字数和规则来写，写完再自动检查一遍。")} /></div>
        )}
        {versions && (
          <>
            <div className="mx-bar">
              <span className="sm muted">{tf("{n} 个版本 · 可以直接在卡片里改，改完自动重查", "{n} versions", { n: versions.length })}</span>
              <span className="spacer" />
              <Btn sm busy={saving === "save"} onClick={() => save(false)}>{t("全部存为草稿")}</Btn>
              <Btn sm kind="primary" busy={saving === "submit"} onClick={() => save(true)}>{t("全部送审")}</Btn>
            </div>
            <div className="mx-grid">
              {versions.map((v, i) => <VersionCard key={v.platform} v={v} spec={specMap[v.platform]} channel={chanMap[v.platform]}
                onSettings={() => navigate("settings")} onChange={(p) => update(i, p)} />)}
            </div>
          </>
        )}
      </section>
    </div>
  );
}

// 按钮上用的短名（卡片标题仍用后端给的全名）
const SHORT = {
  wechat: "公众号", xiaohongshu: "小红书", website: "官网博客", linkedin: "LinkedIn", facebook: "Facebook",
  instagram: "Instagram", tiktok: "TikTok", youtube: "YouTube", youtube_shorts: "YouTube Shorts", x: "X",
  threads: "Threads", douyin: "抖音", weibo: "微博", weibo_article: "微博长文", wechat_channels: "视频号",
  bilibili: "B站", shopee_my: "Shopee MY", lazada_my: "Lazada MY", tiktok_shop_my: "TikTok Shop MY",
  amazon: "Amazon", shopify: "Shopify", taobao_tmall: "淘宝/天猫", jd: "京东", pdd: "拼多多", douyin_shop: "抖店",
};
function shortName(s) {
  return SHORT[s.key] || s.name;
}

function limitLine(s) {
  const bits = [];
  if (s.title_max) bits.push(tf("标题 {n}", "title {n}", { n: s.title_max }));
  if (s.body_max) bits.push(tf("正文 {n}", "body {n}", { n: s.body_max }));
  if (s.hashtags) bits.push(tf("话题 {a}–{b}", "tags {a}–{b}", { a: s.hashtags.min, b: s.hashtags.max }));
  return bits.join(" · ");
}

function VersionCard({ v, spec, channel, onSettings, onChange }) {
  const toast = useToast();
  const look = LOOK[v.platform] || { mark: (v.name || "?").slice(0, 1), color: "#0B4A7A" };
  const [check, setCheck] = useState(v.check);
  const timer = useRef(null);
  const tagsText = (v.hashtags || []).map((h) => (h.startsWith("#") ? h : "#" + h)).join(" ");

  // 改了就重查（不调模型，毫秒级）
  function edit(patch) {
    onChange(patch);
    clearTimeout(timer.current);
    const next = { title: v.title, body: v.body, hashtags: v.hashtags, ...patch };
    timer.current = setTimeout(() => {
      api.checkPlatform({ platform: v.platform, title: next.title || "", body: next.body || "", hashtags: next.hashtags || [],
        bullets: next.bullets || v.bullets || [], digest: v.digest || null, seo_title: v.seo_title || "", seo_description: v.seo_description || "" })
        .then(setCheck).catch(() => {});
    }, 350);
  }

  if (v.error) {
    return (
      <article className="mx-card">
        <CardHead v={v} look={look} />
        <Notice kind="err">{v.error}</Notice>
      </article>
    );
  }

  const issues = check?.issues || [];
  const nc = v.numbers || {};
  const bulletsText = (v.bullets || []).map((b) => "• " + b).join("\n");
  const allText = [v.title, bulletsText, v.body, tagsText].filter(Boolean).join("\n\n");
  return (
    <article className="mx-card">
      <CardHead v={v} look={look} ok={check?.ok} />

      <div className="mx-limits">
        {(check?.limits || []).map((l) => (
          <div key={l.field} className={l.ok ? "mx-lim" : "mx-lim bad"}>
            <span>{fieldName(l.field)}</span>
            <b>{l.value}{l.max ? ` / ${l.max}` : ""}</b>
            {l.max ? <i style={{ width: `${Math.min(100, (l.value / l.max) * 100)}%` }} /> : null}
          </div>
        ))}
      </div>

      {spec?.title_max !== 0 && v.platform !== "linkedin" && (
        <input className="mx-title" type="text" value={v.title || ""} onChange={(e) => edit({ title: e.target.value })} aria-label={t("标题")} />
      )}
      <textarea className="mx-body" value={v.body || ""} onChange={(e) => edit({ body: e.target.value })} aria-label={t("正文")} />
      {!!(v.bullets || []).length && (
        <div className="mx-bullets">
          <span>{t("卖点")}</span>
          <ul>{v.bullets.map((b, k) => <li key={k}>{b}</li>)}</ul>
        </div>
      )}
      {!!(v.hashtags || []).length && <div className="mx-tags">{tagsText}</div>}
      {v.digest && <div className="mx-digest"><span>{t("摘要")}</span>{v.digest}</div>}
      {(v.seo_title || v.seo_description) && (
        <div className="mx-digest"><span>SEO</span>{v.seo_title}{v.seo_description ? ` — ${v.seo_description}` : ""}</div>
      )}
      {spec?.limits_confidence === "low" && <div className="xs faint">{t("这个平台的部分字数规则没找到官方出处，发之前请再看一眼平台后台的提示。")}</div>}

      {!!issues.length && (
        <div className="mx-issues">
          {issues.map((x, k) => <div key={k}><b>{t(ISSUE_LABEL[x.type] || x.type)}</b>{x.text ? `「${x.text}」` : ""} {x.message}</div>)}
        </div>
      )}
      {!!(v.fixes || []).length && (
        <details className="mx-fixes">
          <summary>{tf("已自动避开 {n} 处", "Auto-fixed {n}", { n: v.fixes.length })}</summary>
          {v.fixes.map((f, k) => (
            <div key={k}><span className="strike">{f.before}</span> → {f.after ? <b>{f.after}</b> : <span className="faint">{t("删掉")}</span>}</div>
          ))}
        </details>
      )}

      <div className="mx-facts">
        {(nc.new || []).length
          ? <span className="pill red">{tf("多出 {n} 个原文没有的数字", "{n} new numbers", { n: nc.new.length })}</span>
          : <span className="pill green">{t("没有新增数字")}</span>}
        {v.naturalness && <span className={v.naturalness.risk === "high" ? "pill amber" : "pill green"}>{v.naturalness.risk === "high" ? t("还有点模板味") : t("读起来自然")}</span>}
      </div>

      <div className="mx-acts">
        {v.title && <Btn sm onClick={() => copy(v.title, toast, t("标题"))}>{t("复制标题")}</Btn>}
        <Btn sm onClick={() => copy(v.body, toast, t("正文"))}>{t("复制正文")}</Btn>
        {bulletsText && <Btn sm onClick={() => copy(bulletsText, toast, t("卖点"))}>{t("复制卖点")}</Btn>}
        {tagsText && <Btn sm onClick={() => copy(tagsText, toast, t("话题"))}>{t("复制话题")}</Btn>}
        <span className="spacer" />
        <Btn sm kind="primary" onClick={() => copy(allText, toast, t("全部"))}>{t("复制全部")}</Btn>
      </div>
      {channel && <PublishBar v={v} channel={channel} onSettings={onSettings} />}
    </article>
  );
}

function CardHead({ v, look, ok }) {
  return (
    <header className="mx-head">
      <span className="mx-mark" style={{ background: look.color }}>{look.mark}</span>
      <b>{v.name || v.platform}</b>
      <span className="spacer" />
      {v.error ? <span className="pill red">{t("失败")}</span>
        : ok === false ? <span className="pill amber">{t("有问题")}</span>
          : <span className="pill green">{t("合规")}</span>}
    </header>
  );
}

function fieldName(f) {
  return { title: t("标题"), body: t("正文"), digest: t("摘要"), hashtags: t("话题"), bullets: t("卖点"), bullet: t("单条卖点"), bullets_each: t("每条卖点"), search_terms: t("搜索词"), tags: t("标签"), mentions: t("提及"), links: t("链接"), body_cjk: t("正文"), body_feed_preview: t("信息流预览"), body_in_app: t("正文"), description_api: t("描述"), photo_title: t("图片标题"),
    seo_title: t("SEO 标题"), seo_description: t("SEO 描述"), short_title: t("短标题") }[f] || f;
}
