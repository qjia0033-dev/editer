import { getLang, t } from "./i18n.js";
// 后端接口封装。构建后与后端同源，开发时由 vite.config.js 的 proxy 转发。
const BASE = import.meta.env.DEV ? "" : "";

export class ApiError extends Error {}

// 登录（只有后端 AUTH_MODE=on 时用）：token 存在 localStorage，每个请求带上
const TOKEN_KEY = "editer.token";
export function getToken() { try { return localStorage.getItem(TOKEN_KEY) || ""; } catch { return ""; } }
export function setToken(v) { try { if (v) localStorage.setItem(TOKEN_KEY, v); else localStorage.removeItem(TOKEN_KEY); } catch { /* 隐私模式 */ } }

export async function request(path, opt = {}) {
  const init = { method: opt.method || "GET", headers: {} };
  if (opt.body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(opt.body);
  }
  const token = getToken();
  if (token) init.headers.Authorization = `Bearer ${token}`;
  let timer = null;
  if (opt.timeoutMs) {
    const c = new AbortController();
    init.signal = c.signal;
    timer = setTimeout(() => c.abort(), opt.timeoutMs);
  }
  let res;
  try {
    res = await fetch(BASE + path, init);
  } catch (e) {
    if (e && e.name === "AbortError") throw new ApiError(t("请求超时——模型可能还在生成，稍后再试或在设置里调大超时时间。"));
    throw new ApiError(t("连不上本地服务，请确认后端已启动（127.0.0.1:8000）。"));
  } finally {
    if (timer) clearTimeout(timer);
  }
  if (res.status === 401 && path !== "/auth/login") {
    setToken("");
    window.dispatchEvent(new Event("auth:required"));
  }
  if (!res.ok) {
    let msg = await res.text();
    try {
      const body = JSON.parse(msg);
      // 422 的 detail 是 FastAPI 的校验列表，读不懂，改用后端给的那句中文
      msg = typeof body.detail === "string" ? body.detail : (body.error && body.error.message) || body.detail || msg;
      // 登录和权限的报错由后端用中文给出；英文界面下换成英文
      const kind = body.error && body.error.type;
      if (getLang() === "en" && kind === "auth_required") msg = "Please sign in.";
      if (getLang() === "en" && (kind === "forbidden" || res.status === 403) && /「(\w+)」.*「(\w+)」/.test(String(msg))) {
        const [, need, have] = String(msg).match(/「(\w+)」.*「(\w+)」/);
        msg = `This action needs the “${need}” role; you are “${have}”.`;
      }
    } catch { /* 非 JSON 错误体，原样抛出 */ }
    throw new ApiError(String(msg));
  }
  if (res.status === 204) return {};
  return res.json();
}

