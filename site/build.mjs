import { mkdir, readFile, writeFile } from "node:fs/promises";
import { Buffer } from "node:buffer";
import { fileURLToPath } from "node:url";

const file = (path) => fileURLToPath(new URL(path, import.meta.url));
let html = await readFile(file("index.html"), "utf8");
const styles = await readFile(file("portfolio.css"), "utf8");
const printStyles = await readFile(file("print.css"), "utf8");
const script = await readFile(file("portfolio.js"), "utf8");
html = html.replace('<link rel="stylesheet" href="portfolio.css">', () => `<style>\n${styles}\n</style>`);
html = html.replace('<link rel="stylesheet" href="print.css" media="print">', () => `<style media="print">\n${printStyles}\n</style>`);
html = html.replace('<script src="portfolio.js" defer></script>', "");
html = html.replace("</body>", () => `<script>\n${script}\n</script>\n</body>`);
const images = [...new Set(Array.from(html.matchAll(/src="(public\/portfolio\/[\w-]+\.webp)"/g), (match) => match[1]))];
for (const path of images) {
  const image = await readFile(file(path));
  html = html.replaceAll(`src="${path}"`, `src="data:image/webp;base64,${Buffer.from(image).toString("base64")}"`);
}
await mkdir(file("dist"), { recursive: true });
await writeFile(file("dist/index.html"), html);
