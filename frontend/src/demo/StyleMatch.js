import { blake2b } from "@noble/hashes/blake2b";
import { formats, styles } from "./StyleBook.js";

// Keep the original offsets for explaining the match, before hashing or ranking.
function* tokens(input) {
  for (const {0:token,index} of input.matchAll(/[a-z0-9]+/g)) yield [token,index];
  for (const {0:run,index} of input.matchAll(/[㐀-鿿豈-﫿]+/g)) {
    if (run.length===1) yield [run,index];
    for (let i=0;i<run.length-1;i++) yield [run.slice(i,i+2),index+i];
  }
}

// A shared hash bucket alone does not count as a shared phrase.
export function sharedFragments(input,sample) {
  const query=new Set(Array.from(tokens(input.toLowerCase()),([token])=>token));
  const lower=sample.toLowerCase();
  const marks=new Uint8Array(lower.length);
  for (const [token,start] of tokens(lower)) {
    if (query.has(token)) marks.fill(1,start,start+token.length);
  }
  const pieces=[];
  let offset=0;
  for (const char of sample) {
    const shared=!!marks[offset];
    const last=pieces.at(-1);
    if (last?.shared===shared) last.text+=char;
    else pieces.push({text:char,shared});
    // The lowercase form can be longer than the original (e.g. İ).
    offset+=char.toLowerCase().length;
  }
  return pieces;
}

// The backend's local-stable-v1 embedding (backend/app/embedding.py).
// Hash with a 16-byte BLAKE2b digest. Bucket = low 9 bits of its first eight bytes.
export function vector(text) {
  const input = text.toLowerCase();
  const result = new Float32Array(512);
  const counts = new Map();
  for (const [token] of tokens(input)) counts.set(token,(counts.get(token)||0)+1);
  for (const [token,n] of counts) {
    const hash = blake2b(token,{dkLen:16});
    result[(hash[6]&1)*256+hash[7]] += (hash[8]&1) ? -n : n;
  }
  const length = Math.hypot(...result);
  return length ? result.map(x=>x/length) : result;
}

const entries = Object.keys(styles).flatMap((key,i)=>Object.values(formats).map(item=>{
  const text=item.samples[i];
  return {key,text,values:vector(text)};
}));

// In-memory only. A page reload always returns to the built-in samples.
export const sampleLimit = 5;
export const sampleLength = 600;
const personal = [];

export function mySamples(style) {
  return personal.filter(e=>e.key===style).map(e=>e.text);
}

const normalized = text => text.normalize("NFKC").toLowerCase().replace(/\s+/gu," ").trim();

export function addSample(style,raw) {
  if (!Object.hasOwn(styles,style)) throw Error("请先选择风格库。");
  const text=raw.trim();
  if (!text) throw Error("请先粘贴范文。");
  if (text.length>sampleLength) throw Error("请选取 "+sampleLength+" 字以内的片段。");
  if ([...entries,...personal].some(e=>e.key===style && normalized(e.text)===normalized(text))) {
    throw Error("这个风格库已经有这篇范文。");
  }
  if (mySamples(style).length>=sampleLimit) throw Error("每个风格库最多添加 "+sampleLimit+" 篇，请先移除一篇。");
  const values=vector(text);
  if (!values.some(Boolean)) throw Error("请粘贴含中文、英文字母或数字的范文。");
  personal.unshift({key:style,text,values,personal:true});
}

export function removeSample(style,text) {
  const index=personal.findIndex(e=>e.key===style && e.text===text);
  if (index<0) throw Error("这篇范文不在当前风格库。");
  personal.splice(index,1);
}

export function matchStyle(text,style) {
  const q = vector(text);
  return [...personal,...entries].filter(e=>e.key===style)
    .map(({key,values,...sample})=>({...sample, score:q.reduce((sum,x,i)=>sum+x*values[i],0)}))
    .filter(e=>e.score>=0.18).sort((a,b)=>b.score-a.score).slice(0,3);
}

export function compose(id,style,selected) {
  const recipe=formats[id];
  const [title,lead]=recipe[style];
  const extra=recipe.facts.filter(([key])=>selected.includes(key)).map(([,line])=>line);
  return {title,content:[lead,...extra].join(style==="brief"?"":"\n\n")};
}
