import type { APIContext } from 'astro';
import { IS_TEST_BUILD } from '../lib/site';
export function GET(context: APIContext) {
  const body = IS_TEST_BUILD
    ? 'User-agent: *\nDisallow: /\n'
    : `User-agent: *\nAllow: /\nDisallow: /go/\n\nSitemap: ${new URL('/sitemap-index.xml', context.site).toString()}\n`;
  return new Response(body, { headers: { 'Content-Type': 'text/plain' } });
}
