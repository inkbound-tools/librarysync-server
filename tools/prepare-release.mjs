import { readFileSync, writeFileSync } from 'node:fs';

const version = process.argv[2];
if (!/^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$/.test(version ?? '')) {
  throw new Error('Expected a semantic version');
}

const initUrl = new URL('../librarysync_server/__init__.py', import.meta.url);
const initSrc = readFileSync(initUrl, 'utf8');
if ((initSrc.match(/__version__ = "[^"]+"/g) ?? []).length !== 1) {
  throw new Error('Expected exactly one __version__ in librarysync_server/__init__.py');
}
writeFileSync(initUrl, initSrc.replace(/__version__ = "[^"]+"/, `__version__ = "${version}"`));

const pyprojUrl = new URL('../pyproject.toml', import.meta.url);
const pyprojSrc = readFileSync(pyprojUrl, 'utf8');
if ((pyprojSrc.match(/^version = "[^"]+"/gm) ?? []).length !== 1) {
  throw new Error('Expected exactly one version in pyproject.toml');
}
writeFileSync(pyprojUrl, pyprojSrc.replace(/^version = "[^"]+"/m, `version = "${version}"`));
