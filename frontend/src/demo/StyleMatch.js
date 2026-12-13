import { blake2b } from "@noble/hashes/blake2b";
import { formats, styles } from "./StyleBook.js";

// The backend's local-stable-v1 embedding (backend/app/embedding.py).
// Hash with a 16-byte BLAKE2b digest. Bucket = low 9 bits of its first eight bytes.
export function vector(text) {
  const input = text.toLowerCase();
  const result = new Float32Array(512);
  const tokens = input.match(/[a-z0-9]+/g) || [];
  for (const run of input.match(/[㐀-鿿豈-﫿]+/g) || []) {
    if (run.length === 1) tokens.push(run);
    for (let i=0;i<run.length-1;i++) tokens.push(run.slice(i,i+2));
  }
  const counts = new Map();
  for (const token of tokens) counts.set(token,(counts.get(token)||0)+1);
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

export function matchStyle(text,style) {
  const q = vector(text);
  return entries.filter(e=>e.key===style)
    .map(e=>({text:e.text, score:q.reduce((sum,x,i)=>sum+x*e.values[i],0)}))
    .filter(e=>e.score>=0.18).sort((a,b)=>b.score-a.score).slice(0,3);
}

export function compose(id,style,selected) {
  const recipe=formats[id];
  const [title,lead]=recipe[style];
  const extra=recipe.facts.filter(([key])=>selected.includes(key)).map(([,line])=>line);
  return {title,content:[lead,...extra].join(style==="brief"?"":"\n\n")};
}
