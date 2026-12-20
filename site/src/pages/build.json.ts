// Deployment marker read by the publishing workflow to confirm that a commit went live.
export function GET() {
  return new Response(JSON.stringify({ commit: process.env.CF_PAGES_COMMIT_SHA || process.env.GITHUB_SHA || 'local', branch: process.env.CF_PAGES_BRANCH || 'local', builtAt: new Date().toISOString() }), { headers: { 'Content-Type': 'application/json' } });
}
