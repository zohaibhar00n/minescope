# Founder profile and portfolio

Nothing in this folder is published until the founder approves it.

1. Write `profile.md` (Markdown, no front matter needed) with the text for the About the Founder page.
2. Write `portfolio.json` in this shape:

```json
{
  "interests": ["mineral processing", "critical minerals"],
  "projects": [
    { "title": "Project name", "period": "2026", "summary": "One or two sentences.", "skills": ["Python", "Surpac"], "link": "https://..." }
  ]
}
```

3. Set `"founder": { "approved": true }` in `config/site.json`.

Do not add academic transcripts, registration numbers, ID documents, private reports or photographs
unless you have decided to make them public.
