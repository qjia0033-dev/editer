import React from "react";
import { useApp } from "../App.jsx";
import { Panel, Btn, useToast } from "../components/ui.jsx";
import { runJob, examples } from "./data.js";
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
        {examples.filter(e=>e.source===source).map(e=>
          <div key={e.id} className="kv"><span>{e.title}</span>
            {items.some(a=>a.id===e.id)?<Btn sm onClick={()=>navigate("library",{articleId:e.id})}>查看来稿</Btn>:
              <Btn sm kind="primary" onClick={collect}>采集样例</Btn>}
          </div>)}
      </Panel>)}
  </div>
}
