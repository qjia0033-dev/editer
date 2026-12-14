import React from "react";
import { Panel, Btn } from "../components/ui.jsx";
export default function Settings(){
  return <Panel title="中文演示版">
    <p>你可以修改来稿标题和正文、给草稿打分、退回修改，也可以通过审核后下载文件。</p>
    <p>内置来稿和初稿为示例。你也可以粘贴自己的来稿或范文。查重和超时使用预设情境，演示不会调用模型、连接外部订阅源或向网站发稿。</p>
    <p>所有改动仅保存在当前页面中，刷新或关闭页面后清除。已下载的文件会保留。</p>
    <Btn onClick={()=>location.reload()}>恢复初始数据</Btn>
  </Panel>
}
