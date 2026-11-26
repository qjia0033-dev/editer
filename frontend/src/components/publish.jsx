import React, { useEffect, useState } from "react";
import { api } from "../api.js";
import { Btn, Field, Loading, Panel, Pill, relTime, useToast } from "./ui.jsx";
import { t, tf } from "../i18n.js";
function usePublishChannels() {
  const [channels, setChannels] = useState(null);
  const load = () => api.publishChannels().then(setChannels).catch(() => setChannels([]));
  useEffect(() => { load(); }, []);
  return [channels, load];
}

export function PublishAccounts() {
  const [channels, load] = usePublishChannels();
  const [open, setOpen] = useState("");
  const list = (channels || []).filter((c) => c.supported && c.key === "website");
  return (
    <Panel title={t("发布账号")} sub="WordPress" flush>
      {!channels ? <div className="pb"><Loading /></div> : list.map((c) => (
        <div key={c.key} className="pub-row">
          <div className="pub-head">
            <b>{t(c.name)}</b>
            <span className="spacer" />
            {c.connected
              ? <Pill kind={c.account ? "green" : "amber"}>{c.account || t("已保存，未测试")}</Pill>
              : <Pill>{t("未连接")}</Pill>}
            <Btn sm onClick={() => setOpen(open === c.key ? "" : c.key)}>{open === c.key ? t("收起") : t("设置")}</Btn>
          </div>
          {open === c.key && <ChannelForm c={c} onChanged={load} />}
        </div>
      ))}
    </Panel>
  );
}

function ChannelForm({ c, onChanged }) {
  const toast = useToast();
  const [form, setForm] = useState(() => Object.fromEntries(c.fields.map((f) => [f.name, f.secret ? "" : (c.values?.[f.name] || "")])));
  const [busy, setBusy] = useState("");

  async function run(kind, fn, ok) {
    setBusy(kind);
    try { const r = await fn(); if (ok) toast(ok(r), "ok"); await onChanged(); }
    catch (e) { toast(e.message, "err"); }
    setBusy("");
  }

  const save = (e) => { e.preventDefault(); run("save", () => api.savePublishChannel(c.key, form), () => t("已保存")); };
  const test = () => run("test", () => api.testPublishChannel(c.key), (r) => (r.note ? `${r.account} · ${r.note}` : tf("连接成功：{a}", "Connected: {a}", { a: r.account })));
  const drop = () => { if (window.confirm(tf("断开 {n}？", "Disconnect {n}?", { n: c.name }))) run("drop", () => api.deletePublishChannel(c.key), () => t("已断开")); };

  return (
    <form className="pub-form" onSubmit={save} autoComplete="off">
      {c.fields.map((f) => (
        <Field key={f.name} label={t(f.label) + (f.required ? "" : t("（选填）"))} hint={t(f.help)}>
          <input type={f.secret ? "password" : "text"} value={form[f.name]} onChange={(e) => setForm({ ...form, [f.name]: e.target.value })}
            placeholder={f.secret && c.values?.[f.name] ? tf("不变（{k}）", "Unchanged ({k})", { k: c.values[f.name] }) : f.placeholder} />
        </Field>
      ))}
      <div className="pub-acts">
        <Btn sm kind="primary" type="submit" busy={busy === "save"}>{t("保存")}</Btn>
        {c.connected && <Btn sm type="button" busy={busy === "test"} onClick={test}>{t("测试连接")}</Btn>}
        <span className="spacer" />
        {c.connected && <Btn sm kind="danger" type="button" busy={busy === "drop"} onClick={drop}>{t("断开")}</Btn>}
      </div>
      {c.tested_at && <div className="xs faint">{tf("上次测试 {t}", "Last tested {t}", { t: relTime(c.tested_at) })}</div>}
    </form>
  );
}
