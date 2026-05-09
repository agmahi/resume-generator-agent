from __future__ import annotations

from pathlib import Path

import httpx
from bs4 import BeautifulSoup

from .slug import is_url


class JDFetchError(RuntimeError):
    pass


_USER_AGENT = (
    "Mozilla/5.0 (compatible; resume-generator-agent/0.2; +https://example.invalid)"
)


def fetch_jd_text(source: str) -> str:
    """Return plain text for a JD given a URL or a local file path."""
    if is_url(source):
        return _fetch_url(source)
    return _read_file(source)


def _fetch_url(url: str) -> str:
    try:
        response = httpx.get(
            url,
            timeout=10.0,
            follow_redirects=True,
            headers={"User-Agent": _USER_AGENT},
        )
    except httpx.HTTPError as e:
        raise JDFetchError(
            f"couldn't fetch {url}; paste the JD into a file and pass that path instead. ({e})"
        ) from e
    if response.status_code >= 400:
        raise JDFetchError(
            f"fetch of {url} returned HTTP {response.status_code}; paste the JD into a file instead."
        )
    return _html_to_text(response.text)


def _html_to_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    return soup.get_text(separator="\n", strip=True)


def _read_file(path: str) -> str:
    p = Path(path).expanduser()
    if not p.exists():
        raise JDFetchError(f"file not found: {p}")
    return p.read_text(encoding="utf-8")
