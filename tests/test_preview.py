"""Link preview (design.md §9). No real network: a fake resolver and an httpx.MockTransport stand in for DNS and HTTP."""

import gzip
import ipaddress
import threading
from types import SimpleNamespace

import httpcore
import httpx
import pytest

from app import preview
from app.preview import MAX_BYTES, fetch_preview, price_to_cents

API = "/wishlists/api"
PUBLIC = "93.184.216.34"
DNS = {"shop.example": [PUBLIC], "www.shop.example": [PUBLIC], "other.example": ["2606:2800:220:1::1"],
       "sneaky.example": [PUBLIC, "10.1.2.3"], "internal.example": ["192.168.1.10"],
       "mapped.example": ["::ffff:127.0.0.1"]}

OG_PAGE = """<!doctype html><html><head>
<title>Ignored title</title>
<meta property="og:title" content="Lego Castle &amp; Knights">
<meta property="og:image" content="/img/castle.jpg">
<meta property="og:site_name" content="Shop Example">
<meta property="product:price:amount" content="1,299.99">
<meta property="product:price:currency" content="usd">
</head><body></body></html>"""

JSON_LD_PAGE = """<html><head><title>Teddy | Shop</title>
<script type="application/ld+json">{"@context": "https://schema.org", "@graph": [
  {"@type": "WebPage", "name": "x"},
  {"@type": "Product", "name": "Teddy", "offers": [{"@type": "Offer", "price": 24.5, "priceCurrency": "GBP"}]}
]}</script></head></html>"""


def resolver(host: str, port: int) -> list[str]:
    try:
        return [str(ipaddress.ip_address(host))]  # literals resolve to themselves, as getaddrinfo does
    except ValueError:
        pass
    if host not in DNS:
        raise OSError("no such host")
    return DNS[host]


class Net:
    """An httpx.MockTransport that serves pages by (host header, path) and records what was requested."""

    def __init__(self, pages: dict):
        self.pages, self.requests = pages, []
        self.transport = httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        page = self.pages[(request.headers["host"], request.url.path)]
        return page(request) if callable(page) else page


def html(body: str) -> httpx.Response:
    return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, content=body.encode())


def redirect(location: str) -> httpx.Response:
    return httpx.Response(302, headers={"location": location})


def test_open_graph_page():
    net = Net({("www.shop.example", "/castle"): html(OG_PAGE)})
    assert fetch_preview("https://www.shop.example/castle", net.transport, resolver) == {
        "title": "Lego Castle & Knights", "image_url": "https://www.shop.example/img/castle.jpg",
        "price_cents": 129999, "currency": "USD", "site_name": "Shop Example"}
    # It connected to the checked address, with the real name in the Host header and TLS SNI.
    (request,) = net.requests
    assert request.url.host == PUBLIC
    assert request.extensions["sni_hostname"] == "www.shop.example"
    assert "Mozilla" in request.headers["user-agent"]


def test_json_ld_price():
    net = Net({("shop.example", "/teddy"): html(JSON_LD_PAGE)})
    assert fetch_preview("https://shop.example/teddy", net.transport, resolver) == {
        "title": "Teddy | Shop", "price_cents": 2450, "currency": "GBP", "site_name": "shop.example"}


def test_title_fallback_and_ipv6():
    net = Net({("other.example", "/"): html("<html><head><title>\n  Just a   title </title></head></html>")})
    assert fetch_preview("http://other.example/", net.transport, resolver) == {
        "title": "Just a title", "site_name": "other.example"}
    assert net.requests[0].url.host == "2606:2800:220:1::1"


def test_redirects_are_followed_and_rechecked():
    net = Net({("shop.example", "/a"): redirect("https://www.shop.example/b"),
               ("www.shop.example", "/b"): redirect("/c"),
               ("www.shop.example", "/c"): html(OG_PAGE)})
    assert fetch_preview("http://shop.example/a", net.transport, resolver)["title"] == "Lego Castle & Knights"
    assert [str(r.url) for r in net.requests] == [f"http://{PUBLIC}/a", f"https://{PUBLIC}/b", f"https://{PUBLIC}/c"]


def test_at_most_three_redirects():
    net = Net({("shop.example", f"/{i}"): redirect(f"/{i + 1}") for i in range(4)}
              | {("shop.example", "/4"): html(OG_PAGE)})
    assert fetch_preview("https://shop.example/0", net.transport, resolver) == {"site_name": "shop.example"}
    assert len(net.requests) == 4


@pytest.mark.parametrize("url, site", [
    ("http://127.0.0.1/", "127.0.0.1"),
    ("http://10.0.0.5/admin", "10.0.0.5"),
    ("http://169.254.169.254/latest/meta-data/", "169.254.169.254"),
    ("http://[::1]:8000/", "::1"),
    ("http://224.0.0.1/", "224.0.0.1"),
    ("http://0.0.0.0/", "0.0.0.0"),
    ("file:///etc/passwd", ""),
    ("ftp://shop.example/x", "shop.example"),
    ("http://user:pass@shop.example/", "shop.example"),
    ("http://sneaky.example/", "sneaky.example"),   # public, but one of its addresses is private
    ("http://mapped.example/", "mapped.example"),   # ::ffff:127.0.0.1
    ("http://nowhere.example/", "nowhere.example"),
    ("not a url", ""),
])
def test_refused(url, site):
    net = Net({})
    assert fetch_preview(url, net.transport, resolver) == {"site_name": site}
    assert net.requests == []


