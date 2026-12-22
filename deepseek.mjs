// Keep the prompt and resources in the same bundle used by Codex and Claude.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

export const name = "x-personal-ops";
export const inject = ["skills"];

export function apply(ctx) {
  const base = dirname(fileURLToPath(import.meta.url));
  const skill = "x-daily-report";
  const directory = join(base, "skills", skill);
  const path = join(directory, "SKILL.md");
  const raw = readFileSync(path, "utf8").replaceAll("\r\n", "\n");
  // The bundled skill uses a single line for each frontmatter field.
  const meta = raw.match(/^---\nname: ([^\n]+)\ndescription: ([^\n]+)\n---\n/);
  if (!meta || meta[1] !== skill) throw new Error("Invalid x-daily-report metadata");
  ctx.skills.register({
    name: skill, path, source: "bundled", provider: name,
    description: meta[2], content: raw.slice(meta[0].length).trim(),
    resourceBase: { kind: "directory", path: directory }
  });
}
