"""Link preview (design.md §9): paste a product link, get its title, image and price.

The server fetches a URL someone typed, so it must never become a way into the VPS's own network. Every hop (the first
request and each of at most 3 redirects) resolves the host, refuses it if *any* address is not a public unicast one,
and connects to that checked address only (the hostname still goes in the Host header and TLS SNI, so certificates are
verified against it); a second DNS answer can't swap in an internal address. Any failure gives `{site_name}` only.
"""

import ipaddress
import json
import re
import socket
import time
import zlib
from collections.abc import Callable
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from html.parser import HTMLParser
from typing import Annotated
from urllib.parse import urljoin, urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, StringConstraints

from .auth import User, current_user
from .families import RateLimiter
from .items import MAX_PRICE_CENTS

router = APIRouter(prefix="/wishlists/api")

PREVIEW_LIMIT = 20
PREVIEW_WINDOW_S = 60.0
MAX_REDIRECTS = 3
TIMEOUT_S = 5.0
MAX_BYTES = 1_000_000
USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36 "
              "XmasWishlists/1.0")
REDIRECTS = {301, 302, 303, 307, 308}

Resolver = Callable[[str, int], list[str]]


class PreviewError(Exception):
    """Anything that ends the preview early; the caller answers `{site_name}`."""


class PreviewIn(BaseModel):
    url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


def site_name(url: str) -> str:
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:
        return ""
    return host.removeprefix("www.")


def resolve(host: str, port: int) -> list[str]:
    """Every address the host resolves to (the default resolver; tests pass their own)."""
    return [info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]


def is_public(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped  # ::ffff:127.0.0.1 is loopback, whatever the Python version thinks
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local
                                 or ip.is_private or ip.is_unspecified)


def checked_address(url: httpx.URL, resolver: Resolver) -> str:
    """The address to connect to for this URL, if every address its host resolves to is public."""
    if url.scheme not in ("http", "https") or not url.host or url.userinfo:
        raise PreviewError("not a plain http(s) URL")
    try:
        addresses = resolver(url.host, url.port or (443 if url.scheme == "https" else 80))
    except (OSError, UnicodeError) as e:
        raise PreviewError("does not resolve") from e
    if not addresses or not all(is_public(a) for a in addresses):
        raise PreviewError("not a public address")
    return addresses[0]


def _read_capped(response: httpx.Response, deadline: float) -> bytes:
    """At most MAX_BYTES of the (decompressed) body, stopping the download there; past the deadline, give up."""
    if response.is_stream_consumed:
        return response.content[:MAX_BYTES]  # already in memory (a body given up front, as in tests): just cap it
    encoding = response.headers.get("content-encoding", "identity").strip().lower()
    if encoding in ("", "identity"):
        decoder = None
    elif encoding in ("gzip", "x-gzip", "deflate"):
        decoder = zlib.decompressobj(zlib.MAX_WBITS | 32)  # gzip or zlib header, detected
    else:
        raise PreviewError(f"unsupported encoding {encoding}")
    body, raw = bytearray(), 0
    for chunk in response.iter_raw():
        if time.monotonic() > deadline:
            raise PreviewError("timed out")
        raw += len(chunk)
        if decoder is not None:
            try:
                chunk = decoder.decompress(chunk, MAX_BYTES - len(body))
            except zlib.error as e:
                raise PreviewError("bad compressed body") from e
        body += chunk[:MAX_BYTES - len(body)]
        if len(body) >= MAX_BYTES or raw >= MAX_BYTES:
            break
    return bytes(body)


def fetch(url: str, transport: httpx.BaseTransport | None = None, resolver: Resolver | None = None) -> tuple[str, str]:
    """GET the page behind `url` following up to MAX_REDIRECTS redirects, each hop address-checked. Returns
    (final URL, decoded HTML)."""
    resolver = resolver or resolve
    deadline = time.monotonic() + TIMEOUT_S
    try:
        target = httpx.URL(url)
    except (httpx.InvalidURL, TypeError) as e:
        raise PreviewError("bad URL") from e
    headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
               "Accept-Encoding": "gzip, deflate", "Accept-Language": "en-US,en;q=0.8"}
    with httpx.Client(transport=transport, follow_redirects=False, trust_env=False) as client:
        for _hop in range(MAX_REDIRECTS + 1):
            address = checked_address(target, resolver)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise PreviewError("timed out")
            # Connect to the checked address; the Host header and SNI keep the real name (and certificate check).
            request = client.build_request(
                "GET", target.copy_with(host=address), headers={**headers, "Host": target.netloc.decode("ascii")},
                timeout=httpx.Timeout(remaining), extensions={"sni_hostname": target.host})
            try:
                response = client.send(request, stream=True)
                try:
                    if response.status_code in REDIRECTS and "location" in response.headers:
                        target = httpx.URL(urljoin(str(target), response.headers["location"]))
                        continue
                    if response.status_code != 200:
                        raise PreviewError(f"status {response.status_code}")
                    content_type = response.headers.get("content-type", "text/html").lower()
                    if "html" not in content_type:
                        raise PreviewError("not HTML")
                    body = _read_capped(response, deadline)
                    charset = response.charset_encoding or "utf-8"
                finally:
                    response.close()
            except (httpx.HTTPError, httpx.InvalidURL) as e:
                raise PreviewError(str(e)) from e
            try:
                return str(target), body.decode(charset, errors="replace")
            except LookupError:
                return str(target), body.decode("utf-8", errors="replace")
    raise PreviewError("too many redirects")


