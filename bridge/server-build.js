import { createHash } from 'node:crypto';
import { globSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

// The two /healthz build tags cover the game clients. The launcher also needs to
// distinguish processes that loaded different 4v4 rules or Studio handlers.
const sources = [
  'start.js', 'bridge/*.js',
  'game_ops/public/studio/**/*.{html,css,js}', 'game_ops/public/i18n/*.json',
  'game_ops/server/index.js', 'game_ops/server/studio/**/*.js',
  'game/server/match/**/*.js', 'game_ops/server/match/**/*.js',
];

export function computeServerBuild(root = fileURLToPath(new URL('../', import.meta.url))) {
  const hash = createHash('sha256');
  for (const file of globSync(sources, { cwd: root }).sort()) {
    hash.update(file).update('\0').update(readFileSync(path.join(root, file))).update('\0');
  }
  return hash.digest('hex').slice(0, 16);
}
