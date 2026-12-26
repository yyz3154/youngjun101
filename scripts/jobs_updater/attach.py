# -*- coding: utf-8 -*-
"""첨부파일(hwp · hwpx · pdf) 다운로드 및 텍스트 추출.

급여·요일·세부 종목은 대부분 첨부 공고문에만 있어서 첨부 본문을 뽑는다.
외부 명령(curl·hwpx 도구) 없이 파이썬만으로 처리한다.
"""
from __future__ import annotations

import io
import logging
import re
import zipfile
import zlib

from .config import MAX_ATTACHMENT_BYTES, MAX_ATT_TEXT
from .net import Fetcher, FetchError

logging.getLogger("pypdf").setLevel(logging.ERROR)  # 깨진 첨부 pdf 의 'EOF marker not found' 소음 억제


def sniff_ext(data: bytes) -> str:
    """파일 앞부분으로 형식 판별: .pdf / .hwpx / .hwp / ''."""
    if not data:
        return ""
    if data[:4] == b"%PDF":
        return ".pdf"
    if data[:2] == b"PK":
        return ".hwpx" if b"hwp" in data[:3000].lower() else ""
    if data[:4] == b"\xd0\xcf\x11\xe0":
        return ".hwp"
    return ""


# ------------------------------------------------------------
# HWP (구형 바이너리 OLE) — 문서 본문(HWPTAG_PARA_TEXT) 추출
# ------------------------------------------------------------
def hwp_text(data: bytes) -> str:
    import olefile  # requirements.txt

    ole = olefile.OleFileIO(io.BytesIO(data))
    out: list[str] = []
    try:
        if ole.exists("PrvText"):
            raw = ole.openstream("PrvText").read()
            try:
                out.append(raw.decode("utf-16-le", "replace"))
            except Exception:  # noqa: BLE001
                pass
        compressed = True
        if ole.exists("FileHeader"):
            fh = ole.openstream("FileHeader").read()
            if len(fh) >= 40:
                import struct
                prop = struct.unpack("<I", fh[36:40])[0]
                compressed = bool(prop & 1)
        sections = [e for e in ole.listdir() if e[0] == "BodyText"]
        sections.sort(key=lambda e: e[1])
        bodies: list[str] = []
        for sec in sections:
            sec_data = ole.openstream(sec).read()
            if compressed:
                try:
                    sec_data = zlib.decompress(sec_data, -15)
                except Exception:  # noqa: BLE001
                    try:
                        sec_data = zlib.decompress(sec_data)
                    except Exception:  # noqa: BLE001
                        pass
            bodies.append(_hwp_section_text(sec_data))
        body_text = "\n".join(bodies)
        return "\n".join(out + [body_text]) if out else body_text
    finally:
        ole.close()


def _hwp_section_text(data: bytes) -> str:
    import struct

    pos, n = 0, len(data)
    cur: list[str] = []
    while pos + 4 <= n:
        h = struct.unpack("<I", data[pos:pos + 4])[0]
        tag = h & 0x3FF
        size = (h >> 20) & 0xFFF
        pos += 4
        if size == 0xFFF:
            if pos + 4 > n:
                break
            size = struct.unpack("<I", data[pos:pos + 4])[0]
            pos += 4
        if pos + size > n:
            break
        rec = data[pos:pos + size]
        pos += size
        if tag != 67:  # HWPTAG_PARA_TEXT
            continue
        txt = rec.decode("utf-16-le", "replace")
        buf: list[str] = []
        i = 0
        while i < len(txt):
            ch = txt[i]
            o = ord(ch)
            if o in (10, 13):
                buf.append("\n")
                i += 1
            elif o == 9:
                buf.append("\t")
                i += 1
            elif o < 32:
                if o in (1, 2, 3, 17, 18):  # 인라인/개체 제어문자 — 뒤에 12바이트가 붙는다
                    i += 7
                else:
                    i += 1
                buf.append(" ")
            else:
                buf.append(ch)
                i += 1
        cur.append("".join(buf))
    return "\n".join(cur)


# ------------------------------------------------------------
# HWPX (ZIP + XML) — Contents/*.xml 텍스트
# ------------------------------------------------------------
def hwpx_text(data: bytes) -> str:
    parts: list[str] = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = sorted(n for n in z.namelist() if n.startswith("Contents/") and n.endswith(".xml"))
        for n in names:
            xml = z.read(n).decode("utf-8", "replace")
            xml = re.sub(r"<hp:tab[^>]*/>", "\t", xml)
            xml = xml.replace("</hp:p>", "\n")
            parts.append(re.sub(r"<[^>]+>", "", xml))
    return "\n".join(parts)


# ------------------------------------------------------------
# PDF — pypdf 로 텍스트 추출
# ------------------------------------------------------------
def pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    texts = []
    for page in reader.pages[:12]:
        try:
            texts.append(page.extract_text() or "")
        except Exception:  # noqa: BLE001
            continue
    return "\n".join(texts)


def extract_bytes(data: bytes) -> tuple[str, str]:
    """(ext, text) 반환. 실패하면 ('', '')."""
    ext = sniff_ext(data)
    if not ext:
        return "", ""
    try:
        if ext == ".hwp":
            t = hwp_text(data)
        elif ext == ".hwpx":
            t = hwpx_text(data)
        else:
            t = pdf_text(data)
    except Exception:  # noqa: BLE001
        t = ""
    t = re.sub(r"[ \t]+", " ", t or "")
    t = re.sub(r"\n\s*\n+", "\n", t)
    return ext, t[:MAX_ATT_TEXT]


def download_and_extract(fetcher: Fetcher, url: str, *, method: str = "GET", data=None,
                         referer: str | None = None,
                         max_bytes: int | None = None) -> tuple[str, str]:
    """첨부 URL 하나를 받아 (ext, text) 반환. 실패·미지원 형식이면 ('', '')."""
    try:
        r = fetcher.request(method, url, data=data, referer=referer, binary=True,
                            max_bytes=max_bytes or MAX_ATTACHMENT_BYTES)
    except FetchError:
        return "", ""
    return extract_bytes(r.content)
