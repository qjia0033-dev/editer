import React, { useEffect, useState } from "react";
import { api } from "../api.js";
import { useApp } from "../App.jsx";
import { Btn, Empty, Field, Loading, Panel, Pill, Switch, num, relTime, useToast } from "../components/ui.jsx";
import { t, tf } from "../i18n.js";
import { PublishAccounts } from "../components/publish.jsx";

export default function Settings() {
  const { core, reload } = useApp();
  const toast = useToast();
  const [rw, setRw] = useState(null);
  const [train, setTrain] = useState(null);
  const [sc, setSc] = useState(null);
  const [form, setForm] = useState(null);
  const [keyInput, setKeyInput] = useState("");
  const [searchForm, setSearchForm] = useState({ provider: "", tavily: "", brave: "" });
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState(null);

  useEffect(() => {
    (async () => {
      try {
        const [r, s, tr] = await Promise.all([
          api.rewriteSettings(), api.searchSettings().catch(() => null),
          api.trainingStats().catch(() => null)]);
        setRw(r); setSc(s); setTrain(tr);
        setForm({ enabled: r.enabled, base_url: r.base_url || "", model: r.model || "", temperature: r.temperature, timeout_seconds: r.timeout_seconds, max_tokens: r.max_tokens });
        if (s) setSearchForm({ provider: s.provider || "", tavily: "", brave: "" });
      } catch (e) { setErr(e.message); }
    })();
  }, []);

  async function saveModel(e) {
    e.preventDefault();
    setBusy("model");
    try {
      const body = { ...form, temperature: Number(form.temperature), timeout_seconds: Number(form.timeout_seconds), max_tokens: Number(form.max_tokens) };
      if (keyInput.trim()) body.api_key = keyInput.trim();
      const r = await api.saveRewriteSettings(body);
      setRw(r); setKeyInput("");
      toast("设置已保存，运行时已生效" + (r.api_key_changed ? t("（密钥已更新）") : ""), "ok");
      await reload();
    } catch (e) { toast(e.message, "err"); }
    setBusy("");
  }

  async function saveSearch(e) {
    e.preventDefault();
    setBusy("search");
    try {
      const body = { provider: searchForm.provider };
      if (searchForm.tavily.trim()) body.tavily_api_key = searchForm.tavily.trim();
      if (searchForm.brave.trim()) body.brave_api_key = searchForm.brave.trim();
      const r = await api.saveSearchSettings(body);
      setSc(r); setSearchForm({ provider: r.provider || "", tavily: "", brave: "" });
      toast("外部搜索设置已保存并生效", "ok");
    } catch (e) { toast(e.message, "err"); }
    setBusy("");
  }

  if (err) return <Panel><Empty title={t("无法读取设置")} sub={err} /></Panel>;
  if (!rw || !form) return <Panel><Loading /></Panel>;

  const usage = core.status?.usage || {};
  const src = core.status?.sources || {};
  const ds = core.drafts || {};

  return (
    <div className="settings-cols">
      <div className="stack">
        <form className="panel" onSubmit={saveModel} autoComplete="off">
          <div className="ph">
            <h3>{t("写作模型")}</h3><div className="spacer" />
            <Pill kind={rw.enabled ? "green" : "red"}>{rw.enabled ? t("已启用") : t("已停用")}</Pill>
          </div>
          <div className="pb">
            <div style={{ marginBottom: 16 }}>
              <Switch checked={form.enabled} onChange={(v) => setForm({ ...form, enabled: v })}>
                {t("启用写作模型（关闭后改写、检测、翻译都不会调用外部 API）")}
              </Switch>
            </div>
            <Field label="API Base URL" hint={t("OpenAI 兼容接口，例如 Moonshot / DeepSeek / OpenRouter。")}>
              <input type="url" value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} placeholder="https://api.moonshot.cn/v1" />
            </Field>
            <Field label="API Key" hint={t("留空表示保持原密钥不变。后端永远只返回末 4 位，日志里也不会出现完整密钥。")}>
              <input type="password" value={keyInput} onChange={(e) => setKeyInput(e.target.value)}
                placeholder={rw.configured ? tf("保持不变（当前 {k}）", "Unchanged (current {k})", { k: rw.api_key_masked }) : t("尚未配置，请粘贴密钥")} />
            </Field>
            <div className="row-2">
              <Field label={t("模型名称")}>
                <input type="text" value={form.model} onChange={(e) => setForm({ ...form, model: e.target.value })} placeholder="kimi-k2" />
              </Field>
              <Field label="Temperature（0–2）">
                <input type="number" step="0.1" min="0" max="2" value={form.temperature} onChange={(e) => setForm({ ...form, temperature: e.target.value })} />
              </Field>
            </div>
            <div className="row-2">
              <Field label={t("超时时间（秒，1–1800）")} hint={t("长文改写很吃时间，推理型模型建议 600 以上。")}>
                <input type="number" min="1" max="1800" value={form.timeout_seconds} onChange={(e) => setForm({ ...form, timeout_seconds: e.target.value })} />
              </Field>
              <Field label={t("Max tokens（0 = 不限）")} hint={t("0 表示不传这个参数。部分 Kimi 模型传 max_tokens 会返回空内容。")}>
                <input type="number" min="0" max="200000" value={form.max_tokens} onChange={(e) => setForm({ ...form, max_tokens: e.target.value })} />
              </Field>
            </div>
            <Btn kind="primary" type="submit" busy={busy === "model"}>{t("保存设置")}</Btn>
            <div className="hint">{t("保存后写入 .env（原子写、保留其它密钥），并立即对运行中的服务生效，无需重启。")}</div>
          </div>
        </form>

        <form className="panel" onSubmit={saveSearch} autoComplete="off">
          <div className="ph"><h3>{t("外部搜索")}</h3><div className="spacer" />
            <Pill kind={sc?.configured ? "green" : "amber"}>{sc?.configured ? t("可用") : t("未配置")}</Pill></div>
          <div className="pb">
            <Field label={t("搜索服务")} hint={t("Tavily 适合 AI/主题搜索与新闻；Brave 是独立全网索引。二选一即可。")}>
              <select value={searchForm.provider} onChange={(e) => setSearchForm({ ...searchForm, provider: e.target.value })}>
                <option value="">{t("停用（不调用外部搜索）")}</option>
                <option value="tavily">Tavily{sc?.tavily_configured ? t("（已配置）") : ""}</option>
                <option value="brave">Brave{sc?.brave_configured ? t("（已配置）") : ""}</option>
              </select>
            </Field>
            <Field label="Tavily API Key">
              <input type="password" value={searchForm.tavily} onChange={(e) => setSearchForm({ ...searchForm, tavily: e.target.value })}
                placeholder={sc?.tavily_configured ? tf("保持不变（当前 {k}）", "Unchanged (current {k})", { k: sc.tavily_api_key_masked }) : "tvly-…"} />
            </Field>
            <Field label="Brave Search API Key">
              <input type="password" value={searchForm.brave} onChange={(e) => setSearchForm({ ...searchForm, brave: e.target.value })}
                placeholder={sc?.brave_configured ? tf("保持不变（当前 {k}）", "Unchanged (current {k})", { k: sc.brave_api_key_masked }) : t("尚未配置，请粘贴密钥")} />
            </Field>
            <Btn kind="primary" type="submit" busy={busy === "search"}>{t("保存搜索设置")}</Btn>
            <div className="hint">{t("留空表示保持原 key 不变。保存后写入 .env 并立即生效；后端永远只返回末 4 位。")}</div>
          </div>
        </form>

        <PublishAccounts />
      </div>

      <div className="stack">
          <Panel title={t("当前配置")}>
            <div className="kv"><span className="k">{t("状态")}</span><span className="v">{rw.enabled ? t("启用") : t("停用")} · {rw.configured ? t("已配置密钥") : t("无密钥")}</span></div>
            <div className="kv"><span className="k">{t("脱敏密钥")}</span><span className="v mono">{rw.api_key_masked || t("（空）")}</span></div>
            <div className="kv"><span className="k">{t("模型")}</span><span className="v mono">{rw.model || "—"}</span></div>
            <div className="kv"><span className="k">Base URL</span><span className="v mono">{rw.base_url || "—"}</span></div>
            <div className="kv"><span className="k">Temperature</span><span className="v">{rw.temperature}</span></div>
            <div className="kv"><span className="k">{t("超时")}</span><span className="v">{rw.timeout_seconds}s</span></div>
            <div className="kv"><span className="k">Max tokens</span><span className="v">{rw.max_tokens || t("不限")}</span></div>
            <div className="kv"><span className="k">{t("配置文件")}</span><span className="v mono">{rw.env_file || ".env"}</span></div>
          </Panel>

          <Panel title={t("模型用量")} sub={t("真实调用统计")}>
            <div className="kv"><span className="k">{t("总调用")}</span><span className="v">{num(usage.total_calls || 0)}</span></div>
            <div className="kv"><span className="k">{t("成功 / 失败")}</span><span className="v">{num(usage.success || 0)} / {num(usage.failed || 0)}</span></div>
            <div className="kv"><span className="k">{t("成功率")}</span><span className="v">{usage.success_rate != null ? `${Math.round(usage.success_rate * 100)}%` : "—"}</span></div>
            <div className="kv"><span className="k">{t("平均延迟")}</span><span className="v">{num(usage.avg_latency_ms || 0)} ms</span></div>
            <div className="kv"><span className="k">Tokens</span><span className="v">{num(usage.tokens?.total_tokens || 0)}</span></div>
            <div className="kv"><span className="k">{t("最近一次")}</span><span className="v">{relTime(usage.last_call_at)}</span></div>
          </Panel>

          {train && (
            <Panel title={t("训练数据积累")} sub={t("真实修订计数")}>
              <div className="kv"><span className="k">{t("人工修订")}</span>
                <span className="v">{num(train.edits)} / {num(train.retrain_target)}</span></div>
              <div className="meter" style={{ margin: "4px 0 10px" }}>
                <i style={{ width: `${train.ready_pct}%` }} /></div>
              <div className="kv"><span className="k">{t("通过 / 驳回")}</span>
                <span className="v">{num(train.approvals)} / {num(train.rejections)}</span></div>
              <div className="kv"><span className="k">{t("最近修订")}</span>
                <span className="v">{relTime(train.last_at)}</span></div>
              <div className="hint">{t("编辑在审核页每改一次稿，改前改后的全文都会存下来。这是训练模型唯一的对齐信号——老师模型的输出只能教它模仿那个模型的口味，教不了「什么算好」。")}</div>
            </Panel>
          )}

          <Panel title={t("系统状态")}>
            <div className="kv"><span className="k">{t("向量后端")}</span><span className="v">{core.status?.vector_backend || "local"}</span></div>
            <div className="kv"><span className="k">{t("RSS 来源")}</span><span className="v">{tf("{a} · 失败 {b}", "{a} · {b} failing", { a: num(src.total || 0), b: num(src.failing || 0) })}</span></div>
            <div className="kv"><span className="k">{t("草稿")}</span><span className="v">{tf("草稿箱 {a} · 待审 {b} · 已发布 {c}", "inbox {a} · in review {b} · published {c}", { a: num(ds.unsubmitted || 0), b: num(ds.pending_review || 0), c: num(ds.published || 0) })}</span></div>
            <div className="kv"><span className="k">{t("发布方式")}</span><span className="v">{t("导出 CSV / JSON；10 个平台可走官方接口，小红书/抖音/TikTok 可扫码发到手机")}</span></div>
            <div className="hint">{t("只有点「发到…」才会发，没有定时或生成完自动发。")}</div>
          </Panel>

          <Panel title={t("外部搜索说明")}>
            <div className="sm" style={{ color: "var(--text-2)", lineHeight: 1.75 }}>
              <p style={{ margin: "0 0 8px" }}><b>Tavily</b> {t("— 面向 AI/RAG 的实时搜索，支持主题 general/news/finance 与时间范围。")}</p>
              <p style={{ margin: "0 0 8px" }}><b>Brave Search</b> {t("— 独立全网索引，支持网页与新闻搜索。")}</p>
              <p style={{ margin: 0 }}><b>Feedsearch</b> {t("— 按网站地址查 RSS，免 key，在「来源管理 → 全网搜索」里使用。")}</p>
            </div>
          </Panel>
      </div>
    </div>
  );
}
