import React,{useEffect,useMemo,useRef,useState} from "react";
import {useApp} from "../App.jsx";
import {Btn,Icon,useToast} from "../components/ui.jsx";
import {PasteStory} from "./DraftTools.jsx";
import {addSample,matchStyle,mySamples,removeSample,sampleLength,sampleLimit} from "./StyleMatch.js";
import {styles} from "./StyleBook.js";
import "./StyleDemo.css";
import {MatchEvidence} from "./MatchEvidence.jsx";

// Keep work in this page only. Returning from the desk restores the selected library.
let previous={style:"brief",id:"night",text:""};
const unfinished=new Map();

function SampleEditor({style,samples,onChange}) {
  const [value,setValue]=useState(unfinished.get(style)||"");
  const [open,setOpen]=useState(Boolean(value));
  const [error,setError]=useState("");
  const [removed,setRemoved]=useState("");
  const opener=useRef(null);
  const field=useRef(null);
  const toast=useToast();
  const name=styles[style].label;

  function update(next) {
    setValue(next);
    if(next) unfinished.set(style,next);
    else unfinished.delete(style);
    setError("");
  }
  function save(event) {
    event.preventDefault();
    try {addSample(style,value);}
    catch(e) {setError(e.message);field.current.focus();return;}
    update("");
    setOpen(false);
    setRemoved("");
    onChange();
    toast("已加入「"+name+"」");
    opener.current.focus();
  }
  function remove(text) {
    removeSample(style,text);
    setRemoved(text);
    setError("");
    onChange();
  }
  function undo() {
    addSample(style,removed);
    setRemoved("");
    setError("");
    onChange();
  }
  return <>
    <div className="sample-tools">
      <span>范文只参考写法，事实以来稿为准。</span>
      <button type="button" className="ink-link" ref={opener} aria-expanded={open}
        aria-controls="sample-editor" onClick={()=>setOpen(!open)}>
        {open?"收起":samples.length?"我的范文 ("+samples.length+")":"添加范文"}<Icon.down size={14}/>
      </button>
    </div>
    <div id="sample-editor" hidden={!open}>
      <form onSubmit={save}>
        <label htmlFor="sample-text">添加到「{name}」</label>
        <textarea id="sample-text" ref={field} rows={3} value={value} aria-describedby="sample-help sample-error"
          placeholder="粘贴一段想参考的文字" aria-invalid={!!error} onChange={e=>update(e.target.value)}/>
        <div className="sample-status" id="sample-help">
          <span>只在本页使用，刷新后清空。</span>
          <span>{value.length} / {sampleLength}</span>
        </div>
        <div id="sample-error" role="alert">{error}</div>
        <div className="sample-save">
          <Btn type="submit">保存范文</Btn>
          <span>{samples.length} / {sampleLimit} 篇</span>
        </div>
      </form>
      {removed && <div className="sample-status" role="status">
        <span>已移除一篇范文</span>
        <button className="ink-link" type="button" onClick={undo}>撤销移除</button>
      </div>}
      {samples.map((text,i)=><div key={text} className="saved-sample">
        <div>{text}</div>
        <button className="ink-link" type="button" aria-label={"移除第 "+(i+1)+" 篇范文"} onClick={()=>remove(text)}>
          <Icon.trash size={16}/>移除
        </button>
      </div>)}
    </div>
  </>;
}

function StyleResults({input,style}) {
  const [samples,setSamples]=useState(()=>mySamples(style));
  const matches=useMemo(()=>matchStyle(input,style),[input,style,samples]);
  return <>
    <h2>{styles[style].guide}</h2>
    <SampleEditor style={style} samples={samples} onChange={()=>setSamples(mySamples(style))}/>
    <div aria-live="polite">
      {matches.length ? matches.map(match=><MatchEvidence key={match.text} match={match} input={input}/>) :
        <p>{input.trim()?"没有相近的范文。可以自己添加一篇，或换个风格库。":"请输入要匹配的文字。"}</p>}
    </div>
  </>;
}

export default function Voice(){
  const {core,navigate,takeHandoff}=useApp();
  const [adding,setAdding]=useState(false);
  const [style,setStyle]=useState(previous.style);
  const [id,setId]=useState(previous.id);
  const [text,setText]=useState(previous.text);
  useEffect(()=>{
    const next=takeHandoff();
    if(next?.articleId) setId(next.articleId);
    if(Object.hasOwn(styles,next?.style)) setStyle(next.style);
  },[takeHandoff]);
  useEffect(()=>{previous={style,id,text};},[style,id,text]);
  const articles=core.articles?.articles.filter(a=>a.status!=="ignored") || [];
  const article=articles.find(e=>e.id===id);
  const input=article?article.full_text:text.length>3000?"":text;
  return <><section className="matcher">
    <div className="match-input">
      <div className="sample-tools">
        <label htmlFor="pick-article">用哪篇来稿找范文？</label>
        {article && <button type="button" className="ink-link" onClick={()=>setId("")}><Icon.pen size={15}/>粘贴来稿</button>}
      </div>
      <select value={article?id:""} id="pick-article" onChange={e=>setId(e.target.value)}>
        <option value="">粘贴自己的文字</option>
        {articles.map(e=><option key={e.id} value={e.id}>{e.title}</option>)}
      </select>
      {article?<p>{input}</p>:<>
        <textarea value={text} rows={5} aria-label="粘贴自己的文字" placeholder="粘贴来稿，立即查找相近的范文" onChange={e=>setText(e.target.value)} />
        <div className="sample-status"><span>{text.length>3000?"超过 3000 字，请缩短来稿。":"在本页匹配，刷新后清空。"}</span><span>{text.length} / 3000</span></div>
      </>}
    </div>
    <div className="match-results">
      <div className="style-switch" role="group" aria-label="选择风格库">
        {Object.entries(styles).map(([key,s])=><button key={key} aria-pressed={style===key} onClick={()=>setStyle(key)}>{s.label}</button>)}
      </div>
      <StyleResults key={style} input={input} style={style}/>
      <div className="write-actions">
        {article?<><Btn kind="primary" onClick={()=>navigate("write",{articleId:id,style})}>用这个风格改写</Btn>
          <button type="button" className="ink-link" onClick={()=>navigate("library",{articleId:id})}>查看原始来稿</button></>:
          <Btn kind="primary" disabled={!input.trim()} onClick={()=>setAdding(true)}>带到改写台</Btn>}
      </div>
    </div>
  </section>
    {adding && <div className="write-main"><PasteStory body={text} onClose={()=>setAdding(false)} onAdded={articleId=>{previous={style,id:articleId,text:""};navigate("write",{articleId,style})}}/></div>}
  </>;
}
