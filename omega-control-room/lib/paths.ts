import path from "node:path";

export const rootDir = process.cwd();
export const dataDir = path.join(rootDir, "data");
export const outputDir = path.join(rootDir, "output");

export const paths = {
  constitution: path.join(dataDir, "constitution"),
  navigator: path.join(dataDir, "navigator"),
  patches: path.join(dataDir, "patches"),
  arsenal: path.join(dataDir, "arsenal"),
  rules: path.join(dataDir, "rules"),
  projects: path.join(dataDir, "projects"),
  contextPacks: path.join(outputDir, "context_packs"),
  htmlExports: path.join(outputDir, "html_exports")
};
