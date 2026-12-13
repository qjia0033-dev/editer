import test from "node:test";
import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {filterArticles} from "../src/libraryFilter.js";

const load = id => import("../src/demo/data.js?case=" + id);

test("演示文件无需服务器，禁止向外部发送请求", async()=>{
  const page=await readFile(new URL("../dist-demo/index.html",import.meta.url),"utf8");
  assert.match(page,/connect-src 'none'/);
  assert.doesNotMatch(page,/fetch\(|sourceMappingURL|editer\.token|\/auth\/login|\/settings\/rewrite|<script[^>]+src=/);
});

test("初稿时间有误时须先改稿，审核通过后才能导出",async()=>{
  const {api}=await load("edit");
  const d=await api.draft("retail");
  await assert.rejects(api.publishDraft(d.id),/审核通过/);
  await assert.rejects(api.approveDraft(d.id,{}),/修改标题/);
  await api.updateDraft(d.id,{title:d.suggestion,content:d.content});
  await api.approveDraft(d.id,{score:5});
  await api.publishDraft(d.id);
  assert.deepEqual((await api.exports()).files.map(f=>f.name),["retail.json","retail.csv"]);
  await assert.rejects(api.updateDraft(d.id,d),/无法再修改/);
});

test("标题批注在只改空白或标点时仍然有效，恢复初稿后重新核对",async()=>{
  const {api}=await load("headline-check");
  const draft=await api.draft("retail");
  for (const title of [draft.initial_title+"！",draft.initial_title.replace("明年再开","明年 再开")]) {
    await api.updateDraft(draft.id,{title,content:draft.content});
    assert.equal((await api.draft(draft.id)).title_issue,true);
    await assert.rejects(api.approveDraft(draft.id,{}),/修改标题/);
  }
  await api.updateDraft(draft.id,{title:draft.suggestion,content:draft.content});
  assert.equal((await api.draft(draft.id)).title_issue,false);
  await api.updateDraft(draft.id,draft);
  const restored=await api.draft(draft.id);
  assert.equal(restored.title_issue,true);
  assert.equal(restored.current_check.revision,4);
  assert.deepEqual(restored.current_check.new,[]);
});

test("数字随改稿更新，区分标题和正文、门店数和百分比",async()=>{
  const {api}=await load("current-check");
  const d=await api.draft("retail");
  await api.updateDraft(d.id,{title:d.suggestion.replace("12","120"),content:d.content.replace("18%","12%")});
  const first=(await api.draft(d.id)).current_check;
  assert.deepEqual(first.title_new,["120"]);
  assert.deepEqual(first.body_new,["12%"]);
  assert.deepEqual(first.dropped,["12","18%"]);
  await api.approveDraft(d.id,{note:"人工确认"});
  assert.equal((await api.draft(d.id)).status,"approved");
  await api.updateDraft(d.id,{title:d.suggestion,content:d.content});
  const resolved=await api.draft(d.id);
  assert.equal(resolved.status,"draft");
  assert.equal(resolved.current_check.revision,2);
  assert.deepEqual(resolved.current_check.new,[]);
  assert.deepEqual(resolved.current_check.dropped,[]);
});

test("全部样本可对照原文，精确比较季度、单位、符号和小数",async()=>{
  const {examples}=await load("figures");
  const {checkDraft}=await import("../src/demo/checks.js");
  for (const {full_text:original,headline:title,copy:content} of examples) {
    const result=checkDraft({original,title,content,edit_count:0}).current_check;
    assert.deepEqual(result.new,[]);
    assert.deepEqual(result.dropped,[]);
  }
  const original="第三季度，收入 1,234.50 million，下降 8 个百分点，净增 -3.2%。";
  const compare=(title,content)=>checkDraft({original,title,content,edit_count:1}).current_check;
  const same=compare("Q3 收入 12.345 亿","1. 下降 8％，净增 −3.20%。");
  assert.deepEqual(same.new,[]);
  assert.deepEqual(same.dropped,[]);
  const changed=compare("第四季度 8 家店","净增 3.2%，收入 12.34500000000000001 亿。");
  assert.deepEqual(changed.title_new,["第四季度","8"]);
  assert.deepEqual(changed.body_new,["3.2%","12.34500000000000001 亿"]);
});

test("重复稿件由人选择继续或停止",async()=>{
  for(const decision of ["continue","stop"]){
    const {api}=await load(decision);
    const run=await api.startWorkflow({article_id:"fx"});
    assert.equal(run.status,"waiting_duplicate");
    const result=await api.decideWorkflow(run.run_id,{decision});
    assert.equal(result.status,decision==="continue"?"waiting_review":"dropped");
    assert.equal((await api.drafts()).count,decision==="continue"?2:1);
  }
});

test("改写重试复用查重结果，退稿保留意见",async()=>{
  const {api}=await load("retry");
  const run=await api.startWorkflow({article_id:"cargo"});
  const result=await api.retryWorkflow(run.run_id);
  assert.equal(result.events.filter(e=>e.node==="check_duplicates").length,1);
  assert.equal(result.status,"waiting_review");
  await api.decideWorkflow(run.run_id,{decision:"reject",note:"核对试运行时间"});
  const draft=await api.draft(result.draft_id);
  assert.equal(draft.reject_reason,"核对试运行时间");
  assert.equal(draft.status,"rejected");
});

test("采集不重复，访客数据隔离",async()=>{
  const {api,runJob}=await load("ingest");
  assert.equal((await runJob("/jobs/ingest")).ingested,1);
  assert.equal((await runJob("/jobs/ingest")).ingested,0);
  assert.equal((await api.articles()).count,11);
  assert.equal((await (await load("new")).api.articles()).count,10);
});

test("AI 改写前筛到三篇，确认一篇只处理这一篇", async()=>{
  const {api}=await load("filter");
  const stories=(await api.articles()).articles;
  assert.equal((await api.workflowRuns()).runs.length,3);
  assert.equal(filterArticles(stories,{}).length,10);
  assert.equal(filterArticles(stories,{source:"槟城商业通讯"}).length,4);
  assert.equal(filterArticles(stories,{rewritten:"yes"}).length,1);
  const matches=filterArticles(stories,api.filterPreset);
  assert.equal(matches.length,3);
  assert.equal((await api.workflowRuns()).runs.length,3);
  const [chosen,...others]=matches;
  await api.article(chosen.id);
  assert.equal((await api.workflowRuns()).runs.length,3);
  await api.startWorkflow({article_id:chosen.id});
  assert.deepEqual(filterArticles((await api.articles()).articles,api.filterPreset),others);
  assert.equal((await api.workflowRuns()).runs.length,4);
  assert.deepEqual((await api.drafts()).drafts.filter(d=>matches.some(m=>m.id===d.article_id)).map(d=>d.article_id),[chosen.id]);
  for (const item of others) {
    assert.equal(item.source,"槟城商业通讯");
    assert.ok(!item.has_rewrite);
    const result=await api.startWorkflow({article_id:item.id});
    assert.equal(result.status,"waiting_review");
    assert.ok((await api.draft(result.draft_id)).content);
  }
  assert.equal(filterArticles((await api.articles()).articles,api.filterPreset).length,0);
});

test("每篇演示来稿均有题图及可进入的采编流程", async()=>{
  const {api,runJob}=await load("covers");
  await runJob("/jobs/ingest");
  for (const a of (await api.articles()).articles) {
    assert.ok(["books","retail","fx","cargo"].includes(api.coverKey(a.id)));
    assert.equal((await api.startWorkflow({article_id:a.id})).article_id,a.id);
  }
});
