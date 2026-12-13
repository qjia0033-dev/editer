import React from "react";
import { useApp } from "../App.jsx";
import { Panel, Btn, useToast } from "../components/ui.jsx";
import { runJob, examples } from "./data.js";
import { styles,bySource } from "./StyleBook.js";
import "./StyleDemo.css";

function StyleBinding({source}){
  const [bound,setBound]=React.useState(bySource.get(source)||"");
  const toast=useToast();
  return <div className="feed-style">
    <label>绑定风格
      <select aria-label={source+"绑定风格"} value={bound} onChange={e=>{
        const key=e.target.value;
        if(key)bySource.set(source,key);else bySource.delete(source);
        setBound(key);
        toast(key?"已绑定"+styles[key].label:"已解除绑定","ok");
      }}>
        <option value="">未绑定</option>
        {Object.entries(styles).map(([key,s])=><option key={key} value={key}>{s.label}</option>)}
      </select>
    </label>
    <span>本次演示中，同来源来稿沿用此风格。</span>
  </div>;
}
export default function Sources(){
  const {core,reload,navigate}=useApp();
  const toast=useToast();
  const items=core.articles?.articles ?? [];
  async function collect(){
    const result=await runJob("/jobs/ingest");
    await reload();
    toast("已采集 "+result.ingested+" 篇来稿","ok");
  }
  return <div className="stack">
    {[...new Set(examples.map(e=>e.source))].map(source=>
      <Panel key={source} title={source}>
        <StyleBinding source={source}/>
        {examples.filter(e=>e.source===source).map(e=>
          <div key={e.id} className="kv"><span>{e.title}</span>
            {items.some(a=>a.id===e.id)?<span className="source-actions"><Btn sm onClick={()=>navigate("library",{articleId:e.id})}>查看来稿</Btn>
                {items.some(a=>a.id===e.id && a.status!=="ignored") && <Btn sm onClick={()=>navigate("write",{articleId:e.id})}>设置改写</Btn>}</span>:
              <Btn sm kind="primary" onClick={collect}>采集样例</Btn>}
          </div>)}
      </Panel>)}
  </div>
}
