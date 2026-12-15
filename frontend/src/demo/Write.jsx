import React,{useState,useEffect,useMemo} from "react";
import {useApp} from "../App.jsx";
import {Cover} from "../pages/Desk.jsx";
import {Btn,Icon,useToast,chars} from "../components/ui.jsx";
import {submitPreview} from "./data.js";
import {formats,styles,bySource} from "./StyleBook.js";
import {compose,matchStyle} from "./StyleMatch.js";
import {checkDraft} from "./checks.js";
import {MatchEvidence} from "./MatchEvidence.jsx";
import "./StyleDemo.css";
import {Compare, EditVersion, PasteStory} from "./DraftTools.jsx";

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
      <div className="write-meta"><b>{story.pasted?"手动来稿":"RSS 来稿"}</b><span>{story.pasted?chars(story.full_text)+" 字":story.source}</span></div>
      <StorySelect story={story} choices={choices} onSelect={onSelect}/>
      <button type="button" className="toggle-original" aria-expanded={expanded} aria-controls="story-original"
        onClick={()=>setExpanded(!expanded)}>
        {expanded?"收起原文":"展开原文"}<Icon.down size={15}/>
      </button>
      <div id="story-original" className="original-text" data-pasted={story.pasted}>
        <Cover id={story.id} small />
        <p>{story.full_text}</p>
        <button type="button" className="ink-link" onClick={()=>navigate("library",{articleId:story.id})}>在文章库查看 <Icon.arrow size={17}/></button>
      </div>
    </section>
  );
}

// One working copy per article. A source default changes the starting style,
// never an editor's text. Reloading resets this demo along with its review queue.
const workingCopies=new Map();
let lastArticle;

