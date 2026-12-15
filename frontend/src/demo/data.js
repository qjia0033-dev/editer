// 演示构建专用。所有操作仅影响当前页面内存。
import { checkDraft } from "./checks.js";

export const examples = [
  {
    id:"retail", coverKey:"retail", minutes:75, source:"槟城商业通讯", title:"槟城家具商公布第三季度业绩",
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
    id:"fx", coverKey:"fx", minutes:108, source:"每日汇市", title:"周二收盘，林吉特兑美元小幅走强",
    full_text:"周二收盘，1 美元兑 4.38 林吉特。上一个交易日的收盘价为 4.41 林吉特。\n\n周一的快讯也报道了这一货币对，但报价日期不同。",
    headline:"林吉特周二收高，1 美元兑 4.38 林吉特", copy:"周一收盘时，1 美元兑 4.41 林吉特。",
    similar:"周一收盘，林吉特兑美元小幅走强", hint:"请确认两天的汇价与日期一一对应。",
    style:"市场快讯", guide:"先写最新报价，再给出对比日期和前值。同一货币对的相邻两日快讯很像，要保留各自的日期。"
  },
  {
    id:"cargo", coverKey:"cargo", minutes:157, source:"港口简报", title:"北港增开两条夜间货运专线",
    full_text:"北港自周五起增开 2 条夜间货运专线。首班车晚上 8 点发车，试运行 30 天。\n\n港口将在试运行结束后决定是否保留这两条线路。",
    headline:"北港新增 2 条夜间货运专线，试运行 30 天", copy:"新专线从周五开始运营，首班车晚上 8 点出发。港口将在试运行结束后决定是否保留线路。",
    timeout:true, hint:"线路仍在试运行，长期安排尚未确定。",
    style:"交通简讯", guide:"从读者最关心的开通时间和服务变化写起。临时安排要写明期限。"
  },
  {
    id:"night", coverKey:"books", minutes:8, source:"槟城商业通讯",
    title:"乔治市老书店重启夜读计划",
    full_text:"本周五起，乔治市一间老书店将恢复夜间阅读活动。每周五、周六晚 8 点至 10 点，店内的长桌将留给读者免费使用。\n\n每晚开放 24 个座位，读者可在当天中午预约。店方会在试行 6 周后决定是否长期开放。",
    headline:"乔治市老书店周末开放 24 个夜读座位",
    copy:"从本周五开始，这家书店将在每周五和周六晚 8 点到 10 点免费开放长桌。读者可于当天中午预约。\n\n书店将先试行 6 周，再决定是否长期开放。",
    hint:"请核对活动时段和试行期限。", style:"社区活动", guide:"把读者能参加的时间、地点和预约办法写在前面。"
  },
  {
    id:"repair", coverKey:"retail", minutes:34, source:"槟城商业通讯",
    title:"槟城家具行推出旧木椅修复服务",
    full_text:"槟城一家家具行将每周三上午的展厅改为维修站，首批受理 40 把旧木椅。\n\n店内木工会免费检查松动的榫卯和椅面，换件与上漆另计费用。顾客确认报价后，师傅才会动工。",
    headline:"槟城家具行周三开维修站，首批受理 40 把木椅",
    copy:"家具行将在周三上午提供免费检查，顾客确认报价后再修复木椅。换件和上漆需另付费用。",
    hint:"免费项目仅限检查。", style:"零售服务", guide:"分清免费检查与付费维修，写清顾客何时确认报价。"
  },
  {
    id:"exports", coverKey:"cargo", minutes:66, source:"槟城商业通讯",
    title:"槟城小型出口商试用拼箱新航线",
    full_text:"槟城首批 16 家小型出口商已报名参加拼箱试运。货物将集中运往北港，再装船发往新加坡。\n\n试运行期间每周安排 2 班。承运商表示，后续班次将视实际货量调整。",
    headline:"槟城 16 家小型出口商报名参加拼箱试运",
    copy:"新航线经北港发往新加坡，初期每周安排 2 班。承运商将根据货量调整班次。",
    hint:"报名数量不代表实际发运量。", style:"出口贸易", guide:"把已报名的企业数和计划班次放在不同句子里。"
  },
  {
    id:"midday", coverKey:"fx", minutes:138, source:"每日汇市",
    title:"午盘林吉特兑美元回到 4.40",
    full_text:"周二午盘，1 美元兑 4.40 林吉特，早盘开市时报 4.42 林吉特。\n\n汇市仍在交易，午盘报价并非当日收盘价。",
    headline:"林吉特午盘走强，1 美元兑 4.40 林吉特",
    copy:"周二开市时，1 美元兑 4.42 林吉特。午盘报价为 4.40 林吉特。",
    hint:"请保留午盘时点。", style:"盘中报价", guide:"先写报价时点，再补开盘价，避免将盘中数据写成收盘结论。"
  },
  {
    id:"counter", coverKey:"fx", minutes:232, source:"每日汇市",
    title:"吉隆坡换汇点增加小面额外币备钞",
    full_text:"吉隆坡市中心一组换汇柜台已增加小面额外币库存。参与的 6 家门店接受电话预留，最迟可保留至当天下午 5 点。\n\n门店提醒，预留的是纸币面额，实际汇率以取钞时的报价为准。",
    headline:"吉隆坡 6 家换汇门店可预留小面额外币",
    copy:"预留服务最长持续至当天下午 5 点。顾客取钞时按现场报价兑换。",
    hint:"预留纸币不代表锁定汇率。", style:"消费金融", guide:"明确门店承诺保留的是现金面额，汇率按取钞时计算。"
  },
  {
    id:"gate", coverKey:"cargo", minutes:280, source:"港口简报",
    title:"北港新增预约提箱时段",
    full_text:"北港从下周一起增加清晨提箱时段，货车可提前预约早上 6 点至 8 点的进场名额。\n\n新安排只适用于已完成通关的普通集装箱，冷藏箱继续走原有通道。",
    headline:"北港下周起开放清晨提箱预约",
    copy:"已通关的普通集装箱可预约早上 6 点至 8 点提取。冷藏箱仍按原流程办理。",
    hint:"请说明适用箱型。", style:"港务通知", guide:"写清业务开始时间和适用范围，再说明例外。"
  },
  {
    id:"pier", coverKey:"cargo", minutes:360, source:"港口简报",
    title:"北港两台岸桥完成检修",
    full_text:"北港 2 台岸桥已完成季度检修，今天上午恢复装卸。码头安排工程人员连续观察设备运行 48 小时。\n\n港方尚未公布检修后的装卸效率数据。",
    headline:"北港 2 台岸桥恢复装卸",
    copy:"岸桥完成季度检修后于今天上午重新投入使用。工程人员将持续观察 48 小时。",
    hint:"暂无装卸效率数据。", style:"设施动态", guide:"先交代设备是否恢复运行，缺少实测数据时不要推算增幅。"
  },
  {
    id:"books", coverKey:"books", minutes:0, collect:true, source:"槟城商业通讯",title:"社区书店延长周末营业时间",
    full_text:"自本周六起，槟城一家社区书店的周末闭店时间从晚上 8 点延至 10 点。工作日营业时间不变。",
    headline:"槟城社区书店周末营业至晚上 10 点", copy:"这项调整从本周六开始。书店此前在周末晚上 8 点闭店，工作日营业时间维持不变。",
    hint:"请核实延长营业的日期范围。",style:"社区新闻",guide:"用具体变化做标题，把例外情况和生效日期放在开头。"
  }
];
const copy = x => structuredClone(x);
const now = () => new Date().toISOString();
const articles = [], runs = [], drafts = [];
const files = new Map();
let pastedCount = 0;
const lookup = (items,id) => {
  const item = items.find(x=>(x.id ?? x.run_id)===id);
  if (!item) throw Error("找不到这条记录，请重新选择。");
  return item;
};
function ingest(example) {
  const {id,source,title,full_text,coverKey,minutes} = example;
  const published_at = new Date(Date.now() - minutes * 60000).toISOString();
  const status = ["repair","midday","gate"].includes(id) ? "new" : "saved";
  articles.push({id,source,title,full_text,coverKey,summary:full_text,status,published_at});
}
export function addPastedArticle(title,text) {
  title=title?.trim();
  text=text?.trim();
  if(!title || !text) throw Error("请填写来稿标题和正文。");
  if(title.length>180) throw Error("来稿标题最多 180 字。");
  if(text.length>3000) throw Error("来稿正文最多 3000 字。");
  if(articles.some(a=>a.title===title && a.full_text===text)) throw Error("这篇来稿已在文章库中。");
  const id="pasted-"+(++pastedCount);
  articles.unshift({id,title,full_text:text,summary:text,source:"手动来稿",pasted:true,
    coverKey:null,status:"saved",published_at:now()});
  return id;
}
function log(r,node,message,kind="done") {
  r.updated_at = now();
  r.events.push({id:r.events.length+1, at:new Date().toTimeString().slice(0,8),node,message,kind});
}
function queueDraft(r,article,{title,content,style,reference,edited},sample) {
  const {id,source,full_text}=article;
  r.error = "";
  r.current_node = "human_review";
  r.status = "waiting_review";
  r.draft_id = id;
  r.state.attention = sample ? [sample.hint] : [];
  r.state.style={examples:reference?[{title:reference}]:[]};
  article.has_rewrite=true;
  const draft = {id,article_id:id,edit_count:0,title,content,source,model:edited?"手改稿":"示例稿",
    status:"draft",submitted:true,revision_history:[],updated_at:now(),quality:{estimated_char_count:content.length},
    editorial_review_notes:style,original:full_text,source_title:article.title,initial_title:title,
    ...(sample && {suggestion:sample.suggestion,proof:sample.proof})};
  drafts.unshift({...draft,...checkDraft(draft)});
}
function generate(r) {
  const sample=lookup(examples,r.article_id);
  const version=r.preview || {title:sample.headline,content:sample.copy,style:sample.guide,reference:sample.style};
  queueDraft(r,lookup(articles,r.article_id),version,sample);
  delete r.preview;
  log(r,"generate",version.edited?"载入编辑修改的初稿":"载入预设初稿");
  log(r,"validate","提交人工核对");
}
function start(id,preview) {
  const old = runs.find(r=>r.article_id===id);
  if(old && !["stopped","dropped"].includes(old.status)) return old;
  const article=lookup(articles,id);
  if(article.pasted && !preview) throw Error("请先手动写好初稿再送审。");
  const r = {run_id:String(runs.length+1),article_id:id,options:{output_language:"zh"},created_at:now(),
    events:[],state:{article:{title:article.title,chars:article.full_text.length}}};
  runs.unshift(r);
  if(article.pasted) {
    queueDraft(r,article,preview);
    log(r,"load_article","读取手动来稿");
    log(r,"human_review","提交手写初稿","decision");
    log(r,"validate","已对照来稿核对数字");
    return r;
  }
  const e = lookup(examples,id);
  if(preview) r.preview=preview;
  r.state.duplicates=[];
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
  log(r,"retrieve_style","参考写法："+(r.preview?.style || e.style));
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
    d.edit_count++;
    Object.assign(d,checkDraft(d));
    d.status="draft"; d.reject_reason=""; d.approved_at=null;
    d.review_note=""; d.review_score=null;
  }
  if(type==="reject") {
    if(!body.reason?.trim()) throw Error("请填写退回原因。");
    d.reject_reason=body.reason; d.status="rejected";
  }
  if(type==="approve") {
    if(d.title_issue) throw Error("这个标题把第三季度的开店数写成了明年的计划。请先修改标题。");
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
  d.updated_at=now();
  d.revision_history.push({type,at:d.updated_at,score:body.score,note:body.note,
    ...(type==="reject"?{reason:body.reason}:{}),...(type==="edit"?{from_title:before,to_title:d.title}:{})});
  r.status=d.status==="draft"?"waiting_review":d.status;
  r.current_node=d.status==="draft"?"human_review":null;
  if(d.suggestion) r.state.attention=d.title_issue?[lookup(examples,id).hint]:["标题已修改，请核对时间和数字。"];
  log(r,type==="publish"?"publish":"human_review",({review:"保存评分",edit:d.title===d.suggestion?"采用标题建议":d.title===d.initial_title && before!==d.title?"恢复原标题":"修改草稿",approve:"通过审核",reject:"退回："+body.reason,publish:"已生成本地下载文件"})[type],"decision");
  return copy(r);
}
examples.filter(e=>!e.collect).forEach(ingest);
start("cargo"); start("fx"); start("retail");
// Transfer the chosen preview, never an unrelated default draft, to the same review queue.
export function submitPreview(id, {title,content,edited}, style, reference) {
  const article=lookup(articles,id);
  if(article.status==="ignored") throw Error("请先在文章库重新确认这篇来稿。");
  if(article.pasted && edited!==true) throw Error("请先手动写好初稿再送审。");
  if(!title?.trim() || !content?.trim()) throw Error("请填写初稿标题和正文。");
  const current=drafts.find(d=>d.article_id===id);
  if (current && current.status!=="draft") throw Error("稿件已处理，请在审核发布中查看。");
  const preview={title,content,edited,style,reference};
  const r=start(id,preview);
  if(r.status==="failed" || r.status==="waiting_duplicate"){
    r.preview=preview;
    return r.run_id;
  }
  if (r.status!=="waiting_review") throw Error("当前稿件无法送审。");
  if(current) {
    revise(id,"edit",{title,content});
    current.model=edited?"手改稿":"示例稿";
    current.editorial_review_notes=style;
    r.state.style={examples:reference?[{title:reference}]:[]};
  }
  if(style) log(r,"human_review",(article.pasted?"选择写法：":"采用写法：")+style,"decision");
  return r.run_id;
}
export const api = {
  coverKey:id=>lookup(articles,id).coverKey,
  filterPreset:{source:"槟城商业通讯",rewritten:"no"},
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
