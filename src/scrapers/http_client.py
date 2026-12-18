"""SSRF-safe, rate-limited HTTP client with allowlist, IP checks, and size caps."""

from __future__ import annotations

import hashlib
import ipaddress
import socket
import time
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests

DEFAULT_USER_AGENT = "KenyaPriceIntelBot/0.1 (+https://github.com/kenya-price-intel; research)"


class SecurityFetchError(ValueError):
    """Raised when an outbound request violates SSRF, redirect, size, or content-type policy."""


@dataclass(frozen=True)
class FetchResult:
    url: str
    status_code: int
    content_type: str
    content: bytes
    sha256: str


def _is_forbidden_ip(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_url_and_resolve(url: str, allowed_hosts: frozenset[str]) -> None:
    """Validate scheme, host allowlist, and resolved IP addresses against SSRF."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise SecurityFetchError(f"Blocked unsupported scheme: {parsed.scheme!r}")
    host = (parsed.hostname or "").lower().strip(".")
    if not host:
        raise SecurityFetchError("Blocked URL without hostname")
    if host not in allowed_hosts:
        raise SecurityFetchError(f"Host {host!r} is not in allowlist")

    # Block raw IP literals in forbidden ranges immediately
    try:
        if _is_forbidden_ip(host):
            raise SecurityFetchError(f"Blocked forbidden IP literal: {host}")
    except ValueError:
        pass

    # Resolve DNS and verify every returned IP is public
    try:
        addr_infos = socket.getaddrinfo(
            host, parsed.port or (443 if parsed.scheme == "https" else 80)
        )
    except socket.gaierror as exc:
        raise SecurityFetchError(f"DNS resolution failed for {host!r}: {exc}") from exc

    if not addr_infos:
        raise SecurityFetchError(f"No DNS records for {host!r}")

    for info in addr_infos:
        resolved_ip = str(info[4][0])
        if _is_forbidden_ip(resolved_ip):
            raise SecurityFetchError(
                f"Blocked SSRF target IP {resolved_ip} resolved for host {host!r}"
            )


class SafeHttpClient:
    """Polite, SSRF-hardened HTTP client for data scrapers."""

    def __init__(
        self,
        allowed_hosts: frozenset[str],
        *,
        user_agent: str = DEFAULT_USER_AGENT,
        delay_seconds: float = 2.0,
        timeout_seconds: float = 20.0,
        max_bytes: int = 15 * 1024 * 1024,
        max_retries: int = 3,
        max_redirects: int = 3,
    ) -> None:
        self.allowed_hosts = frozenset(h.lower().strip(".") for h in allowed_hosts)
        self.user_agent = user_agent
        self.delay_seconds = delay_seconds
        self.timeout_seconds = timeout_seconds
        self.max_bytes = max_bytes
        self.max_retries = max_retries
        self.max_redirects = max_redirects
        self._last_request_ts = 0.0
        self._robots_cache: dict[str, RobotFileParser | None] = {}
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": self.user_agent})

    def _polite_wait(self) -> None:
        if self.delay_seconds <= 0:
            return
        elapsed = time.monotonic() - self._last_request_ts
        if elapsed < self.delay_seconds and self._last_request_ts > 0:
            time.sleep(self.delay_seconds - elapsed)
        self._last_request_ts = time.monotonic()

    def is_allowed_by_robots(self, url: str) -> bool:
        """Check robots.txt for the target origin; fail open on 404, respect Disallow on 200."""
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in self._robots_cache:
            robots_url = f"{origin}/robots.txt"
            try:
                validate_url_and_resolve(robots_url, self.allowed_hosts)
                resp = self._session.get(
                    robots_url, timeout=self.timeout_seconds, allow_redirects=False
                )
                if resp.status_code == 200:
                    rp = RobotFileParser()
                    rp.parse(resp.text.splitlines())
                    self._robots_cache[origin] = rp
                else:
                    self._robots_cache[origin] = None
            except Exception:
                self._robots_cache[origin] = None

        rp_cached = self._robots_cache[origin]
        if rp_cached is None:
            return True
        return rp_cached.can_fetch(self.user_agent, url)

    def get(
        self,
        url: str,
        *,
        expected_content_types: tuple[str, ...] = ("text/html", "application/json", "text/csv"),
        check_robots: bool = True,
        allow_allowlisted_redirects: bool = False,
    ) -> FetchResult:
        """Fetch URL safely with SSRF checks, redirect validation, retries, and byte cap."""
        validate_url_and_resolve(url, self.allowed_hosts)
        if check_robots and not self.is_allowed_by_robots(url):
            raise SecurityFetchError(f"Blocked by robots.txt: {url}")

        current_url = url
        for attempt in range(1, self.max_retries + 1):
            try:
                return self._fetch_once(
                    current_url,
                    expected_content_types=expected_content_types,
                    allow_allowlisted_redirects=allow_allowlisted_redirects,
                )
            except SecurityFetchError:
                raise
            except requests.RequestException as exc:
                if attempt == self.max_retries:
                    raise SecurityFetchError(
                        f"Request failed after {attempt} attempts: {exc}"
                    ) from exc
                time.sleep(min(2**attempt, 10))
        raise SecurityFetchError("Unreachable retry state")

    def _fetch_once(
        self,
        url: str,
        *,
        expected_content_types: tuple[str, ...],
        allow_allowlisted_redirects: bool = False,
    ) -> FetchResult:
        current_url = url
        for _ in range(self.max_redirects + 1):
            validate_url_and_resolve(current_url, self.allowed_hosts)
            self._polite_wait()
            with self._session.get(
                current_url,
                timeout=self.timeout_seconds,
                allow_redirects=False,
                stream=True,
            ) as resp:
                if resp.status_code in {301, 302, 303, 307, 308}:
                    location = resp.headers.get("Location", "")
                    if not location:
                        raise SecurityFetchError("Redirect response missing Location header")
                    next_url = urljoin(current_url, location)
                    next_host = (urlparse(next_url).hostname or "").lower()
                    cur_host = (urlparse(current_url).hostname or "").lower()
                    if next_host != cur_host and not (
                        allow_allowlisted_redirects and next_host in self.allowed_hosts
                    ):
                        raise SecurityFetchError(
                            f"Blocked cross-host redirect from {current_url} to {next_url}"
                        )
                    current_url = next_url
                    continue

                resp.raise_for_status()
                content_type = (
                    (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                )
                if expected_content_types and content_type not in expected_content_types:
                    # Allow octet-stream / text/plain for CSVs when explicitly listed
                    raise SecurityFetchError(
                        f"Unexpected Content-Type {content_type!r} from {current_url}"
                    )

                content_length = resp.headers.get("Content-Length")
                if (
                    content_length
                    and content_length.isdigit()
                    and int(content_length) > self.max_bytes
                ):
                    raise SecurityFetchError(
                        f"Content-Length {content_length} exceeds max_bytes {self.max_bytes}"
                    )

                chunks: list[bytes] = []
                total = 0
                for chunk in resp.iter_content(chunk_size=65536):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > self.max_bytes:
                        raise SecurityFetchError(
                            f"Streamed response exceeded max_bytes ({self.max_bytes})"
                        )
                    chunks.append(chunk)

                raw = b"".join(chunks)
                digest = hashlib.sha256(raw).hexdigest()
                return FetchResult(
                    url=current_url,
                    status_code=resp.status_code,
                    content_type=content_type,
                    content=raw,
                    sha256=digest,
                )

        raise SecurityFetchError(f"Exceeded max_redirects ({self.max_redirects}) for {url}")
