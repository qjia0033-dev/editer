import React, { useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { tf } from "../i18n.js";
import "./DeskSplit.css";

const MOBILE = "(max-width: 800px)";
const MIN_PANE = 320;
const FOLD_EDGE = 160;
const clampWidth = (left, width) => Math.max(MIN_PANE, Math.min(width - MIN_PANE, left));

// A fold retains the last committed ratio, including null (the responsive editorial default).
function layoutAt(left, width, start) {
  if (left <= FOLD_EDGE) return { ...start, folded: "article" };
  if (left >= width - FOLD_EDGE) return { ...start, folded: "notes" };
  return { ratio: clampWidth(left, width) / width, folded: null };
}

export default function DeskSplit({ children, preview, revealOn }) {
  const root = useRef(null);
  const handle = useRef(null);
  const drag = useRef(null);
  const [compact, setCompact] = useState(() => window.matchMedia(MOBILE).matches);
  const [saved, setSaved] = useState({ ratio: null, folded: null });
  const [pending, setPending] = useState(null);
  const [measured, setMeasured] = useState(0);
  const [article, notes] = React.Children.toArray(children);
  const enabled = !preview && !compact && !!notes;
  const { ratio, folded } = pending || saved;
  const percent = folded === "article" ? 0 : folded === "notes" ? 100 : measured;
  const restoreLabel = folded === "article" ? tf("展开稿件", "Show story") : tf("展开核对面板", "Show checks");
  const hint = tf("拖动调整宽度，双击均分，拖到边缘收起，按 Esc 取消拖动",
    "Drag to resize, double-click to split evenly, drag to an edge to collapse, Esc to cancel");

  useLayoutEffect(() => {
    const media = window.matchMedia(MOBILE);
    const change = () => setCompact(media.matches);
    media.addEventListener("change", change);
    return () => media.removeEventListener("change", change);
  }, []);

  // No temporary drag coordinates outlive this view, including on mobile or in preview.
  useLayoutEffect(() => {
    setPending(null);
    if (!enabled) return;
    const container = root.current;
    const pane = container.querySelector(".desk-article");
    const measure = () => {
      const width = container.getBoundingClientRect().width;
      if (width) setMeasured(Math.round(100 * pane.getBoundingClientRect().width / width));
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(container);
    observer.observe(pane);
    return () => {
      observer.disconnect();
      drag.current?.dispose();
    };
  }, [enabled, revealOn]);

  useLayoutEffect(() => {
    setSaved(previous => previous.folded ? { ...previous, folded: null } : previous);
  }, [compact, revealOn]);

  function restore() {
    setSaved({ ratio: saved.ratio, folded: null });
    handle.current?.focus({ preventScroll: true });
  }

  function begin(event) {
    if (!event.isPrimary || event.button !== 0 || drag.current) return;
    const target = event.currentTarget;
    const { pointerId, clientX } = event;
    const width = root.current.getBoundingClientRect().width;
    const start = folded ? (folded === "notes" ? width : 0)
      : root.current.querySelector(".desk-article").getBoundingClientRect().width;
    // Keep the grab offset when the pointer starts on either edge of the 24px target.
    const position = x => x === clientX ? saved : layoutAt(start + x - clientX, width, saved);
    const controller = new AbortController();
    const opts = { capture: true, signal: controller.signal };
    function dispose() {
      controller.abort();
      drag.current = null;
      if (target.hasPointerCapture(pointerId)) target.releasePointerCapture(pointerId);
    }
    function cancel() {
      dispose();
      setPending(null);
    }
    target.focus({ preventScroll: true });
    target.setPointerCapture(pointerId);
    drag.current = { dispose };
    setPending(saved);
    window.addEventListener("pointermove", e => {
      if (e.pointerId === pointerId) setPending(position(e.clientX));
    }, opts);
    window.addEventListener("pointerup", e => {
      if (e.pointerId !== pointerId) return;
      dispose();
      setSaved(position(e.clientX));
      setPending(null);
    }, opts);
    window.addEventListener("pointercancel", e => {
      if (e.pointerId === pointerId) cancel();
    }, opts);
    target.addEventListener("lostpointercapture", e => {
      if (e.pointerId === pointerId) cancel();
    }, opts);
    window.addEventListener("keydown", e => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        cancel();
      } else if (e.key === "Tab") cancel();
    }, opts);
    for (const type of ["blur", "resize", "pagehide"]) {
      window.addEventListener(type, cancel, { signal: controller.signal });
    }
    document.addEventListener("visibilitychange", () => { if (document.hidden) cancel(); }, opts);
  }

  function resizeByKey(event) {
    if (drag.current || event.altKey || event.ctrlKey || event.metaKey || event.nativeEvent.isComposing) return;
    const { key } = event;
    if (!["ArrowLeft", "ArrowRight", "Home", "End", "Enter", " "].includes(key)) return;
    event.preventDefault();
    if (key === "Home" || key === "End") {
      setSaved({ ratio, folded: key === "Home" ? "article" : "notes" });
    } else if (key === "Enter" || key === " ") {
      if (folded) restore();
      else setSaved({ ratio, folded: "notes" });
    } else if (folded) {
      if ((key === "ArrowLeft") === (folded === "notes")) restore();
    } else {
      const width = root.current.getBoundingClientRect().width;
      const left = root.current.querySelector(".desk-article").getBoundingClientRect().width;
      const delta = (key === "ArrowLeft" ? -1 : 1) * (event.shiftKey ? 64 : 16);
      setSaved({ ratio: clampWidth(left + delta, width) / width, folded: null });
    }
  }

  return (
    <div ref={root} className={enabled ? "desk-columns desk-split" : "desk-columns"}
      data-folded={enabled && folded || undefined} data-dragging={enabled && pending ? "true" : undefined}
      data-resized={enabled && ratio != null ? "true" : undefined}
      style={enabled && ratio != null ? { "--split-left": ratio * 100 + "%" } : undefined}
      onClickCapture={e => {
        if (folded === "notes" && e.target.closest(".see-note")) setSaved({ ratio, folded: null });
      }}>
      {article}
      {notes}
      {enabled && <div ref={handle} role="separator" tabIndex={0} className="desk-splitter"
        aria-orientation="vertical" aria-label={tf("调整稿件与核对面板宽度", "Resize story and checks")}
        aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}
        aria-valuetext={tf("稿件 {n}%，核对面板 {m}%", "Story {n}%, checks {m}%", { n: percent, m: 100 - percent })}
        aria-keyshortcuts="ArrowLeft ArrowRight Home End Enter" title={hint}
        onPointerDown={begin} onKeyDown={resizeByKey}
        onDoubleClick={() => setSaved({ ratio: 0.5, folded: null })} />}
      {enabled && folded && !pending && <div className="desk-split-edge">
        <button type="button" className="desk-split-restore" onClick={restore} title={restoreLabel} aria-label={restoreLabel}>
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
            <path d={folded === "article" ? "M7 4l6 6-6 6" : "M13 4l-6 6 6 6"}/>
          </svg>
        </button>
      </div>}
      {enabled && pending && createPortal(<div className="desk-split-mask" aria-hidden="true" />, document.body)}
    </div>
  );
}
