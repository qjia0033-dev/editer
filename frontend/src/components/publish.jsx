import React, { useEffect, useMemo, useState } from "react";
import { api } from "../api.js";
import { Btn, Field, Loading, Modal, Notice, Panel, Pill, relTime, useToast } from "./ui.jsx";
import { t, tf } from "../i18n.js";
import { encodeQR, qrPath } from "../lib/qr.js";

/** 官方接口发布：设置页的账号面板 + 文案卡片上的发布按钮。 */

export function usePublishChannels() {
  const [channels, setChannels] = useState(null);
  const load = () => api.publishChannels().then(setChannels).catch(() => setChannels([]));
  useEffect(() => { load(); }, []);
  return [channels, load];
}

export function PublishAccounts() {
  const [channels, load] = usePublishChannels();
  const [open, setOpen] = useState("");
  // 编辑部只发 WordPress；其他平台的发布器代码还在，只是这里不列出来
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

  function cover(e) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => run("cover", () => api.uploadWechatCover({ filename: file.name, data_b64: String(reader.result) }), () => t("封面已上传"));
    reader.readAsDataURL(file);
  }

  return (
    <form className="pub-form" onSubmit={save} autoComplete="off">
      {c.fields.map((f) => (
        <Field key={f.name} label={t(f.label) + (f.required ? "" : t("（选填）"))} hint={t(f.help)}>
          <input type={f.secret ? "password" : "text"} value={form[f.name]} onChange={(e) => setForm({ ...form, [f.name]: e.target.value })}
            placeholder={f.secret && c.values?.[f.name] ? tf("不变（{k}）", "Unchanged ({k})", { k: c.values[f.name] }) : f.placeholder} />
        </Field>
      ))}
      {AUTH_HINT[c.key] && c.connected && <AuthLink k={c.key} hint={AUTH_HINT[c.key]} />}
      {c.key === "wechat" && c.connected && (
        <Field label={t("封面图")} hint={t("jpg / png，10MB 以内")}>
          <input type="file" accept=".jpg,.jpeg,.png,.gif,.bmp" onChange={cover} disabled={busy === "cover"} />
        </Field>
      )}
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

// 要先授权拿 code 的平台：设置页给「生成授权链接」
const AUTH_HINT = {
  shopee_my: "填应用里登记的回调地址，点按钮去 Shopee 授权；授权后把回调地址里的 code 和 shop_id 填到上面，保存再点「测试连接」。链接 5 分钟内有效。",
  douyin: "填抖音开放平台应用里登记的回调地址（你自己的网址），点按钮让账号主人扫码授权；授权后把回调地址里的 code 填到上面，保存再点「测试连接」换口令。code 10 分钟内有效。",
};

/** 授权链接（Shopee 店铺 / 抖音用户）：按应用登记的回调地址生成，授权后把回调里的 code 填回上面。 */
function AuthLink({ k, hint }) {
  const toast = useToast();
  const [redirect, setRedirect] = useState("");
  const [busy, setBusy] = useState(false);
  async function open() {
    setBusy(true);
    try { const r = await api.authLink(k, redirect.trim()); window.open(r.url, "_blank", "noopener,noreferrer"); }
    catch (e) { toast(e.message, "err"); }
    setBusy(false);
  }
  return (
    <Field label={t("授权")} hint={t(hint)}>
      <div className="pub-bar">
        <input type="url" value={redirect} onChange={(e) => setRedirect(e.target.value)} placeholder="https://your-app.example.com/shopee/callback" style={{ flex: 1, minWidth: 0 }} />
        <Btn sm type="button" busy={busy} disabled={!redirect.trim()} onClick={open}>{t("生成授权链接")}</Btn>
      </div>
    </Field>
  );
}

// 这些平台发帖必须带视频或图片链接
const MEDIA_PLATFORMS = {
  tiktok: "TikTok 自己来拉取：链接域名要先在开发者后台验证；链接不能跳转（3xx 算失败），要在 1 小时内一直能打开。图片 JPG / WebP、最大 1080p、每张 ≤20MB、最多 35 张；视频 MP4 / MOV / WebM、23–60 fps、边长 360–4096 px、≤4GB",
  douyin: "后端先下载再传到抖音：视频 ≤50MB（更大的要分片上传，这里没做）；图片每张 ≤20MB、最多 30 张（这两个数待核实）；图文只能公开发布",
};

function versionBody(v) {
  return { title: v.title || "", body: v.body || "", hashtags: v.hashtags || [], digest: v.digest || "",
    bullets: v.bullets || [], seo_title: v.seo_title || "", seo_description: v.seo_description || "" };
}

/** 文案卡片底部：能发的平台给发布按钮；没接口/没连接的平台可「发到手机」，其余提示复制后手动发。 */
export function PublishBar({ v, channel, onSettings }) {
  const toast = useToast();
  const [mode, setMode] = useState(channel?.default_mode || "");
  const [busy, setBusy] = useState("");
  const [done, setDone] = useState(null);
  const [mediaType, setMediaType] = useState("video");
  const [mediaText, setMediaText] = useState("");
  const [itemId, setItemId] = useState("");
  const [item, setItem] = useState(null);
  const [tiktokOpen, setTiktokOpen] = useState(false);

  const handoff = channel?.handoff ? <HandoffButton v={v} name={channel.name} /> : null;
  if (!channel || !channel.supported) {
    return handoff
      ? <div className="pub-bar"><span className="xs faint">{t("没有发布接口：发到手机，一键复制后在 App 里发")}</span><span className="spacer" />{handoff}</div>
      : <div className="xs faint">{t("没有发布接口，复制后手动发")}</div>;
  }
  if (!channel.connected) {
    return (
      <div className="pub-bar">
        <span className="xs faint">{t("还没连接账号")} · <button type="button" className="linkbtn" onClick={onSettings}>{t("去设置")}</button></span>
        {handoff && <><span className="spacer" />{handoff}</>}
      </div>
    );
  }
  const m = mode || channel.default_mode;
  const label = (k) => t(channel.mode_labels?.[k] || k);
  const needsMedia = v.platform in MEDIA_PLATFORMS;
  const isShopee = v.platform === "shopee_my";
  const urls = mediaText.split(/\s+/).map((x) => x.trim()).filter(Boolean);

  async function lookup() {
    setBusy("item");
    try { const r = await api.publishPreview({ platform: v.platform, target: { item_id: itemId.trim() } }); setItem(r); }
    catch (e) { setItem(null); toast(e.message, "err"); }
    setBusy("");
  }

  async function go() {
    if (needsMedia && !urls.length) return toast(t("请先填视频或图片链接（纯文字不能发）"), "err");
    if (isShopee && !itemId.trim()) return toast(t("请先填商品 ID"), "err");
    // TikTok 直接发布：按 TikTok 规范用专门的发布框，让用户自己选可见范围、互动和商业披露
    if (v.platform === "tiktok" && m === "publish") { setTiktokOpen(true); return; }
    let what = isShopee && item?.item_name ? tf("（会覆盖「{x}」）", " (overwrites \"{x}\")", { x: item.item_name }) : "";
    if (isShopee && item?.desc_images) what += tf("描述里 {n} 张图会保留。", " {n} description images kept.", { n: item.desc_images });
    if (!window.confirm(tf("发到 {n}（{m}）？", "Send to {n} ({m})?", { n: channel.name, m: label(m) }) + what)) return;
    await send();
  }

  async function send(options) {
    setBusy("go");
    try {
      const body = { platform: v.platform, mode: m, version: versionBody(v) };
      if (needsMedia) body.media = { type: mediaType, urls, cover_index: 0 };
      if (isShopee) body.target = { item_id: itemId.trim() };
      if (options) body.options = options;
      const r = await api.publish(body);
      setDone(r);
      toast(r.note || t("已发出"), "ok");
      setBusy("");
      return true;
    } catch (e) { toast(e.message, "err"); }
    setBusy("");
    return false;
  }

  async function refresh() {
    setBusy("st");
    try {
      const r = await api.publishStatus({ platform: v.platform, remote_id: done.remote_id });
      setDone({ ...done, ...r });
      toast(r.note, r.mode === "failed" ? "err" : "ok");
    } catch (e) { toast(e.message, "err"); }
    setBusy("");
  }

  return (
    <>
    {needsMedia && (
      <div className="pub-extra">
        <div className="pub-bar">
          <select value={mediaType} onChange={(e) => setMediaType(e.target.value)} aria-label={t("媒体类型")}>
            <option value="video">{t("视频")}</option>
            <option value="photos">{t("图片")}</option>
          </select>
          <span className="xs faint">{mediaType === "video" ? t("1 个视频链接") : t("每行一个图片链接，第一张做封面")}</span>
        </div>
        <textarea rows={mediaType === "video" ? 1 : 3} value={mediaText} onChange={(e) => setMediaText(e.target.value)}
          placeholder={t("视频或图片链接（https://…）")} aria-label={t("视频或图片链接")} />
        <div className="xs faint">{t(MEDIA_PLATFORMS[v.platform])}</div>
      </div>
    )}
    {isShopee && (
      <div className="pub-extra">
        <div className="pub-bar">
          <input type="text" inputMode="numeric" value={itemId} onChange={(e) => { setItemId(e.target.value); setItem(null); }}
            placeholder={t("商品 ID（item_id）")} aria-label={t("商品 ID")} style={{ flex: 1, minWidth: 0 }} />
          <Btn sm busy={busy === "item"} disabled={!itemId.trim()} onClick={lookup}>{t("查看商品")}</Btn>
        </div>
        <div className="xs faint">{item
          ? tf("原商品名：{x}", "Current name: {x}", { x: item.item_name || "—" }) + (item.desc_images ? tf("；图文描述里 {n} 张图会保留，只换文字", "; {n} description images kept", { n: item.desc_images }) : "")
          : t("只能改已有商品的标题和描述；商品链接 -i.店铺ID.商品ID 里最后那段就是商品 ID")}</div>
      </div>
    )}
    <div className="pub-bar">
      {channel.modes.length > 1 && (
        <select value={m} onChange={(e) => setMode(e.target.value)} aria-label={t("发布方式")}>
          {channel.modes.map((k) => <option key={k} value={k}>{label(k)}</option>)}
        </select>
      )}
      <Btn sm kind="primary" busy={busy === "go"} onClick={go}>{tf("发到 {n}", "Send to {n}", { n: channel.name })}</Btn>
      {done?.url && <a className="xs" href={done.url} target="_blank" rel="noopener noreferrer">{t("查看")}</a>}
      {done?.mode === "submitted" && <Btn sm busy={busy === "st"} onClick={refresh}>{t("查结果")}</Btn>}
      {handoff && <><span className="spacer" />{handoff}</>}
    </div>
    {tiktokOpen && <TikTokPostModal v={v} mediaType={mediaType} urls={urls} busy={busy === "go"}
      onClose={() => setTiktokOpen(false)} onSubmit={async (o) => { if (await send(o)) setTiktokOpen(false); }} />}
    </>
  );
}

const PRIVACY_LABEL = {
  PUBLIC_TO_EVERYONE: "所有人", MUTUAL_FOLLOW_FRIENDS: "互关好友", FOLLOWER_OF_CREATOR: "粉丝", SELF_ONLY: "仅自己",
};
const MUSIC_URL = "https://www.tiktok.com/legal/page/global/music-usage-confirmation/en";
const BC_URL = "https://www.tiktok.com/legal/page/global/bc-policy/en";

// 跟后端 social_text 一样拼：正文 + 卖点 + 话题
function captionOf(v) {
  const parts = [(v.body || "").trim()];
  const bullets = (v.bullets || []).filter((b) => b && b.trim());
  if (bullets.length) parts.push(bullets.map((b) => "• " + b.trim()).join("\n"));
  const tags = (v.hashtags || []).filter(Boolean).map((h) => (h.startsWith("#") ? h : "#" + h));
  if (tags.length) parts.push(tags.join(" "));
  return parts.filter(Boolean).join("\n\n");
}

/** TikTok 直接发布框（按 TikTok Content Sharing Guidelines）：
 *  显示要发到的账号；可见范围没有默认值；评论/合拍/拼接默认不勾、账号关掉的置灰；
 *  商业内容披露（自己的品牌 / 合作推广），合作推广不能仅自己可见；发布前给出音乐使用确认声明。 */
function TikTokPostModal({ v, mediaType, urls, busy, onClose, onSubmit }) {
  const [info, setInfo] = useState(null);
  const [err, setErr] = useState("");
  const [privacy, setPrivacy] = useState("");
  const [allow, setAllow] = useState({ comment: false, duet: false, stitch: false });
  const [commercial, setCommercial] = useState(false);
  const [own, setOwn] = useState(false);
  const [paid, setPaid] = useState(false);
  const photos = mediaType === "photos";

  useEffect(() => {
    let alive = true;
    api.tiktokCreatorInfo().then((r) => alive && setInfo(r)).catch((e) => alive && setErr(e.message));
    return () => { alive = false; };
  }, []);

  // 勾了合作推广就不能选仅自己
  useEffect(() => { if (paid && privacy === "SELF_ONLY") setPrivacy(""); }, [paid, privacy]);

  const brandOk = !commercial || own || paid;
  const ready = info && privacy && brandOk && !busy;
  const label = commercial && paid ? t("你的作品会被标为「Paid partnership」（合作推广）")
    : commercial && own ? t("你的作品会被标为「Promotional content」（推广内容）") : "";
  const box = (key, text, disabledByCreator) => (
    <label className={disabledByCreator ? "tt-check off" : "tt-check"}>
      <input type="checkbox" checked={!disabledByCreator && allow[key]} disabled={disabledByCreator}
        onChange={(e) => setAllow({ ...allow, [key]: e.target.checked })} />
      {text}{disabledByCreator && <span className="xs faint">{t("（账号设置里关掉了）")}</span>}
    </label>
  );

  function submit() {
    if (!ready) return;
    onSubmit({
      privacy_level: privacy, allow_comment: !info.comment_disabled && allow.comment,
      allow_duet: !photos && !info.duet_disabled && allow.duet, allow_stitch: !photos && !info.stitch_disabled && allow.stitch,
      brand_organic: commercial && own, brand_content: commercial && paid, music_confirmed: true,
    });
  }

  return (
    <Modal title={t("直接发布到 TikTok")} onClose={onClose} footer={info && (
      <>
        <span className="spacer" />
        <Btn sm onClick={onClose}>{t("取消")}</Btn>
        <Btn sm kind="primary" busy={busy} disabled={!ready} onClick={submit}>{t("发布")}</Btn>
      </>
    )}>
      {!info && !err && <Loading />}
      {err && <Notice kind="err">{err}</Notice>}
      {info && (
        <div className="tt-post">
          <div className="sm">{t("发到账号：")}<b>{info.nickname || info.username || "TikTok"}</b>{info.username ? ` @${info.username}` : ""}</div>

          <div className="tt-preview">
            {photos
              ? <div className="tt-thumbs">{urls.slice(0, 35).map((u) => <img key={u} src={u} alt="" referrerPolicy="no-referrer" />)}</div>
              : <video src={urls[0]} controls muted preload="metadata" />}
            <pre className="tt-caption">{photos && v.title ? v.title + "\n\n" : ""}{captionOf(v)}</pre>
            <div className="xs faint">{t("文案在卡片里改，改完再点发布。")}{!photos && info.max_video_post_duration_sec
              ? tf("视频不能超过 {n} 秒（TikTok 自己拉取，这里查不了时长）。", " Max {n}s video.", { n: info.max_video_post_duration_sec }) : ""}</div>
          </div>

          <Field label={t("谁可以看")}>
            <select value={privacy} onChange={(e) => setPrivacy(e.target.value)}>
              <option value="" disabled>{t("请选择…")}</option>
              {(info.privacy_level_options || []).map((p) => (
                <option key={p} value={p} disabled={paid && p === "SELF_ONLY"}>
                  {t(PRIVACY_LABEL[p] || p)}{paid && p === "SELF_ONLY" ? t("（合作推广不能仅自己可见）") : ""}
                </option>
              ))}
            </select>
          </Field>

          <Field label={t("允许别人")}>
            <div className="tt-checks">
              {box("comment", t("评论"), info.comment_disabled)}
              {!photos && box("duet", t("合拍（Duet）"), info.duet_disabled)}
              {!photos && box("stitch", t("拼接（Stitch）"), info.stitch_disabled)}
            </div>
          </Field>

          <Field label={t("商业内容披露")} hint={t("推广品牌、产品或服务要打开")}>
            <div className="tt-checks">
              <label className="tt-check"><input type="checkbox" checked={commercial} onChange={(e) => setCommercial(e.target.checked)} />{t("这是商业内容")}</label>
              {commercial && <>
                <label className="tt-check"><input type="checkbox" checked={own} onChange={(e) => setOwn(e.target.checked)} />{t("你自己的品牌")}</label>
                <label className="tt-check"><input type="checkbox" checked={paid} onChange={(e) => setPaid(e.target.checked)} />{t("合作推广（Branded content）")}</label>
              </>}
            </div>
            {commercial && !brandOk && <div className="xs" style={{ color: "var(--red)" }}>{t("请选一项：你自己的品牌 / 合作推广")}</div>}
            {label && <div className="xs faint">{label}</div>}
          </Field>

          <p className="xs faint">
            {t("点「发布」即表示你同意 TikTok 的")}<a href={MUSIC_URL} target="_blank" rel="noopener noreferrer">{t("音乐使用确认")}</a>
            {commercial && paid && <>{t(" 和 ")}<a href={BC_URL} target="_blank" rel="noopener noreferrer">{t("品牌内容政策")}</a></>}
            {t("。发布后可能要几分钟才在主页出现。")}
          </p>
        </div>
      )}
    </Modal>
  );
}

/** 「发到手机」：把这一版文案存 24 小时，生成二维码，手机扫开后一键复制。 */
export function HandoffButton({ v, name }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Btn sm onClick={() => setOpen(true)}>{t("发到手机")}</Btn>
      {open && <HandoffModal v={v} name={name} onClose={() => setOpen(false)} />}
    </>
  );
}