def test_redirect_to_a_private_address_is_refused():
    net = Net({("shop.example", "/"): redirect("http://internal.example/secret"),
               ("internal.example", "/secret"): html(OG_PAGE)})
    assert fetch_preview("https://shop.example/", net.transport, resolver) == {"site_name": "shop.example"}
    assert len(net.requests) == 1
    net = Net({("shop.example", "/"): redirect("http://127.0.0.1:6379/")})
    assert fetch_preview("https://shop.example/", net.transport, resolver) == {"site_name": "shop.example"}
    assert len(net.requests) == 1


def test_oversize_body_stops_at_1mb():
    sent = []

    def endless():
        yield b"<html><head><title>Huge</title></head><body>"
        while True:
            sent.append(64 * 1024)
            yield b"x" * (64 * 1024)

    net = Net({("shop.example", "/"): lambda r: httpx.Response(200, headers={"content-type": "text/html"},
                                                               content=endless())})
    assert fetch_preview("https://shop.example/", net.transport, resolver) == {
        "title": "Huge", "site_name": "shop.example"}
    assert MAX_BYTES <= sum(sent) < MAX_BYTES + 2 * 64 * 1024


def test_gzip_bomb_stops_at_1mb():
    bomb = gzip.compress(b"<title>Bomb</title>" + b" " * (50 * MAX_BYTES))
    net = Net({("shop.example", "/"): httpx.Response(
        200, headers={"content-type": "text/html", "content-encoding": "gzip"}, stream=httpx.ByteStream(bomb))})
    assert fetch_preview("https://shop.example/", net.transport, resolver) == {
        "title": "Bomb", "site_name": "shop.example"}


def test_timeout_and_errors_give_site_name_only():
    def slow(request):
        raise httpx.ReadTimeout("too slow", request=request)

    net = Net({("www.shop.example", "/"): slow, ("shop.example", "/404"): httpx.Response(404),
               ("shop.example", "/pdf"): httpx.Response(200, headers={"content-type": "application/pdf"},
                                                        content=b"%PDF")})
    assert fetch_preview("https://www.shop.example/", net.transport, resolver) == {"site_name": "shop.example"}
    assert fetch_preview("https://shop.example/404", net.transport, resolver) == {"site_name": "shop.example"}
    assert fetch_preview("https://shop.example/pdf", net.transport, resolver) == {"site_name": "shop.example"}


