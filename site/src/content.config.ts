import { defineCollection } from 'astro:content';
import { glob } from 'astro/loaders';
import { z } from 'astro/zod';
import categories from '../../config/categories.json';

const categoryKeys = categories.map((c) => c.key) as [string, ...string[]];

const source = z.object({
  title: z.string(),
  url: z.url(),
  publisher: z.string().optional(),
  date: z.coerce.date().optional(),
  retrieved: z.coerce.date().optional(),
});

const opportunity = z.object({
  kind: z.enum(['scholarship', 'job', 'internship', 'graduate-programme', 'research-position']),
  status: z.enum(['open', 'upcoming', 'closed', 'unverified']),
  organisation: z.string(),
  programme: z.string().optional(),
  level: z.string().optional(),
  country: z.string().optional(),
  subjects: z.array(z.string()).default([]),
  nationality: z.string().optional(),
  funding: z.string().optional(),
  deadline: z.string().optional(), // ISO date (YYYY-MM-DD) or "unknown"
  deadlineTimezone: z.string().optional(),
  applyUrl: z.url(),
  documents: z.array(z.string()).default([]),
  lastChecked: z.coerce.date(),
});

const articles = defineCollection({
  loader: glob({ pattern: '**/*.md', base: '../content/articles' }),
  schema: z.object({
    title: z.string().max(110),
    description: z.string().max(200),
    date: z.coerce.date(),
    updated: z.coerce.date().optional(),
    lastVerified: z.coerce.date().optional(),
    category: z.enum(categoryKeys),
    type: z.enum(['news', 'scholarship', 'job', 'guide', 'research', 'career', 'explainer']),
    tags: z.array(z.string()).default([]),
    author: z.string().default('MineScope Desk'),
    aiAssisted: z.boolean().default(true),
    sponsored: z.boolean().default(false),
    sponsor: z.string().optional(),
    sources: z.array(source).min(1),
    image: z
      .object({ src: z.string().optional(), alt: z.string(), description: z.string().optional(), credit: z.string().optional(), licence: z.string().optional() })
      .optional(),
    opportunity: opportunity.optional(),
    faqs: z.array(z.object({ q: z.string(), a: z.string() })).default([]),
    related: z.array(z.string()).default([]),
    contentId: z.string(),
    qualityScore: z.number().min(0).max(100).optional(),
    changelog: z.array(z.object({ date: z.coerce.date(), note: z.string() })).default([]),
    test: z.boolean().default(false),
  }),
});

const pages = defineCollection({
  loader: glob({ pattern: '**/*.md', base: '../content/pages' }),
  schema: z.object({
    title: z.string(),
    description: z.string(),
    updated: z.coerce.date(),
    group: z.enum(['about', 'policy']).default('policy'),
    order: z.number().default(50),
  }),
});

export const collections = { articles, pages };
