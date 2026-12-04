# Animated Ads Studio on the intranet

- URL: https://animated-ads.apps.intranet.grayandsons.com/
- App directory: https://index.apps.intranet.grayandsons.com/
- Coolify project: Intranet / production
- Application UUID: `5y77vubuez0thhu0scleb26y`
- Source: `dlindo55/animated-ads-studio`, branch `main`, root Dockerfile
- Internal port: 8765; no host port publication
- Runtime origin: `STUDIO_ORIGIN=https://animated-ads.apps.intranet.grayandsons.com`
- Persistent volume: `5y77vubuez0thhu0scleb26y-animated-ads-studio-data`, mounted at `/data`
- Container budget: 2 CPUs, 4 GB RAM; one media export at a time
- Health endpoint: `/api/health`

Deploy updated GitHub source using Coolify's Deploy / Redeploy action. Never remove the persistent volume when replacing the container. Campaign backups can also be downloaded from the studio. The directory entry is maintained in `Gray-and-Sons/intranet-index/public/apps.json` and is deployed separately through its existing Coolify application.

Local workspaces and browser-only working drafts are separate from the shared server. Migrate saved campaign records through the existing campaign API or the backup import feature; do not commit campaign contents or uploaded audio to Git.
