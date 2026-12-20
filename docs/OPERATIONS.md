# Operations

## The daily job

The workflow `Daily research and publishing` starts at 02:17 UTC (07:17 in Pakistan). GitHub can start
scheduled jobs late when its servers are busy, and under heavy load may skip one. A second scheduled run at
06:17 UTC checks `data/status.json` and only does work if the morning run did not succeed that day.

A normal run:

1. Reads every source in the registry and records its health.
2. Picks up to 8 new items per source, ranks them, and works through them until it has published 3
   articles or attempted 6 drafts (both set in `config/engine.yaml`). There is no daily target.
3. On Mondays (or the first run 7 days after the last digest) it writes one research digest if at least five
   new papers appeared in the tracked journals.
4. Runs maintenance.
5. Writes a report to `data/reports/<year>/<date>-runN.md`, builds the site to make sure the new content
   renders, commits, pushes, and waits until Cloudflare serves the new commit.

If the model cannot be downloaded or started, the run still reads sources and maintains published
content; the items it could not draft are retried the next day.

## Manual runs

Actions > Daily research and publishing > Run workflow:

- **mode = test**: publishes to the test site (`staging` branch) only. Production is untouched.
- **mode = production**: the same as the scheduled run.
- **mode = dry-run**: drafts and quality reports are attached to the run as a downloadable artifact;
  nothing is committed.
- **backend = mock**: runs the whole pipeline without a model (useful to test sources and gates).
- **backend = none**: research and maintenance only.

## The hold queue

Held drafts are in `data/holds/<date>/`, each with a `.quality.json` file that lists the failed checks.
To publish one after you have checked and fixed it yourself, move the `.md` file into
`content/articles/<year>/`, remove `test: true` if present, and commit. CI will validate it.

## When something goes wrong

- The daily job opens a GitHub issue titled "Daily run problem <date>" when a step fails, when no source
  answers, or when the site build fails with new content (the new articles are then moved to the hold queue
  and the rest of the run is still committed).
- To re-run, use Run workflow. Re-running is safe: published articles are never published twice.
- If GitHub disables the schedule (see below), open the Actions tab and click **Enable workflow**.

## Scheduled workflow limits you should know

- GitHub disables scheduled workflows in a public repository after 60 days with no repository activity.
  The daily commit of reports and state counts as activity, so this only happens if the job stops
  committing for 60 days (for example, if it keeps failing before the commit step).
- Each job may run for up to 6 hours; the daily job is capped at 150 minutes.
- Scheduled runs use the default branch only.

## Correcting an article

Edit the Markdown file, add an entry to its `changelog` with the date and what changed, set `updated`, and
commit. Factual changes made by maintenance are recorded the same way automatically, and also in
`data/history/`.

## Withdrawing an article

Replace its body with a short notice explaining why it was withdrawn, add a changelog entry, and commit.
Deleting the file is also possible; git keeps the history.
