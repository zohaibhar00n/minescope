// MineScope site configuration.
// SITE_URL is set by the build environment (Cloudflare Pages sets CF_PAGES_URL for previews).
import { defineConfig } from 'astro/config';
import sitemap from '@astrojs/sitemap';
import { readFileSync } from 'node:fs';

const settings = JSON.parse(readFileSync(new URL('../config/site.json', import.meta.url), 'utf8'));
// On the production branch use the canonical URL; on preview/test branches use the preview URL.
const isProduction = process.env.CF_PAGES_BRANCH ? process.env.CF_PAGES_BRANCH === settings.productionBranch : true;
const site = isProduction ? settings.siteUrl : (process.env.CF_PAGES_URL || settings.siteUrl);

export default defineConfig({
  site,
  trailingSlash: 'always',
  integrations: [
    sitemap({
      filter: (page) => !page.includes('/go/') && !page.includes('/404'),
    }),
  ],
  markdown: {
    shikiConfig: { theme: 'github-light' },
  },
  build: { format: 'directory' },
});
