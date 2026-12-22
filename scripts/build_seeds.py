import argparse
import base64
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) PDC-DistributedAnalyzer/1.0"
AGGREGATOR_HOSTS = ("news.google.com", "bing.com", "www.bing.com")
PRINTABLE_URL = re.compile(rb"https?://[\x21-\x7e]+")


def fetch_bytes(url, timeout=15):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def local_name(tag):
    return tag.rsplit("}", 1)[-1]


def child_text(element, name):
    for child in element:
        if local_name(child.tag) == name and child.text and child.text.strip():
            return child.text.strip()
    return None


def child_href(element, name):
    for child in element:
        if local_name(child.tag) == name:
            href = child.get("href")
            if href and href.strip():
                return href.strip()
    return None


def extract_links(feed_xml):
    root = ET.fromstring(feed_xml)
    links = []
    for element in root.iter():
        name = local_name(element.tag)
        if name == "item":
            text = child_text(element, "link")
            if text:
                links.append(text)
        elif name == "entry":
            href = child_href(element, "link")
            if href:
                links.append(href)
    return links


def load_links(source, topic, rss_url):
    if source == "rss":
        if not rss_url:
            raise SystemExit("[seeds] --rss-url is required when --source rss")
        url = rss_url
    elif source == "bing":
        url = f"https://www.bing.com/news/search?q={urllib.parse.quote_plus(topic)}&format=RSS"
    else:
        url = f"https://news.google.com/rss/search?q={urllib.parse.quote_plus(topic)}&hl=en-US&gl=US&ceid=US:en"
    print(f"[seeds] fetching feed: {url}")
    return extract_links(fetch_bytes(url))


def decode_google_article(url):
    marker = "/articles/"
    if marker not in url:
        return None
    segment = url.split(marker, 1)[1].split("?")[0].split("#")[0]
    try:
        padded = segment + "=" * (-len(segment) % 4)
        raw = base64.urlsafe_b64decode(padded)
    except Exception:
        return None
    match = PRINTABLE_URL.search(raw)
    if not match:
        return None
    return match.group(0).decode("ascii", "ignore").rstrip("\"'<>,")


def resolve_link(url):
    host = urllib.parse.urlparse(url).hostname or ""
    if host not in AGGREGATOR_HOSTS:
        return url
    final = url
    try:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=15) as response:
            response.read(65536)
            final = response.geturl()
    except Exception:
        final = url
    host = urllib.parse.urlparse(final).hostname or ""
    if host in AGGREGATOR_HOSTS:
        return decode_google_article(final)
    return final


def dedupe(urls):
    seen = set()
    ordered = []
    for url in urls:
        if url.startswith("http://") or url.startswith("https://"):
            if url not in seen:
                seen.add(url)
                ordered.append(url)
    return ordered


def main():
    parser = argparse.ArgumentParser(description="Build a real-world seed URL list from a news topic")
    parser.add_argument("--topic", default="")
    parser.add_argument("--source", choices=["bing", "google", "rss"], default="bing")
    parser.add_argument("--rss-url", default="")
    parser.add_argument("--limit", type=int, default=40)
    parser.add_argument("--out", default="data/topic_urls.txt")
    args = parser.parse_args()

    if not args.topic and args.source != "rss":
        parser.error("--topic is required unless --source rss is used")

    try:
        links = load_links(args.source, args.topic, args.rss_url)
    except SystemExit:
        raise
    except Exception as error:
        if args.source != "bing":
            raise SystemExit(f"[seeds] feed fetch failed: {error}")
        print(f"[seeds] bing feed failed ({error}), falling back to google news rss")
        links = []
    if not links and args.source == "bing":
        args.source = "google"
        try:
            links = load_links(args.source, args.topic, args.rss_url)
        except Exception as error:
            raise SystemExit(f"[seeds] feed fetch failed: {error}")
    if not links:
        raise SystemExit("[seeds] 0 links from the feed, try a broader topic")

    print(f"[seeds] feed returned {len(links)} links (source={args.source})")
    candidates = dedupe(links)
    pool = candidates[: args.limit * 3]
    resolved = []
    for index, url in enumerate(pool, start=1):
        host = urllib.parse.urlparse(url).hostname or ""
        final = resolve_link(url)
        if final:
            resolved.append(final)
        if host in AGGREGATOR_HOSTS:
            time.sleep(0.2)
        if index % 10 == 0:
            print(f"[seeds] resolved {index}/{len(pool)} candidates")

    urls = dedupe(resolved)[: args.limit]
    if not urls:
        raise SystemExit("[seeds] 0 usable urls, try another topic or source")
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(urls) + "\n", encoding="utf-8")
    print(f"[seeds] wrote {len(urls)} urls -> {out_path}")
    for url in urls[:3]:
        print(f"[seeds]   sample: {url}")
    print(f"[seeds] next: java -cp master-java MasterServer --urls {out_path.as_posix()} --batch-size 4")


if __name__ == "__main__":
    main()