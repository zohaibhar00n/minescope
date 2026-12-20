import settings from '../../../config/site.json';
import categories from '../../../config/categories.json';
import { getCollection, type CollectionEntry } from 'astro:content';

export const SITE = settings;
export const CATEGORIES = categories;
export type Article = CollectionEntry<'articles'>;

export function categoryByKey(key: string) {
  return CATEGORIES.find((c) => c.key === key);
}

/** True when this build is the isolated test site (Cloudflare preview branch). */
export const IS_TEST_BUILD = !!process.env.CF_PAGES_BRANCH && process.env.CF_PAGES_BRANCH !== settings.productionBranch;

/** All articles that should appear on this build, newest first. Test articles only appear on test builds. */
export async function getArticles(): Promise<Article[]> {
  const all = await getCollection('articles', (e) => IS_TEST_BUILD || !e.data.test);
  return all.sort((a, b) => b.data.date.valueOf() - a.data.date.valueOf());
}

export function articleUrl(a: Article) {
  return `/articles/${a.id}/`;
}

export function tagSlug(tag: string) {
  return tag.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/(^-|-$)/g, '');
}

const fmt = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });
export function formatDate(d: Date | string | undefined) {
  if (!d) return '';
  const date = typeof d === 'string' ? new Date(d + (d.length === 10 ? 'T00:00:00Z' : '')) : d;
  if (Number.isNaN(date.valueOf())) return String(d);
  return fmt.format(date);
}

/** Opportunity status computed at build time, so an expired deadline never shows as open. */
export function effectiveStatus(a: Article): 'open' | 'upcoming' | 'closed' | 'unverified' | undefined {
  const o = a.data.opportunity;
  if (!o) return undefined;
  if (o.deadline && /^\d{4}-\d{2}-\d{2}$/.test(o.deadline)) {
    // Treat the deadline as ending at 23:59:59 UTC+14 (the latest time zone) unless stated otherwise,
    // then compare to build time; the daily maintenance run also rewrites the stored status.
    const end = new Date(o.deadline + 'T23:59:59Z').valueOf() + 14 * 3600 * 1000;
    if (Date.now() > end) return 'closed';
  }
  return o.status;
}

export function readingMinutes(body: string | undefined) {
  const words = (body || '').split(/\s+/).filter(Boolean).length;
  return Math.max(1, Math.round(words / 220));
}
