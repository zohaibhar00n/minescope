import rss from '@astrojs/rss';
import type { APIContext } from 'astro';
import { SITE, getArticles } from '../lib/site';
export async function GET(context: APIContext) {
  const items = (await getArticles()).slice(0, 50);
  return rss({
    title: SITE.name,
    description: SITE.description,
    site: context.site!,
    items: items.map((a) => ({ title: a.data.title, description: a.data.description, pubDate: a.data.date, link: `/articles/${a.id}/`, categories: [a.data.category, ...a.data.tags] })),
  });
}
