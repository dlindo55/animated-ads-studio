"""Local launcher and same-origin importer for public Gray & Sons product cards."""
import argparse
import base64
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
import shutil
from pathlib import Path
import re
import subprocess
import threading
import uuid
from urllib.parse import parse_qs, unquote, urljoin, urlsplit
from urllib.request import Request, urlopen
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://www.grayandsons.com"
SKU = re.compile(r"^/([a-z]\d{5,8})-[a-z0-9-]+/?$", re.I)
DATA_ROOT = Path(os.environ.get('STUDIO_DATA_DIR', str(ROOT / '.local')))
CAMPAIGNS = DATA_ROOT / 'campaigns'
CAMPAIGN_LOCK = threading.Lock()


def fetch(url, limit=5_000_000):
    with urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=9) as response:
        data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError("The source file is too large.")
        return data


def number(value):
    try:
        return float(value) if value is not None else 0
    except (TypeError, ValueError):
        return math.nan


def discount_badge(item):
    # Mirrors GrayAndSons/src/helpers/product/discountBadge.js and its price helpers.
    quantity = item.get("qty")
    hold = number(item.get("on_hold"))
    if (quantity is not None and number(quantity) <= 0) or (hold != 0 and not math.isnan(hold)):
        return None, None
    if number(item.get("ask_for_price")) == 1:
        return None, None
    regular = number(item.get("price"))
    special = number(item.get("special_price"))
    is_on_sale = 0 < special < regular
    listed_price = item.get("price")
    price = special if is_on_sale else number(listed_price if listed_price is not None else item.get("final_price"))
    if not math.isfinite(price) or price <= 0:
        return None, None
    retail = number(item.get("retail_price"))
    has_retail = math.isfinite(retail) and retail > price
    if not has_retail and not is_on_sale:
        return None, None
    reference = retail if has_retail else regular
    if not math.isfinite(reference):
        return None, None
    percent = math.floor(100 * (1 - price / reference) + 0.5)
    if not 0 < percent <= 100:
        return None, None
    return percent, "retail" if has_retail else "sale"


def encode_product_image(photo):
    image_url = urljoin(SITE, photo)
    parsed = urlsplit(image_url)
    if parsed.scheme != "https" or not ((parsed.hostname or "").endswith(".grayandsons.com") or parsed.hostname == "grayandsons.com"):
        raise ValueError("The product image is outside Gray & Sons. Check the product URL.")
    original = fetch(image_url, limit=8_000_000)
    image = subprocess.run(
        ["magick", "-", "-auto-orient", "-strip", "-resize", "540x540>", "-quality", "86", "webp:-"],
        input=original, capture_output=True, check=True, timeout=12
    ).stdout
    return "data:image/webp;base64," + base64.b64encode(image).decode("ascii")


def import_product(raw_url):
    url = urlsplit(raw_url.strip())
    match = SKU.fullmatch(url.path)
    if url.scheme != "https" or url.netloc.lower() not in ("www.grayandsons.com", "grayandsons.com") or not match:
        raise ValueError("Enter a Gray & Sons product URL, including https://.")
    sku = match[1].lower()
    canonical = SITE + url.path.rstrip("/") + "/"
    data_url = SITE + "/page-data" + url.path.rstrip("/") + "/page-data.json"
    try:
        item = json.loads(fetch(data_url))["result"]["data"]["item"]
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("This page did not return readable product data.") from exc
    if not isinstance(item, dict) or str(item.get("sku", "")).lower() != sku:
        raise ValueError("The product data did not match the SKU in the URL.")
    sale, reference = discount_badge(item)
    photo = next((entry["url"] for entry in (item.get("image"), item.get("small_image"), item.get("thumbnail"))
                  if isinstance(entry, dict) and entry.get("url")), None)
    if not photo:
        raise ValueError("No product image was found in the product data.")
    images = [encode_product_image(photo)]
    seen = {photo}
    for entry in item.get("media_gallery") or []:
        if not isinstance(entry, dict):
            continue
        url = entry.get("url")
        mime = (entry.get("gatsbyImageDataMock") or {}).get("mime") or ""
        if not isinstance(url, str) or not url or url in seen or mime.startswith("video/"):
            continue
        seen.add(url)
        try:
            images.append(encode_product_image(url))
        except (OSError, ValueError, subprocess.SubprocessError):
            continue
        if len(images) == 3:
            break
    return {"sku": sku.upper(), "name": item.get("title") or item.get("name") or sku.upper(),
            "url": canonical, "sale": sale, "reference": reference,
            "brand": item.get("brand") or item.get("manufacturer"),
            "image": images[0], "images": images}


