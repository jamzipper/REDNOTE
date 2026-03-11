"""
Xiaohongshu (小红书 / RedNote) Explore Page Scraper

Attempts access in two tiers:
  1. Lightweight HTTP request via requests (fast, may be blocked)
  2. Headless browser via Playwright (handles JS rendering & soft anti-bot)

Usage
-----
  pip install -r requirements.txt
  playwright install chromium

  # Basic run (prints post titles / links to stdout)
  python xiaohongshu_scraper.py

  # Save raw HTML
  python xiaohongshu_scraper.py --save-html explore.html

  # Use Playwright directly (skip requests attempt)
  python xiaohongshu_scraper.py --playwright

  # Provide cookies for authenticated scraping (recommended)
  python xiaohongshu_scraper.py --cookies cookies.json

  # Download images from posts to a directory
  python xiaohongshu_scraper.py --download-images ./images

  # Combine: use Playwright + cookies + download images
  python xiaohongshu_scraper.py --playwright --cookies cookies.json --download-images ./images

Notes
-----
- Xiaohongshu enforces login for full content. Export your browser cookies to
  cookies.json (Netscape / JSON format) and pass them with --cookies.
- Respect the site's Terms of Service and robots.txt when using this tool.
"""

import argparse
import json
import re
import sys
import time
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

EXPLORE_URL = "https://www.xiaohongshu.com/explore"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;"
        "q=0.9,image/avif,image/webp,*/*;q=0.8"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Referer": "https://www.xiaohongshu.com/",
}