function Draft({story,initialStyle,bindOnOpen,keep,compare}) {
  const [submitting,setSubmitting]=useState(false);
  const {core,reload,navigate}=useApp();
  const toast=useToast();
  const [bound,setBound]=useState(()=>bindOnOpen ? initialStyle : bySource.get(story.source));
  const saved=workingCopies.get(story.id);
  const plan=formats[story.id];
  const own=story.pasted;
  const [refs,setRefs]=useState(()=>saved?.refs || {});
  const [style,setStyle]=useState(()=>initialStyle || (saved?.bound===bound && saved?.style) || bound || "brief");
  const [focus,setFocus]=useState(()=>own ? [] : !keep && saved ? saved.focus : plan.facts.filter((_,i)=>keep?.[i]!=="0").map(([key])=>key));
  const [edits,setEdits]=useState(()=>saved?.edits || {});
  const [sheet,setSheet]=useState(compare ? "compare" : "");
  useEffect(()=>{
    if(bindOnOpen) bySource.set(story.source,initialStyle);
  },[bindOnOpen,story.source,initialStyle]);
  useEffect(()=>{
    lastArticle=story.id;
    workingCopies.set(story.id,{style,bound,focus,edits,refs});
  },[story.id,style,bound,focus,edits,refs]);
  const matches=useMemo(()=>matchStyle(story.full_text,style),[story,style]);
  const index=Math.max(0,matches.findIndex(m=>m.text===refs[style]));
  const match=matches[index];
  function moveMatch(by) {
    const next=matches[(index+by+matches.length)%matches.length];
    setRefs({...refs,[style]:next.text});
  }
  const versions=own ? null : Object.fromEntries(Object.keys(styles).map(key=>[key,
    edits[key] ? {...edits[key],edited:true} : {...compose(story.id,key,focus), headlineParts:plan.headlineParts?.[key]}]));
  const preview=own ? edits.personal || {title:story.title,content:story.full_text} : versions[style];
  const needsDraft=own && !preview.edited;
  const extra=checkDraft({...preview,original:story.full_text,source_title:story.title}).current_check.new;
  const draft=core.drafts?.drafts.find(d=>d.article_id===story.id);
  const locked=draft && draft.status!=="draft";

  function save(next){
    if(own) {
      setEdits({personal:{...next,edited:true}});
      setSheet("");
      return;
    }
    const base=compose(story.id,style,focus);
    const unchanged=base.title===next.title && base.content===next.content;
    setEdits({...edits,[style]:unchanged ? undefined : next});
    setSheet("");
  }
  function restore(){
    if(window.confirm("放弃这版的手动修改，恢复「"+styles[style].label+"」示例？")){
      setEdits({...edits,[style]:undefined});
    }
  }
  function bind() {
    if(bound===style) {
      bySource.delete(story.source); setBound(undefined);
      if(!preview.edited) setStyle("brief");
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
        {!own && <div className="style-tools">
        <button type="button" className="ink-link" aria-haspopup="dialog" onClick={()=>setSheet("compare")}>
          <svg width="17" height="17" viewBox="0 0 24 24" stroke="currentColor" fill="none" strokeWidth="1.7" aria-hidden="true"><rect x="2" y="4" width="20" height="16" rx="2"/><path d="M9 4v16m6-16v16"/></svg>
          对比三版
        </button>
        <button type="button" className="bind-style" onClick={bind} aria-describedby="binding-desc">
          <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" aria-hidden="true">
            {bound===style?<path d="m5 12 5 5 9-10"/>:<path d="M10 13a4 4 0 0 0 6 .4l4-4a4 4 0 1 0-5.6-5.6L12 6m2 5a4 4 0 0 0-6-.4l-4 4a4 4 0 1 0 5.6 5.6L12 18"/>}
          </svg>
          {bound===style?"解除绑定":bound?"更新来源绑定":"绑定到此来源"}
        </button>
        </div>}
      </div>
      {!own && <div id="binding-desc" role="status">
        {bound ? story.source+"默认用「"+styles[bound].label+"」。" : "绑定后，"+story.source+"的新稿沿用这个风格。"}
      </div>}
      <div className="style-switch" role="group" aria-label="写作风格">
        {Object.entries(styles).map(([key,s])=><button key={key} aria-pressed={style===key} onClick={()=>setStyle(key)}>{s.label}</button>)}
      </div>
      <div className="match-explain">
        <div>{styles[style].guide}</div>
        <details open={own || undefined}>
          <summary>匹配范文</summary>
          <div className="reference-panel">
          {match && <MatchEvidence match={match} input={story.full_text}/>}
          <div className="match-note">
            {matches.length>1?<span className="ref-pager">
              <button type="button" aria-label="上一篇范文" onClick={()=>moveMatch(-1)}><Icon.arrow/></button>
              <span aria-live="polite">{index+1} / {matches.length}</span>
              <button type="button" aria-label="下一篇范文" onClick={()=>moveMatch(1)}><Icon.arrow/></button>
            </span>:match?"参考写法，数字以来稿为准。":"没有相近的范文。"}
            <button type="button" className="ink-link" onClick={()=>navigate("voice",{articleId:story.id,style})}>去风格库 <Icon.arrow/></button>
          </div>
          </div>
        </details>
      </div>
      {own ? <div className="own-story"><p>切换风格只更换参考范文，正文由你改写。</p></div> : preview.edited?<div className="manual-mode">已编辑「{styles[style].label}」
        <button className="ink-link" type="button" onClick={restore}>恢复示例</button>
      </div>:<fieldset><legend>保留内容</legend>
        {plan.facts.map(([key])=><label key={key}><input type="checkbox" checked={focus.includes(key)} onChange={e=>{
          setFocus(e.target.checked?[...focus,key]:focus.filter(x=>x!==key));
        }}/>{key}</label>)}
      </fieldset>}
      {!needsDraft && <div className="draft-output">
        <div className="draft-caption">
          <b>{preview.edited?"我的初稿":"示例初稿"}</b>
          <div className="draft-tools">
            <span>{chars(preview.content)} 字</span>
            {!locked && <button className="ink-link" type="button" aria-haspopup="dialog" onClick={()=>setSheet("edit")}><Icon.pen size={16}/>编辑初稿</button>}
          </div>
        </div>
        <div aria-live="polite" aria-atomic="true">
          <h2 key={style}>{preview.title}</h2>
          <p className={preview.edited?"user-copy":undefined}>{preview.content}</p>
          {extra.length>0 && <div className="draft-check">原文里没有 {extra.join("、")}，请核对。</div>}
        </div>
      </div>}
      <div className="write-actions">
        {locked ? <Btn onClick={()=>navigate("review",{selectedId:draft.id,tab:draft.status})}>查看已处理稿件</Btn>:needsDraft ?
          <Btn kind="primary" onClick={()=>setSheet("edit")}><Icon.pen/>从原文起稿</Btn>:
          <Btn busy={submitting} kind="primary" onClick={review}>送到审稿台 <Icon.arrow size={18}/></Btn>}
        <span>{locked ? "这篇已有审核记录" : needsDraft?"":draft?"已有一版在审稿台":preview.edited?"本页已保留，刷新清空":"可以先改标题和正文"}</span>
      </div>
      {sheet==="compare" && <Compare story={story} current={style} versions={versions}
        onChoose={key=>{setStyle(key);setSheet("")}} onClose={()=>setSheet("")}/>}
      {sheet==="edit" && <EditVersion story={story} version={preview} style={style} reference={match} onSave={save} onClose={()=>setSheet("")}/>}
    </section>
  );
}

export default function Write({initialWrite}){
  const {core,navigate,takeHandoff}=useApp();
  const [paste,setPaste]=useState(!!initialWrite?.paste);
  const [state,setState]=useState(()=>{
    if(location.hash) return {style:"brief",...initialWrite};
    const previous=core.articles?.articles.find(a=>a.id===lastArticle && a.status!=="ignored");
    return previous ? {articleId:previous.id} : initialWrite;
  });
  useEffect(()=>{const next=takeHandoff();if(next)setState(next);},[takeHandoff]);
  const available=core.articles?.articles.filter(a=>a.status!=="ignored");
  const pasteForm=paste && <PasteStory onClose={()=>setPaste(false)} onAdded={articleId=>{setState({articleId});setPaste(false)}}/>;
  if(!core.articles) return <p role="status">正在打开文章库…</p>;
  if(!available.length) return <div className="write-main"><div className="write-actions">没有可改写的稿件。<Btn onClick={()=>navigate("library")}>打开文章库</Btn><Btn onClick={()=>setPaste(true)}>粘贴来稿</Btn></div>{pasteForm}</div>;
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
        <button type="button" className="ink-link" aria-haspopup="dialog" onClick={()=>setPaste(true)}><Icon.pen size={16}/>粘贴来稿</button>
        <button type="button" className="ink-link" onClick={()=>navigate("sources")}>RSS 来源</button>
        <button type="button" className="ink-link" onClick={()=>navigate("library")}>
          <svg width="17" height="17" viewBox="0 0 24 24" stroke="currentColor" fill="none" strokeWidth="1.7" strokeLinecap="round" aria-hidden="true"><path d="M2 7h4m4 0h12M2 17h12m4 0h4"/><circle cx="8" cy="7" r="2.4"/><circle cx="16" cy="17" r="2.4"/></svg>
          筛选来稿
        </button>
      </div>
    </div>
    {pasteForm}
    <div className="rewrite-spread">
      <Source story={article} choices={choices} onSelect={change} />
      <Draft key={article.id+":"+(state?.style||"")} story={article} initialStyle={state?.style} bindOnOpen={state?.bindOnOpen} keep={state?.keep} compare={state?.compare} />
    </div>
  </div>;
}
