export type DepthMode = "Lite" | "Normal" | "Deep";
export type OutputTarget = "BGM" | "SFX" | "Vocal" | "Cubase" | "Suno" | "MJ" | "ComfyUI";

export interface ProjectCaseInput {
  project_name: string;
  project_type: string;
  current_stage: string;
  depth_mode: DepthMode;
  output_target: OutputTarget;
  brief: string;
}

export interface ProjectCase extends ProjectCaseInput {
  id: string;
  created_at: string;
  updated_at: string;
  context_pack?: ContextPack;
}

export interface PatchManifestItem {
  title: string;
  file: string;
  applies_to_targets?: OutputTarget[];
  applies_to_stages?: string[];
}

export interface PatchManifest {
  patches: Record<string, PatchManifestItem>;
}

export interface StageRouter {
  defaults?: {
    patches?: string[];
    timeline?: string[];
  };
  routes?: Record<string, Record<string, { patches?: string[] }>>;
}

export interface OutputSchema {
  sections: string[];
  red_team_checklist: string[];
  output_targets: Record<OutputTarget, string>;
}

export interface CoreDocument {
  title: string;
  file: string;
  content: string;
}

export interface LoadedPatch {
  id: string;
  title: string;
  file: string;
  content: string;
}

export interface ArsenalAsset {
  asset_id: string;
  name: string;
  category: string;
  tags: string;
  notes: string;
}

export interface ContextPack {
  markdown: string;
  loadedCoreDocuments: CoreDocument[];
  loadedPatches: LoadedPatch[];
  assetSuggestions: ArsenalAsset[];
  redTeamChecklist: string[];
  timeline: string[];
  generatedAt: string;
}
