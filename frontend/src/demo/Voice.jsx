import React from "react";
import { useApp } from "../App.jsx";
import { Panel, Btn } from "../components/ui.jsx";
import { examples } from "./data.js";
export default function Voice(){
  const {core,navigate}=useApp();
  return <div className="stack">
    {examples.map(e=><Panel key={e.id} title={e.style}>
      <div>{e.guide}</div>
      <p><b>示例　</b>{e.suggestion || e.headline}</p>
      {core.articles?.articles.some(a=>a.id===e.id) ?
        <Btn sm onClick={()=>navigate("library",{articleId:e.id})}>查看原始来稿</Btn>:
        <Btn sm onClick={()=>navigate("sources")}>去采集这篇来稿</Btn>}
    </Panel>)}
  </div>
}
