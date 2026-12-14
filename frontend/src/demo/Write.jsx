import React,{useState,useEffect,useMemo} from "react";
import {useApp} from "../App.jsx";
import {Cover} from "../pages/Desk.jsx";
import {Btn,Icon,useToast} from "../components/ui.jsx";
import {examples,submitPreview} from "./data.js";
import {formats,styles,bySource} from "./StyleBook.js";
import {compose,matchStyle} from "./StyleMatch.js";
import "./StyleDemo.css";

function StorySelect({story, choices, onSelect}) {
  return <div className="story-picker">
    <h2>{story.title}</h2>
    <svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="m5 9 7 7 7-7"/></svg>
    <select aria-label="选择来稿" value={story.id} onChange={e=>onSelect(e.target.value)}>
      {choices.map(item=><option value={item.id} key={item.id}>{item.title}</option>)}
    </select>
  </div>;
}

function Source({story,choices,onSelect}) {
  const {navigate}=useApp();
  const [expanded,setExpanded]=useState(false);
  return (
    <section className="write-source" aria-label="来稿原文">
      <div className="write-meta"><b>RSS 来稿</b><span>{story.source}</span></div>
      <StorySelect story={story} choices={choices} onSelect={onSelect}/>
      <button type="button" className="toggle-original" aria-expanded={expanded} aria-controls="story-original"
        onClick={()=>setExpanded(!expanded)}>
        {expanded?"收起原文":"展开原文"}<Icon.down size={15}/>
      </button>
      <div id="story-original" className="original-text">
        <Cover id={story.id} small />
        <p>{story.full_text}</p>
        <button type="button" className="ink-link" onClick={()=>navigate("library",{articleId:story.id})}>在文章库查看 <Icon.arrow size={17}/></button>
      </div>
    </section>
  );
}

function Draft({story,initialStyle,bindOnOpen,keep}) {
  const [submitting,setSubmitting]=useState(false);
  const {core,reload,navigate}=useApp();
  const toast=useToast();
  const [bound,setBound]=useState(()=>bindOnOpen ? initialStyle : bySource.get(story.source));
  useEffect(()=>{
    if(bindOnOpen) bySource.set(story.source,initialStyle);
  },[bindOnOpen,story.source,initialStyle]);
  const [style,setStyle]=useState(initialStyle || bound || "brief");
  const plan=formats[story.id];
  const [focus,setFocus]=useState(()=>plan.facts.filter((_,i)=>keep?.[i]!=="0").map(([key])=>key));
  const match=useMemo(()=>matchStyle(story.full_text,style)[0],[story,style]);
  const preview=compose(story.id,style,focus);
  const draft=core.drafts?.drafts.find(d=>d.article_id===story.id);

  function bind() {
    if(bound===style) {
      bySource.delete(story.source); setBound(undefined);
    } else {
      bySource.set(story.source,style);setBound(style);
    }
  }
  async function review(){
    if (draft && !window.confirm("这篇来稿已有草稿。用当前版本替换后送审？")) return;
    setSubmitting(true);
    try{
      const runId=submitPreview(story.id,preview,styles[style].label+" · "+styles[style].guide,match?.text);
      await reload();
      navigate("pipeline",{runId});
    }catch(e){toast(e.message,"err");setSubmitting(false);}
  }
  return (
    <section className="write-output" aria-label="改写设置与初稿">
      <div className="write-meta"><b>写作风格</b>
        <button type="button" className="bind-style" onClick={bind} aria-describedby="binding-desc">
          <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" aria-hidden="true">
            {bound===style?<path d="m5 12 5 5 9-10"/>:<path d="M10 13a4 4 0 0 0 6 .4l4-4a4 4 0 1 0-5.6-5.6L12 6m2 5a4 4 0 0 0-6-.4l-4 4a4 4 0 1 0 5.6 5.6L12 18"/>}
          </svg>
          {bound===style?"解除绑定":bound?"更新来源绑定":"绑定到此来源"}
        </button>
      </div>
      <div id="binding-desc" role="status">
        {bound ? story.source+"默认用「"+styles[bound].label+"」。" : "绑定后，"+story.source+"的新稿也会用这个风格。"}
      </div>
      <div className="style-switch" role="group" aria-label="写作风格">
        {Object.entries(styles).map(([key,s])=><button key={key} aria-pressed={style===key} onClick={()=>setStyle(key)}>{s.label}</button>)}
      </div>
      <div className="match-explain">
        <div>{styles[style].guide}</div>
        {match && <details><summary>匹配范文</summary><blockquote>{match.text}</blockquote></details>}
      </div>
      <fieldset><legend>保留内容</legend>
        {plan.facts.map(([key])=><label key={key}><input type="checkbox" checked={focus.includes(key)} onChange={e=>{
          setFocus(e.target.checked?[...focus,key]:focus.filter(x=>x!==key));
        }}/>{key}</label>)}
      </fieldset>
      <div className="draft-output" aria-live="polite" aria-atomic="true">
        <div className="draft-caption"><b>初稿预览</b><span>{styles[style].label}</span></div>
        <h2 key={style}>{preview.title}</h2>
        <p>{preview.content}</p>
      </div>
      <div className="write-actions">
        {draft && draft.status!=="draft" ? <Btn onClick={()=>navigate("review",{selectedId:draft.id,tab:draft.status})}>查看已处理稿件</Btn>:
          <Btn busy={submitting} kind="primary" onClick={review}>生成初稿 <Icon.arrow size={18}/></Btn>}
        <span>{draft && draft.status!=="draft" ? "这篇已有审核记录" : "生成后进入审稿台"}</span>
      </div>
    </section>
  );
}

