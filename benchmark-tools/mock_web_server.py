import argparse
import json
import random
import socket
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

NEUTRAL_WORDS = [
    "market", "report", "data", "city", "water", "energy", "transport", "school",
    "project", "team", "system", "network", "process", "result", "study", "group",
    "area", "service", "level", "number", "public", "center", "plan", "policy",
    "sector", "resource", "demand", "supply", "price", "month", "year", "daily",
    "weekly", "annual", "local", "national", "total", "average", "record", "review",
    "section", "dataset", "server", "client", "user", "account", "channel", "signal",
    "measure", "factor", "status", "trend", "pattern", "baseline", "estimate",
    "forecast", "schedule", "deadline", "budget", "allocation", "distribution",
    "operation", "maintenance", "infrastructure", "platform", "module", "component",
    "framework", "analysis", "summary", "overview", "context", "detail", "feature",
    "option", "parameter", "variable", "function", "method", "structure", "instance",
    "header", "message", "protocol", "session", "target", "route", "traffic",
    "volume", "density", "cluster", "region", "district", "zone", "manager", "office",
    "staff", "survey", "sample", "source", "metric",
]

POSITIVE_WORDS = [
    "good", "great", "excellent", "amazing", "outstanding", "brilliant", "wonderful",
    "fantastic", "superb", "awesome", "benefit", "gain", "profit", "success",
    "successful", "improve", "boost", "support", "happy", "love", "best", "strong",
    "safe", "reliable", "efficient", "innovative", "progress", "win", "advantage",
    "praise", "recommend", "positive", "growth", "hope", "helpful", "valuable",
    "quality", "perfect", "pleased", "delight", "impressive", "remarkable",
    "effective", "empower", "robust", "thrive", "flourish", "prosperity",
    "opportunity", "celebrate", "champion", "superior", "secure", "smooth", "bright",
    "honor", "ideal", "joy", "noble", "peace", "prestige", "rich", "smart", "solve",
    "talent", "trust", "victory", "vivid", "warm", "wise",
]

NEGATIVE_WORDS = [
    "bad", "poor", "terrible", "awful", "horrible", "worst", "loss", "fail",
    "failure", "decline", "weak", "damage", "risk", "crisis", "problem", "delay",
    "cost", "expensive", "angry", "hate", "broken", "unsafe", "slow", "waste",
    "corrupt", "complaint", "drop", "harm", "negative", "downturn", "deficit",
    "shortage", "outage", "disruption", "frustration", "disappointed",
    "disappointing", "unstable", "unreliable", "crash", "bug", "blame", "bitter",
    "bleak", "chaos", "cheap", "confusion", "danger", "dead", "defect", "dirty",
    "disaster", "distress", "dull", "evil", "fake", "fear", "flood", "fraud",
    "grief", "grim", "gross", "harsh", "hurt", "illegal", "insult", "junk", "mess",
    "misery", "nasty", "pain", "panic", "poison", "pollution", "reject", "ruin",
    "scandal", "scam", "severe", "shock", "sick", "slump", "sorrow", "storm",
    "stress", "struggle", "suffer", "threat", "tragedy", "trouble", "ugly", "upset",
    "victim", "violent", "virus", "worry",
]

SCRIPT_BLOCK = ("<script>var status = 'broken'; monitor.fail('crash'); "
                "log('terrible bug detected');</script>")
STYLE_BLOCK = "<style>.header { color: #004466; } .footer { display: none; }</style>"

stats = {"requests": 0, "pages": 0}
stats_lock = None
PAGES = {}
MOCK = {"words": 140, "pages": 1000}

INDEX_HTML = (
    "<!DOCTYPE html><html><head><meta charset=\"utf-8\"><title>Mock Web Server</title></head>"
    "<body><h1>Mock Web Server</h1>"
    "<p>Endpoints: /page/&lt;id&gt;, /slow/&lt;id&gt;?delay=1.0, /health, /stats</p>"
    "</body></html>"
)