def test_total_timeout_across_hops(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(preview, "time", SimpleNamespace(monotonic=lambda: now[0]))

    def slow_redirect(request):
        now[0] += 6.0  # the first hop used up the whole 5 s budget
        return redirect("/b")

    net = Net({("shop.example", "/a"): slow_redirect, ("shop.example", "/b"): html(OG_PAGE)})
    assert fetch_preview("https://shop.example/a", net.transport, resolver) == {"site_name": "shop.example"}
    assert len(net.requests) == 1


@pytest.mark.parametrize("value, cents", [
    ("19.99", 1999), (19.99, 1999), (25, 2500), ("$1,299.00", 129900), ("1.299,00", 129900), ("12,50", 1250),
    ("1,000", 100000), ("€ 7", 700), ("free", None), ("", None), (None, None), (True, None),
    ("99999999999", None),
])
def test_price_to_cents(value, cents):
    assert price_to_cents(value) == cents


@pytest.fixture
def network(app):
    net = Net({("shop.example", "/"): html(OG_PAGE)})
    app.state.preview_transport, app.state.preview_resolver = net.transport, resolver
    return net


def test_endpoint(client, headers, network):
    r = client.post(f"{API}/items/preview", json={"url": "https://shop.example/"}, headers=headers("ann@example.com"))
    assert r.status_code == 200, r.text
    assert r.json()["price_cents"] == 129999
    r = client.post(f"{API}/items/preview", json={"url": "http://10.0.0.5/"}, headers=headers("ann@example.com"))
    assert r.json() == {"site_name": "10.0.0.5"}
    assert client.post(f"{API}/items/preview", json={"url": "https://shop.example/"},
                       headers={"Origin": "http://testserver"}).status_code == 401


def test_rate_limit_is_per_user(client, headers, network):
    def ask(email):
        return client.post(f"{API}/items/preview", json={"url": "https://shop.example/"}, headers=headers(email))

    assert all(ask("ann@example.com").status_code == 200 for _ in range(20))
    r = ask("ann@example.com")
    assert r.status_code == 429
    assert r.json()["error"] == "rate_limited"
    assert ask("bob@example.com").status_code == 200


@pytest.mark.parametrize("address", ["64:ff9b::a00:5", "64:ff9b::a9fe:a9fe", "2002:a00:5::1", "2001:0::1"])
def test_tunnelled_ipv4_addresses_are_refused(address):
    net = Net({})
    assert fetch_preview("http://tunnel.example/", net.transport, lambda h, p: [address]) == {
        "site_name": "tunnel.example"}
    assert net.requests == []


def test_dns_lookup_counts_against_the_deadline(monkeypatch):
    monkeypatch.setattr(preview, "TIMEOUT_S", 0.2)
    release = threading.Event()

    def stuck(host, port):
        release.wait(5)
        return [PUBLIC]

    try:
        assert fetch_preview("https://shop.example/", Net({}).transport, stuck) == {"site_name": "shop.example"}
    finally:
        release.set()


def test_awkward_pages():
    deep = "[" * 100_000 + "]" * 100_000
    pages = {
        ("shop.example", "/deep"): html(f'<title>Deep</title><script type="application/ld+json">{deep}</script>'),
        ("shop.example", "/latin1"): httpx.Response(200, headers={"content-type": "text/html"}, content=(
            '<meta charset="windows-1252"><title>Café Crème</title>').encode("cp1252")),
        ("shop.example", "/blank"): html('<meta property="og:image" content=""><meta property="og:image" '
                                         'content="https://cdn.example/x.jpg"><meta property="og:title" content="T">'),
        ("shop.example", "/zero"): html('<title>Z</title><meta property="product:price:amount" content="0">'
                                        '<script type="application/ld+json">{"@type": "Product", "offers": '
                                        '{"@type": "AggregateOffer", "price": null, "lowPrice": "24.99"}}</script>'),
    }
    net = Net(pages)
    assert fetch_preview("https://shop.example/deep", net.transport, resolver) == {
        "title": "Deep", "site_name": "shop.example"}
    assert fetch_preview("https://shop.example/latin1", net.transport, resolver)["title"] == "Café Crème"
    assert fetch_preview("https://shop.example/blank", net.transport, resolver)["image_url"] == \
        "https://cdn.example/x.jpg"
    assert fetch_preview("https://shop.example/zero", net.transport, resolver)["price_cents"] == 2499


@pytest.mark.parametrize("depth, found", [(1000, True), (3000, True), (5000, False)])
def test_deep_json_ld_is_walked_without_recursion(depth, found):
    # Deep enough to break a recursive walk; up to some depth json.loads still copes and the Product at the bottom is
    # found, past it json.loads gives up. Either way the answer is a 200, never a crash.
    product = '{"@type": "Product", "offers": {"price": "9.99", "priceCurrency": "USD"}}'
    nested = '{"@graph": [' * depth + product + "]}" * depth
    net = Net({("shop.example", "/"): html(f'<title>Deep</title><script type="application/ld+json">{nested}'
                                           "</script>")})
    price = {"price_cents": 999, "currency": "USD"} if found else {}
    assert fetch_preview("https://shop.example/", net.transport, resolver) == {
        "title": "Deep", **price, "site_name": "shop.example"}


class TrickleBackend(httpcore.NetworkBackend):
    """Fake sockets (no network) for a server that sends its response headers one byte per second, forever."""

    def __init__(self, now: list[float]):
        self.now, self.connects, self.reads = now, [], 0

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        self.connects.append((host, port, timeout))
        backend = self

        class Stream(httpcore.NetworkStream):
            def write(self, buffer, timeout=None):
                pass

            def read(self, max_bytes, timeout=None):
                assert timeout is not None and timeout <= 5.0
                backend.reads += 1
                backend.now[0] += 1.0
                return b"HTTP/1.1 200 OK\r\n"[:1] if backend.reads == 1 else b"X"

            def close(self):
                pass

            def start_tls(self, ssl_context, server_hostname=None, timeout=None):
                return self

        return Stream()


def test_slow_headers_hit_the_total_timeout(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(preview, "time", SimpleNamespace(monotonic=lambda: now[0]))
    backend = TrickleBackend(now)
    monkeypatch.setattr(preview, "NETWORK_BACKEND", backend)
    assert fetch_preview("http://shop.example/", resolver=resolver) == {"site_name": "shop.example"}
    # It connected to the checked address within the budget, and gave up once the 5 s were spent.
    assert backend.connects == [(PUBLIC, 80, 5.0)]
    assert backend.reads == 5
    assert now[0] == 5.0


def test_connect_after_the_deadline_is_refused(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(preview, "time", SimpleNamespace(monotonic=lambda: now[0]))
    backend = TrickleBackend(now)
    monkeypatch.setattr(preview, "NETWORK_BACKEND", backend)
    transport = preview._deadline_transport(5.0)
    now[0] = 5.0
    with pytest.raises(httpx.ConnectTimeout):
        httpx.Client(transport=transport).get(f"http://{PUBLIC}/")
    assert backend.connects == []
