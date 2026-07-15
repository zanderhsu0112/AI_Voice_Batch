import { promises as fs } from "node:fs";
import path from "node:path";

import { paths } from "@/lib/paths";
import type { ProjectCase, ProjectCaseInput } from "@/lib/types";

export function safeSlug(value: string): string {
  return value
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9\u4e00-\u9fff]+/gi, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 80) || "project";
}

export async function ensureDirectories(): Promise<void> {
  await Promise.all([
    fs.mkdir(paths.projects, { recursive: true }),
    fs.mkdir(paths.contextPacks, { recursive: true }),
    fs.mkdir(paths.htmlExports, { recursive: true })
  ]);
}

export async function listProjects(): Promise<ProjectCase[]> {
  await ensureDirectories();
  const entries = await fs.readdir(paths.projects, { withFileTypes: true });
  const projects = await Promise.all(
    entries
      .filter((entry) => entry.isFile() && entry.name.endsWith(".json"))
      .map(async (entry) => {
        const raw = await fs.readFile(path.join(paths.projects, entry.name), "utf8");
        return JSON.parse(raw) as ProjectCase;
      })
  );

  return projects.sort((a, b) => b.updated_at.localeCompare(a.updated_at));
}

export async function getProject(id: string): Promise<ProjectCase | null> {
  await ensureDirectories();
  const file = path.join(paths.projects, `${id}.json`);

  try {
    const raw = await fs.readFile(file, "utf8");
    return JSON.parse(raw) as ProjectCase;
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === "ENOENT") {
      return null;
    }
    throw error;
  }
}

export async function saveProject(project: ProjectCase): Promise<ProjectCase> {
  await ensureDirectories();
  project.updated_at = new Date().toISOString();
  await fs.writeFile(path.join(paths.projects, `${project.id}.json`), JSON.stringify(project, null, 2), "utf8");
  return project;
}

export async function createProject(input: ProjectCaseInput): Promise<ProjectCase> {
  const now = new Date().toISOString();
  const id = `${safeSlug(input.project_name)}-${Date.now().toString(36)}`;
  return saveProject({
    ...input,
    id,
    created_at: now,
    updated_at: now
  });
}

export async function exportContextPack(project: ProjectCase): Promise<string> {
  if (!project.context_pack) {
    throw new Error("案件尚未產生 Context Pack");
  }

  await ensureDirectories();
  const filename = `${safeSlug(project.project_name)}-${project.id}.md`;
  const file = path.join(paths.contextPacks, filename);
  await fs.writeFile(file, project.context_pack.markdown, "utf8");
  return file;
}
