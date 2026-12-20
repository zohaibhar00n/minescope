# Setup guide

This guide takes MineScope from code to a live site with a daily publishing job. You do the account steps
yourself; nobody else needs your passwords. Budget about 30 minutes. Nothing here costs money, and none of
these services needs a credit card for the free tier used.

Throughout this guide the GitHub account is `zohaibhar00n` and the repository is called `minescope`.
If you chose another name, use it wherever you see `minescope`.

## Part 1. GitHub

### 1.1 Create the empty repository

1. Sign in to github.com as `zohaibhar00n`.
2. Click the **+** at the top right, then **New repository**.
3. Repository name: `minescope`.
4. Choose **Public**. (Public repositories get unlimited free minutes on standard GitHub runners. A private
   repository would run out of free minutes.)
5. Leave "Add a README", ".gitignore" and "license" all unticked, so the repository is completely empty.
6. Click **Create repository**.

### 1.2 Let Claude push the code

1. Open https://github.com/apps/claude/installations/select_target and choose `zohaibhar00n`.
2. Under **Repository access**, either choose **All repositories**, or choose **Only select repositories**
   and add `minescope`.
3. Click **Save**. Then tell Claude in the chat that it is done.

### 1.3 Allow the daily job to commit

1. In the repository, open **Settings > Actions > General**.
2. Under **Workflow permissions**, choose **Read and write permissions** and click **Save**.
3. Under **Fork pull request workflows from outside collaborators**, choose
   **Require approval for first-time contributors** (the default) or stricter.

### 1.4 Protect the main branch

1. Open **Settings > Rules > Rulesets > New ruleset > New branch ruleset**.
2. Name: `protect-main`. Enforcement status: **Active**.
3. Target branches: **Add target > Include default branch**.
4. Tick **Restrict deletions** and **Block force pushes**. Leave "Require a pull request" unticked,
   because the daily job commits directly.
5. Click **Create**.

## Part 2. Cloudflare Pages

### 2.1 Create the Pages project

1. Create a free Cloudflare account at dash.cloudflare.com if you do not have one, and sign in.
2. Go to **Workers & Pages > Create > Pages > Connect to Git**. (If you only see a Workers form, look for
   the link that says you want to create a Pages project or "Looking to deploy Pages?".)
3. Click **Connect GitHub**, sign in to GitHub as `zohaibhar00n`, and give the Cloudflare app access to the
   `minescope` repository only.
4. Choose the `minescope` repository and click **Begin setup**.
5. Fill in:
   - Project name: `minescope` (this gives the address `minescope.pages.dev`; if the name is taken,
     Cloudflare suggests another, so tell Claude which address you got)
   - Production branch: `main`
   - Framework preset: **Astro**
   - Build command: `npm run build`
   - Build output directory: `dist`
   - Root directory (advanced): `site`
   - Environment variable: `NODE_VERSION` = `22`
6. Click **Save and Deploy**. The first build takes two or three minutes.

### 2.2 Make the test site

The test site is the `staging` branch, which Cloudflare serves at `https://staging.minescope.pages.dev`.

1. In the Pages project, open **Settings > Builds > Branch control**.
2. Production branch: `main`. Automatic deployments: on.
3. Preview branches: **Custom branches**, include `staging`. This stops other branches from using builds.

### 2.3 Optional: privacy-friendly analytics

1. In the Pages project, open **Metrics** and turn on **Web Analytics**. This counts visits without cookies.
2. If you want the affiliate click counts too, copy the token Cloudflare shows into
   `config/site.json` under `analytics.cloudflareWebAnalyticsToken`.

## Part 3. First runs

1. In the GitHub repository, open the **Actions** tab. If GitHub asks, click to enable workflows.
2. Run **Model benchmark** (Run workflow). It downloads each candidate model, writes three test articles
   with it, and records speed, memory and accuracy in `docs/benchmarks/`. It takes about an hour.
3. Run **Daily research and publishing** with mode **test**. New articles go only to the test site at
   `https://staging.minescope.pages.dev`, which is hidden from search engines.
4. Read the run summary on the Actions page and look at the test site.
5. When you are happy, run it once with mode **production**. From then on it runs every day at 07:17
   Pakistan time by itself.

## Part 4. Search Console (after the site is live)

1. Go to search.google.com/search-console and add a **URL prefix** property for
   `https://minescope.pages.dev/`.
2. Choose the **HTML tag** method. Copy only the `content` value from the tag Google shows.
3. Put it in `config/site.json` as `googleSiteVerification` (Claude can do this for you), wait for the
   deploy, then click **Verify**.
4. In Search Console, open **Sitemaps** and submit `sitemap-index.xml`.

## Part 5. Founder page

The About the Founder and portfolio pages stay empty until you approve their content. See
`content/founder/README.md`, or send Claude the text you want and say that it is approved.

## Things only you can do

- Sign in to GitHub and Cloudflare and create the accounts and projects above.
- Apply for Google AdSense or any affiliate programme, and accept their terms.
- Decide what personal information appears on the founder pages.
