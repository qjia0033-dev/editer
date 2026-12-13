import React, {useEffect, useLayoutEffect, useRef, useState} from "react";
import {tf, useLang} from "../i18n.js";

// Only reveal newly written feedback. Existing stories and history stay immediately readable.
export function Feedback({fresh,children}){
  const [animated,setAnimated]=useState(()=>fresh && !window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  useEffect(()=>{
    if(!animated)return;
    const media=window.matchMedia("(prefers-reduced-motion: reduce)");
    const stop=()=>setAnimated(false);
    const timer=setTimeout(stop,510);
    media.addEventListener("change",stop);
    return ()=>{clearTimeout(timer); media.removeEventListener("change",stop);};
  },[animated]);
  return <p className="editor-feedback">{animated ? Array.from(children,(c,i)=>
    <span key={i} style={{animationDelay:Math.min(i*16,230)+"ms"}}>{c}</span>) : children}</p>;
}

// Keep the reader's scroll anchor stable when the next workflow event arrives.
export function LiveHistory({events,open,children}){
  const lang=useLang();
  const feed=useRef(null), follow=useRef(true);
  const [paused,setPaused]=useState(false);
  const latest=()=>{
    const el=feed.current;
    el.scrollTop=el.scrollHeight;
    follow.current=true;
    setPaused(false);
  };
  function readPosition(){
    const el=feed.current;
    const near=el.scrollHeight-el.clientHeight-el.scrollTop<=48;
    follow.current=near;
    setPaused(!near);
  }
  useLayoutEffect(()=>{
    if(open && follow.current) latest();
  },[events.length,open,lang]);
  useEffect(()=>{
    if(!open) return;
    const observer=new ResizeObserver(()=>{if(follow.current)latest();});
    observer.observe(feed.current);
    return ()=>observer.disconnect();
  },[open]);
  return <div className="event-fold" aria-hidden={!open} inert={open?undefined:""}>
    <div className="event-clip">
      <div className="event-body">
        <div className="event-feed" ref={feed} role="log" aria-label={tf("处理记录列表","Activity log")} tabIndex={open?0:-1} onScroll={readPosition}>
          <ol>{events.map(e=><li key={e.id}><span>{lang==="en"&&e.message_en?e.message_en:e.message}</span><time>{e.at?.includes("T")?e.at.slice(11,19):e.at}</time></li>)}</ol>
        </div>
        {paused && <button className="jump-event" onClick={()=>{latest();feed.current.focus({preventScroll:true});}}>{tf("跳至最新","Jump to latest")} ↓</button>}
        {children}
      </div>
    </div>
  </div>;
}
