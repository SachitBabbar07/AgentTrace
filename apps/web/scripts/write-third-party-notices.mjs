import { readFile, writeFile } from 'node:fs/promises';

const webRoot = new URL('../', import.meta.url);
const readText = (path) => readFile(new URL(path, webRoot), 'utf8');
const notices = JSON.parse(await readText('dist/.vite/bundled-licenses.json'));

// Vite's manifest walks JavaScript chunks. Include font assets and the virtual
// module preload helper even when their packages do not appear in the manifest.
for (const [name, file] of [
  ['@fontsource-variable/inter', 'LICENSE'],
  ['@fontsource/ibm-plex-mono', 'LICENSE'],
  ['vite', 'LICENSE.md'],
]) {
  const directory = `node_modules/${name}/`;
  const { version, license: identifier } = JSON.parse(await readText(`${directory}package.json`));
  if (notices.some((entry) => entry.name === name && entry.version === version)) continue;

  const upstream = await readText(`${directory}${file}`);
  const text = name === 'vite'
    ? upstream.split(/^# Licenses of bundled dependencies$/m)[0]
    : upstream;
  notices.push({ name, version, identifier, text });
}

const sections = notices
  .sort((a, b) => a.name.localeCompare(b.name) || a.version.localeCompare(b.version))
  .map(({ name, version, identifier, text }) => {
    if (!text?.trim()) throw new Error(`Missing license text for ${name}@${version}`);
    const versionedName = `${name}@${version}`;
    return `${identifier ? `${versionedName} (${identifier})` : versionedName}\n\n${text.trim()}`;
  });

await writeFile(
  new URL('dist/assets/third-party-notices.txt', webRoot),
  `AgentTrace browser distribution\nThird-party notices\n\n${sections.join('\n\n' + '-'.repeat(72) + '\n\n')}\n`,
  'utf8',
);
