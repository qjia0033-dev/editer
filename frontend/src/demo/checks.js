// Standalone Chinese demo. Compare the same typed figures as backend/app/fact_check.py.
// The source is the article itself, never the demo's generated timestamp or other stories.
const powers = new Map(Object.entries({
  "万亿":12, "十亿":9, "百万":6, "亿":8, "万":4, "千":3,
  trillion:12, billion:9, million:6, thousand:3, bn:9, b:9, m:6, k:3,
}));
const quarter = /(?<![a-z])Q([1-4])(?!\d)|第([一二三四1-4])季度/gi;
const amount = /(?<![\d.])([−+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)(?:[ \t]*(万亿|十亿|百万|亿|万|千|trillion|billion|million|thousand|bn|b|m|k)(?![a-z]))?(?:[ \t]*(%|(?:个\s*)?百分点|percent(?:age)?(?:\s+points?)?\b|per\s+cent\b))?/gi;

// Use a digit string and a base-ten exponent. Number() rounds large amounts.
function decimal(raw, scale) {
  const [whole, fraction = ""] = raw.replace(/[,+−-]/g, "").split(".");
  const digits = (whole + fraction).replace(/^0+/, "");
  if (!digits) return "0";
  const mantissa = digits.replace(/0+$/, "");
  const exponent = scale - fraction.length + digits.length - mantissa.length;
  return (/^[−-]/.test(raw) ? "-" : "") + mantissa + "e" + exponent;
}

function figures(input, headline = false) {
  let text = input.normalize("NFKC");
  // NFKC can expand one character into several. Keep exact browser offsets into the original.
  const span = originalSpan(input, text);
  if (!headline) text = text.replace(/^[ \t]*\d{1,2}[ \t]*[.、)][ \t]+/gm, raw=>" ".repeat(raw.length));
  const items = [];
  text = text.replace(quarter, (raw, q, ordinal, index) => {
    const digit = q || ordinal;
    items.push([index, "quarter:" + ("一二三四".indexOf(digit) + 1 || digit), raw]);
    return " ".repeat(raw.length);
  });
  for (const match of text.matchAll(amount)) {
    const [raw, digits, scale, pct] = match;
    const isMonth = /^[ \t]*月/.test(text.slice(match.index + raw.length));
    const type = pct ? "pct" : isMonth ? "month" : "num";
    const value = decimal(digits, scale ? powers.get(scale.toLowerCase()) : 0);
    items.push([match.index, type + ":" + value, raw]);
  }
  const result = new Map();
  for (const [index,key,raw] of items.sort((a,b)=>a[0]-b[0])) {
    if (!result.has(key)) result.set(key,{raw,spans:[]});
    result.get(key).spans.push(span(index,index+raw.length));
  }
  return result;
}

function originalSpan(input, normalized) {
  if (input === normalized) return (start,end)=>[start,end];
  const startAt=[], endAt=[];
  for (const {segment,index} of new Intl.Segmenter("zh").segment(input)) {
    const length=segment.normalize("NFKC").length;
    for (let i=0;i<length;i++) {
      startAt.push(index);
      endAt.push(index+segment.length);
    }
  }
  if (startAt.length!==normalized.length) throw Error("无法在原文中定位数字。");
  return (start,end)=>[startAt[start],endAt[end-1]];
}

function evidence(source_text, source, headline, body) {
  const groups = new Map();
  for(const [field,items] of Object.entries({headline,body,source})) {
    for(const [key,{raw,spans}] of items) {
      if(!groups.has(key)) groups.set(key,{label:raw,kind:key.split(":")[0],headline:[],body:[],source:[]});
      groups.get(key)[field]=spans;
    }
  }
  return {source_text,groups:[...groups.values()]};
}

function missing(values, known) {
  return Array.from(values).filter(([key])=>!known.has(key)).map(([,item])=>item.raw);
}

// Keep the editor's existing annotation while its exact marked text remains.
// Punctuation and spacing are typography, not a change to the highlighted words.
const words = s => s.normalize("NFKC").replace(/[\p{White_Space}\p{P}\p{Cf}]/gu, "");
export function checkDraft(draft) {
  const {title, content, original, proof, edit_count} = draft;
  const source = draft.source_title ? draft.source_title+"\n"+original : original;
  const src = figures(source);
  const head = figures(title, true), body = figures(content);
  const combined = new Map([...head, ...body]);
  return {
    title_issue: !!proof && words(title).includes(words(proof.problem)),
    current_check: {
      revision: edit_count, available: true, evidence:evidence(source,src,head,body),
      title_new: missing(head,src), body_new: missing(body,src),
      new: missing(combined,src), dropped: missing(src,combined),
    },
  };
}
