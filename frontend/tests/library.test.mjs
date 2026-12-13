import test from 'node:test';
import assert from 'node:assert/strict';
import { filterArticles } from '../src/libraryFilter.js';

const records = Object.freeze([
  {id:1, title:'稿件 A',source:'槟城',status:'saved',has_rewrite:true,in_draft:true},
  {id:2, title:'稿件 B',source:'槟城',status:'new'},
  {id:3, title:'稿件 C',source:'槟城',status:'ignored'},
  {id:4, title:'稿件 D',source:'新山',status:'saved',summary:'Local news',has_rewrite:false}
].map(Object.freeze));
const ids = filters => filterArticles(records, filters).map(r=>r.id);

test('试用和文章库共用相同的来源、改写条件，草稿过滤独立生效', ()=>{
  assert.deepEqual(ids({source:'槟城',rewritten:'no'}),[2]);
  assert.deepEqual(ids({source:'槟城',rewritten:'yes',drafted:'yes'}),[1]);
  assert.deepEqual(ids({drafted:'no',status:'saved'}),[4]);
});
test('忽略的稿件仅在明确选中已忽略时显示', ()=>{
  assert.deepEqual(ids({status:'all'}),[1,2,4]);
  assert.deepEqual(ids({status:'ignored'}),[3]);
  assert.deepEqual(ids({status:'new'}),[2]);
});
test('搜索来源、标题和摘要时保留其他条件与顺序', ()=>{
  assert.deepEqual(ids({search:'新山'}),[4]);
  assert.deepEqual(ids({search:'  local NEWS '}),[4]);
  assert.deepEqual(ids({search:'稿件',source:'槟城'}),[1,2]);
  assert.deepEqual(ids({search:'稿件 d',source:'槟城'}),[]);
});
