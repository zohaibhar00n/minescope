# Security

## What this repository must never contain

Passwords, access tokens, API keys, private keys, personal identity documents, university records,
private CV details or confidential research material. The daily job needs no secrets at all, so there is
no reason to add any. `.gitignore` excludes `.env` files, keys and downloaded model files.

## How the workflows are locked down

- Third-party GitHub Actions are pinned to full commit SHAs, with the version in a comment.
- Each workflow declares the smallest permissions it needs. CI is read-only. Only the daily job and the
  benchmark's final step can write, and only to this repository.
- The daily job runs only on the default branch (`main`). Pull requests, including from forks, run the
  read-only CI workflow, which has no write permission and no secrets.
- Workflow inputs are passed to scripts through environment variables, never pasted into shell commands.
- The language model runs on the runner with its server bound to 127.0.0.1. Prompts contain only public
  source text.
- The fetcher identifies itself, respects robots.txt, refuses private network addresses and caps download size.

## Recommended repository settings

- A ruleset on `main` that blocks force pushes and branch deletion.
- Actions > General > Workflow permissions: "Read and write permissions" (the daily job commits content).
- Actions > General > Fork pull request workflows: require approval for first-time contributors.

## Reporting a problem

Open a GitHub issue without sensitive details, or contact the maintainer listed on the site's contact page.