class _PageParser(HTMLParser):
    """Collects the first value of each `<meta property|name>`, the `<title>` text and JSON-LD script bodies."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.title = ""
        self.json_ld: list[str] = []
        self._in: str | None = None  # "title" or "json_ld" while inside one
        self._buffer: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta":
            key = (a.get("property") or a.get("name") or "").strip().lower()
            if key and "content" in a:
                self.meta.setdefault(key, a["content"].strip())
        elif tag == "title" and not self.title and self._in is None:
            self._in, self._buffer = "title", []
        elif tag == "script" and a.get("type", "").strip().lower() == "application/ld+json":
            self._in, self._buffer = "json_ld", []

    def handle_data(self, data):
        if self._in:
            self._buffer.append(data)

    def handle_endtag(self, tag):
        if self._in == "title" and tag == "title":
            self.title = " ".join("".join(self._buffer).split())
            self._in = None
        elif self._in == "json_ld" and tag == "script":
            self.json_ld.append("".join(self._buffer))
            self._in = None


def price_to_cents(value) -> int | None:
    """"19.99", 19.99, "$1,299.00", "1.299,00" or "12,50" → cents; None when it isn't a sensible price."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        text = str(value)
    else:
        text = re.sub(r"[^\d.,]", "", str(value))
        if "," in text and "." in text:
            # Whichever comes last is the decimal separator.
            text = text.replace(".", "").replace(",", ".") if text.rfind(",") > text.rfind(".") \
                else text.replace(",", "")
        elif "," in text:
            text = text.replace(",", "") if re.fullmatch(r"\d{1,3}(,\d{3})+", text) else text.replace(",", ".")
    try:
        cents = int((Decimal(text) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    except (InvalidOperation, ValueError):
        return None
    return cents if 0 <= cents <= MAX_PRICE_CENTS else None


def _products(node):
    """Every JSON-LD object whose @type is (or includes) Product, wherever it sits (lists, @graph)."""
    if isinstance(node, list):
        for n in node:
            yield from _products(n)
    elif isinstance(node, dict):
        kind = node.get("@type")
        if kind == "Product" or (isinstance(kind, list) and "Product" in kind):
            yield node
        for key in ("@graph", "mainEntity", "itemListElement"):
            if key in node:
                yield from _products(node[key])


def _json_ld_price(scripts: list[str]) -> tuple[int | None, str | None]:
    for text in scripts:
        try:
            data = json.loads(text)
        except ValueError:
            continue
        for product in _products(data):
            offers = product.get("offers")
            for offer in offers if isinstance(offers, list) else [offers]:
                if not isinstance(offer, dict):
                    continue
                cents = price_to_cents(offer.get("price", offer.get("lowPrice")))
                if cents is not None:
                    return cents, offer.get("priceCurrency")
    return None, None


def parse_page(html: str, base_url: str) -> dict:
    """The preview fields found in the page (any of title, image_url, price_cents, currency, site_name)."""
    parser = _PageParser()
    try:
        parser.feed(html)
        parser.close()
    except (AssertionError, ValueError):
        pass  # keep whatever was collected before the markup went bad
    meta = parser.meta
    out: dict = {}
    title = meta.get("og:title") or meta.get("twitter:title") or parser.title
    if title:
        out["title"] = title[:120]
    image = meta.get("og:image") or meta.get("og:image:url") or meta.get("og:image:secure_url")
    if image:
        image = urljoin(base_url, image)
        if urlsplit(image).scheme in ("http", "https") and len(image) <= 2000:
            out["image_url"] = image
    cents = price_to_cents(meta.get("product:price:amount") or meta.get("og:price:amount"))
    currency = meta.get("product:price:currency") or meta.get("og:price:currency")
    if cents is None:
        cents, currency = _json_ld_price(parser.json_ld)
    if cents is not None:
        out["price_cents"] = cents
        if isinstance(currency, str) and re.fullmatch(r"[A-Za-z]{3}", currency.strip()):
            out["currency"] = currency.strip().upper()
    if meta.get("og:site_name"):
        out["site_name"] = meta["og:site_name"][:120]
    return out


def fetch_preview(url: str, transport: httpx.BaseTransport | None = None, resolver: Resolver | None = None) -> dict:
    """`{title?, image_url?, price_cents?, currency?, site_name}` for the page at `url`; `{site_name}` on any failure."""
    fallback = {"site_name": site_name(url)}
    try:
        final_url, html = fetch(url, transport, resolver)
    except PreviewError:
        return fallback
    return {**fallback, **parse_page(html, final_url)}


@router.post("/items/preview")
def preview(body: PreviewIn, request: Request, user: User = Depends(current_user)) -> dict:
    # A sync endpoint, so the blocking DNS lookup and fetch run in the threadpool.
    if not request.app.state.preview_limiter.allow(user.id):
        raise HTTPException(429, detail={"error": "rate_limited", "message": "Too many previews; wait a minute."})
    return fetch_preview(body.url, request.app.state.preview_transport, request.app.state.preview_resolver)
