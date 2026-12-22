// Load the linked plugin with the CLI's own Cordis and SkillRegistry, without an API request.
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';
import { realpathSync } from 'node:fs';
import { join } from 'node:path';
import assert from 'node:assert/strict';

const runtime = createRequire(realpathSync(process.argv[2]));
const load = id => import(pathToFileURL(runtime.resolve(id)));
const { Context } = await load('@deepseek-ai/cordis');
const { SkillRegistry } = await load('@deepseek-ai/dsh-skill');
const profile = createRequire(join(process.env.DSH_HOME, 'profiles/web/package.json'));
const plugin = await import(pathToFileURL(profile.resolve('x-personal-ops')));
const context = new Context();
context.plugin(SkillRegistry);
context.plugin(plugin);
await new Promise(resolve => setImmediate(resolve));
const skill = await context.skills.get('x-daily-report');
assert.equal(skill?.provider, 'x-personal-ops');
assert.ok(skill.content.includes('scripts/report.py') && skill.invocation.modelInvocable);
console.log(skill.resourceBase.path);
