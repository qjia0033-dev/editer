import test from "node:test";
import assert from "node:assert/strict";
import {examples} from "../src/demo/data.js";
import {formats,styles} from "../src/demo/StyleBook.js";
import {addSample,compose,matchStyle,mySamples,removeSample,sampleLength,sampleLimit,sharedFragments,vector} from "../src/demo/StyleMatch.js";

test("all built-in stories still retrieve the expected reference in each style",()=>{
  for (const {id,full_text} of examples) {
    for (const [i,key] of Object.keys(styles).entries()) {
      const results=matchStyle(full_text,key);
      assert.equal(results[0].text,formats[id].samples[i]);
      assert.ok(results.length<=3);
      assert.ok(results.every(({score},j)=>score>=0.18 && (!j || score<=results[j-1].score)));
    }
  }
});

test("match evidence preserves original text, casing and offsets",()=>{
  const text="İ 📰 书店夜读，RSS 2026年。24名。";
  const parts=sharedFragments("rss 书店夜读 20人。",text);
  assert.equal(parts.map(p=>p.text).join(""),text);
  assert.deepEqual(parts.filter(p=>p.shared).map(p=>p.text),["书店夜读","RSS"]);
  assert.deepEqual(sharedFragments("书店","书"),[{text:"书",shared:false}]);
  assert.deepEqual(sharedFragments("24","240"),[{text:"240",shared:false}]);
});

test("a hash collision never counts as an exact overlap",()=>{
  assert.deepEqual(vector("news26"),vector("news74"));
  assert.deepEqual(sharedFragments("news26","news74"),[{text:"news74",shared:false}]);
});

test("adding a reference changes retrieval in its own library only, never story facts",()=>{
  const sample="巴生谷的小型图书市集开放 940 个展位。";
  const initial=matchStyle(sample,"business");
  const before=compose("night","business",["预约方式"]);
  addSample("business","  "+sample+"  ");
  assert.deepEqual(mySamples("business"),[sample]);
  assert.equal(matchStyle(sample,"business")[0].personal,true);
  assert.equal(matchStyle(sample,"business")[0].text,sample);
  assert.ok(!matchStyle(sample,"brief").some(e=>e.personal));
  assert.deepEqual(compose("night","business",["预约方式"]),before);
  assert.throws(()=>removeSample("brief",sample));
  removeSample("business",sample);
  assert.deepEqual(matchStyle(sample,"business"),initial);
  assert.throws(()=>removeSample("business",formats.night.samples[1]));
});

test("adding samples rejects blanks, unsearchable input, long text and duplicates",()=>{
  assert.throws(()=>addSample("invalid","新稿"));
  assert.throws(()=>addSample("brief","   "));
  assert.throws(()=>addSample("brief"," 📰。"));
  assert.throws(()=>addSample("brief","夜".repeat(sampleLength+1)));
  assert.throws(()=>addSample("brief",formats.night.samples[0]));
  addSample("brief","RSS 来稿");
  assert.throws(()=>addSample("brief"," ｒｓｓ   来稿  "));
  assert.deepEqual(mySamples("brief"),["RSS 来稿"]);
  removeSample("brief","RSS 来稿");
});

test("library capacity is per style and removing a sample frees a slot",()=>{
  for(let i=0;i<sampleLimit;i++) addSample("faq","范文 "+i);
  assert.throws(()=>addSample("faq","额外范文"));
  addSample("business","额外范文");
  removeSample("faq","范文 0");
  addSample("faq","额外范文");
  assert.equal(mySamples("faq").length,sampleLimit);
  for(const key of ["faq","business"]) {
    for(const text of mySamples(key)) removeSample(key,text);
  }
});
