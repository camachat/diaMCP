"""Outbound HTTP shared by all tools, hardened against SSRF and oversized responses."""

import ipaddress
import socket
import time
from dataclasses import dataclass
from http.cookiejar import CookieJar, DefaultCookiePolicy
from urllib.parse import urljoin

import httpx
from curl_cffi import CurlECode, CurlOpt
from curl_cffi import requests as curl_requests
from curl_cffi.requests.exceptions import RequestException as CurlRequestError
from mcp.server.mcpserver.exceptions import ToolError

# Pages are fetched with curl_cffi impersonating a current browser: bot protection such as
# Cloudflare challenges clients whose TLS/HTTP2 fingerprint does not match their User-Agent.
IMPERSONATE = "chrome"
MAX_BYTES = 10 * 1024 * 1024
MAX_REDIRECTS = 5
DEADLINE_SECONDS = 30.0
CONNECT_TIMEOUT_MS = 10_000

# Client for fixed, trusted JSON APIs (Brave). Cookies are refused so no state leaks between calls.
client = httpx.Client(
    http2=True,
    timeout=httpx.Timeout(15.0, connect=10.0),
    follow_redirects=False,
    cookies=CookieJar(policy=DefaultCookiePolicy(allowed_domains=[])),
    headers={"user-agent": "diaMCP/2.0 (+https://github.com/camachat/diaMCP)"},
)


@dataclass(frozen=True)
class Response:
    url: str
    content_type: str
    charset: str | None
    body: bytes

    def text(self) -> str:
        return self.body.decode(self.charset or "utf-8", errors="replace")


def is_public(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return ip.is_global and not ip.is_multicast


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
        if not is_public(ip):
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


def _open_pinned(url: httpx.URL, timeout: float) -> tuple[curl_requests.Session, curl_requests.Response]:
    """Start a GET of `url` connected to the checked IP; curl keeps the original Host and TLS SNI."""
    url, ip = check_url(url)
    port = url.port or (443 if url.scheme == "https" else 80)
    address = f"[{ip}]" if ":" in ip else ip
    session = curl_requests.Session(
        impersonate=IMPERSONATE,
        discard_cookies=True,
        curl_options={
            CurlOpt.RESOLVE: [f"{url.host}:{port}:{address}"],
            CurlOpt.CONNECTTIMEOUT_MS: CONNECT_TIMEOUT_MS,
            CurlOpt.MAXFILESIZE_LARGE: MAX_BYTES,
        },
    )
    try:
        response = session.get(str(url), allow_redirects=False, stream=True, timeout=timeout)
    except BaseException:
        session.close()
        raise
    return session, response


def fetch(url: str) -> Response:
    """GET `url`, following redirects, with every hop checked and the body size and time bounded."""
    deadline = time.monotonic() + DEADLINE_SECONDS
    current, _ = check_url(url)
    try:
        for _ in range(MAX_REDIRECTS + 1):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ToolError(f"Timed out fetching {url}")
            session, response = _open_pinned(current, remaining)
            try:
                if response.is_redirect:
                    current = httpx.URL(urljoin(str(current), response.headers["location"]))
                    continue
                if response.status_code >= 400:
                    raise ToolError(f"HTTP {response.status_code} fetching {current}")
                if int(response.headers.get("content-length") or 0) > MAX_BYTES:
                    raise ToolError(f"Response from {current} exceeds {MAX_BYTES} bytes")

                chunks, size = [], 0
                for chunk in response.iter_content():
                    size += len(chunk)
                    if size > MAX_BYTES:
                        raise ToolError(f"Response from {current} exceeds {MAX_BYTES} bytes")
                    chunks.append(chunk)
                return Response(
                    url=str(current),
                    content_type=response.headers.get("content-type", "").split(";")[0].strip().lower(),
                    charset=response.charset_encoding,
                    body=b"".join(chunks),
                )
            finally:
                response.close()
                session.close()
    except CurlRequestError as e:
        if e.code == CurlECode.FILESIZE_EXCEEDED:
            raise ToolError(f"Response from {current} exceeds {MAX_BYTES} bytes") from e
        raise ToolError(f"Failed to fetch {current}: {e}") from e
    raise ToolError(f"Too many redirects fetching {url}")
