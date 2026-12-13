import {readFile,writeFile} from "node:fs/promises";
import {join} from "node:path";
const root="dist-demo";
let html=await readFile(join(root,"index.html"),"utf8");
const [js,css]=await Promise.all(["js","css"].map(ext=>{
  const name=html.match(new RegExp('"(\\./assets/index-[\\w-]+\\.'+ext+')"'));
  if(!name) throw Error("未找到 "+ext);
  return readFile(join(root,name[1]),"utf8");
}));
if(/<\/script|sourceMappingURL|editer\.token|\/auth\/login|\/settings\/rewrite|\/Users\//i.test(js)) throw Error("演示包含非预期内容");
html=html.replace(/<script type="module"[^>]*><\/script>/,"")
  .replace(/<link rel="stylesheet"[^>]*>/,()=>"<style>"+css+"</style>")
  .replace("<title>编辑工作台",'<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; script-src \'unsafe-inline\'; img-src data:; connect-src \'none\'; form-action \'none\'; base-uri \'none\'">\n    <title>中文工作台演示')
  .replace("</body>",()=>"<script type=\"module\">"+js+"</script></body>");
if(/(?:src|href)="\.\/assets/.test(html)) throw Error("演示有外部依赖");
await writeFile(join(root,"index.html"),html);
