"""Outbound HTTP shared by all tools, hardened against SSRF and oversized responses."""

import ipaddress
import socket
import time
from dataclasses import dataclass
from http.cookiejar import CookieJar, DefaultCookiePolicy

import httpx
from mcp.server.mcpserver.exceptions import ToolError

USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64; rv:150.0) Gecko/20100101 Firefox/150.0"
MAX_BYTES = 10 * 1024 * 1024
MAX_REDIRECTS = 5
DEADLINE_SECONDS = 30.0

# One pooled client for the whole process. Cookies are refused: requests are pinned to IP
# addresses, so a jar would share cookies between unrelated sites behind the same CDN address.
client = httpx.Client(
    http2=True,
    timeout=httpx.Timeout(15.0, connect=10.0),
    follow_redirects=False,
    cookies=CookieJar(policy=DefaultCookiePolicy(allowed_domains=[])),
    headers={
        "user-agent": USER_AGENT,
        "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/pdf,*/*;q=0.8",
        "accept-language": "en-US,en;q=0.7",
    },
)


@dataclass(frozen=True)
class Response:
    url: str
    content_type: str
    charset: str | None
    body: bytes

    def text(self) -> str:
        return self.body.decode(self.charset or "utf-8", errors="replace")


def resolve_public(host: str) -> str:
    """Resolve `host` and return an address to connect to, refusing any non-public address."""
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as e:
        raise ToolError(f"Cannot resolve host {host}: {e}") from e

    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if ip.version == 6 and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not ip.is_global or ip.is_multicast:
            raise ToolError(f"Blocked request to non-public address {ip} ({host})")
    return infos[0][4][0]


def check_url(url: str | httpx.URL) -> tuple[httpx.URL, str]:
    """Validate scheme and host of `url`; return the parsed URL and the public IP to use."""
    try:
        parsed = httpx.URL(url)
    except httpx.InvalidURL as e:
        raise ToolError(f"Invalid URL {url}: {e}") from e
    if parsed.scheme not in ("http", "https") or not parsed.host:
        raise ToolError(f"Only http(s) URLs are allowed: {url}")
    return parsed, resolve_public(parsed.host)


def _send_pinned(url: httpx.URL) -> httpx.Response:
    url, ip = check_url(url)
    request = client.build_request(
        "GET",
        url.copy_with(host=ip),
        headers={"host": url.netloc.decode("ascii")},
        extensions={"sni_hostname": url.host} if url.scheme == "https" else {},
    )
    return client.send(request, stream=True)


def fetch(url: str) -> Response:
    """GET `url`, following redirects, with every hop checked and the body size and time bounded."""
    deadline = time.monotonic() + DEADLINE_SECONDS
    current, _ = check_url(url)
    try:
        for _ in range(MAX_REDIRECTS + 1):
            response = _send_pinned(current)
            try:
                if response.is_redirect:
                    current = current.join(response.headers["location"])
                    continue
                if response.is_error:
                    raise ToolError(f"HTTP {response.status_code} fetching {current}")
                if int(response.headers.get("content-length") or 0) > MAX_BYTES:
                    raise ToolError(f"Response from {current} exceeds {MAX_BYTES} bytes")

                chunks, size = [], 0
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > MAX_BYTES:
                        raise ToolError(f"Response from {current} exceeds {MAX_BYTES} bytes")
                    if time.monotonic() > deadline:
                        raise ToolError(f"Timed out reading {current}")
                    chunks.append(chunk)
                return Response(
                    url=str(current),
                    content_type=response.headers.get("content-type", "").split(";")[0].strip().lower(),
                    charset=response.charset_encoding,
                    body=b"".join(chunks),
                )
            finally:
                response.close()
    except httpx.HTTPError as e:
        raise ToolError(f"Failed to fetch {current}: {e}") from e
    raise ToolError(f"Too many redirects fetching {url}")
