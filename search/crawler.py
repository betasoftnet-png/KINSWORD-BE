import os
import sys
import django
import aiohttp
import asyncio
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser
from asgiref.sync import sync_to_async
from django.core.files.base import ContentFile
# ---------------------------------------------
# Django Setup (must be done before importing models)
# ---------------------------------------------
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "searchengine.settings")
django.setup()

from search.models import Page, Image
from search.utils import get_favicon_url

# ---------------------------------------------
# Configuration
# ---------------------------------------------
DEFAULT_SEED_URLS = ["https://www.beta-softnet.com/terms"]
DEFAULT_MAX_PAGES = 50
CONCURRENT_REQUESTS = 3
CRAWL_DELAY = 0.5
TIMEOUT = aiohttp.ClientTimeout(total=15)
IGNORE_ROBOTS = True  # Toggle to bypass robots.txt restriction

queue = []
visited = set()

# ---------------------------------------------
# Logging Helpers
# ---------------------------------------------
def log(msg, level="INFO"):
    print(f"[{level}] {msg}")

# ---------------------------------------------
# Helpers: URL Normalization and Domain Analysis
# ---------------------------------------------
def normalize_url(url):
    """Normalize URL by stripping trailing slashes and ensuring consistent domain casing."""
    if not url:
        return url
    parsed = urlparse(url)
    # Rebuild URL with lowercase netloc and without trailing slash in path
    clean_path = parsed.path.rstrip('/')
    # If path was empty or only '/', keep it as empty to avoid double slashes in joining later
    return f"{parsed.scheme}://{parsed.netloc.lower()}{clean_path}{'?' + parsed.query if parsed.query else ''}"

def get_base_domain(url):
    """Extract base domain, stripping 'www.' for robust cross-subdomain matching."""
    netloc = urlparse(url).netloc.lower()
    return netloc.replace("www.", "")

# ---------------------------------------------
# Robots.txt checker
# ---------------------------------------------
def is_allowed_by_robots(url):
    if IGNORE_ROBOTS:
        return True
    parsed = urlparse(url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    rp = RobotFileParser()
    try:
        rp.set_url(robots_url)
        rp.read()
        allowed = rp.can_fetch("*", url)
        if not allowed:
            log(f"Blocked by robots.txt → {url}", "WARN")
        return allowed
    except Exception as e:
        log(f"Robots.txt error for {url}: {e}", "WARN")
        return True

# ---------------------------------------------
# Fetch Function
# ---------------------------------------------
async def fetch(session, url):
    try:
        if not is_allowed_by_robots(url):
            return None

        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/117.0.0.0 Safari/537.36"
            )
        }

        async with session.get(url, headers=headers, timeout=TIMEOUT) as response:
            if response.status != 200:
                log(f"HTTP {response.status} for {url}", "WARN")
                return None

            html = await response.text(errors="ignore")
            soup = BeautifulSoup(html, "html.parser")

            title = soup.title.string.strip() if soup.title and soup.title.string else "No title"
            content = soup.get_text(separator=" ", strip=True)
            # Normalize found links immediately
            links = [normalize_url(urljoin(url, a["href"])) for a in soup.find_all("a", href=True)]
            favicon_url = get_favicon_url(soup, url)

            images = []
            for img in soup.find_all("img", src=True):
                try:
                    img_url = urljoin(url, img["src"])
                    alt_text = img.get("alt", "")
                    filename = os.path.basename(urlparse(img_url).path) or f"image_{hash(img_url)}.jpg"
                    images.append({
                        "img_url": img_url,
                        "alt_text": alt_text,
                        "filename": filename,
                        "favicon": favicon_url
                    })
                except Exception as e:
                    log(f"Image parse error on {url}: {e}", "WARN")
                    continue

            return {
                "url": url,
                "title": title,
                "content": content,
                "links": links,
                "images": images,
                "favicon": favicon_url
            }

    except asyncio.TimeoutError:
        log(f"Timeout fetching {url}", "WARN")
        return None
    except aiohttp.ClientError as e:
        log(f"Network error fetching {url}: {e}", "WARN")
        return None
    except Exception as e:
        log(f"Unexpected error fetching {url}: {e}", "ERROR")
        return None

