// The portfolio runs the same example matcher as the React demo, including offline.
import { build } from "vite";

export async function bundlePortfolio(input) {
  const bundle = await build({
    configFile: false, publicDir: false, logLevel: "error",
    build: {write: false, rollupOptions: {input, output: {format: "iife"}}}
  });
  const [{code}] = bundle.output;
  if (bundle.output.length !== 1 || !code || /<\/script|sourceMappingURL|\/Users\//i.test(code))
    throw Error("作品集脚本未完整打包");
  return code;
}
