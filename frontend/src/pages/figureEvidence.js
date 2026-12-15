// Each span addresses the exact saved text in UTF-16. Never locate values by
// substring: 12 stores, 12%, and 120 stores are three different groups.
export function excerpts(text, spans) {
  if (!spans.length) return [];
  const sentences = new Intl.Segmenter("zh", {granularity:"sentence"}).segment(text);
  const result = [];
  for (const [start, end] of spans) {
    if (!(start >= 0 && start < end && end <= text.length)) throw Error("数字位置超出了本版稿件的范围。");
    let record = result.at(-1);
    if (!record || start >= record.end) {
      const {segment, index} = sentences.containing(start);
      record = {start:index, end:index+segment.length, marks:[]};
      result.push(record);
    }
    if (record.end < end) {
      const last = sentences.containing(end-1);
      record.end = last.index + last.segment.length;
    }
    record.marks.push([start-record.start,end-record.start]);
  }
  return result.map(r=>({...r, text:text.slice(r.start,r.end)}));
}

export function checkRecord(draft) {
  const {revision,available,evidence,new:added,dropped,title_new,body_new}=draft.current_check;
  if (!available || !evidence || revision!==(draft.edit_count??0)) throw Error("核对记录和当前稿件版本不一致。");
  return {
    schema:"newsroom.figures.v1", draft_id:draft.id, article_id:draft.article_id,
    revision, saved_at:draft.updated_at, title:draft.title,
    // Keep one copy of each checked passage. Offset pairs are [start,end).
    text:{headline:draft.title,body:draft.content,source:evidence.source_text},
    new:added, title_new, body_new, dropped, offsets:"UTF-16 [start,end)", groups:evidence.groups,
  };
}
