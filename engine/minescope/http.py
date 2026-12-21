"""Polite HTTP client: identifies itself, obeys robots.txt, rate-limits per host, caps size, retries."""
from __future__ import annotations

import ipaddress
import re
import logging
import socket
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import requests

log = logging.getLogger(__name__)


class FetchError(Exception):
    pass


class RobotsDisallowed(FetchError):
    pass


@dataclass
class Page:
    url: str           # final URL after redirects
    status: int
    text: str
    content_type: str
    headers: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300


def _is_public_host(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return True  # let the request fail normally (also allows proxy-only environments)
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return False
    return True


class Fetcher:
    def __init__(self, user_agent: str, timeout: float = 25, max_bytes: int = 3_000_000,
                 per_host_delay: float = 3.0, retries: int = 2, offline: bool = False):
        self.ua = user_agent
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.delay = per_host_delay
        self.retries = retries
        self.offline = offline
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": user_agent, "Accept-Language": "en"})
        self._last: dict[str, float] = {}
        self._robots: dict[str, RobotFileParser | None] = {}
        self.log: list[dict] = []   # every request made, for the daily report

    # -- robots.txt ---------------------------------------------------------------------
    def allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        base = f"{parts.scheme}://{parts.netloc}"
        if base not in self._robots:
            rp = RobotFileParser()
            try:
                self._wait(parts.netloc)
                r = self.session.get(base + "/robots.txt", timeout=self.timeout)
                if r.status_code in (401, 403):
                    rp.disallow_all = True
                elif r.status_code >= 400:
                    rp.allow_all = True
                else:
                    rp.parse(r.text.splitlines())
                self._robots[base] = rp
            except requests.RequestException:
                self._robots[base] = None   # robots.txt unreachable: treat as allowed, the page fetch decides
        rp = self._robots[base]
        return True if rp is None else rp.can_fetch(self.ua, url)

    def _wait(self, netloc: str) -> None:
        last = self._last.get(netloc)
        if last is not None:
            gap = time.monotonic() - last
            if gap < self.delay:
                time.sleep(self.delay - gap)
        self._last[netloc] = time.monotonic()

    # -- fetch --------------------------------------------------------------------------
    def get(self, url: str, *, params: dict | None = None, check_robots: bool = True,
            accept: str = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.5") -> Page:
        if self.offline:
            raise FetchError(f"offline mode: {url}")
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise FetchError(f"unsupported URL: {url}")
        if not _is_public_host(parts.hostname):
            raise FetchError(f"refusing non-public host: {parts.hostname}")
        if check_robots and not self.allowed(url):
            self.log.append({"url": url, "status": "robots-disallowed"})
            raise RobotsDisallowed(f"robots.txt does not allow automated access: {url}")
        err: Exception | None = None
        for attempt in range(self.retries + 1):
            self._wait(parts.netloc)
            try:
                with self.session.get(url, params=params, timeout=self.timeout, stream=True,
                                      headers={"Accept": accept}, allow_redirects=True) as r:
                    chunks, size = [], 0
                    for chunk in r.iter_content(65536):
                        size += len(chunk)
                        if size > self.max_bytes:
                            raise FetchError(f"response larger than {self.max_bytes} bytes: {url}")
                        chunks.append(chunk)
                    body = b"".join(chunks)
                    enc = r.encoding
                    if not enc:
                        m = re.search(rb'encoding=["\']([A-Za-z0-9_\-]+)["\']', body[:200]) or re.search(rb'charset=["\']?([A-Za-z0-9_\-]+)', body[:2000])
                        enc = m.group(1).decode() if m else "utf-8"
                    try:
                        text = body.decode(enc, errors="replace")
                    except LookupError:
                        text = body.decode("utf-8", errors="replace")
                    page = Page(url=r.url, status=r.status_code, text=text,
                                content_type=r.headers.get("Content-Type", ""), headers=dict(r.headers))
                    self.log.append({"url": url, "status": r.status_code})
                    if r.status_code in (429, 500, 502, 503, 504) and attempt < self.retries:
                        time.sleep(5 * (attempt + 1))
                        continue
                    return page
            except (requests.RequestException, FetchError) as e:
                err = e
                if isinstance(e, FetchError):
                    break
                time.sleep(3 * (attempt + 1))
        self.log.append({"url": url, "status": f"error: {type(err).__name__}"})
        reason = type(err).__name__
        txt = str(err)
        for key in ("ProxyError", "SSLError", "ConnectTimeout", "ReadTimeout", "ConnectionError", "NameResolution", "403", "404", "429", "500"):
            if key in txt:
                reason += f" ({key})"
                break
        raise FetchError(f"{reason}: {txt[-160:]}")

    def check_link(self, url: str) -> int | str:
        """Return the HTTP status of a link (HEAD, then GET when HEAD is refused)."""
        if self.offline:
            return "offline"
        parts = urlsplit(url)
        try:
            self._wait(parts.netloc)
            r = self.session.head(url, timeout=self.timeout, allow_redirects=True)
            if r.status_code in (403, 405, 501) or r.status_code >= 500:
                self._wait(parts.netloc)
                r = self.session.get(url, timeout=self.timeout, allow_redirects=True, stream=True)
                r.close()
            return r.status_code
        except requests.RequestException as e:
            return f"error: {type(e).__name__}"