# Known Xiaohongshu image CDN hostnames
XHS_IMAGE_HOSTS = {
    "sns-img-bd.xhscdn.com",
    "sns-img-hw.xhscdn.com",
    "ci.xiaohongshu.com",
    "sns-webpic-qc.xhscdn.com",
    "sns-avatar-qc.xhscdn.com",
    "fe-video-qc.xhscdn.com",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def load_cookies(path: str) -> dict:
    """Load cookies from a JSON file (list of {name, value, ...} dicts)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, list):
        return {c["name"]: c["value"] for c in data}
    return data


def _is_xhs_image(url: str) -> bool:
    """Return True if the URL looks like a Xiaohongshu CDN image."""
    try:
        host = urlparse(url).netloc
        return host in XHS_IMAGE_HOSTS or "xhscdn.com" in host or "xiaohongshu.com" in host
    except Exception:
        return False


def extract_image_urls(html: str) -> list[str]:
    """
    Extract image URLs from the page HTML.

    Looks for:
      - <img src="..."> and <img data-src="..."> (lazy-loaded)
      - CSS background-image: url(...) inline styles
      - JSON-embedded URLs inside <script> tags (Xiaohongshu hydrates state)

    Returns a deduplicated list of absolute URLs for CDN images only.
    """
    soup = BeautifulSoup(html, "html.parser")
    seen: set[str] = set()
    urls: list[str] = []

    def _add(url: str) -> None:
        url = url.strip().split("?")[0]  # strip query params / resize tokens
        if url and url not in seen and _is_xhs_image(url):
            seen.add(url)
            urls.append(url)

    # 1. <img> tags — src / data-src / data-lazy-src
    for img in soup.find_all("img"):
        for attr in ("src", "data-src", "data-lazy-src", "data-original"):
            val = img.get(attr, "")
            if val.startswith("http"):
                _add(val)

    # 2. Inline style background-image
    for tag in soup.find_all(style=True):
        for m in re.finditer(r'url\(["\']?(https?://[^"\')\s]+)["\']?\)', tag["style"]):
            _add(m.group(1))

    # 3. Scan <script> tags for CDN URLs (Xiaohongshu embeds state JSON)
    for script in soup.find_all("script"):
        if script.string:
            for m in re.finditer(r'https?://[^\s"\'<>]+\.(?:jpg|jpeg|png|webp|gif)', script.string):
                _add(m.group(0))

    return urls


def parse_posts(html: str) -> list[dict]:
    """Extract post cards from raw HTML using BeautifulSoup."""
    soup = BeautifulSoup(html, "html.parser")
    posts = []

    # Xiaohongshu renders feed cards with several possible selectors.
    # We try the most common ones; the exact selector may change over time.
    selectors = [
        "section.note-item",          # desktop feed cards
        "div.note-item",
        "div[class*='note-item']",
        "a[href*='/explore/']",        # direct anchor links
    ]

    seen = set()
    for sel in selectors:
        for tag in soup.select(sel):
            href = tag.get("href") or (tag.find("a") or {}).get("href", "")
            title_tag = tag.find(["span", "div", "p"], class_=lambda c: c and "title" in c)
            title = title_tag.get_text(strip=True) if title_tag else tag.get_text(strip=True)[:80]
            link = href if href.startswith("http") else f"https://www.xiaohongshu.com{href}"

            # Collect image URLs within this card
            card_images: list[str] = []
            for img in tag.find_all("img"):
                for attr in ("src", "data-src", "data-lazy-src", "data-original"):
                    val = img.get(attr, "")
                    if val.startswith("http") and _is_xhs_image(val):
                        card_images.append(val.strip().split("?")[0])

            key = link or title
            if key and key not in seen:
                seen.add(key)
                posts.append({"title": title, "link": link, "images": card_images})

    return posts


def print_posts(posts: list[dict]) -> None:
    if not posts:
        print("[!] No posts parsed — page may require login or selector changed.")
        return
    print(f"\n{'='*60}")
    print(f"  Found {len(posts)} post(s) on explore page")
    print(f"{'='*60}")
    for i, p in enumerate(posts, 1):
        print(f"{i:>3}. {p['title'][:60]}")
        print(f"       {p['link']}")
        if p.get("images"):
            print(f"       {len(p['images'])} image(s) found")
    print()


# ---------------------------------------------------------------------------
# Image downloading
# ---------------------------------------------------------------------------

def download_images(
    image_urls: list[str],
    dest_dir: str,
    cookies: Optional[dict] = None,
) -> int:
    """
    Download a list of image URLs into dest_dir.

    Returns the number of successfully downloaded images.
    """
    out = Path(dest_dir)
    out.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    session.headers.update({
        "User-Agent": HEADERS["User-Agent"],
        "Referer": "https://www.xiaohongshu.com/",
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    })
    if cookies:
        session.cookies.update(cookies)

    ok = 0
    for i, url in enumerate(image_urls, 1):
        # Derive a filename from the URL path
        path_part = urlparse(url).path
        name = Path(path_part).name
        if not name:
            name = f"image_{i}"
        # Ensure a file extension
        if "." not in name:
            name += ".jpg"
        dest = out / name

        if dest.exists():
            print(f"  [skip] {name} (already exists)")
            ok += 1
            continue

        try:
            resp = session.get(url, timeout=20, stream=True)
            if resp.status_code == 200:
                dest.write_bytes(resp.content)
                print(f"  [✓] {name}  ({len(resp.content) // 1024} KB)")
                ok += 1
            else:
                print(f"  [!] {name} — HTTP {resp.status_code}")
        except requests.RequestException as exc:
            print(f"  [!] {name} — {exc}")

    return ok


# ---------------------------------------------------------------------------
# Tier 1 – requests
# ---------------------------------------------------------------------------

def fetch_with_requests(cookies: Optional[dict] = None) -> Optional[str]:
    """
    Attempt a plain HTTP GET. Returns HTML string on success, None otherwise.
    """
    session = requests.Session()
    session.headers.update(HEADERS)
    if cookies:
        session.cookies.update(cookies)

    try:
        print(f"[*] Fetching {EXPLORE_URL} with requests …")
        resp = session.get(EXPLORE_URL, timeout=20, allow_redirects=True)
        print(f"[*] Status: {resp.status_code}  |  Content-length: {len(resp.text)}")

        if resp.status_code == 200:
            # Basic check: page should contain recognisable markers
            if "xiaohongshu" in resp.text.lower() or "小红书" in resp.text:
                return resp.text
            print("[!] Response received but doesn't look like the expected page.")
        else:
            print(f"[!] Non-200 status received: {resp.status_code}")
    except requests.RequestException as exc:
        print(f"[!] requests error: {exc}")

    return None


# ---------------------------------------------------------------------------
# Tier 2 – Playwright
# ---------------------------------------------------------------------------

def fetch_with_playwright(
    cookies: Optional[list] = None,
    headless: bool = True,
    wait_seconds: int = 6,
    block_images: bool = True,
) -> Optional[str]:
    """
    Launch a Chromium browser via Playwright to load the explore page.

    Parameters
    ----------
    cookies:      list of cookie dicts (playwright format)
    headless:     run without a visible window
    wait_seconds: seconds to wait after page load for JS to settle
    block_images: block image/font resources to speed up loading.
                  Set to False when you need actual image URLs in the HTML.
    """
    try:
        from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout
    except ImportError:
        print("[!] Playwright not installed. Run: pip install playwright && playwright install chromium")
        return None

    html = None
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=headless)
        context = browser.new_context(
            user_agent=HEADERS["User-Agent"],
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
            viewport={"width": 1440, "height": 900},
        )

        if cookies:
            context.add_cookies(cookies)

        page = context.new_page()

        if block_images:
            # Block unnecessary resource types to speed things up
            page.route(
                "**/*.{png,jpg,jpeg,gif,svg,woff,woff2,ttf}",
                lambda route: route.abort(),
            )

        try:
            print(f"[*] Playwright loading {EXPLORE_URL} …")
            page.goto(EXPLORE_URL, wait_until="domcontentloaded", timeout=30_000)
            print(f"[*] Page loaded. Waiting {wait_seconds}s for JS …")
            time.sleep(wait_seconds)

            # Scroll down once to trigger lazy-load
            page.evaluate("window.scrollBy(0, window.innerHeight * 2)")
            time.sleep(2)

            html = page.content()
            print(f"[*] Captured {len(html)} bytes of HTML")
        except PWTimeout:
            print("[!] Playwright timed out waiting for page load.")
        finally:
            browser.close()

    return html


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Scrape the Xiaohongshu explore page",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument(
        "--playwright", action="store_true",
        help="Skip requests and go straight to Playwright",
    )
    p.add_argument(
        "--no-headless", action="store_true",
        help="Show the browser window (Playwright only)",
    )
    p.add_argument(
        "--cookies", metavar="FILE",
        help="Path to a JSON cookies file for authenticated access",
    )
    p.add_argument(
        "--save-html", metavar="FILE",
        help="Save the raw HTML to this file instead of (or in addition to) parsing",
    )
    p.add_argument(
        "--wait", type=int, default=6, metavar="SECONDS",
        help="Seconds to wait for JS rendering in Playwright (default: 6)",
    )
    p.add_argument(
        "--download-images", metavar="DIR",
        help="Download all post images to this directory",
    )
    return p


def main() -> int:
    args = build_parser().parse_args()

    # Load cookies
    req_cookies: Optional[dict] = None
    pw_cookies: Optional[list] = None

    if args.cookies:
        raw = json.loads(Path(args.cookies).read_text(encoding="utf-8"))
        if isinstance(raw, list):
            pw_cookies = raw
            req_cookies = {c["name"]: c["value"] for c in raw}
        else:
            req_cookies = raw
            pw_cookies = [{"name": k, "value": v, "domain": ".xiaohongshu.com", "path": "/"}
                          for k, v in raw.items()]

    # When downloading images we need the browser to load them so URLs appear in HTML
    want_images = bool(args.download_images)

    html: Optional[str] = None

    # --- Tier 1 ---
    if not args.playwright:
        html = fetch_with_requests(cookies=req_cookies)

    # --- Tier 2 ---
    if html is None:
        html = fetch_with_playwright(
            cookies=pw_cookies,
            headless=not args.no_headless,
            wait_seconds=args.wait,
            block_images=not want_images,  # allow images when we need to download them
        )

    if html is None:
        print("[✗] Failed to retrieve the page with all available methods.")
        return 1

    # Save HTML if requested
    if args.save_html:
        Path(args.save_html).write_text(html, encoding="utf-8")
        print(f"[✓] HTML saved to {args.save_html}")

    # Parse and display posts
    posts = parse_posts(html)
    print_posts(posts)

    # Download images
    if want_images:
        # Collect images from post cards first, then fall back to full-page scan
        card_images: list[str] = []
        for p in posts:
            card_images.extend(p.get("images", []))

        # If card-level extraction found nothing (JS-heavy page), scan the whole HTML
        all_images = card_images if card_images else extract_image_urls(html)
        # Deduplicate while preserving order
        seen: set[str] = set()
        unique_images = [u for u in all_images if not (u in seen or seen.add(u))]  # type: ignore[func-returns-value]

        print(f"\n[*] Downloading {len(unique_images)} image(s) to '{args.download_images}' …")
        downloaded = download_images(unique_images, args.download_images, cookies=req_cookies)
        print(f"[✓] {downloaded}/{len(unique_images)} image(s) saved.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
