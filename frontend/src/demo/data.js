// 演示构建专用。所有操作仅影响当前页面内存。
export const examples = [
  {
    id:"retail", source:"槟城商业通讯", title:"槟城家具商公布第三季度业绩",
    full_text:"第三季度，槟城一家家具商新开了 12 家门店。营收同比增长 18%，原材料成本上涨 9%。\n\n管理层表示，公司明年计划继续扩张，具体开店数量尚未确定。",
    headline:"槟城家具商明年再开 12 家店",
    copy:"这家家具商第三季度营收同比增长 18%，同期原材料成本上涨 9%。\n\n管理层表示，公司明年计划继续扩张。",
    suggestion:"槟城家具商第三季度新开 12 家店",
    proof:{ issue:"开店时间有误", problem:"明年再开", correct:"第三季度新开", evidence:"第三季度",
      explanation:"12 家店开在第三季度，明年的开店数还没确定。" },
    hint:"请核对开店时间。",
    style:"业绩报道", guide:"标题写清时间和已经发生的变化。把管理层的计划留在正文里，并注明是谁说的。",
  },
  {
    id:"fx", source:"每日汇市", title:"周二收盘，林吉特兑美元小幅走强",
    full_text:"周二收盘，1 美元兑 4.38 林吉特。上一个交易日的收盘价为 4.41 林吉特。\n\n周一的快讯也报道了这一货币对，但报价日期不同。",
    headline:"林吉特周二收高，1 美元兑 4.38 林吉特", copy:"周一收盘时，1 美元兑 4.41 林吉特。",
    similar:"周一收盘，林吉特兑美元小幅走强", hint:"请确认两天的汇价与日期一一对应。",
    style:"市场快讯", guide:"先写最新报价，再给出对比日期和前值。同一货币对的相邻两日快讯很像，要保留各自的日期。"
  },
  {
    id:"cargo", source:"港口简报", title:"北港增开两条夜间货运专线",
    full_text:"北港自周五起增开 2 条夜间货运专线。首班车晚上 8 点发车，试运行 30 天。\n\n港口将在试运行结束后决定是否保留这两条线路。",
    headline:"北港新增 2 条夜间货运专线，试运行 30 天", copy:"新专线从周五开始运营，首班车晚上 8 点出发。港口将在试运行结束后决定是否保留线路。",
    timeout:true, hint:"线路仍在试运行，长期安排尚未确定。",
    style:"交通简讯", guide:"从读者最关心的开通时间和服务变化写起。临时安排要写明期限。"
  },
  {
    id:"books", source:"槟城商业通讯",title:"社区书店延长周末营业时间",
    full_text:"自本周六起，槟城一家社区书店的周末闭店时间从晚上 8 点延至 10 点。工作日营业时间不变。",
    headline:"槟城社区书店周末营业至晚上 10 点", copy:"这项调整从本周六开始。书店此前在周末晚上 8 点闭店，工作日营业时间维持不变。",
    hint:"请核实延长营业的日期范围。",style:"社区新闻",guide:"用具体变化做标题，把例外情况和生效日期放在开头。"
  }
];
const copy = x => structuredClone(x);
const now = () => new Date().toISOString();
const articles = [], runs = [], drafts = [];
const files = new Map();
const lookup = (items,id) => {
  const item = items.find(x=>(x.id ?? x.run_id)===id);
  if (!item) throw Error("找不到这条记录，请重新选择。");
  return item;
};
function ingest(example) {
  const {id,source,title,full_text} = example;
  articles.push({id,source,title,full_text,summary:full_text,status:"saved",published_at:now()});
}
function log(r,node,message,kind="done") {
  r.updated_at = now();
  r.events.push({id:r.events.length+1, at:new Date().toTimeString().slice(0,8),node,message,kind});
}
function generate(r) {
  const e = lookup(examples,r.article_id);
  r.error = "";
  r.current_node = "human_review";
  r.status = "waiting_review";
  r.draft_id = e.id;
  r.state.attention = [e.hint];
  lookup(articles,e.id).has_rewrite = true;
  drafts.unshift({id:e.id,article_id:e.id,title:e.headline,content:e.copy,source:e.source,model:"示例稿",
    status:"draft",submitted:true,revision_history:[],updated_at:now(),quality:{estimated_char_count:e.copy.length},
    editorial_review_notes:e.guide,original:e.full_text,suggestion:e.suggestion,initial_title:e.headline,proof:e.proof});
  log(r,"generate","载入预设初稿");
  log(r,"validate","提交人工核对");
}
function start(id) {
  const old = runs.find(r=>r.article_id===id);
  if(old && !["stopped","dropped"].includes(old.status)) return old;
  const e = lookup(examples,id);
  const r = {run_id:String(runs.length+1),article_id:id,options:{output_language:"zh"},created_at:now(),
    events:[],state:{article:{title:e.title,chars:e.full_text.length},duplicates:[]}};
  runs.unshift(r);
  log(r,"load_article","读取"+e.source+"的来稿");
  if (e.similar) {
    r.status="waiting_duplicate";
    r.current_node="duplicate_gate";
    r.state.duplicates=[{id:"previous",title:e.similar,score:0.94}];
    log(r,"check_duplicates","找到一篇相似的旧稿，请核对日期","flag");
  } else {
    log(r,"check_duplicates","没有重复稿件");
    prepare(r,e);
  }
  return r;
}
function prepare(r,e) {
  log(r,"retrieve_style","参考写法："+e.style);
  r.state.style={examples:[{title:e.style}]};
  if(e.timeout) {
    r.status="failed";
    r.error="模拟改写超时。前面的步骤已保存，可以从改写处继续。";
    r.current_node="generate";
    log(r,"generate","模拟超时","error");
  } else generate(r);
}
function revise(id,type,body={}) {
  const d = lookup(drafts,id);
  const r = runs.find(r=>r.draft_id===id);
  if(d.status==="published") throw Error("已经导出，无法再修改。");
  const before=d.title;
  if(type==="edit") {
    if(!body.title.trim() || !body.content.trim()) throw Error("请填写标题和正文。");
    d.title=body.title.trim();
    d.content=body.content.trim();
    d.quality.estimated_char_count=d.content.length;
    d.status="draft"; d.reject_reason="";
  }
  if(type==="reject") {
    if(!body.reason?.trim()) throw Error("请填写退回原因。");
    d.reject_reason=body.reason; d.status="rejected";
  }
  if(type==="approve") {
    if(d.suggestion && d.title === lookup(examples,id).headline) throw Error("这个标题把第三季度的开店数写成了明年的计划。请先修改标题。");
    d.status="approved"; d.reject_reason=""; d.approved_at=now();
  }
  if(type==="publish") {
    if(d.status!=="approved") throw Error("请先审核通过。");
    const data={标题:d.title,正文:d.content,来源:d.source};
    const csvCell = v => '"'+(/^[\s=+@-]/.test(v)?"'":"")+v.replaceAll('"','""')+'"';
    const csv = "\uFEFF标题,正文,来源\r\n"+Object.values(data).map(csvCell).join(",");
    d.publish={json_url:id+".json",csv_url:id+".csv"};
    files.set(d.publish.json_url,new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
    files.set(d.publish.csv_url,new Blob([csv],{type:"text/csv;charset=utf-8"}));
    d.status="published"; d.published_at=now();
  }
  if("score" in body) d.review_score=body.score;
  if("note" in body) d.review_note=body.note;
  d.updated_at=now(); d.revision_history.push({type,at:d.updated_at,score:body.score,...(type==="edit"?{from_title:before,to_title:d.title}:{})});
  r.status=d.status==="draft"?"waiting_review":d.status;
  r.current_node=d.status==="draft"?"human_review":null;
  r.state.attention=d.suggestion && d.title!==lookup(examples,id).headline?["标题已修改，请核对时间和数字。"]:[lookup(examples,id).hint];
  log(r,type==="publish"?"publish":"human_review",({review:"保存评分",edit:d.title===d.suggestion?"采用标题建议":d.title===d.initial_title && before!==d.title?"恢复原标题":"修改草稿",approve:"通过审核",reject:"退回："+body.reason,publish:"已生成本地下载文件"})[type],"decision");
  return copy(r);
}
examples.slice(0,3).forEach(ingest);
start("cargo"); start("fx"); start("retail");
export const api = {
  authStatus:async()=>({enabled:false}), health:async()=>({sources:3}), status:async()=>({sources:{total:3}}),
  articles:async()=>({articles:copy(articles),count:articles.length}),
  article:async id=>copy(lookup(articles,id)),
  confirm:async ids=>ids.forEach(id=>{lookup(articles,id).status="saved";}),
  ignore:async ids=>ids.forEach(id=>{lookup(articles,id).status="ignored";}),
  drafts:async()=>({drafts:copy(drafts),count:drafts.length,unsubmitted:0,
    ...Object.fromEntries(["draft","approved","rejected","published"].map(s=>[s==="draft"?"pending_review":s,drafts.filter(d=>d.status===s).length]))}),
  draft:async id=>copy(lookup(drafts,id)),
  updateDraft:async (id,body)=>revise(id,"edit",body),
  approveDraft:async (id,body)=>revise(id,"approve",body),
  rejectDraft:async (id,body)=>revise(id,"reject",body),
  reviewDraft:async (id,body)=>revise(id,"review",body),
  publishDraft:async id=>revise(id,"publish"),
  exports:async()=>({files:Array.from(files,([name,f])=>({name,url:name,size:f.size}))}),
  workflowGraph:async()=>({faults_enabled:false}),
  workflowRuns:async()=>({runs:copy(runs)}),workflowRun:async id=>copy(lookup(runs,id)),
  startWorkflow:async body=>copy(start(body.article_id)),
  decideWorkflow:async(id,body)=>{
    const r=lookup(runs,id);
    if(r.status==="waiting_duplicate" && ["continue","stop"].includes(body.decision)){
      const proceed=body.decision==="continue";
      log(r,"duplicate_gate",proceed?"编辑确认继续":"按重复稿件处理","decision");
      if(proceed) prepare(r,lookup(examples,r.article_id));
      else {r.status="dropped";r.current_node=null;}
      return copy(r);
    }
    if(r.status!=="waiting_review" || !["approve","reject"].includes(body.decision)) throw Error("当前步骤不能审核。");
    return revise(r.draft_id,body.decision,{...body,reason:body.note});
  },
  retryWorkflow:async id=>{
    const r=lookup(runs,id);
    if(r.status!=="failed") throw Error("此稿无需重试。");
    log(r,"generate","从改写处继续","retry"); generate(r); return copy(r);
  },
  stopWorkflow:async id=>{
    const r=lookup(runs,id);
    if(r.status!=="failed") throw Error("无法停止。");
    r.status="stopped";r.error="";r.current_node=null;
    log(r,"generate","编辑停止了流程","decision");return copy(r);
  }
};
export async function runJob(path) {
  if(path!=="/jobs/ingest") throw Error("演示仅支持样例采集。");
  const extra=examples.filter(e=>!articles.some(a=>a.id===e.id));
  extra.forEach(ingest);return {ingested:extra.length};
}
export async function downloadFile(name) {
  if(!files.has(name)) throw Error("找不到导出文件。");
  const a=document.createElement("a");
  a.href=URL.createObjectURL(files.get(name)); a.download=name; a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}
export const getToken=()=>null;
export function setToken(){throw Error("演示无需登录。");}
