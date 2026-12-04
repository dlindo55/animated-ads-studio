# Animated Ads Studio

A local HTML5 marketing banner editor for Gray & Sons.

## Run locally

Requires Python 3 and ImageMagick (`magick` on PATH). Double-click **Open Banner Dashboard.command** on macOS, or run:

```sh
python3 source/server.py --open
```

Open http://127.0.0.1:8765/ in a browser. Code and template changes automatically reload the dashboard and preserve its working state. Python server changes require a restart.

## Create and save ads

Add Gray & Sons product URLs to import the main photo, gallery, brand and pricing from the product page JSON. Discount percentages follow the storefront's pricing rules. Change the creative text and colors, then generate the ads.

Campaigns are saved on this computer in `.local/campaigns/` and mirrored in browser IndexedDB. Existing browser campaigns migrate to disk automatically. A new name creates a separate campaign; saving an open campaign under the same name updates it and keeps the previous disk version in `.local/campaigns/history/`. Use **Save as copy** to duplicate a setup. Campaign files are excluded from Git.

Use **Download campaign backup** to export all saved campaigns (including product photos, colors, text and layouts), and **Import campaign backup** to restore them as separate copies without replacing existing campaigns. Keep this backup when moving to another computer.

The **HTML5 ads** section contains 728×90, 300×600 and 300×250, plus custom sizes. **GIF export** renders those banner sizes as silent looping GIFs. **Animated video** contains 1080×1920 (9:16 portrait, based on the 300×600 layout). Its preview displays at one-third scale; MP4 exports retain full resolution. All sections use the selected campaign's creative fields and products. Size-specific controls are under **Edit layout**.

For video, upload an MP3 (up to 50 MB), choose a duration (1–180 seconds), and click **Export MP4**. The MP3 duration initially sets the video duration, capped at 180 seconds; audio plays once and is trimmed if the video is shorter. If the video is longer, the remaining time is silent. Download the finished MP4 or play it in the studio. Audio uploads are temporary and are not stored with saved campaigns.

Media exports run locally using Chrome, Playwright and FFmpeg. Install FFmpeg with `brew install ffmpeg`. The server automatically finds the Codex Playwright runtime in `~/Library/Caches/ms-playwright-go/`; other setups can specify `STUDIO_PLAYWRIGHT` (package path), `STUDIO_NODE` (Node executable), and `STUDIO_CHROME` (Chrome executable). MP4 uses H.264 video at 30 fps with AAC audio; GIF uses 12 fps with an optimized palette. One export renders at a time, with progress displayed. Outputs are kept under `.local/media/`; temporary source HTML and audio are removed after rendering.

## Export

The download icon on each HTML5 preview saves an individual Simpli.fi ZIP. **Download All** bundles those HTML5 ZIPs only. Extract that bundle and upload each size's ZIP separately. GIF and video exports have their own download buttons and contain no HTML click tracking.

Each upload ZIP contains a root `index.html`, local JPG product photos, a PNG logo, and one `{{clickMacro}}`. Configure the destination in Simpli.fi. Package limits are checked during export. Platform acceptance and live tracking require verification in Simpli.fi.

Single-product ads hold their layout, fade through up to three gallery images, rotate the star outline and animate the CTA border. Multiple products cycle with 1.5-second holds. The 728×90 brand layout cycles brands and inserts a dynamic maximum retail-discount card.

## Base templates

Requires Node.js and ImageMagick:

```sh
node source/build.mjs
```

Templates live in `banners/`. The dashboard renders the current campaign from those templates and creates the final upload ZIPs in the browser.

## Coolify intranet deployment

Deploy this repository with the root `Dockerfile`, internal port **8765**, and domain `https://animated-ads.apps.intranet.grayandsons.com`. Set `STUDIO_ORIGIN` to that exact HTTPS origin. Mount a persistent volume at **/data**; campaigns, save history and media exports live there across releases. The container includes Python, ImageMagick, FFmpeg, Chromium and a pinned Playwright runtime. `/api/health` provides the health check. No host port or database connection is needed. Existing local campaign backups can be imported into the intranet studio.

The intranet instance is a shared team workspace: saved campaigns belong to the service, rather than a single browser. Access follows the existing intranet network controls. Keep `/data` out of the public Git repository and back it up alongside the other intranet application data.
