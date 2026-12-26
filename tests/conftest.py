"""A tiny website on localhost, so the tests never touch the internet."""

import gzip
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

STARS = ["One", "Two", "Three", "Four", "Five"]


def shop(page: int) -> str:
    items = "".join(f"""
      <li class="col-md-4"><article class="product_pod">
        <a href="/item/{n}"><img src="/img/{n}.jpg" alt="Lamp number {n}"></a>
        <p class="star-rating {STARS[n % 5]}"><i class="icon-star"></i></p>
        <h3><a href="/item/{n}" title="Lamp number {n}">Lamp num...</a></h3>
        <div class="product_price"><p class="price_color">£{n}.50</p>
        <p class="instock availability"><i class="icon-ok"></i> In stock </p>
        <form><button>Add to basket</button></form></div>
      </article></li>""" for n in range(page * 10, page * 10 + 5))
    following = f'<li class="next"><a href="/shop?page={page + 1}">next</a></li>' if page < 3 else ""
    menu = "".join(f'<li><a href="/c/{c}">{c}</a></li>' for c in ("Lamps", "Chairs", "Tables", "Rugs", "Beds", "Sofas"))
    return f"""<html lang="en"><head><title>Lamp shop</title></head><body><nav><ul>{menu}</ul></nav>
      <section><ol class="row">{items}</ol><ul class="pager">{following}</ul></section></body></html>"""


APP = """<html><head><title>App</title></head><body><div id="root"></div><script>
setTimeout(() => { document.getElementById('root').innerHTML = [1,2,3,4].map(n =>
  `<div class="post"><h2>Post ${n}</h2><p class="excerpt">Text of post number ${n}</p></div>`).join('') }, 600)
</script></body></html>"""


class Site(BaseHTTPRequestHandler):
    hits: dict[str, int] = {}
    ai_replies: list = []
    ai_requests: list = []
    retry_after = "0"

    def log_message(self, *_args):
        pass

    def reply(self, body, status=200, kind="text/html; charset=utf-8", **headers):
        body = body if isinstance(body, bytes) else body.encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path, _, query = self.path.partition("?")
        Site.hits[path] = Site.hits.get(path, 0) + 1
        if path == "/robots.txt":
            self.reply("User-agent: *\nDisallow: /private\n", kind="text/plain")
        elif path == "/shop":
            self.reply(shop(int(query.removeprefix("page=") or 1)))
        elif path == "/app":
            self.reply(APP)
        elif path == "/flaky":
            ok = Site.hits[path] > 1
            self.reply("<p>Recovered</p>" if ok else "busy", 200 if ok else 503, Retry_After="0")
        elif path == "/no-charset":
            self.reply('<html><head><meta charset="utf-8"></head><body>£5 café</body></html>', kind="text/html")
        elif path == "/file":
            self.reply(b"%PDF-1.7", kind="application/pdf")
        elif path == "/huge":
            self.reply(gzip.compress(b"a" * 20_000_000), Content_Encoding="gzip")
        elif path == "/loop":
            self.reply("", 302, Location="/loop")
        elif path == "/to-file":
            self.reply("", 302, Location="file:///C:/Windows/win.ini")
        elif path == "/private/page":
            self.reply("<p>secret</p>")
        elif path in {"/v1/models", "/v1/key"}:
            if self.headers["Authorization"] == "Bearer good":
                names = ["b/paid", "whisper-large", "models/gemini-x", "models/gemini-x-tts", "a/tiny:free"]
                self.reply(json.dumps({"data": [{"id": n} for n in names]}), kind="application/json")
            else:
                self.reply('{"error": {"message": "Invalid API Key"}}', 401, "application/json")
        else:
            self.reply("missing", 404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Site.ai_requests.append(body)
        status, content = Site.ai_replies.pop(0)
        data = {"choices": [{"message": {"content": content}}]} if status == 200 else {"error": {"message": content}}
        data = content if isinstance(content, list) else data
        self.reply(json.dumps(data), status, "application/json", Retry_After=Site.retry_after)


@pytest.fixture(scope="session")
def _server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture
def site(_server):
    Site.hits.clear()
    Site.ai_replies.clear()
    Site.ai_requests.clear()
    Site.retry_after = "0"
    return _server


@pytest.fixture
def ai(site):
    """The fake model service: queue ``(status, text)`` replies, then read the requests."""
    return Site
