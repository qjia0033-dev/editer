import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { t, tf } from "../i18n.js";

/* ------------------------------------------------------------------ 图标 */
const S = { fill: "none", stroke: "currentColor", strokeWidth: 1.8, strokeLinecap: "round", strokeLinejoin: "round" };
export const Icon = {
  pen: (p) => <svg viewBox="0 0 24 24" width={p?.size || 18} height={p?.size || 18} {...S}><path d="M12 20h9" /><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z" /></svg>,
  library: (p) => <svg viewBox="0 0 24 24" width={p?.size || 18} height={p?.size || 18} {...S}><rect x="3" y="4" width="18" height="16" rx="2" /><path d="M7 9h10M7 13h7" /></svg>,
  spark: (p) => <svg viewBox="0 0 24 24" width={p?.size || 18} height={p?.size || 18} {...S}><path d="M12 3.5 13.9 9l5.6 1.9-5.6 1.9L12 18.5 10.1 12.8 4.5 10.9 10.1 9Z" /></svg>,
  target: (p) => <svg viewBox="0 0 24 24" width={p?.size || 18} height={p?.size || 18} {...S}><circle cx="12" cy="12" r="8.5" /><circle cx="12" cy="12" r="3" /></svg>,
  voice: (p) => <svg viewBox="0 0 24 24" width={p?.size || 18} height={p?.size || 18} {...S}><path d="M12 3.5 20 8v8l-8 4.5L4 16V8Z" /><path d="M12 3.5v17" /></svg>,
  db: (p) => <svg viewBox="0 0 24 24" width={p?.size || 18} height={p?.size || 18} {...S}><ellipse cx="12" cy="6.5" rx="7.5" ry="3" /><path d="M4.5 6.5v11c0 1.7 3.4 3 7.5 3s7.5-1.3 7.5-3v-11" /><path d="M4.5 12c0 1.7 3.4 3 7.5 3s7.5-1.3 7.5-3" /></svg>,
  check: (p) => <svg viewBox="0 0 24 24" width={p?.size || 18} height={p?.size || 18} {...S}><rect x="4" y="4" width="16" height="16" rx="2.5" /><path d="m8.5 12.5 2.5 2.5 4.5-5" /></svg>,
  gear: (p) => <svg viewBox="0 0 24 24" width={p?.size || 18} height={p?.size || 18} {...S}><circle cx="12" cy="12" r="3.2" /><path d="M12 3v2.5M12 18.5V21M21 12h-2.5M5.5 12H3M18.4 5.6l-1.8 1.8M7.4 16.6l-1.8 1.8M18.4 18.4l-1.8-1.8M7.4 7.4 5.6 5.6" /></svg>,
  grid: (p) => <svg viewBox="0 0 24 24" width={p?.size || 18} height={p?.size || 18} {...S}><rect x="3.5" y="3.5" width="7" height="7" rx="1.5" /><rect x="13.5" y="3.5" width="7" height="7" rx="1.5" /><rect x="3.5" y="13.5" width="7" height="7" rx="1.5" /><rect x="13.5" y="13.5" width="7" height="7" rx="1.5" /></svg>,
  swap: (p) => <svg viewBox="0 0 24 24" width={p?.size || 16} height={p?.size || 16} {...S}><path d="M4 8h10M9 4l5 4-5 4" /><path d="M20 16H10M15 12l-5 4 5 4" /></svg>,
  arrow: (p) => <svg viewBox="0 0 24 24" width={p?.size || 15} height={p?.size || 15} {...S} strokeWidth="2.2"><path d="M5 12h13M13 6l6 6-6 6" /></svg>,
  trash: (p) => <svg viewBox="0 0 24 24" width={p?.size || 15} height={p?.size || 15} {...S} strokeWidth="2"><path d="M6 7h12M9 7V5h6v2M10 11v6M14 11v6M7 7l1 12h8l1-12" /></svg>,
  search: (p) => <svg viewBox="0 0 24 24" width={p?.size || 15} height={p?.size || 15} {...S} strokeWidth="2"><circle cx="11" cy="11" r="6.5" /><path d="m16 16 4 4" /></svg>,
  down: (p) => <svg viewBox="0 0 24 24" width={p?.size || 16} height={p?.size || 16} {...S} strokeWidth="2"><path d="M12 4v13M6 12l6 6 6-6" /></svg>,
  save: (p) => <svg viewBox="0 0 24 24" width={p?.size || 15} height={p?.size || 15} {...S} strokeWidth="2"><path d="M5 4h11l3 3v13H5z" /><path d="M9 4v5h6V4M8 20v-6h8v6" /></svg>,
  up: (p) => <svg viewBox="0 0 24 24" width={p?.size || 15} height={p?.size || 15} {...S} strokeWidth="2"><path d="M12 20V7M6 12l6-6 6 6" /></svg>,
  flow: (p) => <svg viewBox="0 0 24 24" width={p?.size || 18} height={p?.size || 18} {...S}><circle cx="5.5" cy="6" r="2.2" /><circle cx="18.5" cy="6" r="2.2" /><circle cx="12" cy="18" r="2.2" /><path d="M7.7 6h8.6M6.6 8l4.3 8M17.4 8l-4.3 8" /></svg>,
  rss: (p) => <svg viewBox="0 0 24 24" width={p?.size || 17} height={p?.size || 17} fill="none" stroke="#fff" strokeWidth="2.1" strokeLinecap="round"><path d="M4 11a9 9 0 0 1 9 9" /><path d="M4 4a16 16 0 0 1 16 16" /><circle cx="5" cy="19" r="1.4" fill="#fff" stroke="none" /></svg>,
};

