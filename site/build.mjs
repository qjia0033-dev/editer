import { bundlePortfolio } from "../frontend/portfolio-build.mjs";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";

const file = (path) => fileURLToPath(new URL(path, import.meta.url));
const [source, projects, styles, printStyles, script] = await Promise.all([
  readFile(file("index.html"), "utf8"),
  readFile(file("projects.html"), "utf8"),
  readFile(file("portfolio.css"), "utf8"),
  readFile(file("print.css"), "utf8"),
  bundlePortfolio(file("portfolio.js"))
]);
let html = source.replace('<link rel="stylesheet" href="portfolio.css">', () => `<style>\n${styles}\n</style>`);
html = html.replace('<link rel="stylesheet" href="print.css" media="print">', () => `<style media="print">\n${printStyles}\n</style>`);
html = html.replace('  <script type="module" src="portfolio.js"></script>\n', "");
html = html.replace("</body>", () => `<script>\n${script}\n</script>\n</body>`);

async function standalone(page, output) {
  const images = new Set(Array.from(page.matchAll(/src="(public\/portfolio\/[\w-]+\.(?:webp|jpg|png))"/g), m => m[1]));
  const assets = await Promise.all([...images].map(async path => {
    const mime = path.endsWith(".jpg") ? "jpeg" : path.split(".").pop();
    const data = await readFile(file(path));
    return [path, `data:image/${mime};base64,${data.toString("base64")}`];
  }));
  for (const [path, url] of assets) page = page.replaceAll(`src="${path}"`, `src="${url}"`);
  if (/<(?:script|img)\b[^>]*\bsrc="(?!data:)|<link rel="stylesheet"/.test(page)) {
    throw new Error("作品集仍依赖外部脚本、图片或样式。");
  }
  await writeFile(file(output), page);
}
await mkdir(file("dist/projects"), {recursive:true});
await Promise.all([standalone(html,"dist/index.html"), standalone(projects,"dist/projects/index.html")]);