/** 下载导出文件：带上登录 token（直接用 <a href> 打开时浏览器不会带）。 */
export async function downloadFile(path, filename) {
  const token = getToken();
  const res = await fetch(BASE + path, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  if (!res.ok) throw new ApiError(t("下载失败") + ` (${res.status})`);
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = filename || path.split("/").pop();
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const api = {
  health: () => request("/health", { timeoutMs: 6000 }),

  authStatus: () => request("/auth/status", { timeoutMs: 6000 }),
  login: (body) => request("/auth/login", { method: "POST", body }),
  logout: () => request("/auth/logout", { method: "POST" }),
  me: () => request("/auth/me"),

  workflowGraph: () => request("/workflow/graph"),
  workflowStats: () => request("/workflow/stats"),
  workflowRuns: () => request("/workflow/runs"),
  workflowRun: (id) => request(`/workflow/runs/${encodeURIComponent(id)}`),
  startWorkflow: (body) => request("/workflow/runs", { method: "POST", body }),
  decideWorkflow: (id, body) => request(`/workflow/runs/${encodeURIComponent(id)}/decision`, { method: "POST", body }),
  retryWorkflow: (id) => request(`/workflow/runs/${encodeURIComponent(id)}/retry`, { method: "POST" }),
  stopWorkflow: (id) => request(`/workflow/runs/${encodeURIComponent(id)}/stop`, { method: "POST" }),
  articles: () => request("/articles"),
  article: (id) => request(`/articles/${encodeURIComponent(id)}`),
  pasteArticle: (body) => request("/articles/paste", { method: "POST", body }),
  confirm: (ids) => request("/confirm", { method: "POST", body: { article_ids: ids } }),
  ignore: (ids) => request("/ignore", { method: "POST", body: { article_ids: ids } }),
  filter: (body) => request("/filter", { method: "POST", body, timeoutMs: 45000 }),

  drafts: () => request("/drafts"),
  draft: (id) => request(`/drafts/${encodeURIComponent(id)}`),
  updateDraft: (id, body) => request(`/drafts/${encodeURIComponent(id)}`, { method: "PATCH", body }),
  submitDraft: (id) => request(`/drafts/${encodeURIComponent(id)}/submit`, { method: "POST" }),
  reviewDraft: (id, body) => request(`/drafts/${encodeURIComponent(id)}/review`, { method: "POST", body }),
  approveDraft: (id, body) => request(`/drafts/${encodeURIComponent(id)}/approve`, { method: "POST", body }),
  rejectDraft: (id, body) => request(`/drafts/${encodeURIComponent(id)}/reject`, { method: "POST", body }),
  publishDraft: (id) => request(`/drafts/${encodeURIComponent(id)}/publish`, { method: "POST" }),
  saveDraft: (body) => request("/humanize/save", { method: "POST", body }),
  exports: () => request("/exports"),

  selfDetect: (body) => request("/self-detector/scan", { method: "POST", body, timeoutMs: 900000 }),
  // /humanize 是同步接口（慢）；前端默认走 runJob("/jobs/humanize")
  humanize: (body) => request("/humanize", { method: "POST", body, timeoutMs: 1800000 }),
  translate: (body) => request("/translate", { method: "POST", body, timeoutMs: 900000 }),

  sources: () => request("/sources"),
  addSource: (body) => request("/sources", { method: "POST", body, timeoutMs: 60000 }),
  searchSources: (body) => request("/sources/search", { method: "POST", body, timeoutMs: 60000 }),
  externalSearch: (body) => request("/external/search", { method: "POST", body, timeoutMs: 60000 }),
  feedSearch: (body) => request("/external/feedsearch", { method: "POST", body, timeoutMs: 60000 }),
  externalImport: (body) => request("/external/import", { method: "POST", body, timeoutMs: 120000 }),
  addFeed: (body) => request("/external/add-feed", { method: "POST", body, timeoutMs: 60000 }),

  styleLibraries: () => request("/style/libraries"),
  styleLibrary: (name) => request(`/style/libraries/${encodeURIComponent(name)}`),
  ingestStyle: (body) => request("/style/ingest", { method: "POST", body, timeoutMs: 120000 }),
  brandVoices: (lang) => request(`/brand-voices?lang=${lang}`),
  tonePresets: (lang) => request(`/tone/presets?lang=${lang}`),

  status: () => request("/settings/status"),
  trainingStats: () => request("/training/stats"),
  rewriteSettings: () => request("/settings/rewrite"),
  saveRewriteSettings: (body) => request("/settings/rewrite", { method: "PUT", body }),
  searchSettings: () => request("/settings/search"),
  saveSearchSettings: (body) => request("/settings/search", { method: "PUT", body }),

  platforms: () => request("/platforms"),
  checkPlatform: (body) => request("/platforms/check", { method: "POST", body }),
  saveMatrix: (body) => request("/matrix/save", { method: "POST", body }),

  // 官方接口发布
  publishChannels: () => request("/publish/channels"),
  savePublishChannel: (key, creds) => request(`/publish/channels/${encodeURIComponent(key)}`, { method: "PUT", body: { creds } }),
  deletePublishChannel: (key) => request(`/publish/channels/${encodeURIComponent(key)}`, { method: "DELETE" }),
  testPublishChannel: (key) => request(`/publish/channels/${encodeURIComponent(key)}/test`, { method: "POST", timeoutMs: 90000 }),
  uploadWechatCover: (body) => request("/publish/channels/wechat/cover", { method: "POST", body, timeoutMs: 120000 }),
  // 带视频/图片时后端要下载再上传（抖音），给足 5 分钟
  publish: (body) => request("/publish", { method: "POST", body, timeoutMs: body?.media ? 300000 : 120000 }),
  publishStatus: (body) => request("/publish/status", { method: "POST", body, timeoutMs: 60000 }),
  publishPreview: (body) => request("/publish/preview", { method: "POST", body, timeoutMs: 60000 }),
  authLink: (key, redirect) => request(`/publish/channels/${encodeURIComponent(key)}/auth-link?redirect=${encodeURIComponent(redirect)}`),
  tiktokCreatorInfo: () => request("/publish/channels/tiktok/creator-info", { method: "POST", timeoutMs: 60000 }),
  // 发到手机
  lanUrl: () => request("/publish/lan-url"),
  publishHandoff: (body) => request("/publish/handoff", { method: "POST", body }),

  job: (id) => request(`/jobs/${encodeURIComponent(id)}`),
  startJob: (path, body) => request(path, { method: "POST", body }),
};

/** 起一个后台任务并轮询到结束。onUpdate 用来驱动顶部进度条。 */
export async function runJob(path, body, onUpdate) {
  const created = await api.startJob(path, body);
  if (onUpdate) onUpdate(created);
  for (;;) {
    await new Promise((r) => setTimeout(r, 1200));
    const job = await api.job(created.id);
    if (onUpdate) onUpdate(job);
    if (job.status === "succeeded") return job.result || {};
    if (job.status === "failed") throw new ApiError(job.error || t("任务失败"));
  }
}