export default function Write({initialWrite}){
  const {core,navigate,takeHandoff}=useApp();
  const [state,setState]=useState(initialWrite);
  useEffect(()=>{const next=takeHandoff();if(next)setState(next);},[takeHandoff]);
  const available=examples.filter(e=>core.articles?.articles.some(a=>a.id===e.id && a.status!=="ignored"));
  if(!core.articles) return <p role="status">正在打开文章库…</p>;
  if(!available.length) return <div className="write-actions">没有可改写的稿件。<Btn onClick={()=>navigate("library")}>打开文章库</Btn></div>;
  const start=available.findIndex(item=>item.id==="night");
  const choices=start>0 ? [...available.slice(start),...available.slice(0,start)] : available;
  const pos=state?.articleId ? choices.findIndex(item=>item.id===state.articleId) : 0;
  if(pos<0) return <div className="write-actions">这篇来稿已移出待改列表。<Btn onClick={()=>navigate("library")}>打开文章库</Btn></div>;
  const article=choices[pos];
  const change=id=>setState({articleId:id});
  const turn=offset=>change(choices[(pos+offset+choices.length)%choices.length].id);
  return <div className="write-main">
    <div className="write-toolbar">
      <h1>改写台</h1>
      <div className="write-pager">
        <span><b>{String(pos+1).padStart(2,"0")}</b> / {String(choices.length).padStart(2,"0")}</span>
        <button type="button" aria-label="上一篇来稿" disabled={choices.length===1} onClick={()=>turn(-1)}><Icon.arrow size={18}/></button>
        <button type="button" aria-label="下一篇来稿" disabled={choices.length===1} onClick={()=>turn(1)}><Icon.arrow size={18}/></button>
      </div>
      <div className="write-tools">
        <span className="compact-source">{article.source}</span>
        <button type="button" className="ink-link" onClick={()=>navigate("sources")}>RSS 来源</button>
        <button type="button" className="ink-link" onClick={()=>navigate("library")}>
          <svg width="17" height="17" viewBox="0 0 24 24" stroke="currentColor" fill="none" strokeWidth="1.7" strokeLinecap="round" aria-hidden="true"><path d="M2 7h4m4 0h12M2 17h12m4 0h4"/><circle cx="8" cy="7" r="2.4"/><circle cx="16" cy="17" r="2.4"/></svg>
          筛选来稿
        </button>
      </div>
    </div>
    <div className="rewrite-spread">
      <Source story={article} choices={choices} onSelect={change} />
      <Draft key={article.id+":"+(state?.style||"")} story={article} initialStyle={state?.style} bindOnOpen={state?.bindOnOpen} keep={state?.keep} />
    </div>
  </div>;
}
