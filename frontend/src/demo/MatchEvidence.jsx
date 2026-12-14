import React from "react";
import {sharedFragments} from "./StyleMatch.js";
import "./MatchEvidence.css";

export function MatchEvidence({match,input}) {
  const pieces=sharedFragments(input,match.text);
  return <blockquote className="match-evidence">
    <span className="evidence-label">
      {match.personal?"我的范文":"示例范文"} · {pieces.some(p=>p.shared)?"下划线标出与来稿重合的字词":"没有重合的字词"}
    </span>
    <div className="evidence-text">
      {pieces.map(({text,shared},i)=>shared?<mark key={i}>{text}</mark>:text)}
    </div>
  </blockquote>;
}
