import { SITE } from '../lib/site';
// ads.txt is only meaningful once AdSense has approved the site.
export function GET() {
  const id = SITE.ads.adsensePublisherId;
  const body = SITE.ads.enabled && /^ca-pub-\d{10,20}$/.test(id) ? `google.com, ${id.replace('ca-', '')}, DIRECT, f08c47fec0942fa0\n` : '# No advertising partners yet.\n';
  return new Response(body, { headers: { 'Content-Type': 'text/plain' } });
}
