import test from "node:test";
import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";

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
  assert.equal((await api.articles()).count,4);
  assert.equal((await (await load("new")).api.articles()).count,3);
});
