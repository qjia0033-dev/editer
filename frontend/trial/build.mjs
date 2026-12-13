import { mkdir, readFile, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { build } from "vite";

const root = fileURLToPath(new URL("./", import.meta.url));
const [source, css, bundle] = await Promise.all([
  readFile(root + "index.html", "utf8"),
  readFile(root + "trial.css", "utf8"),
  build({
    root, configFile: false, publicDir: false, logLevel: "error",
    build: { write: false, rollupOptions: { input: root + "trial.js", output: { format: "iife" } } },
  }),
]);
const [{code}] = bundle.output;
if (bundle.output.length !== 1 || !code || /<\/script|sourceMappingURL|\/Users\//i.test(code))
  throw Error("计时页构建结果异常");
const html = source.replace('<link rel="stylesheet" href="trial.css">', () => "<style>"+css+"</style>")
  .replace('<script type="module" src="trial.js"></script>', () => "<script>"+code+"</script>");
if (/<script[^>]*src=|<link rel="stylesheet"/.test(html)) throw Error("计时页未完整打包");
await mkdir(root+"dist", {recursive:true});
await writeFile(root+"dist/index.html", html);
