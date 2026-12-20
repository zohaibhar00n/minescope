// Checks the built site: every internal link and asset resolves, every page has a title,
// description and canonical link, and the sitemap, RSS feed and robots.txt exist.
import { readFileSync, existsSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';

const dist = process.argv[2] || 'site/dist';
const pages = [];
(function walk(d) { for (const f of readdirSync(d)) { const p = join(d, f); statSync(p).isDirectory() ? walk(p) : p.endsWith('.html') && pages.push(p); } })(dist);
const problems = [];
const exists = (href) => {
  const clean = decodeURIComponent(href.split('#')[0].split('?')[0]);
  if (!clean || clean === '/') return existsSync(join(dist, 'index.html'));
  const p = join(dist, clean);
  return existsSync(p) && (statSync(p).isFile() || existsSync(join(p, 'index.html')));
};
for (const file of pages) {
  const html = readFileSync(file, 'utf8');
  const rel = file.slice(dist.length);
  const isRedirect = rel.startsWith('/go/');
  if (!isRedirect) {
    if (!/<title>[^<]{5,}<\/title>/.test(html)) problems.push(`${rel}: missing title`);
    if (!/<meta name="description" content="[^"]{20,}"/.test(html)) problems.push(`${rel}: missing description`);
    if (!/<link rel="canonical"/.test(html)) problems.push(`${rel}: missing canonical`);
  }
  for (const m of html.matchAll(/(?:href|src)="(\/[^"]*)"/g)) {
    const href = m[1];
    if (href.startsWith('//') || href.startsWith('/pagefind/')) continue;
    if (!exists(href)) problems.push(`${rel}: broken internal link ${href}`);
  }
}
for (const f of ['sitemap-index.xml', 'rss.xml', 'robots.txt', 'build.json', '404.html']) if (!existsSync(join(dist, f))) problems.push(`missing ${f}`);
console.log(`${pages.length} pages checked, ${problems.length} problems`);
problems.slice(0, 50).forEach((p) => console.log(' -', p));
process.exit(problems.length ? 1 : 0);