/** 品牌标志：一张报纸（深蓝），标题栏 + 两栏正文，右下角一条改好的稿子（浅蓝）。 */
export function Logo({ size = 28 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-label="Newsroom AI" role="img" style={{ flex: "none" }}>
      <rect x="2" y="3" width="28" height="26" rx="6" fill="#0B4A7A" />
      <rect x="7" y="8" width="18" height="3" rx="1.5" fill="#fff" />
      <rect x="7" y="14" width="8" height="2" rx="1" fill="#fff" opacity=".7" />
      <rect x="7" y="18" width="8" height="2" rx="1" fill="#fff" opacity=".7" />
      <rect x="7" y="22" width="6" height="2" rx="1" fill="#fff" opacity=".7" />
      <rect x="17" y="14" width="8" height="10" rx="2" fill="#89CFF0" />
    </svg>
  );
}

/* ------------------------------------------------------------------ 基础件 */
export function Panel({ title, sub, right, children, flush, style }) {
  return (
    <section className="panel" style={style}>
      {(title || right) && (
        <div className="ph">
          {title && <h3>{title}</h3>}
          {sub && <span className="sub">{sub}</span>}
          <div className="spacer" />
          {right}
        </div>
      )}
      <div className={flush ? "pb flush" : "pb"}>{children}</div>
    </section>
  );
}

export function Btn({ kind, sm, block, busy, children, ...rest }) {
  const cls = ["btn", kind, sm && "sm", block && "block"].filter(Boolean).join(" ");
  return (
    <button className={cls} {...rest} disabled={rest.disabled || busy}>
      {busy && <span className="spin" />}
      {children}
    </button>
  );
}

export function Pill({ kind, children }) {
  return <span className={kind ? `pill ${kind}` : "pill"}>{children}</span>;
}

export function Field({ label, hint, children }) {
  return (
    <div className="field">
      {label && <label>{label}</label>}
      {children}
      {hint && <div className="hint">{hint}</div>}
    </div>
  );
}

export function Switch({ checked, onChange, children }) {
  return (
    <label className="switch">
      <input type="checkbox" checked={!!checked} onChange={(e) => onChange(e.target.checked)} />
      <span className="track" />
      <span>{children}</span>
    </label>
  );
}

export function Seg({ value, options, onChange }) {
  return (
    <div className="seg">
      {options.map(([v, label]) => (
        <button key={v} className={value === v ? "active" : ""} onClick={() => onChange(v)}>{label}</button>
      ))}
    </div>
  );
}

export function Empty({ title, sub }) {
  return <div className="empty"><div className="et">{title}</div>{sub && <div className="es">{sub}</div>}</div>;
}

export function Stat({ label, value, sub }) {
  return <div className="stat"><div className="sl">{label}</div><div className="sv">{value}</div><div className="sx">{sub}</div></div>;
}