def dashboard_revision():
    paths = [ROOT / "index.html"]
    paths.extend(path for path in (ROOT / "source").rglob("*")
                 if path.is_file() and path.suffix in {".js", ".mjs", ".css", ".py", ".webp"})
    paths.extend((ROOT / "banners").glob("*.html"))
    revision = hashlib.sha256()
    for path in sorted(paths):
        try:
            stamp = path.stat()
        except FileNotFoundError:
            continue
        revision.update(f"{path.relative_to(ROOT)}:{stamp.st_mtime_ns}:{stamp.st_size}\n".encode())
    return revision.hexdigest()


MEDIA_JOBS = {}
MEDIA_LOCK = threading.Lock()


def media_render(identifier, folder, config):
    try:
        home = Path.home()
        packages = sorted((home / 'Library/Caches/ms-playwright-go').glob('*/package'))
        package = os.environ.get('STUDIO_PLAYWRIGHT') or (str(packages[-1]) if packages else '')
        node = os.environ.get('STUDIO_NODE') or (str(Path(package).parent / 'node') if package else shutil.which('node'))
        ffmpeg = shutil.which('ffmpeg') or '/opt/homebrew/bin/ffmpeg'
        chrome = os.environ.get('STUDIO_CHROME', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
        if not package or not Path(ffmpeg).is_file():
            raise ValueError('Local export requires FFmpeg and Playwright. See README setup instructions.')
        env = {**os.environ, 'STUDIO_PLAYWRIGHT': package, 'STUDIO_CHROME': chrome, 'STUDIO_FFMPEG': ffmpeg}
        with (folder / 'render.log').open('w') as errors:
            process = subprocess.Popen([node, str(ROOT / 'source/render-media.cjs'), str(folder)],
                stdout=subprocess.PIPE, stderr=errors, text=True, env=env)
            for line in process.stdout:
                try:
                    progress = json.loads(line)['progress']
                    MEDIA_JOBS[identifier]['status'] = f'Rendering {progress}%…'
                except (ValueError, KeyError):
                    pass
            code = process.wait(timeout=1800)
        if code:
            raise ValueError('Rendering failed: ' + (folder / 'render.log').read_text()[-500:])
        MEDIA_JOBS[identifier].update(status='Ready to download.', download=f'/api/media/{identifier}/download')
    except Exception as exc:
        MEDIA_JOBS[identifier].update(error=str(exc), status='Rendering failed.')
    finally:
        # Keep only the output; audio and campaign HTML need not remain after rendering.
        for name in ('audio.mp3', 'config.json', 'render.log'):
            (folder / name).unlink(missing_ok=True)
        MEDIA_LOCK.release()


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def list_directory(self, path):
        return self.send_error(404)

    def allowed_origin(self):
        return self.headers.get('Origin') in (None, f'http://{self.headers.get("Host")}', os.environ.get('STUDIO_ORIGIN'))

    def json_response(self, payload, status=200):
        content = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_POST(self):
        if urlsplit(self.path).path == '/api/media':
            return self.create_media()
        if urlsplit(self.path).path != '/api/campaigns':
            return self.send_error(404)
        if not self.allowed_origin():
            return self.send_error(403)
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 100_000_000:
                raise ValueError('Campaign exceeds the storage limit.')
            campaign = json.loads(self.rfile.read(length))
            identifier = str(uuid.UUID(campaign['id']))
            if not isinstance(campaign.get('name'), str) or not isinstance(campaign.get('state'), dict):
                raise ValueError('Invalid campaign.')
            with CAMPAIGN_LOCK:
                CAMPAIGNS.mkdir(parents=True, exist_ok=True)
                target = CAMPAIGNS / f'{identifier}.json'
                content = json.dumps(campaign)
                if target.exists() and target.read_text() != content:
                    history = CAMPAIGNS / 'history'
                    history.mkdir(exist_ok=True)
                    (history / f'{identifier}-{uuid.uuid4()}.json').write_text(target.read_text())
                temporary = CAMPAIGNS / f'{uuid.uuid4()}.tmp'
                temporary.write_text(content)
                temporary.replace(target)
            self.json_response({'saved': True})
        except (ValueError, KeyError, TypeError) as exc:
            self.json_response({'error': str(exc)}, 400)
        except OSError:
            self.json_response({'error': 'Could not write campaign to disk.'}, 500)

    def create_media(self):
        if not self.allowed_origin():
            return self.send_error(403)
        if not MEDIA_LOCK.acquire(blocking=False):
            return self.json_response({'error': 'Another export is rendering. Wait for it to finish.'}, 409)
        folder = None
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 100_000_000:
                raise ValueError('Upload exceeds 100 MB.')
            config = json.loads(self.rfile.read(length))
            if config.get('format') not in ('mp4', 'gif'):
                raise ValueError('Choose MP4 or GIF.')
            duration = float(config['duration'])
            width, height = int(config['width']), int(config['height'])
            if not math.isfinite(duration) or not 1 <= duration <= 180 or not 1 <= width <= 3840 or not 1 <= height <= 3840:
                raise ValueError('Unsupported duration or dimensions.')
            if config['format'] == 'mp4' and (width % 2 or height % 2):
                raise ValueError('MP4 dimensions must be even numbers.')
            if not isinstance(config.get('html'), str):
                raise ValueError('Missing animation.')
            identifier = str(uuid.uuid4())
            folder = DATA_ROOT / 'media' / identifier
            folder.mkdir(parents=True)
            if config['format'] == 'mp4':
                audio = base64.b64decode(config.pop('audio', ''), validate=True)
                if not audio or len(audio) > 50_000_000:
                    raise ValueError('Supply an MP3 smaller than 50 MB.')
                (folder / 'audio.mp3').write_bytes(audio)
                probe = shutil.which('ffprobe') or '/opt/homebrew/bin/ffprobe'
                subprocess.run([probe, '-v', 'error', '-select_streams', 'a:0', '-show_entries',
                    'stream=codec_name', '-of', 'csv=p=0', str(folder / 'audio.mp3')],
                    check=True, capture_output=True, timeout=15)
            config.update(duration=duration, width=width, height=height)
            (folder / 'config.json').write_text(json.dumps(config))
            MEDIA_JOBS[identifier] = {'status': 'Starting renderer…', 'format': config['format']}
            threading.Thread(target=media_render, args=(identifier, folder, config), daemon=True).start()
            self.json_response({'id': identifier}, 202)
        except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
            if folder:
                shutil.rmtree(folder, ignore_errors=True)
            MEDIA_LOCK.release()
            self.json_response({'error': str(exc)}, 400)

    def do_GET(self):
        path = urlsplit(self.path)
        if any(part.startswith('.') for part in unquote(path.path).split('/') if part):
            return self.send_error(404)
        if path.path == '/api/health':
            return self.json_response({'status': 'ok', 'app': 'animated-ads-studio'})
        if path.path.startswith('/api/media/'):
            parts = path.path.strip('/').split('/')
            job = MEDIA_JOBS.get(parts[2]) if len(parts) >= 3 else None
            if not job:
                return self.json_response({'error': 'Export not found. Render it again.'}, 404)
            if len(parts) == 3:
                return self.json_response(job)
            if len(parts) == 4 and parts[3] == 'download' and job.get('download'):
                output = DATA_ROOT / 'media' / parts[2] / ('output.' + job['format'])
                self.send_response(200)
                self.send_header('Content-Type', 'video/mp4' if job['format'] == 'mp4' else 'image/gif')
                self.send_header('Content-Length', str(output.stat().st_size))
                self.send_header('Content-Disposition', 'inline; filename="gray-and-sons.' + job['format'] + '"')
                self.end_headers()
                with output.open('rb') as stream:
                    shutil.copyfileobj(stream, self.wfile)
                return
            return self.send_error(404)
        if path.path.startswith('/.local/'):
            return self.send_error(404)
        if path.path == '/api/campaigns':
            try:
                with CAMPAIGN_LOCK:
                    campaigns = [json.loads(file.read_text()) for file in CAMPAIGNS.glob('*.json')]
                self.json_response({'campaigns': campaigns})
            except (OSError, ValueError):
                self.json_response({'error': 'Could not read campaign storage.'}, 500)
            return
        if path.path == "/api/revision":
            content = json.dumps({"revision": dashboard_revision()}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            return
        if path.path != "/api/product":
            return super().do_GET()
        try:
            payload = import_product(parse_qs(path.query).get("url", [""])[0])
            status = 200
        except ValueError as exc:
            payload, status = {"error": str(exc)}, 400
        except (OSError, subprocess.SubprocessError):
            payload, status = {"error": "Could not reach or read the Gray & Sons product data or image. Check the URL and try again."}, 502
        content = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=int(os.environ.get('PORT', '8765')))
    parser.add_argument("--host", default=os.environ.get('HOST', '127.0.0.1'))
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    with ThreadingHTTPServer((args.host, args.port), Handler) as server:
        address = f"http://127.0.0.1:{server.server_port}/"
        print(f"Banner dashboard: {address}", flush=True)
        if args.open:
            webbrowser.open(address)
        server.serve_forever()
