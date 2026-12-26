# -*- coding: utf-8 -*-
"""HTTP 요청 도우미 — 타임아웃·재시도·차단(403/429) 판별."""
from __future__ import annotations

import ssl
import threading
import time
from dataclasses import dataclass, field
from urllib.parse import urlparse

import requests
import urllib3
from requests.adapters import HTTPAdapter

from .config import HTTP_RETRIES, HTTP_TIMEOUT, UA

# 인증서 검증을 생략하는 호스트(afschool.use.go.kr, after.gen.go.kr)용 경고만 끈다
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


class LegacyTLSAdapter(HTTPAdapter):
    """옛 TLS 서버(DH_KEY_TOO_SMALL 등)용 어댑터 — 예: after.gen.go.kr."""

    def init_poolmanager(self, *args, **kwargs):  # noqa: D401
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        ctx.set_ciphers("DEFAULT@SECLEVEL=1")
        kwargs["ssl_context"] = ctx
        return super().init_poolmanager(*args, **kwargs)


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

    def __init__(self, timeout: int = HTTP_TIMEOUT, retries: int = HTTP_RETRIES, delay: float = 0.0,
                 legacy_tls_hosts=(), insecure_hosts=()):
        self.timeout = timeout
        self.retries = retries
        self.delay = delay
        # 호스트별 TLS 예외 설정 (기본 포털에는 영향 없음)
        self.legacy_tls_hosts = set(legacy_tls_hosts)
        self.insecure_hosts = set(insecure_hosts)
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
            for host in self.legacy_tls_hosts:
                s.mount(f"https://{host}/", LegacyTLSAdapter())
            self._local.session = s
        return s

    def request(self, method: str, url: str, *, params=None, data=None, referer: str | None = None,
                binary: bool = False, max_bytes: int | None = None) -> Response:
        headers = {}
        if referer:
            headers["Referer"] = referer
        last_err: FetchError | None = None
        t0 = time.time()
        host = urlparse(url).hostname or ""
        verify = None
        if host in self.insecure_hosts or host in self.legacy_tls_hosts:
            verify = False  # 인증서 체인 불완전/옛 TLS 서버 (해당 호스트 요청에만 적용)
        req_timeout = self.timeout
        if isinstance(self.timeout, (int, float)) and self.timeout > 12:
            req_timeout = (10, self.timeout)  # (연결, 응답) — 연결 타임아웃 실패 비용을 줄인다
        for attempt in range(self.retries + 1):
            try:
                r = self.session.request(
                    method, url, params=params, data=data, headers=headers,
                    timeout=req_timeout, allow_redirects=True, stream=binary, verify=verify,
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
