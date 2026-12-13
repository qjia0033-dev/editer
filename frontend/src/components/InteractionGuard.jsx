import { useLayoutEffect } from "react";
import "./InteractionGuard.css";

const SINGLE_LINE = new Set(["text", "search", "url", "tel", "email", "password", "number"]);

function textField(target) {
  if (target instanceof HTMLInputElement) return SINGLE_LINE.has(target.type) ? target : null;
  if (target instanceof HTMLTextAreaElement) return target;
  if (target instanceof HTMLElement && target.isContentEditable) return target.closest("[contenteditable]");
  return null;
}

// 在 React 的委托事件之前处理 Enter。输入法状态只属于正在编辑的字段。
export function useInteractionGuard() {
  useLayoutEffect(() => {
    const composing = new WeakSet();
    const finishedAt = new WeakMap();
    let implicitForm = null;

    function start(event) {
      const field = textField(event.target);
      if (field) composing.add(field);
    }
    function end(event) {
      const field = textField(event.target);
      if (!field) return;
      composing.delete(field);
      finishedAt.set(field, performance.now());
    }
    function blur(event) {
      const field = textField(event.target);
      if (field) composing.delete(field);
    }
    function release() {
      implicitForm = null;
    }
    function keydown(event) {
      release();
      const field = textField(event.target);
      if (!field || !(event.key === "Enter" || event.code === "Enter" ||
          event.code === "NumpadEnter" || event.keyCode === 13)) return;

      const inIME = event.isComposing || event.keyCode === 229 || event.which === 229 || composing.has(field);
      const ended = finishedAt.get(field);
      if (!inIME && !event.shiftKey && !(ended !== undefined && performance.now() - ended < 500)) return;

      // 不取消输入法选字和文本框原生换行，但不让应用把同一次 Enter 当作提交。
      event.stopPropagation();
      if (field instanceof HTMLInputElement) {
        if (inIME) implicitForm = field.form;
        else event.preventDefault();
      }
    }
    function submit(event) {
      // 部分浏览器会为输入法 Enter 额外派发一次隐式表单提交。
      if (event.target !== implicitForm) return;
      event.stopPropagation();
      event.preventDefault();
      release();
    }
    function click(event) {
      // 键盘产生的隐式点击 detail 为 0；主动点击和程序显式点击照常执行。
      if (event.detail > 0 || !event.isTrusted) release();
    }

    const events = { compositionstart: start, compositionend: end, blur, keydown, keyup: release,
      pointerdown: release, click, submit };
    for (const [name, listener] of Object.entries(events)) document.addEventListener(name, listener, true);
    window.addEventListener("blur", release);
    return () => {
      for (const [name, listener] of Object.entries(events)) document.removeEventListener(name, listener, true);
      window.removeEventListener("blur", release);
    };
  }, []);
}