# ---------------------------------------------
# Download Image
# ---------------------------------------------
async def download_image(session, url):
    try:
        async with session.get(url, timeout=TIMEOUT) as response:
            if response.status == 200:
                content = await response.read()
                return content
            return None
    except Exception as e:
        log(f"Error downloading image {url}: {e}", "WARN")
        return None

# ---------------------------------------------
# Save Image Metadata
# ---------------------------------------------
async def store_image_metadata(session, img_data, page_instance):
    try:
        # Check if already exists to avoid redundant downloads
        exists = await sync_to_async(Image.objects.filter(image_url=img_data["img_url"]).exists)()
        if exists:
            return

        # Download image content
        content = await download_image(session, img_data["img_url"])
        local_file = None
        if content:
            local_file = ContentFile(content, name=img_data["filename"])

        await sync_to_async(Image.objects.update_or_create)(
            image_url=img_data["img_url"],
            defaults={
                "page": page_instance,
                "alt_text": img_data.get("alt_text") or "",
                "filename": img_data.get("filename") or "",
                "favicon": img_data.get("favicon"),
                "local_image": local_file,
            },
        )
    except Exception as e:
        log(f"DB error saving image ({img_data['img_url']}): {e}", "ERROR")

# ---------------------------------------------
# Worker
# ---------------------------------------------
async def worker(max_pages, concurrency_domain_restrict=True):
    async with aiohttp.ClientSession() as session:
        while queue and len(visited) < max_pages:
            try:
                url = queue.pop(0)
            except IndexError:
                break

            if url in visited:
                continue

            result = await fetch(session, url)
            if not result:
                continue

            visited.add(result["url"])
            log(f"Crawled [{len(visited)}] {result['url']}")

            # Save page
            try:
                page_instance, _ = await sync_to_async(Page.objects.update_or_create)(
                    url=result["url"],
                    defaults={
                        "title": result["title"],
                        "content": result["content"],
                        "favicon": result.get("favicon"),
                    },
                )
            except Exception as e:
                log(f"DB error saving page {result['url']}: {e}", "ERROR")
                continue

            # Enqueue same-domain links
            base_domain = get_base_domain(result["url"])
            for link in result["links"]:
                normalized_link = normalize_url(link)
                try:
                    if concurrency_domain_restrict:
                        if get_base_domain(normalized_link) == base_domain:
                            if normalized_link not in visited:
                                queue.append(normalized_link)
                            else:
                                # log(f"Link skipped: already visited → {normalized_link}", "DEBUG")
                                pass
                        else:
                            # log(f"Link skipped: outside domain ({get_base_domain(normalized_link)}) → {normalized_link}", "DEBUG")
                            pass
                    else:
                        if normalized_link not in visited:
                            queue.append(normalized_link)
                except Exception as e:
                    log(f"Link processing error: {e}", "WARN")

            # Save images
            if result["images"]:
                await asyncio.gather(*(store_image_metadata(session, img, page_instance) for img in result["images"]))

            await asyncio.sleep(CRAWL_DELAY)

# ---------------------------------------------
# Entry Point
# ---------------------------------------------
async def run_crawler(seed_urls=None, max_pages=DEFAULT_MAX_PAGES, concurrency=CONCURRENT_REQUESTS):
    global queue, visited
    # Normalize seeds
    seeds = [normalize_url(u) for u in (seed_urls or DEFAULT_SEED_URLS)]
    queue = seeds
    visited = set()
    log(f"Starting crawl → {queue[0]} with max_pages={max_pages}, concurrency={concurrency}, ignore_robots={IGNORE_ROBOTS}")
    tasks = [worker(max_pages) for _ in range(concurrency)]
    await asyncio.gather(*tasks)
    log(f"✅ Crawling complete — {len(visited)} pages crawled.")
    return visited

# ---------------------------------------------
# CLI Runner
# ---------------------------------------------
if __name__ == "__main__":
    print("🚀 Django environment setup complete. Starting crawler...")
    seeds = DEFAULT_SEED_URLS
    if len(sys.argv) > 1:
        seeds = sys.argv[1].split(",")
    asyncio.run(run_crawler(seed_urls=seeds, max_pages=50))
