import React,{useState,useEffect,useMemo} from "react";
import {useApp} from "../App.jsx";
import {Cover} from "../pages/Desk.jsx";
import {Btn,useToast} from "../components/ui.jsx";
import {examples,submitPreview} from "./data.js";
import {formats,styles,bySource} from "./StyleBook.js";
import {compose,matchStyle} from "./StyleMatch.js";
import "./StyleDemo.css";

function Story({story,initialStyle,bindOnOpen}) {
  const {core,reload,navigate}=useApp();
  const toast=useToast();
  const [bound,setBound]=useState(()=>bindOnOpen ? initialStyle : bySource.get(story.source));
  useEffect(()=>{
    if(bindOnOpen) bySource.set(story.source,initialStyle);
  },[bindOnOpen,story.source,initialStyle]);
  const [style,setStyle]=useState(initialStyle || bound || "brief");
  const plan=formats[story.id];
  const [focus,setFocus]=useState(()=>plan.facts.map(([key])=>key));
  const match=useMemo(()=>matchStyle(story.full_text,style)[0],[story,style]);
  const preview=compose(story.id,style,focus);
  const draft=core.drafts?.drafts.find(d=>d.article_id===story.id);

  function bind() {
    if(bound===style) {
      bySource.delete(story.source); setBound(undefined);
      toast("已解除来源绑定","ok");
    } else {
      bySource.set(story.source,style);setBound(style);
      toast("本次演示中，"+story.source+"的新稿将沿用"+styles[style].label,"ok");
    }
  }
  async function review(){
    if (draft && !window.confirm("这篇来稿已有草稿。用当前版本替换后送审？")) return;
    try{
      const runId=submitPreview(story.id,preview,styles[style].label+" · "+styles[style].guide,match?.text);
      await reload();
      navigate("pipeline",{runId});
    }catch(e){toast(e.message,"err");}
  }
  return <div className="rewrite-spread">
    <section className="write-source" aria-label="来稿原文">
      <div className="write-meta"><b>RSS 来稿</b><span>{story.source}</span></div>
      <h2>{story.title}</h2>
      <Cover id={story.id} small />
      <p>{story.full_text}</p>
      <button className="ink-link" onClick={()=>navigate("library",{articleId:story.id})}>查看原始来稿 ↗</button>
    </section>
    <section className="write-output" aria-label="改写设置与初稿">
      <div className="write-meta"><b>写作风格</b>
        <button type="button" className="ink-link" onClick={bind}>{bound===style?"解除绑定":bound?"更新来源绑定":"绑定到此来源"}</button>
      </div>
      <div className="style-switch" role="group" aria-label="写作风格">
        {Object.entries(styles).map(([key,s])=><button key={key} aria-pressed={style===key} onClick={()=>{setStyle(key);}}>{s.label}</button>)}
      </div>
      <div className="match-explain">
        <div>{styles[style].guide}</div>
        {bound && <div>来源默认用「{styles[bound].label}」</div>}
        {match && <details key={style}><summary>查看匹配范文</summary><blockquote>{match.text}</blockquote></details>}
      </div>
      <fieldset><legend>正文还要写什么？</legend>
        {plan.facts.map(([key])=><label key={key}><input type="checkbox" checked={focus.includes(key)} onChange={e=>{
          setFocus(e.target.checked?[...focus,key]:focus.filter(x=>x!==key));
        }}/>{key}</label>)}
      </fieldset>
      <div className="draft-output" aria-live="polite">
        <span>改写预览　/　{styles[style].label}</span>
        <h2>{preview.title}</h2>
        <p>{preview.content}</p>
      </div>
      <div className="write-actions">
        {draft && draft.status!=="draft" ? <Btn onClick={()=>navigate("review",{selectedId:draft.id,tab:draft.status})}>查看已处理稿件</Btn>:
          <Btn kind="primary" onClick={review}>生成初稿</Btn>}
        <span>示例改写 · 生成后进入审稿台</span>
      </div>
    </section>
  </div>;
}

export default function Write({initialWrite}){
  const {core,navigate,takeHandoff}=useApp();
  const [state,setState]=useState(initialWrite);
  useEffect(()=>{const next=takeHandoff();if(next)setState(next);},[takeHandoff]);
  const available=examples.filter(e=>core.articles?.articles.some(a=>a.id===e.id && a.status!=="ignored"));
  const article=state?.articleId ? available.find(e=>e.id===state.articleId) : available.find(e=>e.id==="night")||available[0];
  if(!core.articles) return <p role="status">正在打开文章库…</p>;
  if(!article) return <div className="write-actions">请在文章库选择一篇可用稿件。<Btn onClick={()=>navigate("library")}>打开文章库</Btn></div>;
  return <div className="write-main">
    <div className="write-toolbar">
      <h1>改写台</h1>
      <select aria-label="选择来稿" value={article.id} onChange={e=>setState({articleId:e.target.value})}>
        {available.map(e=><option value={e.id} key={e.id}>{e.title}</option>)}
      </select>
      <button className="ink-link" onClick={()=>navigate("sources")}>RSS 来源</button>
      <button className="ink-link" onClick={()=>navigate("library")}>筛选来稿</button>
    </div>
    <Story key={article.id+":"+(state?.style||"")} story={article} initialStyle={state?.style} bindOnOpen={state?.bindOnOpen} />
  </div>;
}
