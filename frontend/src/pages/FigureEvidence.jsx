import React, {useState} from "react";
import {tf} from "../i18n.js";
import {excerpts, checkRecord} from "./figureEvidence.js";
import "./FigureEvidence.css";

function showQuotes(text,spans) {
  return excerpts(text,spans).map(({start,marks,text:quote})=>{
    let last=0;
    const parts=[];
    for (const [a,b] of marks) {
      parts.push(quote.slice(last,a),<mark key={a}>{quote.slice(a,b)}</mark>);
      last=b;
    }
    return <p key={start}>{parts}{quote.slice(last)}</p>;
  });
}

function download(draft) {
  const record=checkRecord(draft);
  const url=URL.createObjectURL(new Blob([JSON.stringify(record,null,2)],{type:"application/json"}));
  const a=document.createElement("a");
  a.href=url;
  a.download="figures-"+draft.id+"-r"+record.revision+".json";
  a.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}

function missing(group){
  return !group.source.length && (!group.published || group.headline.length>0);
}

const omitted=group=>!group.headline.length && !group.body.length;
const label=group=>group.label+(missing(group)?tf(" · 待核实"," · Check"):omitted(group)?tf(" · 未写入"," · Omitted"):"");

export default function FigureEvidence({draft}) {
  const {groups,source_text}=draft.current_check.evidence;
  const [index,setIndex]=useState(()=>{
    const first=groups.findIndex(missing);
    return first<0?0:first;
  });
  const row=groups[index];
  const selector=tf("选择数字","Choose a figure");
  return <section className="figure-evidence">
    {groups.length<=6 ?
      <div className="figure-options" role="group" aria-label={selector}>
        {groups.map((g,i)=><button type="button" key={i} aria-pressed={i===index} onClick={()=>setIndex(i)}>{label(g)}</button>)}
      </div> :
      <select aria-label={selector} value={index} onChange={e=>setIndex(Number(e.target.value))}>
        {groups.map((g,i)=><option key={i} value={i}>{label(g)}</option>)}
      </select>}
    <div aria-live="polite" aria-atomic="true">
      {!!row.headline.length && <div data-quote="headline">
        <h3>{tf("当前标题","Current headline")}</h3>
        {showQuotes(draft.title,row.headline)}
      </div>}
      {!!row.body.length && <div data-quote="body">
        <h3>{tf("当前正文","Current story")}</h3>
        {showQuotes(draft.content,row.body)}
      </div>}
      {omitted(row) && <p>{tf("这一版没写这个数字。","This figure is absent from this version.")}</p>}
      {row.published && <div data-quote="publication">
        <h3>{tf("来稿发布日期","Publication date")}</h3><p>{row.published}</p>
      </div>}
      {!!row.source.length && <div data-quote="source">
        <h3>{tf("来稿原文","Original story")}</h3>
        {showQuotes(source_text,row.source)}
      </div>}
      {missing(row) && <p className="figure-gap">{row.published ?
        tf("标题里的日期在来稿中找不到，请核实。","The headline date is missing from the source.") :
        tf("来稿里没有这个数字，请核实。","This figure is missing from the source. Please check it.")}</p>}
    </div>
    <footer>
      <button type="button" onClick={()=>download(draft)}>{tf("下载核对记录","Download checks")} ↓</button>
      <span>{tf("含来稿和当前稿全文","Includes source and draft")} · JSON</span>
    </footer>
  </section>;
}
