# -*- coding: utf-8 -*-
"""HTTP 요청 도우미 — 타임아웃·재시도·차단(403/429) 판별."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

import requests

from .config import HTTP_RETRIES, HTTP_TIMEOUT, UA


class FetchError(Exception):
    """HTTP 요청 실패. kind: blocked | timeout | network | http | unknown."""

    def __init__(self, message: str, kind: str = "unknown", status: int | None = None):
        super().__init__(message)
        self.kind = kind
        self.status = status


@dataclass
class Response:
    url: str
    status: int
    text: str = ""
    content: bytes = b""
    elapsed: float = 0.0
    headers: dict = field(default_factory=dict)


def _kind_for_status(status: int) -> str:
    if status in (401, 403, 429, 451):
        return "blocked"
    if status in (502, 503, 504):
        return "gateway"
    return "http"


class Fetcher:
    """세션(쿠키 유지) 기반 요청기.

    한 포털이 막혀도(403·타임아웃) 예외로 표시해 호출한 쪽이 그 포털만 건너뛰게 한다.
    """

    def __init__(self, timeout: int = HTTP_TIMEOUT, retries: int = HTTP_RETRIES, delay: float = 0.0):
        self.timeout = timeout
        self.retries = retries
        self.delay = delay
        self._local = threading.local()

    @property
    def session(self) -> requests.Session:
        """스레드마다 별도의 세션(쿠키 유지)을 쓴다."""
        s = getattr(self._local, "session", None)
        if s is None:
            s = requests.Session()
            s.headers.update({
                "User-Agent": UA,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8",
                "Connection": "keep-alive",
            })
            self._local.session = s
        return s

    def request(self, method: str, url: str, *, params=None, data=None, referer: str | None = None,
                binary: bool = False, max_bytes: int | None = None) -> Response:
        headers = {}
        if referer:
            headers["Referer"] = referer
        last_err: FetchError | None = None
        t0 = time.time()
        for attempt in range(self.retries + 1):
            try:
                r = self.session.request(
                    method, url, params=params, data=data, headers=headers,
                    timeout=self.timeout, allow_redirects=True, stream=binary,
                )
                if r.status_code in (403, 429, 451):
                    raise FetchError(f"HTTP {r.status_code} (차단 의심)", _kind_for_status(r.status_code), r.status_code)
                if r.status_code >= 400:
                    raise FetchError(f"HTTP {r.status_code}", _kind_for_status(r.status_code), r.status_code)
                if binary:
                    chunks, size = [], 0
                    for chunk in r.iter_content(64 * 1024):
                        chunks.append(chunk)
                        size += len(chunk)
                        if max_bytes and size > max_bytes:
                            break
                    content = b"".join(chunks)
                    return Response(r.url, r.status_code, "", content, time.time() - t0, dict(r.headers))
                # 인코딩: 서버가 잘못 알려줘도 한글이 깨지지 않게
                if not r.encoding or r.encoding.lower() in ("iso-8859-1", "ascii"):
                    r.encoding = r.apparent_encoding or "utf-8"
                return Response(r.url, r.status_code, r.text, b"", time.time() - t0, dict(r.headers))
            except requests.exceptions.Timeout as e:
                last_err = FetchError(f"timeout: {e}", "timeout")
            except requests.exceptions.SSLError as e:
                last_err = FetchError(f"ssl: {e}", "network")
            except requests.exceptions.ConnectionError as e:
                last_err = FetchError(f"connection: {e}", "network")
            except FetchError as e:
                last_err = e
                if e.kind == "blocked":
                    break  # 차단은 재시도해도 같을 가능성이 높다
            except Exception as e:  # noqa: BLE001
                last_err = FetchError(f"{type(e).__name__}: {e}", "unknown")
            if attempt < self.retries:
                time.sleep(1.5 * (attempt + 1))
        assert last_err is not None
        raise last_err

    def get(self, url: str, **kw) -> Response:
        if self.delay:
            time.sleep(self.delay)
        return self.request("GET", url, **kw)

    def post(self, url: str, **kw) -> Response:
        if self.delay:
            time.sleep(self.delay)
        return self.request("POST", url, **kw)

    # 편의
    def get_text(self, url: str, **kw) -> tuple[int, str]:
        r = self.get(url, **kw)
        return r.status, r.text

    def post_text(self, url: str, **kw) -> tuple[int, str]:
        r = self.post(url, **kw)
        return r.status, r.text


def public_ip(timeout: int = 6) -> str:
    """러너의 공인 IP (차단 진단용). 실패하면 빈 문자열."""
    for url in ("https://api.ipify.org", "https://ifconfig.me/ip"):
        try:
            r = requests.get(url, timeout=timeout, headers={"User-Agent": "curl/8"})
            if r.ok and r.text.strip():
                return r.text.strip()[:64]
        except Exception:  # noqa: BLE001
            continue
    return ""
