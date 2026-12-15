import test from "node:test";
import assert from "node:assert/strict";
import {checkDraft} from "../src/demo/checks.js";
import {checkRecord, excerpts} from "../src/pages/figureEvidence.js";

test("同一数字保留每次出现的位置，百分比、季度和新增数分开",()=>{
  const original="🗞 第三季度\n1. 本季新增 12 家店，收入增幅 12%。\n2. 另有 12 家在筹备中。";
  const draft={original,title:"🏪 Q3 新增 12 家",content:"1. 收入增幅为 12 percent。另有 120 家。",edit_count:1};
  const {evidence}=checkDraft(draft).current_check;
  const byLabel=Object.fromEntries(evidence.groups.map(g=>[g.label,g]));
  const slices=(text,spans)=>spans.map(([a,b])=>text.slice(a,b));
  assert.deepEqual(slices(original,byLabel["12"].source),["12","12"]);
  assert.deepEqual(slices(draft.title,byLabel["12"].headline),["12"]);
  assert.deepEqual(slices(original,byLabel["Q3"].source),["第三季度"]);
  assert.deepEqual(slices(original,byLabel["12 percent"].source),["12%"]);
  assert.deepEqual(slices(draft.content,byLabel["12 percent"].body),["12 percent"]);
  assert.deepEqual(byLabel["120"].source,[]);
  assert.equal(evidence.groups.length,4);
});

test("按保存时的文本取出处，兼容全角百分号和会展开的 Unicode 字符",()=>{
  const draft={original:"🏪🏪 ㍿ １２％，增长 12%。现在有 12 家店。",title:"12%",content:"",edit_count:0};
  const group=checkDraft(draft).current_check.evidence.groups[0];
  const results=excerpts(draft.original,group.source);
  assert.equal(results.length,1);
  const {text,marks}=results[0];
  assert.deepEqual(marks.map(([a,b])=>text.slice(a,b)),["１２％","12%"]);
  assert.ok(!text.includes("12 家店"));
  assert.throws(()=>excerpts("12",[[1,120]]));
});

test("下载的记录只包含本版稿件、来稿和核对值，版本不一致时禁止下载",()=>{
  const draft={original:"正文",source_title:"开业 12 家",title:"12 家",content:"开张",edit_count:1,
               review_note:"内部评语",prompt_messages:["私人提示词"]};
  Object.assign(draft, checkDraft(draft));
  const record=checkRecord(draft);
  assert.equal(record.revision,1);
  assert.deepEqual(record.text,{headline:"12 家",body:"开张",source:"开业 12 家\n正文"});
  assert.equal(record.groups[0].source.length,1);
  assert.doesNotMatch(JSON.stringify(record),/内部评语|私人提示词/);
  assert.throws(()=>checkRecord({...draft,edit_count:2}));
});