function HandoffModal({ v, name, onClose }) {
  const toast = useToast();
  const [state, setState] = useState({ loading: true });

  useEffect(() => {
    let alive = true;
    Promise.all([api.lanUrl().catch(() => ({ url: "" })), api.publishHandoff({ platform: v.platform, version: versionBody(v) })])
      .then(([lan, h]) => {
        if (!alive) return;
        const base = lan.url || window.location.origin;
        setState({ url: base + h.path, lan: !!lan.url, note: lan.note || "" });
      })
      .catch((e) => alive && setState({ error: e.message }));
    return () => { alive = false; };
  }, [v]);

  const qr = useMemo(() => {
    if (!state.url) return null;
    try { return qrPath(encodeQR(state.url)); } catch { return null; }
  }, [state.url]);

  async function copyLink() {
    try { await navigator.clipboard.writeText(state.url); toast(t("已复制链接"), "ok"); }
    catch { toast(t("复制失败，请手动选择链接"), "err"); }
  }

  return (
    <Modal title={tf("发到手机 · {n}", "Send to phone · {n}", { n: name })} onClose={onClose}>
      {state.loading && <Loading />}
      {state.error && <Notice kind="err">{state.error}</Notice>}
      {state.url && (
        <div className="handoff">
          {qr && (
            <svg className="handoff-qr" viewBox={`0 0 ${qr.view} ${qr.view}`} role="img" aria-label={t("二维码")} shapeRendering="crispEdges">
              <rect width={qr.view} height={qr.view} fill="#fff" />
              <path d={qr.d} fill="#111" />
            </svg>
          )}
          <div className="handoff-side">
            <p className="sm">{t("用手机相机扫码，打开后点「复制」，再去 App 里粘贴。")}</p>
            <p className="sm"><b>{t("手机和电脑要连同一个 Wi-Fi。")}</b>{t("后端要用 --host 0.0.0.0 启动，手机才连得上；这时局域网里的设备只能打开文案页，其他接口只有本机能用。链接 24 小时有效。")}</p>
            {!state.lan && <Notice kind="err">{state.note || t("没找到电脑的局域网地址，下面的链接手机可能打不开。")}</Notice>}
            <div className="handoff-url mono xs">{state.url}</div>
            <Btn sm onClick={copyLink}>{t("复制链接")}</Btn>
          </div>
        </div>
      )}
    </Modal>
  );
}