def build_page(page_id, total_pages, words_target):
    rng = random.Random(90000 + page_id)
    positive_count = rng.randint(0, 6)
    negative_count = rng.randint(0, 6)
    neutral_count = max(20, words_target - positive_count - negative_count)
    words = [rng.choice(NEUTRAL_WORDS) for _ in range(neutral_count)]
    words += [rng.choice(POSITIVE_WORDS) for _ in range(positive_count)]
    words += [rng.choice(NEGATIVE_WORDS) for _ in range(negative_count)]
    rng.shuffle(words)
    paragraphs = []
    index = 0
    while index < len(words):
        size = rng.randint(12, 22)
        chunk = words[index:index + size]
        index += size
        paragraphs.append("<p>" + " ".join(chunk) + ".</p>")
    title = "City Monitor Report {} of {}".format(page_id, total_pages)
    parts = [
        "<!DOCTYPE html>",
        "<html>",
        "<head>",
        '<meta charset="utf-8">',
        "<title>{}</title>".format(title),
        STYLE_BLOCK,
        "</head>",
        "<body>",
        "<h1>{}</h1>".format(title),
        "<p>Data supplied by AT&amp;T &lt;research group&gt; &amp; civic partners.</p>",
        "".join(paragraphs),
        SCRIPT_BLOCK,
        "</body>",
        "</html>",
    ]
    return "\n".join(parts)


def parse_page_id(raw):
    try:
        return int(raw)
    except ValueError:
        return None


def lan_ips():
    addresses = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127."):
                addresses.add(ip)
    except OSError:
        pass
    return sorted(addresses)


class MockHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urlsplit(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        with stats_lock:
            stats["requests"] += 1
        if path == "/":
            self.send_html(INDEX_HTML, 200)
        elif path == "/health":
            payload = json.dumps({"status": "ok", "pages": len(PAGES),
                                  "words": MOCK["words"]})
            self.send_text(payload, 200)
        elif path == "/stats":
            payload = json.dumps({
                "pages_available": len(PAGES),
                "pages_served": stats["pages"],
                "requests": stats["requests"],
            })
            self.send_text(payload, 200)
        elif path.startswith("/slow/"):
            page_id = parse_page_id(path[len("/slow/"):])
            delay = float(query.get("delay", ["1"])[0])
            time.sleep(min(delay, 5.0))
            self.serve_page(page_id)
        elif path.startswith("/page/"):
            self.serve_page(parse_page_id(path[len("/page/"):]))
        else:
            self.send_text("not found", 404)

    def serve_page(self, page_id):
        page = PAGES.get(page_id)
        if page is None:
            self.send_text("not found", 404)
            return
        with stats_lock:
            stats["pages"] += 1
        self.send_html(page, 200)

    def send_html(self, body, code):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_text(self, body, code):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format, *args):
        return


def main():
    global stats_lock
    parser = argparse.ArgumentParser(description="Local mock web server for demos and benchmarks")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--pages", type=int, default=1000)
    parser.add_argument("--words", type=int, default=140,
                        help="approximate words per page (raise it for a "
                             "content-rich benchmark corpus)")
    args = parser.parse_args()

    for i in range(args.pages):
        PAGES[i] = build_page(i, args.pages, args.words)
    stats_lock = __import__("threading").Lock()
    MOCK["words"] = args.words
    MOCK["pages"] = args.pages

    MockHandler.protocol_version = "HTTP/1.1"
    server = ThreadingHTTPServer((args.host, args.port), MockHandler)
    print("mock web server ready")
    print("  address : http://{}:{} (bound on all interfaces)".format(args.host, args.port))
    for ip in lan_ips():
        print("  reachable: http://{}:{} (use this address from other laptops)".format(ip, args.port))
    print("  pages   : {} (deterministic, seeded, ~{} words each)".format(args.pages, args.words))
    print("  endpoints: /page/<id>  /slow/<id>?delay=1.0  /health  /stats")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("shutting down")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
