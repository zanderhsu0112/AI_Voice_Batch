import { promises as fs } from "node:fs";
import path from "node:path";

import yaml from "js-yaml";

import { parseCsv, toArsenalAssets } from "@/lib/csv";
import { paths } from "@/lib/paths";
import type {
  ArsenalAsset,
  ContextPack,
  CoreDocument,
  LoadedPatch,
  OutputSchema,
  PatchManifest,
  ProjectCase,
  StageRouter
} from "@/lib/types";

async function readYamlFile<T>(file: string): Promise<T> {
  const raw = await fs.readFile(file, "utf8");
  return yaml.load(raw) as T;
}

async function readMarkdownDirectory(directory: string): Promise<CoreDocument[]> {
  const entries = await fs.readdir(directory, { withFileTypes: true });
  const files = entries.filter((entry) => entry.isFile() && entry.name.endsWith(".md"));

  return Promise.all(
    files.map(async (entry) => {
      const file = path.join(directory, entry.name);
      const content = await fs.readFile(file, "utf8");
      return {
        title: entry.name.replace(/\.md$/i, ""),
        file: entry.name,
        content
      };
    })
  );
}

export function selectPatchIds(project: ProjectCase, router: StageRouter, manifest: PatchManifest): string[] {
  const route = router.routes?.[project.project_type]?.[project.current_stage] ?? router.routes?.default?.[project.current_stage];
  const routedPatches = route?.patches ?? router.defaults?.patches ?? [];
  const targetPatches = Object.entries(manifest.patches)
    .filter(([, patch]) => patch.applies_to_targets?.includes(project.output_target))
    .map(([id]) => id);
  const stagePatches = Object.entries(manifest.patches)
    .filter(([, patch]) => patch.applies_to_stages?.includes(project.current_stage))
    .map(([id]) => id);

  return Array.from(new Set([...routedPatches, ...targetPatches, ...stagePatches]));
}

async function loadPatches(patchIds: string[], manifest: PatchManifest): Promise<LoadedPatch[]> {
  const patches = await Promise.all(
    patchIds.map(async (id) => {
      const item = manifest.patches[id];
      if (!item) {
        return null;
      }

      const content = await fs.readFile(path.join(paths.patches, item.file), "utf8");
      return {
        id,
        title: item.title,
        file: item.file,
        content
      };
    })
  );

  return patches.filter((patch): patch is LoadedPatch => patch !== null);
}

async function loadArsenalAssets(): Promise<ArsenalAsset[]> {
  const entries = await fs.readdir(paths.arsenal, { withFileTypes: true });
  const csvFiles = entries.filter((entry) => entry.isFile() && entry.name.endsWith(".csv"));
  const assets = await Promise.all(
    csvFiles.map(async (entry) => {
      const raw = await fs.readFile(path.join(paths.arsenal, entry.name), "utf8");
      return toArsenalAssets(parseCsv(raw));
    })
  );
  return assets.flat();
}

export function suggestAssets(project: ProjectCase, assets: ArsenalAsset[]): ArsenalAsset[] {
  const target = project.output_target.toLowerCase();
  const stage = project.current_stage.toLowerCase();
  const type = project.project_type.toLowerCase();

  return assets
    .filter((asset) => {
      const haystack = `${asset.category} ${asset.tags} ${asset.notes}`.toLowerCase();
      return haystack.includes(target) || haystack.includes(stage) || haystack.includes(type);
    })
    .slice(0, project.depth_mode === "Deep" ? 8 : project.depth_mode === "Normal" ? 5 : 3);
}

function section(title: string, body: string): string {
  return `## ${title}\n\n${body.trim() || "_No data loaded._"}`;
}

export function renderContextPackMarkdown(
  project: ProjectCase,
  coreDocuments: CoreDocument[],
  patches: LoadedPatch[],
  assets: ArsenalAsset[],
  outputSchema: OutputSchema,
  timeline: string[]
): string {
  const loadedCore = coreDocuments.map((doc) => `- ${doc.title} (${doc.file})`).join("\n");
  const loadedPatches = patches.map((patch) => `- ${patch.title} (${patch.id})`).join("\n");
  const assetSuggestions = assets
    .map((asset) => `- ${asset.name} [${asset.category}] ${asset.tags}：${asset.notes}`)
    .join("\n");
  const outputInstruction = outputSchema.output_targets[project.output_target] ?? "產生符合 output_target 的本地輸出指令。";
  const checklist = outputSchema.red_team_checklist.map((item) => `- [ ] ${item}`).join("\n");

  return [
    `# Context Pack: ${project.project_name}`,
    section(
      "Project Brief",
      [
        `- project_type: ${project.project_type}`,
        `- current_stage: ${project.current_stage}`,
        `- depth_mode: ${project.depth_mode}`,
        `- output_target: ${project.output_target}`,
        "",
        project.brief
      ].join("\n")
    ),
    section("Loaded Core Documents", loadedCore),
    section("Loaded Patches", loadedPatches),
    section("Asset Suggestions", assetSuggestions),
    section("Output Instructions", outputInstruction),
    section("Red Team Checklist", checklist),
    section("Next Action", `依照 ${project.current_stage} 階段，完成 ${project.output_target} 的下一版輸出，並回填 QA 結果。`),
    section("Stage Timeline", timeline.map((stage) => `- ${stage === project.current_stage ? "**" : ""}${stage}${stage === project.current_stage ? "**" : ""}`).join("\n"))
  ].join("\n\n");
}

export async function generateContextPack(project: ProjectCase): Promise<ContextPack> {
  const [manifest, router, outputSchema, constitutionDocs, navigatorDocs, allAssets] = await Promise.all([
    readYamlFile<PatchManifest>(path.join(paths.rules, "patch_manifest.yaml")),
    readYamlFile<StageRouter>(path.join(paths.rules, "stage_router.yaml")),
    readYamlFile<OutputSchema>(path.join(paths.rules, "output_schema.yaml")),
    readMarkdownDirectory(paths.constitution),
    readMarkdownDirectory(paths.navigator),
    loadArsenalAssets()
  ]);

  const patchIds = selectPatchIds(project, router, manifest);
  const loadedPatches = await loadPatches(patchIds, manifest);
  const assetSuggestions = suggestAssets(project, allAssets);
  const timeline = router.defaults?.timeline ?? ["intake", "design", "production", "qa"];
  const loadedCoreDocuments = [...constitutionDocs, ...navigatorDocs];
  const redTeamChecklist = outputSchema.red_team_checklist;
  const markdown = renderContextPackMarkdown(
    project,
    loadedCoreDocuments,
    loadedPatches,
    assetSuggestions,
    outputSchema,
    timeline
  );

  return {
    markdown,
    loadedCoreDocuments,
    loadedPatches,
    assetSuggestions,
    redTeamChecklist,
    timeline,
    generatedAt: new Date().toISOString()
  };
}