export function Notice({ kind = "info", children }) {
  return <div className={`notice ${kind}`}>{children}</div>;
}

export function Loading({ text }) {
  return <div><div className="loadbar"><i /></div>{text && <div className="sm faint" style={{ marginTop: 8 }}>{text}</div>}</div>;
}

/* ------------------------------------------------------------------ 提示 */
const ToastCtx = createContext(() => {});
export const useToast = () => useContext(ToastCtx);

function ToastItem({ item, dismiss }) {
  const { id, msg, kind } = item;
  const error = kind === "err";
  useEffect(() => {
    if (error) return;
    const timer = setTimeout(() => dismiss(id), 2500);
    return () => clearTimeout(timer);
  }, [dismiss, error, id]);
  return (
    <div className={kind ? `toast ${kind}` : "toast"} role={error ? "alert" : "status"}>
      <span aria-hidden="true">{kind === "ok" ? "✓" : error ? "!" : "›"}</span>
      <span>{msg}</span>
      {error && <button type="button" className="toast-close" aria-label={tf("关闭提示", "Dismiss notification")}
        onMouseDown={event => event.preventDefault()} onClick={() => dismiss(id)}>
        <svg aria-hidden="true" width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5">
          <path d="m3 3 10 10M13 3 3 13" />
        </svg>
      </button>}
    </div>
  );
}

export function ToastHost({ children }) {
  const [items, setItems] = useState([]);
  const next = useRef(0);
  const dismiss = useCallback(id => setItems(xs => xs.filter(x => x.id !== id)), []);
  const push = useCallback((message, kind) => {
    const item = { id: ++next.current, msg: String(message), kind };
    setItems(xs => {
      if (kind === "err" && xs.some(x => x.kind === kind && x.msg === item.msg)) return xs;
      return [item, ...xs.filter(x => x.kind !== kind || x.msg !== item.msg)];
    });
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts newsroom-notices">
        {items.map(item => <ToastItem key={item.id} item={item} dismiss={dismiss} />)}
      </div>
    </ToastCtx.Provider>
  );
}

/* ------------------------------------------------------------------ 弹窗 */
export function Modal({ title, children, onClose, footer }) {
  return (
    <div className="modal-bg" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="modal">
        <div className="mh"><span>{title}</span><div className="spacer" /><Btn kind="ghost" sm onClick={onClose}>✕</Btn></div>
        <div className="mb">{children}</div>
        {footer && <div className="mf">{footer}</div>}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ 工具 */
export const num = (n) => (n == null ? 0 : n).toLocaleString();
export const clip = (s, n) => { const x = String(s || "").replace(/\s+/g, " ").trim(); return x.length > n ? x.slice(0, n) + "…" : x; };
export const chars = (s) => (s || "").replace(/\s/g, "").length;

export function relTime(v) {
  if (!v) return t("从未");
  const d = new Date(v);
  if (isNaN(d)) return String(v).slice(0, 16).replace("T", " ");
  const s = (Date.now() - d.getTime()) / 1000;
  if (s < 60) return t("刚刚");
  if (s < 3600) return tf("{n} 分钟前", "{n}m ago", { n: Math.floor(s / 60) });
  if (s < 86400) return tf("{n} 小时前", "{n}h ago", { n: Math.floor(s / 3600) });
  return tf("{n} 天前", "{n}d ago", { n: Math.floor(s / 86400) });
}

export function fmtDate(v) {
  if (!v) return "—";
  const d = new Date(v);
  if (isNaN(d)) return String(v).slice(0, 16).replace("T", " ");
  return d.toISOString().slice(0, 16).replace("T", " ");
}

export function useAsync(fn, deps) {
  const [state, setState] = useState({ loading: true, data: null, error: null });
  const run = useCallback(async () => {
    setState((s) => ({ ...s, loading: true, error: null }));
    try { setState({ loading: false, data: await fn(), error: null }); }
    catch (e) { setState({ loading: false, data: null, error: e.message }); }
  }, deps || []); // eslint-disable-line react-hooks/exhaustive-deps
  React.useEffect(() => { run(); }, [run]);
  return useMemo(() => ({ ...state, reload: run }), [state, run]);
}
