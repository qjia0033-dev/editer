import React,{useState,useMemo} from "react";
import {useApp} from "../App.jsx";
import {Btn} from "../components/ui.jsx";
import {examples} from "./data.js";
import {matchStyle} from "./StyleMatch.js";
import {styles} from "./StyleBook.js";
import "./StyleDemo.css";

export default function Voice(){
  const {core,navigate}=useApp();
  const [style,setStyle]=useState("brief");
  const [id,setId]=useState("night");
  const [text,setText]=useState("");
  const articles=examples.filter(e=>core.articles?.articles.some(a=>a.id===e.id && a.status!=="ignored"));
  const article=articles.find(e=>e.id===id);
  const input=article?article.full_text:text;
  const matches=useMemo(()=>matchStyle(input,style),[input,style]);
  return <section className="matcher">
    <div className="match-input">
      <label htmlFor="pick-article">用哪篇来稿找范文？</label>
      <select value={article?id:""} id="pick-article" onChange={e=>setId(e.target.value)}>
        <option value="">粘贴自己的文字</option>
        {articles.map(e=><option key={e.id} value={e.id}>{e.title}</option>)}
      </select>
      {article?<p>{input}</p>:<textarea value={text} rows={4} maxLength={3000} aria-label="粘贴自己的文字" placeholder="贴一段中文来稿，在浏览器内匹配范文" onChange={e=>setText(e.target.value)} />}
    </div>
    <div className="match-results">
      <div className="style-switch" role="group" aria-label="选择风格库">
        {Object.entries(styles).map(([key,s])=><button key={key} aria-pressed={style===key} onClick={()=>setStyle(key)}>{s.label}</button>)}
      </div>
      <div aria-live="polite">
        <h2>{styles[style].guide}</h2>
        {matches.length ? matches.map(({text},i)=><blockquote key={text}><span>范文 {i+1}</span>{text}</blockquote>) :
          <p>{input.trim()?"没有相近的范文。试试其他风格库，或换一篇来稿。":"请输入要匹配的文字。"}</p>}
      </div>
      <div className="write-actions">
        {article?<><Btn kind="primary" onClick={()=>navigate("write",{articleId:id,style})}>用这个风格改写</Btn>
          <button type="button" className="ink-link" onClick={()=>navigate("library",{articleId:id})}>查看原始来稿</button></>:
          <Btn onClick={()=>setId(articles[0]?.id || "")} disabled={!articles.length}>用示例稿试改写</Btn>}
      </div>
    </div>
  </section>;
}
