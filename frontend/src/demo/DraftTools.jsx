import React, {useLayoutEffect, useRef, useState} from "react";
import {Btn, chars, Icon} from "../components/ui.jsx";
import {useApp} from "../App.jsx";
import {addPastedArticle} from "./data.js";
import {styles} from "./StyleBook.js";
import {checkDraft} from "./checks.js";
import "./DraftTools.css";

function Sheet({name, title, onClose, children}) {
  const ref=useRef(null);
  useLayoutEffect(()=>{
    const dialog=ref.current;
    dialog.showModal();
    dialog.querySelector("h2").focus();
    return ()=>dialog.close();
  },[]);
  return <dialog ref={ref} className={"draft-sheet "+name} aria-labelledby="sheet-title"
    onCancel={e=>{e.preventDefault();onClose()}}>
    <div className="sheet-head">
      <h2 id="sheet-title" tabIndex="-1">{title}</h2>
      <button type="button" onClick={onClose} aria-label="关闭">
        <svg width="23" height="23" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.6" aria-hidden="true"><path d="M5 5l14 14M19 5 5 19"/></svg>
      </button>
    </div>
    {children}
  </dialog>;
}

export function Compare({story, current, versions, onChoose, onClose}) {
  return <Sheet name="compare-sheet" title="同一篇来稿，三种写法" onClose={onClose}>
    <div className="sheet-scroll">
      <div className="compare-origin">{story.source}　/　{story.title}</div>
      <div className="version-list">
        {Object.entries(styles).map(([key,{label,guide}])=>{
          const version=versions[key];
          return <article key={key}>
            <header><b>{label}</b><span>{version.edited?"已改 · ":""}{chars(version.content)} 字</span></header>
            <small>{guide}</small>
            <h3>{version.headlineParts ? version.headlineParts.map(part=><span key={part}>{part}</span>) : version.title}</h3>
            <p>{version.content}</p>
            <Btn kind={key===current?"":"primary"} onClick={()=>onChoose(key)}
              aria-label={key===current?"返回当前版本":"采用"+label}>
              {key===current?<><Icon.check size={17}/>当前版本</>:<>用这版 <Icon.arrow size={17}/></>}
            </Btn>
          </article>;
        })}
      </div>
    </div>
  </Sheet>;
}

function NumberCheck({story, version}) {
  const {current_check:check}=checkDraft({...version,original:story.full_text,source_title:story.title});
  if (!version.title.trim() || !version.content.trim()) return <>请填好标题和正文。</>;
  return <>
    {check.new.length ? <strong>原文里没有 {check.new.join("、")}</strong> : "没有新增数字"}
    {check.dropped.length>0 && <div>这版没写 {check.dropped.join("、")}</div>}
  </>;
}

export function EditVersion({story, version, style, reference, onSave, onClose}) {
  const [title,setTitle]=useState(version.title);
  const [content,setContent]=useState(version.content);
  const changed=title!==version.title || content!==version.content;
  const finished={title:title.trim(),content:content.trim()};
  function cancel(){
    if(!changed || window.confirm("有修改还没保存。放弃这次修改？")) onClose();
  }
  return <Sheet name="edit-sheet" title={"编辑初稿 · "+styles[style].label} onClose={cancel}>
    <div className="sheet-scroll edit-columns">
      <aside>
        <h3>来稿原文</h3>
        <p>{story.full_text}</p>
        {reference && <><h3>范文 · 只参考写法</h3><p>{reference.text}</p></>}
      </aside>
      <div className="edit-fields">
        <label htmlFor="version-title">标题</label>
        <textarea id="version-title" rows="2" maxLength={180} value={title}
          onChange={e=>setTitle(e.target.value.replace(/[\r\n]+/g," "))}/>
        <label htmlFor="version-text">正文 <span>{chars(content)} 字</span></label>
        <textarea id="version-text" rows="7" maxLength={5000} value={content} onChange={e=>setContent(e.target.value)}/>
        <div role="status" className="version-check"><NumberCheck story={story} version={{title,content}}/></div>
      </div>
    </div>
    <div className="sheet-foot">
      <span>本页保留，刷新清空</span>
      <Btn onClick={cancel}>取消</Btn>
      <Btn kind="primary" disabled={!finished.title || !finished.content} onClick={()=>onSave(finished)}>保存修改</Btn>
    </div>
  </Sheet>;
}

export function PasteStory({body="",onClose,onAdded}){
  const {reload}=useApp();
  const [title,setTitle]=useState("");
  const [text,setText]=useState(body);
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  function cancel(){
    if(!busy && ((!title && text===body) || window.confirm("放弃还没添加的来稿？"))) onClose();
  }
  async function add(){
    setBusy(true);
    try {
      const id=addPastedArticle(title,text);
      await reload();
      onAdded(id);
    } catch(e) {
      setError(e.message);
      setBusy(false);
    }
  }
  return <Sheet name="paste-sheet" title="粘贴来稿" onClose={cancel}>
    <div className="sheet-scroll edit-fields">
      <p>先匹配范文，再对照原文手动改稿。</p>
      <label htmlFor="paste-title">来稿标题 <span>{title.length} / 180</span></label>
      <input id="paste-title" type="text" value={title} placeholder="给这篇来稿起个标题" onChange={e=>{setTitle(e.target.value);setError("")}}/>
      <label htmlFor="paste-text">来稿正文 <span>{text.length} / 3000</span></label>
      <textarea id="paste-text" rows="7" value={text} placeholder="粘贴一篇新闻或简报" onChange={e=>{setText(e.target.value);setError("")}}/>
      {error && <div className="paste-error" role="alert">{error}</div>}
    </div>
    <div className="sheet-foot">
      <span>仅本页可见，刷新清空</span>
      <Btn onClick={cancel} disabled={busy}>取消</Btn>
      <Btn kind="primary" busy={busy} disabled={!title.trim()||!text.trim()} onClick={add}>匹配范文</Btn>
    </div>
  </Sheet>;
}
