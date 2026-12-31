# -*- coding: utf-8 -*-
"""추가 10개 시·도 교육청 채용공고 수집기 (2026-12-26 통합).

인천(ICE) · 부산(PEN) · 대구(DGE) · 충남(CNE) · 경북(GBE)
전남(JNE, g-riseon 경유) · 전북(JBE) · 강원(GWE) · 광주(GEN) · 울산(USE)

기존 portals.py 와 같은 Ctx / PortalResult 규격을 따른다:
목록 → 기존 URL 제외 → 상세(병렬) → 첨부 본문 → _row(...) 반환.
한 포털이 막혀도 FetchError 가 그 포털만 실패로 남기고 나머지는 계속 진행한다.
"""
from __future__ import annotations

import base64
import datetime as dt
import html
import json
import re
import threading
import time
import urllib.parse

from . import textutil as T
from .attach import download_and_extract
from .config import (DEADLINE_MAX_DAYS, LIST_LOOKBACK_DAYS, MAX_ATTACHMENTS_PER_POSTING,
                     MAX_ATT_TEXT)
from .geocode import seed_entry
from .net import FetchError
from .portals import Ctx, PortalResult, _fallback_deadline, _org_area, _parallel, _row

# ============================================================
# 공통 도우미
# ============================================================
# 17개 시·도 공식 시·군·구 목록(tax/index.html SUB_REGIONS 와 동일) 중 추가 10개 지역
_SUB_REGIONS = {
    "부산": ["강서구", "금정구", "기장군", "남구", "동구", "동래구", "부산진구", "북구", "사상구",
             "사하구", "서구", "수영구", "연제구", "영도구", "중구", "해운대구"],
    "대구": ["군위군", "남구", "달서구", "달성군", "동구", "북구", "서구", "수성구", "중구"],
    "인천": ["강화군", "검단구", "계양구", "남동구", "동구", "미추홀구", "부평구", "서구", "서해구",
             "연수구", "영종구", "옹진군", "제물포구", "중구"],
    "광주": ["광산구", "남구", "동구", "북구", "서구"],
    "울산": ["남구", "동구", "북구", "울주군", "중구"],
    "강원": ["강릉시", "고성군", "동해시", "삼척시", "속초시", "양구군", "양양군", "영월군", "원주시",
             "인제군", "정선군", "철원군", "춘천시", "태백시", "평창군", "홍천군", "화천군", "횡성군"],
    "충남": ["계룡시", "공주시", "금산군", "논산시", "당진시", "보령시", "부여군", "서산시", "서천군",
             "아산시", "예산군", "천안시", "청양군", "태안군", "홍성군"],
    "전북": ["고창군", "군산시", "김제시", "남원시", "무주군", "부안군", "순창군", "완주군", "익산시",
             "임실군", "장수군", "전주시", "정읍시", "진안군"],
    "전남": ["강진군", "고흥군", "곡성군", "광양시", "구례군", "나주시", "담양군", "목포시", "무안군",
             "보성군", "순천시", "신안군", "여수시", "영광군", "영암군", "완도군", "장성군", "장흥군",
             "진도군", "함평군", "해남군", "화순군"],
    "경북": ["경산시", "경주시", "고령군", "구미시", "김천시", "문경시", "봉화군", "상주시", "성주군",
             "안동시", "영덕군", "영양군", "영주시", "영천시", "예천군", "울릉군", "울진군", "의성군",
             "청도군", "청송군", "칠곡군", "포항시"],
}
_ADMIN_TOKENS = ("특별자치시", "특별자치도", "광역시", "특별시", "도")
_AREA_PREFIXES = ("전남광주통합특별시", "광주광역시", "부산광역시", "대구광역시", "인천광역시",
                  "울산광역시", "충청남도", "경상북도", "전북특별자치도", "전라북도",
                  "강원특별자치도", "강원도", "전라남도", "광주", "부산", "대구", "인천",
                  "울산", "충남", "경북", "전북", "전남", "강원")


def _canon_area(region: str, raw: str) -> str:
    """'진구'·'부산 진구'·'달서구' 같은 표기를 공식 '<시·도> <시·군·구>' 로 맞춘다."""
    s = T.N(raw or "")
    if not s:
        return ""
    s = s.replace("전체", "").strip()
    if not s:
        return region
    changed = True
    while changed:
        changed = False
        for pref in _AREA_PREFIXES + (region,):
            if s.startswith(pref) and len(s) > len(pref):
                s = s[len(pref):].strip()
                changed = True
                break
    for tok in _ADMIN_TOKENS:
        s = s.replace(tok, " ").strip()
    s = re.sub(r"\s+", "", s)
    if not s or s == region:
        return region
    subs = _SUB_REGIONS.get(region, [])
    if s in subs:
        return f"{region} {s}"
    for sub in subs:
        if sub.replace(" ", "") == s:
            return f"{region} {sub}"
    if region + s in subs:            # '진구' → '부산진구'
        return f"{region} {region}{s}"
    for suf in ("시", "군", "구"):
        if s + suf in subs:
            return f"{region} {s}{suf}"
    for sub in subs:
        stem = sub[:-1]
        if len(stem) >= 2 and (s.startswith(stem) or (len(s) >= 2 and stem.startswith(s))):
            return f"{region} {sub}"
    return region


def _district_from_org(region: str, org: str) -> str:
    """기관명 접두 지역명으로 시·군·구 추정 (예: '군산풍문초' → 전북 군산시)."""
    o = T.N(org or "")
    if not o:
        return ""
    for sub in _SUB_REGIONS.get(region, []):
        stem = sub[:-1]
        if len(stem) >= 2 and o.startswith(stem):
            return f"{region} {sub}"
    return ""


def _district_from_text(region: str, text: str) -> str:
    """제목에 드러난 시·군·구 이름 (예: '익산 춘포초' → 전북 익산시, '나주교육지원청' → 전남 나주시)."""
    t = T.N(text or "")
    if not t:
        return ""
    for sub in _SUB_REGIONS.get(region, []):
        stem = sub[:-1]
        if len(stem) < 2:
            continue
        pat = r"(?<![가-힣])" + re.escape(stem) + r"(?=\s|[\(\)\[\],·]|교육|초|중|고|유|학교)"
        if re.search(pat, t):
            return f"{region} {sub}"
    return ""


def _area_for(ctx: Ctx, region: str, org: str, raw: str = "", text: str = "") -> str:
    """지역(area) 결정: 페이지 원문 → 기존 공고 힌트 → 시드 → 기관명 접두 → 제목 → 시·도."""
    if raw:
        c = _canon_area(region, raw)
        if c and c != region:
            return c
    hint = _org_area(ctx, region, org)
    if hint:
        c = _canon_area(region, hint)
        if c and c != region:
            return c
    sd = seed_entry(region, org)
    if sd and sd.get("area"):
        return sd["area"]
    d = _district_from_org(region, org)
    if d:
        return d
    d = _district_from_text(region, text)
    if d:
        return d
    return region


def _cut_footer(s: str) -> str:
    """상세 본문 뒤 사이트 공통 푸터(메뉴·전화번호) 잘라내기."""
    if not s:
        return s
    idx = len(s)
    for m in ("이전글", "다음글", "전체댓글수", "만족도 조사", "유관기관 바로가기", "하단메뉴",
              "하단메뉴 및 주소", "목록보기", "\n목록\n", "문서변환중", "게시물 고유번호",
              "개인정보처리방침", "개인정보 처리방침", "Copyright", "COPYRIGHT", "열람하신",
              "부서누리집", "게시기간 ~", "이 페이지에서 제공하는 정보"):
        i = s.find(m)
        if i >= 0:
            idx = min(idx, i)
    return s[:idx]


def _cutoff(ctx: Ctx) -> str:
    return (ctx.today - dt.timedelta(days=LIST_LOOKBACK_DAYS)).isoformat()


def _norm_date(s: str, with_time: bool = False) -> str:
    """'2026/12/28', '2026.12.28.', '2026. 12. 28. 16:00' → 'YYYY-MM-DD[ HH:MM]'."""
    if not s:
        return ""
    s = T.N(s)
    m = re.search(r"(\d{4})\s*[./\-]\s*(\d{1,2})\s*[./\-]\s*(\d{1,2})", s)
    if not m:
        return ""
    d = f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    if with_time:
        tail = s[m.end():m.end() + 20]
        tm = re.search(r"(\d{1,2}):(\d{2})", tail) or re.search(r"(\d{1,2})\s*시\s*(\d{1,2})?\s*분?", tail)
        if tm:
            hh, mm = int(tm.group(1)), int(tm.group(2) or 0)
            if 0 <= hh < 24 and 0 <= mm < 60:
                return f"{d} {hh:02d}:{mm:02d}"
    return d


def _active(dl: str, ctx: Ctx) -> bool:
    if not dl:
        return True
    if dl in ("상시채용", "채용시까지"):
        return True
    return dl[:10] >= ctx.today.isoformat()


def _plausible(dl: str, ctx: Ctx) -> str:
    """마감일이 오늘보다 DEADLINE_MAX_DAYS 넘게 미래면 운영기간 날짜를 잘못 집은 것으로 보고 버린다."""
    if not dl:
        return ""
    if dl in ("상시채용", "채용시까지"):
        return dl
    ref = dl[:10]
    hi = (ctx.today + dt.timedelta(days=DEADLINE_MAX_DAYS)).isoformat()
    if ref <= hi:
        return dl
    return ""


_DATE_RANGE_RE = re.compile(
    r"(20\d{2})\s*[.\-/]\s*(\d{1,2})\s*[.\-/]\s*(\d{1,2})\.?\s*(?:\([^)]{0,12}\))?\s*"
    r"[~∼～\-–—]\s*"
    r"(?:(20\d{2})\s*[.\-/]\s*)?(\d{1,2})\s*[.\-/]\s*(\d{1,2})")


_OPEN_END_WORDS = ("채용 시 마감", "채용시 마감", "채용 시까지", "채용시까지", "채용 시 까지",
                   "채용시 까지", "채용할 때까지", "채용 완료시", "채용완료시", "상시채용", "상시 모집",
                   "수시채용", "채용 시")


def _fallback_dl(dl: str, text: str) -> str:
    """마감일을 못 뽑았으면 '상시채용/채용 시 마감' 같은 상시 모집 문구라도 확인."""
    dl = _fallback_deadline(dl, text)
    if not dl and any(k in (text or "") for k in _OPEN_END_WORDS):
        return "상시채용"
    return dl


def _fix_year_typo(dl: str, ctx: Ctx) -> str:
    """오타로 마감 연도가 1년 전으로 적힌 공고 보정 (예: 2026/01/08 → 2027-01-08)."""
    if not dl or dl in ("상시채용", "채용시까지"):
        return dl
    try:
        d = dt.date.fromisoformat(dl[:10])
    except ValueError:
        return dl
    if (ctx.today - d).days <= 30:
        return dl  # 최근 지난 마감은 그대로 (이미 마감된 공고)
    try:
        nxt = d.replace(year=d.year + 1)
    except ValueError:
        return dl
    hi = ctx.today + dt.timedelta(days=DEADLINE_MAX_DAYS)
    if ctx.today <= nxt <= hi:
        return f"{nxt.isoformat()}{dl[10:]}"
    return dl


def _parse_deadline_text(t: str, ctx: Ctx) -> str:
    """상세 본문에서 '날짜 ~ 날짜' 접수/모집 기간을 찾아 종료일(마감일) 추출."""
    t = T.N(t or "")
    cands = []
    for m in _DATE_RANGE_RE.finditer(t):
        try:
            y1, m1, d1 = int(m.group(1)), int(m.group(2)), int(m.group(3))
            y2 = int(m.group(4)) if m.group(4) else y1
            m2, d2 = int(m.group(5)), int(m.group(6))
            start = dt.date(y1, m1, d1)
            end = dt.date(y2, m2, d2)
            if not m.group(4) and end < start:  # 연도 생략 + 연말~연초 (12/24~01/04)
                end = dt.date(y2 + 1, m2, d2)
        except ValueError:
            continue
        d = end.isoformat()
        after = t[m.end():m.end() + 40]
        rng = re.search(r"(\d{1,2}):(\d{2})\s*[~∼～\-–—]\s*(\d{1,2}):(\d{2})", after)
        if rng:
            hh, mm = int(rng.group(3)), int(rng.group(4))
            if hh < 24 and mm < 60:
                d = f"{d} {hh:02d}:{mm:02d}"
        else:
            tm = re.search(r"(\d{1,2}):(\d{2})", after) or re.search(r"(\d{1,2})\s*시", after)
            if tm:
                hh = int(tm.group(1))
                mm = int(tm.group(2)) if (tm.lastindex or 0) >= 2 else 0
                if hh < 24 and mm < 60:
                    d = f"{d} {hh:02d}:{mm:02d}"
        before = t[max(0, m.start() - 60):m.start()]
        after2 = t[m.end():m.end() + 30]
        score = 0
        if any(k in before for k in ("접수", "원서", "지원서")):
            score = 3
        elif "모집" in before:
            score = 2
        elif "공고" in before:
            score = 1
        elif "까지" in after2:
            score = 1
        if any(k in before for k in ("운영기간", "운영 기간", "계약기간", "계약 기간", "채용기간",
                                      "채용 기간", "강의기간", "근무기간", "사업기간", "임용기간")):
            score = -1
        d = _plausible(d, ctx)
        if d:
            cands.append((score, d))
    if not cands:
        m = re.search(r"(?:마감일?|접수\s*마감|모집\s*마감)[^0-9]{0,10}(20\d{2})\s*[.\-/]\s*(\d{1,2})"
                      r"\s*[.\-/]\s*(\d{1,2})", t)
        if m:
            d = f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
            return _plausible(d, ctx)
        return ""
    today = ctx.today.isoformat()
    for minscore in (3, 2, 1, 0):
        fut = [c for c in cands if c[0] >= minscore and c[1][:10] >= today]
        if fut:
            return fut[-1][1]
    for minscore in (3, 2, 1, 0):
        sub = [c for c in cands if c[0] >= minscore]
        if sub:
            return sub[-1][1]
    return cands[-1][1] if cands else ""


# --- 제목/유형/기관 -----------------------------------------------------------
_GOOD_TITLE = ("강사", "교사", "교원", "방과후", "돌봄", "늘봄", "특성화", "튜터", "코치", "지도자",
               "수업", "보결", "계약제", "기간제", "시간강사", "강의", "위탁", "산학겸임", "명예교사",
               "영어회화", "원어민", "스포츠")
_BAD_TITLE = ("시설관리", "조리실무사", "조리사", "배움터지킴이", "교통안전", "환경미화", "영양사",
              "취업지원관", "취업실무원", "도제전담", "도제행정", "도제지원", "기업회계", "자원봉사",
              "봉사자", "안전관리인력", "지킴이", "행정실무사", "당직", "통학차량", "급식", "조리",
              "교육복지", "사서", "교무행정", "열관리", "실무사", "운전", "미화", "수위", "기록물",
              "속기", "전문경력관", "기숙사사감")
_HARD_BAD = ("시설관리", "조리실무사", "조리사", "배움터지킴이", "교통안전", "영양사", "당직",
             "통학", "급식", "조리", "기숙사사감")
_RESULT_WORDS = ("합격자", "최종합격", "합격 공고", "합격자 발표", "합격자발표", "채용 결과",
                 "채용결과", "면접 결과", "서류심사 결과")


def _relevant_title(title: str) -> bool:
    t = title or ""
    if any(k in t for k in _RESULT_WORDS):
        return False
    if any(k in t for k in _HARD_BAD):
        return False
    if any(k in t for k in _BAD_TITLE):
        return ("강사" in t or "교사" in t or "교원" in t)
    return any(k in t for k in _GOOD_TITLE)


def _infer_type(title: str) -> str:
    t = title or ""
    if any(k in t for k in ("기간제", "계약제", "계약교원", "계약직", "기간제교원", "기간제 교원")):
        return "기간제"
    if any(k in t for k in ("시간강사", "시간 강사", "보결", "대체강사", "대체 강사")):
        return "시간강사"
    if "협력강사" in t:
        return "협력강사"
    if any(k in t for k in ("코치", "스포츠강사", "스포츠 강사", "클럽강사", "지도자")):
        return "코치·센터"
    return "방과후"


_SCHOOL_RE = re.compile(r"([가-힣A-Za-z0-9]+(?:초등학교|중학교|고등학교|유치원|특수학교|학교))")


def _org_from_title(title: str) -> str:
    """제목에서 학교명 뽑기 (없으면 '')."""
    t = title or ""
    m = _SCHOOL_RE.search(t)
    if m and not m.group(1).endswith(("방과후학교", "늘봄학교")):
        return m.group(1)
    for mm in re.finditer(r"[\(\[]\s*([가-힣A-Za-z0-9]+(?:초|중|고|유|학교))\s*[\)\]]", t):
        s = mm.group(1)
        if s in ("방학중", "방학", "겨울", "여름", "오전", "오후", "선택형", "맞춤형",
                 "재공고", "공고", "모집", "정정", "변경", "긴급", "추가"):
            continue
        if s.endswith("초"):
            return s + "등학교"
        if s.endswith("중"):
            return s + "학교"
        if s.endswith("고"):
            return s + "등학교"
        if s.endswith("유"):
            return s + "치원"
        if s.endswith("학교") and not s.endswith(("방과후학교", "늘봄학교")):
            return s
    for mm in re.finditer(r"([가-힣]{2,8}(?:초|중|고))(?=[\s\)\],·]|$)", t):
        s = mm.group(1)
        if s in ("방학중", "재공고", "공고", "모집", "정정", "변경", "긴급", "추가"):
            continue
        if s.endswith("초"):
            return s + "등학교"
        if s.endswith("중"):
            return s + "학교"
        if s.endswith("고"):
            return s + "등학교"
    m = re.search(r"([가-힣A-Za-z0-9]{2,}학교)", t)
    if m and not m.group(1).endswith(("방과후학교", "늘봄학교", "초등학교", "중학교", "고등학교")):
        return m.group(1)
    return ""


def _clean_title_base(title: str) -> str:
    t = T.N(title or "")
    t = re.sub(r"^NEW\s+", "", t)
    t = re.sub(r"\s*새\s*글\s*$", "", t)
    t = re.sub(r"\s*새글\s*$", "", t)
    return t.strip()


def _att(ctx: Ctx, links: list, referer: str, max_bytes: int | None = None) -> str:
    texts = []
    for method, url, data in links[:MAX_ATTACHMENTS_PER_POSTING]:
        _ext, txt = download_and_extract(ctx.fetcher, url, method=method, data=data,
                                         referer=referer, max_bytes=max_bytes)
        if txt:
            texts.append(txt)
        if sum(len(x) for x in texts) >= MAX_ATT_TEXT:
            break
    return "\n\n".join(texts)[:MAX_ATT_TEXT]


def _finish_details(ctx: Ctx, res: PortalResult, cands: list, fn, workers: int | None = None) -> list:
    """상세 수집 결과를 res 에 반영하고, 실패(FetchError·예외)한 후보 목록을 돌려준다."""
    results = _parallel(fn, cands, workers or ctx.workers)
    failed = []
    for c, out in zip(cands, results):
        key = c.get("sn") or c.get("sid") or c.get("num") or "?"
        if isinstance(out, FetchError):
            res.details_failed += 1
            res.err(f"{res.name} {key}: {out}")
            failed.append(c)
            continue
        if isinstance(out, Exception):
            res.details_failed += 1
            res.err(f"{res.name} {key}: {type(out).__name__}: {out}")
            failed.append(c)
            continue
        row, why = out
        res.details_ok += 1
        if row is None:
            res.skipped[why] += 1
            continue
        res.rows.append(row)
    res.kept = len(res.rows)
    return failed


def _strip_label(cell: str, label: str) -> str:
    c = T.N(cell)
    if c.startswith(label):
        c = c[len(label):].strip()
    return c


# ============================================================
# 7) 인천광역시교육청 (ICE) — www.ice.go.kr 채용공고 게시판
# ============================================================
ICE_BASE = "https://www.ice.go.kr"
ICE_LIST = ICE_BASE + "/ice/na/ntt/selectNttList.do?mi=10994&bbsId=1981"
ICE_DET = ICE_BASE + "/ice/na/ntt/selectNttInfo.do?mi=10994&bbsId=1981&nttSn={sn}"
ICE_MAX_PAGES = 30
_ICE_BAD_CAT = ("시설관리", "배움터지킴이", "조리실무사", "교육공무직", "교육복지", "사서")
_ICE_GOOD_CAT = ("기간제교사", "시간강사", "외국어전문강사", "예체능강사", "방과후강사", "돌봄",
                 "교과보충학습", "보결강사", "협력강사", "특수교육")


def _ice_relevant(cat: str, title: str) -> bool:
    cat = cat or ""
    if any(k in cat for k in _ICE_GOOD_CAT):
        return True
    if any(k in cat for k in _ICE_BAD_CAT):
        return False
    if any(k in title for k in _BAD_TITLE):
        return False
    return any(k in title for k in _GOOD_TITLE)


def _ice_type(cat: str, title: str) -> str:
    c, t = cat or "", title or ""
    if any(k in t for k in ("기간제", "계약제", "기간제교원", "기간제 교원")) or "기간제교사" in c:
        return "기간제"
    if any(k in t for k in ("시간강사", "시간 강사", "보결", "대체강사")) or "시간강사" in c or "보결" in c:
        return "시간강사"
    if "협력강사" in t or "협력강사" in c:
        return "협력강사"
    if any(k in t for k in ("코치", "스포츠강사", "스포츠 강사", "지도자")):
        return "코치·센터"
    return "방과후"


def _ice_parse_list(h: str) -> list[dict]:
    out = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", h, re.S):
        if "nttInfoBtn" not in tr:
            continue
        a = re.search(r'<a[^>]*data-id="(\d+)"[^>]*class="nttInfoBtn"[^>]*title="([^"]*)"', tr)
        if not a:
            continue
        tds = [T.N(T.clean_html(x)) for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        out.append({"sn": a.group(1), "title": T.N(html.unescape(a.group(2))), "cells": tds})
    return out


def _ice_one(ctx: Ctx, cand: dict) -> tuple[dict | None, str]:
    url = cand["url"]
    r = ctx.fetcher.get(url)
    h = r.text
    body = T.text_of(h)
    k0 = body.find("채용공고 상세보기")
    if k0 < 0:
        k0 = body.find("등록일")
    seg = body[k0:k0 + 7000] if k0 >= 0 else body[:7000]
    kend = seg.find("열람하신")
    if kend > 0:
        seg = seg[:kend]
    area = ""
    m = re.search(r"기관위치\s*([가-힣]{2,5}?(?:구|군))", seg)
    if m:
        area = _canon_area("인천", m.group(1))
    if not area or area == "인천":
        area = _area_for(ctx, "인천", cand["org"], text=cand["title"])
    m = re.search(r"연락처\s*(0\d{1,2}[-)\s]?\s?\d{3,4}[-\s]?\d{4})", seg)
    phone = m.group(1) if m else ""
    atts = list(dict.fromkeys(
        ICE_BASE + a for a in re.findall(r"/upload/ice/[^\"']+\.(?:hwpx?|pdf)", h)
    ))
    att = _att(ctx, [("GET", a, None) for a in atts[:2]], url)
    title = cand["title"]
    cat = cand["cat"]
    typ = _ice_type(cat, title)
    sp = T.fix_sports(T.classify(title + " " + cat + " " + att[:500]), typ)
    pay = T.clean_pay(T.extract_pay(att)) or T.clean_pay(T.extract_pay(seg)) or "공고문 참고"
    dl = _fallback_dl(cand["dl"], seg[:600] + " " + att[:300])
    apply_ = T.make_apply("", seg + " " + att, phone=phone)
    days = T.extract_days(att) or T.extract_days(seg) or ""
    org = cand["org"]
    if not org or not title:
        return None, "parse"
    return _row("인천", area or "인천", sp, typ, org, title, pay, dl, apply_, url, days), ""


def collect_ice(ctx: Ctx) -> PortalResult:
    t0 = time.time()
    res = PortalResult("ice")
    cutoff = _cutoff(ctx)
    today = ctx.today.isoformat()
    cands: list[dict] = []
    seen: set[str] = set()
    for page in range(1, ICE_MAX_PAGES + 1):
        r = ctx.fetcher.get(ICE_LIST, params={"currPage": page})
        res.http = r.status
        res.list_pages = page
        items = _ice_parse_list(r.text)
        if not items and page == 1:
            # 해외·클라우드 IP 에서 빈 응답(HTTP 200)이 오는 경우가 있어 진단 정보를 남기고 한 번 더 시도
            res.err(f"ice 목록 0건(1차): http={r.status} len={len(r.text)} final={r.url[:100]} "
                    f"body={T.N(r.text)[:110]!r}")
            time.sleep(1.5)
            r = ctx.fetcher.get(ICE_LIST, params={"currPage": page}, referer=ICE_BASE + "/")
            res.http = r.status
            items = _ice_parse_list(r.text)
            if not items:
                res.err(f"ice 목록 0건(2차): http={r.status} len={len(r.text)} "
                        f"body={T.N(r.text)[:110]!r}")
        if not items:
            break
        posted_page = []
        for it in items:
            sn = it["sn"]
            if sn in seen:
                continue
            seen.add(sn)
            c = it["cells"]
            if len(c) < 6:
                continue
            posted = _norm_date(c[0])
            if posted:
                posted_page.append(posted)
            status = c[1]
            dl = _norm_date(c[5])
            org = T.N(re.sub(r"\s*\((?:공립|사립)\)\s*$", "", c[2]))
            cat = c[3]
            title = it["title"]
            url = ICE_DET.format(sn=sn)
            if url in ctx.existing_urls:
                continue
            if status == "모집종료":
                res.skipped["closed"] += 1
                continue
            if dl and dl[:10] < today:
                res.skipped["expired"] += 1
                continue
            if posted and posted < cutoff and not dl:
                continue
            if not _ice_relevant(cat, title):
                res.skipped["filter"] += 1
                continue
            cands.append({"sn": sn, "url": url, "org": org, "title": title, "cat": cat,
                          "dl": dl, "posted": posted})
        if posted_page and max(posted_page) < cutoff:
            break
    res.list_items = len(seen)
    res.candidates = len(cands)
    _finish_details(ctx, res, cands, lambda c: _ice_one(ctx, c))
    res.elapsed_s = round(time.time() - t0, 1)
    res.status = "ok" if res.details_failed == 0 else "partial"
    return res


# ============================================================
# 8) 부산광역시교육청 (PEN) — www.pen.go.kr 학교인력채용
# ============================================================
PEN_BASE = "https://www.pen.go.kr"
PEN_LIST = PEN_BASE + "/main/na/ntt/selectNttList.do?mi=30367&bbsId=2364"
PEN_DET = PEN_BASE + "/main/na/ntt/selectNttInfo.do?mi=30367&bbsId=2364&nttSn={sn}"
PEN_MAX_PAGES = 60


def _pen_parse_list(h: str) -> list[dict]:
    out = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", h, re.S):
        if "nttInfoBtn" not in tr:
            continue
        a = re.search(r'<a[^>]*data-id="(\d+)"[^>]*class="nttInfoBtn"[^>]*>(.*?)</a>', tr, re.S)
        if not a:
            continue
        title = T.N(html.unescape(re.sub(r"<[^>]+>", " ", a.group(2))))
        title = re.sub(r"\s*새\s*글\s*$", "", title).strip()
        cells = [T.N(T.clean_html(x)) for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        out.append({"sn": a.group(1), "title": title, "cells": cells})
    return out


def _pen_dl_from_seg(seg: str) -> str:
    """상세의 '접수기간 2026/12/24 ~ 2026/12/30' 줄에서 마감일 추출 (목록 접수기간이 빈 공고용)."""
    m = re.search(r"접수기간\s*(\d{4}[/.\-]\d{1,2}[/.\-]\d{1,2})\s*[~∼]\s*"
                  r"(\d{4}[/.\-]\d{1,2}[/.\-]\d{1,2})(?:\s*(\d{1,2}):(\d{2}))?", seg)
    if not m:
        return ""
    dl = _norm_date(m.group(2))
    if dl and m.group(3) and m.group(4):
        hh, mm = int(m.group(3)), int(m.group(4))
        if hh < 24 and mm < 60:
            dl = f"{dl} {hh:02d}:{mm:02d}"
    return dl


def _pen_one(ctx: Ctx, cand: dict) -> tuple[dict | None, str]:
    url = cand["url"]
    r = ctx.fetcher.get(url)
    h = r.text
    body = T.text_of(h)
    k = body.find("접수기간")
    seg = _cut_footer(body[k:k + 12000]) if k >= 0 else _cut_footer(body[:12000])
    org = cand["org"] or _org_from_title(cand["title"]) or _org_from_title(seg[:500])
    atts = list(dict.fromkeys(
        PEN_BASE + a for a in re.findall(r"/upload/main/na/bbs_\d+/ntt_\d+/[^\"']+\.(?:hwpx?|pdf)", h)
    ))
    att = _att(ctx, [("GET", a, None) for a in atts[:2]], url)
    title = cand["title"]
    typ = _infer_type(title)
    sp = T.fix_sports(T.classify(title + " " + att[:500] + " " + seg[:300]), typ)
    pay = T.clean_pay(T.extract_pay(att)) or T.clean_pay(T.extract_pay(seg)) or "공고문 참고"
    dl = cand["dl"] or _pen_dl_from_seg(seg) or _parse_deadline_text(seg, ctx) or _parse_deadline_text(att, ctx)
    dl = _plausible(dl, ctx) or ""
    if not dl:
        dl = _fallback_dl("", seg[:600] + " " + att[:300])
    apply_ = T.make_apply("", seg + " " + att)
    days = T.extract_days(att) or T.extract_days(seg) or ""
    area = _area_for(ctx, "부산", org, text=cand["title"])
    if not org or not title:
        return None, "parse"
    return _row("부산", area or "부산", sp, typ, org, title, pay, dl, apply_, url, days), ""


def collect_pen(ctx: Ctx) -> PortalResult:
    t0 = time.time()
    res = PortalResult("pen")
    cutoff = _cutoff(ctx)
    today = ctx.today.isoformat()
    cands: list[dict] = []
    seen: set[str] = set()
    for page in range(1, PEN_MAX_PAGES + 1):
        r = ctx.fetcher.get(PEN_LIST, params={"currPage": page})
        res.http = r.status
        res.list_pages = page
        items = _pen_parse_list(r.text)
        if not items:
            break
        posted_page = []
        for it in items:
            sn = it["sn"]
            if sn in seen:
                continue
            seen.add(sn)
            cells = it["cells"]
            period = next((x for x in cells if "~" in x and "/" in x), "")
            dl = _norm_date(period.split("~")[-1]) if period else ""
            posted = ""
            for x in cells:
                mm = re.search(r"\d{4}\.\d{2}\.\d{2}", x)
                if mm:
                    posted = _norm_date(mm.group(0))
                    break
            if posted:
                posted_page.append(posted)
            url = PEN_DET.format(sn=sn)
            if url in ctx.existing_urls:
                continue
            if dl and dl[:10] < today:
                res.skipped["expired"] += 1
                continue
            if posted and posted < cutoff and not dl:
                continue
            title = it["title"]
            if not _relevant_title(title):
                res.skipped["filter"] += 1
                continue
            cands.append({"sn": sn, "url": url, "title": title, "org": _org_from_title(title),
                          "dl": dl, "posted": posted})
        if posted_page and max(posted_page) < cutoff:
            break
    res.list_items = len(seen)
    res.candidates = len(cands)
    _finish_details(ctx, res, cands, lambda c: _pen_one(ctx, c))
    res.elapsed_s = round(time.time() - t0, 1)
    res.status = "ok" if res.details_failed == 0 else "partial"
    return res


# ============================================================
# 9) 대구광역시교육청 (DGE) — 늘봄 개인외부강사 공모 + 기간제교사·강사
# ============================================================
DGE_BASE = "https://www.dge.go.kr"
DGE_EXT_LIST = DGE_BASE + "/afterschool/ad/as/pssrp/extPssrpList.do?mi=1840"
DGE_EXT_DET = DGE_BASE + "/afterschool/ad/as/pssrp/pssrpInfoPage.do?mi=1840&pssrpSn={sn}"
DGE_GIG_LIST = DGE_BASE + "/main/na/ntt/selectNttList.do?mi=5186&bbsId=1047"
DGE_GIG_DET = DGE_BASE + "/main/na/ntt/selectNttInfo.do?mi=5186&bbsId=1047&nttSn={sn}"
DGE_EXT_DATA = {"currPage": "1", "srchStatus": "", "xssChk": "N", "pssrpSe": "1",
                "cmmnCode": "asLctreCntntsCd", "maxSn": "10", "pageIndex": "10",
                "adminYn": "N", "mi": "1840"}
DGE_MAX_PAGES = 15
_dge_local = threading.local()


def _dge_follow_js(ctx: Ctx, h: str) -> bool:
    """SSO 리다이렉트(57바이트 JS 껍데기)면 location.href 를 따라가 세션 쿠키를 받는다."""
    if len(h) < 800 and "location.href" in h:
        m = re.search(r'location\.href\s*=\s*["\']([^"\']+)["\']', h)
        if m and m.group(1).startswith("/"):
            ctx.fetcher.get(DGE_BASE + m.group(1))
            return True
    return False


def _dge_boot(ctx: Ctx) -> None:
    """스레드별 1회 SSO 쿠키 확보 (대구 게시판은 세션 없이 목록이 57바이트 껍데기로 온다)."""
    if getattr(_dge_local, "booted", False):
        return
    r = ctx.fetcher.get(DGE_EXT_LIST)
    if _dge_follow_js(ctx, r.text):
        pass
    _dge_local.booted = True


def _dge_req(ctx: Ctx, method: str, url: str, *, data=None, referer: str | None = None):
    _dge_boot(ctx)
    r = ctx.fetcher.request(method, url, data=data, referer=referer)
    if len(r.text) < 800 and "location.href" in r.text and _dge_follow_js(ctx, r.text):
        r = ctx.fetcher.request(method, url, data=data, referer=referer)
    return r


def _dge_ext_parse(h: str) -> list[dict]:
    out = []
    for tr in re.findall(r"<tr[^>]*>(?:(?!</tr>).)*?pssrpView.*?</tr>", h, re.S):
        m = re.search(r"pssrpView\('(\d+)'\)", tr)
        if not m:
            continue
        tds = [T.N(T.clean_html(x)) for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if len(tds) < 8:
            continue
        out.append({"sn": m.group(1), "tds": tds})
    return out


def _dge_gig_parse(h: str) -> list[dict]:
    out = []
    for tr in re.findall(r"<tr[^>]*>(?:(?!</tr>).)*?nttInfoBtn.*?</tr>", h, re.S):
        a = re.search(r'<a[^>]*data-id="(\d+)"[^>]*class="nttInfoBtn"[^>]*>(.*?)</a>', tr, re.S)
        if not a:
            continue
        title = T.N(html.unescape(re.sub(r"<[^>]+>", " ", a.group(2))))
        title = re.sub(r"\s*새\s*글\s*$", "", title).strip()
        tds = [T.N(T.clean_html(x)) for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        out.append({"sn": a.group(1), "title": title, "tds": tds})
    return out


def _dge_ext_one(ctx: Ctx, cand: dict) -> tuple[dict | None, str]:
    url = cand["url"]
    d = _dge_req(ctx, "POST", DGE_BASE + "/afterschool/ad/as/pssrp/pssrpInfoPage.do?mi=1840",
                 data={"pssrpSn": cand["sn"]})
    h = d.text
    body = T.text_of(h)
    k = body.find("공모제목")
    seg = _cut_footer(body[max(0, k - 200):k + 12000]) if k >= 0 else _cut_footer(body[:12000])
    atts = list(dict.fromkeys(
        DGE_BASE + html.unescape(a) for a in
        re.findall(r'href="(/[^"]*(?:fileDownload|FileDownload|fileDown)[^"]*)"', h)
    ))
    att = _att(ctx, [("GET", a, None) for a in atts[:2]], url)
    title = cand["title"]
    typ = _infer_type(title)
    sp = T.fix_sports(T.classify(title + " " + cand.get("cat", "") + " " + att[:500]), typ)
    pay = T.clean_pay(T.extract_pay(att)) or T.clean_pay(T.extract_pay(seg)) or "공고문 참고"
    dl = _fallback_dl(cand["dl"], seg[:600] + " " + att[:300])
    apply_ = T.make_apply("", seg + " " + att)
    days = T.extract_days(att) or T.extract_days(seg) or ""
    area = _canon_area("대구", cand.get("raw_area", "")) or _area_for(ctx, "대구", cand["org"], text=cand["title"])
    if not cand["org"] or not title:
        return None, "parse"
    return _row("대구", area or "대구", sp, typ, cand["org"], title, pay, dl, apply_, url, days), ""


def _dge_gig_one(ctx: Ctx, cand: dict) -> tuple[dict | None, str]:
    url = cand["url"]
    d = _dge_req(ctx, "GET", url)
    h = d.text
    body = T.text_of(h)
    idx = body.find(cand["title"][:20]) if cand["title"] else -1
    if idx < 0:
        idx = body.find("담당자")
    seg = _cut_footer(body[idx:idx + 12000]) if idx >= 0 else _cut_footer(body[:12000])
    atts = list(dict.fromkeys(
        DGE_BASE + html.unescape(a) for a in
        re.findall(r'href="(/[^"]*(?:fileDownload|FileDownload|fileDown)[^"]*)"', h)
    ))
    att = _att(ctx, [("GET", a, None) for a in atts[:2]], url)
    title = cand["title"]
    typ = _infer_type(title)
    sp = T.fix_sports(T.classify(title + " " + att[:500] + " " + seg[:400]), typ)
    pay = T.clean_pay(T.extract_pay(att)) or T.clean_pay(T.extract_pay(seg)) or "공고문 참고"
    dl = _fallback_dl(cand["dl"], seg[:600] + " " + att[:300])
    if not cand["dl"]:
        dl = _parse_deadline_text(seg, ctx) or dl
    m = re.search(r"연락처\s*(0\d{1,2}[-)\s]?\s?\d{3,4}[-\s]?\d{4})", seg)
    phone = m.group(1) if m else ""
    apply_ = T.make_apply("", seg + " " + att, phone=phone)
    days = T.extract_days(att) or T.extract_days(seg) or ""
    org = cand["org"] or _org_from_title(title)
    area = _area_for(ctx, "대구", org, text=title)
    if not org or not title:
        return None, "parse"
    return _row("대구", area or "대구", sp, typ, org, title, pay, dl, apply_, url, days), ""


def collect_dge(ctx: Ctx) -> PortalResult:
    t0 = time.time()
    res = PortalResult("dge")
    cutoff = _cutoff(ctx)
    today = ctx.today.isoformat()
    _dge_boot(ctx)  # 메인 스레드 세션 확보 (목록 조회용)

    # --- 9-1) 늘봄 개인외부강사 공모 (POST 목록) ---
    ext_cands: list[dict] = []
    seen: set[str] = set()
    for page in range(1, DGE_MAX_PAGES + 1):
        data = dict(DGE_EXT_DATA)
        data["currPage"] = str(page)
        r = _dge_req(ctx, "POST", DGE_EXT_LIST, data=data)
        res.http = r.status
        res.list_pages += 1
        items = _dge_ext_parse(r.text)
        if not items:
            break
        active_in_page = 0
        for it in items:
            sn = it["sn"]
            if sn in seen:
                continue
            seen.add(sn)
            tds = it["tds"]
            period = _strip_label(tds[5], "접수기간") if len(tds) > 5 else ""
            dl = _norm_date(period.split("~")[-1]) if period else ""
            status = _strip_label(tds[6], "상태") if len(tds) > 6 else ""
            raw_area = _strip_label(tds[3], "지역") if len(tds) > 3 else ""
            org = _strip_label(tds[4], "학교/지원청") if len(tds) > 4 else ""
            title = _strip_label(tds[2], "공모제목") if len(tds) > 2 else ""
            cat = _strip_label(tds[1], "강좌내용") if len(tds) > 1 else ""
            if status == "모집종료":
                res.skipped["closed"] += 1
                continue
            if dl and dl[:10] < today:
                res.skipped["expired"] += 1
                continue
            active_in_page += 1
            url = DGE_EXT_DET.format(sn=sn)
            if url in ctx.existing_urls:
                continue
            if not _relevant_title(title):
                res.skipped["filter"] += 1
                continue
            ext_cands.append({"sn": sn, "url": url, "title": title, "org": org,
                              "raw_area": raw_area, "cat": cat, "dl": dl})
        if active_in_page == 0:
            break

    # --- 9-2) 기간제교사·강사(학교) 게시판 (GET) ---
    gig_cands: list[dict] = []
    seen_g: set[str] = set()
    for page in range(1, DGE_MAX_PAGES + 1):
        r = _dge_req(ctx, "GET", DGE_GIG_LIST + f"&currPage={page}")
        res.http = r.status
        res.list_pages += 1
        items = _dge_gig_parse(r.text)
        if not items:
            break
        posted_page = []
        for it in items:
            sn = it["sn"]
            if sn in seen_g:
                continue
            seen_g.add(sn)
            tds = it["tds"]
            text = " ".join(tds)
            org = ""
            posted = ""
            dl = ""
            for x in tds:
                if x.startswith("작성자"):
                    org = x.replace("작성자", "", 1).strip()
                elif x.startswith("등록일"):
                    posted = _norm_date(x)
                elif x.startswith("마감일"):
                    dl = _norm_date(x)
            if not posted:
                mm = re.search(r"\d{4}\.\d{2}\.\d{2}", text)
                posted = _norm_date(mm.group(0)) if mm else ""
            if posted:
                posted_page.append(posted)
            url = DGE_GIG_DET.format(sn=sn)
            if url in ctx.existing_urls:
                continue
            if posted and posted < cutoff:
                continue
            if dl and dl[:10] < today:
                res.skipped["expired"] += 1
                continue
            if not _relevant_title(it["title"]):
                res.skipped["filter"] += 1
                continue
            gig_cands.append({"sn": sn, "url": url, "title": it["title"], "org": org, "dl": dl})
        if posted_page and max(posted_page) < cutoff:
            break

    res.list_items = len(seen) + len(seen_g)
    res.candidates = len(ext_cands) + len(gig_cands)
    _finish_details(ctx, res, ext_cands, lambda c: _dge_ext_one(ctx, c))
    _finish_details(ctx, res, gig_cands, lambda c: _dge_gig_one(ctx, c))
    res.elapsed_s = round(time.time() - t0, 1)
    res.status = "ok" if res.details_failed == 0 else "partial"
    return res


# ============================================================
# 10) 충청남도교육청 (CNE) — boardCnts 5종 + 계약제교원 지원 시스템
# ============================================================
CNE_BASE = "https://www.cne.go.kr"
CNE_BOARDS = [("643", "초등방과후"), ("645", "중등방과후"), ("642", "초등특기적성"),
              ("646", "중등특기적성"), ("648", "기타채용")]
CNE_LIST = CNE_BASE + "/boardCnts/list.do?boardID={bid}&m=020201&s=cne&page={p}"
CNE_VIEW = (CNE_BASE + "/boardCnts/view.do?boardID={bid}&boardSeq={seq}&lev={lev}&searchType=null"
            "&statusYN={yn}&page=1&s=cne&m=020201&opType=N")
CNE_APPLY_LIST = CNE_BASE + "/apply/list.do?s=cne&m=032101"
CNE_APPLY_VIEW = CNE_BASE + "/apply/select.do?s=cne&m=032101"
CNE_MAX_PAGES = 25


def _cne_parse_board(h: str) -> list[dict]:
    out = []
    for tr in re.findall(r"<tr[^>]*align=['\"]center['\"]?[^>]*>(.*?)</tr\s*>", h, re.S):
        m = re.search(r"goView\('([^']+)','(\d+)'\s*,\s*'([^']*)'\s*,\s*'([^']*)'\s*,\s*'([^']*)'", tr)
        if not m:
            continue
        tds = [T.N(T.clean_html(x)) for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if len(tds) < 6:
            continue
        out.append({"bid": m.group(1), "seq": m.group(2), "lev": m.group(3) or "0",
                    "statusYN": m.group(5) or "C", "subject": tds[1], "region": tds[2],
                    "school": tds[3], "posted": _norm_date(tds[4]), "deadline": _norm_date(tds[5])})
    return out


def _cne_parse_apply(h: str) -> list[dict]:
    out = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr\s*>", h, re.S):
        if "listAction" not in tr:
            continue
        m = re.search(r"listAction\('(\d+)'\)", tr)
        tds = [T.N(T.clean_html(x)) for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if not m or len(tds) < 10:
            continue
        out.append({"sn": m.group(1), "cells": tds})
    return out


def _cne_board_one(ctx: Ctx, cand: dict) -> tuple[dict | None, str]:
    url = cand["url"]
    r = ctx.fetcher.get(url)
    h = r.text
    body = T.text_of(h)
    k = body.find("채용공고")
    seg = _cut_footer(body[k:k + 12000]) if k >= 0 else _cut_footer(body[:12000])
    title = cand["title"]
    m = re.search(r"(20\d{2}[^。<]{0,50}(?:공고|모집))", seg)
    if m:
        title = T.N(m.group(1))[:120]
    # 본문 첫 문장 앞에 붙는 마감일(2026/12/29) 제거
    title = re.sub(r"^\d{4}[/.]\d{1,2}[/.]\d{1,2}\s*", "", title).strip()
    atts = list(dict.fromkeys(
        CNE_BASE + html.unescape(a) for a in
        re.findall(r"href=['\"](/[^'\"]*fileDown\.do\?[^'\"]+)['\"]", h)
    ))
    att = _att(ctx, [("GET", a, None) for a in atts[:2]], url)
    typ = _infer_type(title)
    sp = T.fix_sports(T.classify(title + " " + cand["subject"] + " " + att[:500]), typ)
    pay = T.clean_pay(T.extract_pay(att)) or T.clean_pay(T.extract_pay(seg)) or "공고문 참고"
    dl = _fallback_dl(cand["dl"], seg[:600] + " " + att[:300])
    if not dl:
        dl = _parse_deadline_text(seg, ctx)
    apply_ = T.make_apply("", seg + " " + att)
    days = T.extract_days(att) or T.extract_days(seg) or ""
    area = _canon_area("충남", cand["raw_area"]) or _area_for(ctx, "충남", cand["org"], text=title)
    if not cand["org"] or not title:
        return None, "parse"
    return _row("충남", area or "충남", sp, typ, cand["org"], title, pay, dl, apply_, url, days), ""


def _cne_apply_one(ctx: Ctx, cand: dict) -> tuple[dict | None, str]:
    url = cand["url"]
    d = ctx.fetcher.post(CNE_APPLY_VIEW, data={"empmn_realm_no": cand["sn"]}, referer=CNE_APPLY_LIST)
    h = d.text
    body = T.text_of(h)
    k = body.find("채용분야 정보")
    seg = body[k:k + 8000] if k >= 0 else body[:8000]
    ci = seg.find("목록 (")
    if ci < 0:
        ci = seg.find("\n목록")
    if ci >= 0:
        seg = seg[:ci]
    seg = _cut_footer(seg)
    title = cand["title"]
    if not title:
        m = re.search(r"첨부파일\s*(.+?\.(?:hwp|hwpx|pdf|docx?))", seg)
        attname = m.group(1).strip() if m else ""
        base_title = re.sub(r"\.(?:hwp|hwpx|pdf|docx?)$", "", attname).strip().replace("+", " ")
        if not base_title:
            base_title = f"{cand['org']} {cand['subject']} 기간제교원 채용 공고"
        title = T.N(base_title)[:120]
    fm = re.search(r"fileDown\('([0-9a-f]+)'\)", h)
    att = ""
    if fm:
        att = _att(ctx, [("GET", CNE_BASE + "/apply/fileDown.do?s=cne&m=032101&fileId=" + fm.group(1),
                          None)], CNE_APPLY_VIEW)
    typ = "기간제" if "기간제" in title else _infer_type(title)
    sp = T.fix_sports(T.classify(title + " " + cand["subject"] + " " + att[:500]), typ)
    pay = T.clean_pay(T.extract_pay(att)) or T.clean_pay(T.extract_pay(seg)) or "공고문 참고"
    dl = _fallback_dl(cand["dl"], seg[:600] + " " + att[:300])
    apply_ = T.make_apply("", seg + " " + att)
    days = T.extract_days(att) or T.extract_days(seg) or ""
    area = _canon_area("충남", cand["raw_area"]) or _area_for(ctx, "충남", cand["org"], text=title)
    if not cand["org"] or not title:
        return None, "parse"
    return _row("충남", area or "충남", sp, typ, cand["org"], title, pay, dl, apply_, url, days), ""


def collect_cne(ctx: Ctx) -> PortalResult:
    t0 = time.time()
    res = PortalResult("cne")
    cutoff = _cutoff(ctx)
    today = ctx.today.isoformat()
    cands: list[dict] = []
    seen: set[str] = set()

    for bid, bname in CNE_BOARDS:
        for page in range(1, CNE_MAX_PAGES + 1):
            r = ctx.fetcher.get(CNE_LIST.format(bid=bid, p=page))
            res.http = r.status
            res.list_pages += 1
            items = _cne_parse_board(r.text)
            if not items:
                break
            newest = max((x["posted"] for x in items if x["posted"]), default="")
            for it in items:
                key = f"{bid}:{it['seq']}"
                if key in seen:
                    continue
                seen.add(key)
                url = CNE_VIEW.format(bid=it["bid"], seq=it["seq"], lev=it["lev"], yn=it["statusYN"])
                if url in ctx.existing_urls:
                    continue
                if it["posted"] and it["posted"] < cutoff:
                    continue
                if it["deadline"] and it["deadline"][:10] < today:
                    res.skipped["expired"] += 1
                    continue
                cands.append({"sn": it["seq"], "url": url, "org": it["school"],
                              "subject": it["subject"], "title": it["school"] + " " + it["subject"],
                              "raw_area": it["region"], "dl": it["deadline"], "board": bname})
            if newest and newest < cutoff:
                break
        time.sleep(0.0)

    # 계약제교원 지원 시스템 (기간제 교원) — 개별 상세 URL 이 없어 목록 URL + 행 번호 파라미터를 url 로 둔다.
    apply_cands: list[dict] = []
    seen_a: set[str] = set()
    for page in range(1, 13):
        r = ctx.fetcher.post(CNE_APPLY_LIST, data={"nowPage": str(page), "listCo": "10"})
        res.http = r.status
        res.list_pages += 1
        items = _cne_parse_apply(r.text)
        if not items:
            break
        active_in_page = 0
        newest = ""
        for it in items:
            sn = it["sn"]
            if sn in seen_a:
                continue
            seen_a.add(sn)
            c = it["cells"]
            region_raw, level, org, subject, status, period = c[1], c[2], c[3], c[5], c[6], c[7]
            dd = re.findall(r"\d{4}-\d{2}-\d{2}(?: \d{2}:\d{2})?", period)
            if dd:
                newest = max(newest, dd[-1][:10])
            if status == "마감" or not dd:
                continue
            dl = dd[-1]
            if dl[:10] < today:
                res.skipped["expired"] += 1
                continue
            active_in_page += 1
            url = f"{CNE_APPLY_LIST}&empmn_realm_no={sn}"
            if url in ctx.existing_urls:
                continue
            apply_cands.append({"sn": sn, "url": url, "org": org, "subject": subject,
                                "title": "", "raw_area": region_raw, "dl": dl,
                                "board": f"계약제교원({level})"})
        if active_in_page == 0 or (newest and newest < cutoff):
            break

    res.list_items = len(seen) + len(seen_a)
    res.candidates = len(cands) + len(apply_cands)
    _finish_details(ctx, res, cands, lambda c: _cne_board_one(ctx, c))
    _finish_details(ctx, res, apply_cands, lambda c: _cne_apply_one(ctx, c))
    res.elapsed_s = round(time.time() - t0, 1)
    res.status = "ok" if res.details_failed == 0 else "partial"
    return res


# ============================================================
# 11) 경상북도교육청 (GBE) — www.gbe.kr 채용 게시판 3종
# ============================================================
GBE_BASE = "https://www.gbe.kr"
GBE_BOARDS = [("giganje", 3626, 1887), ("after", 3642, 1892), ("eng", 19990, 5355)]
GBE_LIST = GBE_BASE + "/main/na/ntt/selectNttList.do?mi={mi}&bbsId={bbs}"
GBE_DET = GBE_BASE + "/main/na/ntt/selectNttInfo.do?mi={mi}&bbsId={bbs}&nttSn={sn}"
GBE_MAX_PAGES = 25
GBE_ATT_MAX_BYTES = 3_500_000   # 3.5MB 넘는 첨부는 건너뛴다 (큰 hwp 가 많아 시간 절약)


def _gbe_parse_list(h: str) -> list[dict]:
    out = []
    for tr in re.findall(r"<tr[^>]*>(?:(?!</tr>).)*?nttInfoBtn.*?</tr>", h, re.S):
        a = re.search(r'<a[^>]*data-id="(\d+)"[^>]*class="nttInfoBtn"[^>]*>(.*?)</a>', tr, re.S)
        if not a:
            continue
        title = T.N(html.unescape(re.sub(r"<[^>]+>", " ", a.group(2))))
        tds = [T.N(T.clean_html(x)) for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        out.append({"sn": a.group(1), "title": title, "tds": tds})
    return out


def _gbe_one(ctx: Ctx, cand: dict) -> tuple[dict | None, str]:
    url = cand["url"]
    r = ctx.fetcher.get(url)
    h = r.text
    body = T.text_of(h)
    k = body.find("상세보기")
    seg = _cut_footer(body[k:k + 14000]) if k >= 0 else _cut_footer(body[:14000])
    atts = list(dict.fromkeys(
        GBE_BASE + html.unescape(a) for a in re.findall(r"/main/cf/fileDownload\.do\?[^\"']+", h)
    ))
    att = _att(ctx, [("GET", a, None) for a in atts[:2]], url, max_bytes=GBE_ATT_MAX_BYTES)
    title = cand["title"]
    dl = cand["dl"] or _parse_deadline_text(seg, ctx) or _parse_deadline_text(att, ctx)
    dl = _fix_year_typo(_plausible(dl, ctx), ctx)
    if not dl:
        dl = _fallback_dl("", seg[:600] + " " + att[:300])
    typ = _infer_type(title)
    sp = T.fix_sports(T.classify(title + " " + att[:500] + " " + seg[:400]), typ)
    pay = T.clean_pay(T.extract_pay(att)) or T.clean_pay(T.extract_pay(seg)) or "공고문 참고"
    apply_ = T.make_apply("", seg + " " + att)
    days = T.extract_days(att) or T.extract_days(seg) or ""
    org = _org_from_title(title) or cand["org"] or _org_from_title(seg[:500])
    area = _canon_area("경북", cand["raw_area"]) or _area_for(ctx, "경북", org, text=title)
    if not org or not title:
        return None, "parse"
    return _row("경북", area or "경북", sp, typ, org, title, pay, dl, apply_, url, days), ""


def collect_gbe(ctx: Ctx) -> PortalResult:
    t0 = time.time()
    res = PortalResult("gbe")
    cutoff = _cutoff(ctx)
    today = ctx.today.isoformat()
    cands: list[dict] = []
    seen: set[str] = set()
    for name, mi, bbs in GBE_BOARDS:
        for page in range(1, GBE_MAX_PAGES + 1):
            r = ctx.fetcher.get(GBE_LIST.format(mi=mi, bbs=bbs), params={"currPage": page})
            res.http = r.status
            res.list_pages += 1
            items = _gbe_parse_list(r.text)
            if not items:
                break
            posted_page = []
            for it in items:
                sn = it["sn"]
                if sn in seen:
                    continue
                seen.add(sn)
                tds = it["tds"]
                if len(tds) < 6:
                    continue
                if name == "eng":
                    # 영어회화전문강사 게시판은 열 구성이 다르다: [2]지역 [3]작성자 [4]등록일 [5]조회수
                    raw_area = tds[2] if len(tds) > 2 else ""
                    org = tds[3] if len(tds) > 3 else ""
                    posted = _norm_date(tds[4]) if len(tds) > 4 else ""
                    dl = ""
                else:
                    raw_area = tds[2] if len(tds) > 2 else ""
                    org = tds[4] if len(tds) > 4 else ""
                    posted = _norm_date(tds[5]) if len(tds) > 5 else ""
                    dl = _norm_date(tds[6]) if len(tds) > 6 else ""
                org = _org_from_title(it["title"]) or org  # 작성자 칸이 교사 이름인 경우가 있어 제목의 학교명 우선
                if posted:
                    posted_page.append(posted)
                url = GBE_DET.format(mi=mi, bbs=bbs, sn=sn)
                if url in ctx.existing_urls:
                    continue
                if posted and posted < cutoff:
                    continue
                if dl:
                    dl = _fix_year_typo(dl, ctx)
                    if dl[:10] < today:
                        res.skipped["expired"] += 1
                        continue
                if not _relevant_title(it["title"]):
                    res.skipped["filter"] += 1
                    continue
                cands.append({"sn": sn, "url": url, "title": it["title"], "org": org,
                              "raw_area": raw_area, "dl": dl, "board": name})
            if posted_page and max(posted_page) < cutoff:
                break
    res.list_items = len(seen)
    res.candidates = len(cands)
    failed = _finish_details(ctx, res, cands, lambda c: _gbe_one(ctx, c))
    if failed:
        # gbe.kr 는 클라우드 IP 에서 연결 타임아웃이 간헐적으로 난다 → 잠시 뒤 실패분만 한 번 더 시도
        time.sleep(2.0)
        res.details_failed -= len(failed)
        _finish_details(ctx, res, failed, lambda c: _gbe_one(ctx, c))
    res.elapsed_s = round(time.time() - t0, 1)
    res.status = "ok" if res.details_failed == 0 else "partial"
    return res


# ============================================================
# 12) 전남 (JNE) — 광주앵커 g-riseon 「기간제교사 채용정보」 경유
# ============================================================
JNE_BOARD = "https://www.g-riseon.or.kr/287/partTimeJobInfo.do"
JNE_MAX_PAGES = 50


def _jne_enc(s: str) -> str:
    return base64.b64encode(urllib.parse.quote(s, safe="").encode()).decode()


def _jne_list_url(page: int) -> str:
    return JNE_BOARD + "?q=" + _jne_enc(f"act=list&PageNum={page}")


def _jne_view_url(seq: str) -> str:
    return JNE_BOARD + "?q=" + _jne_enc(f"act=view&seq={seq}")


def _jne_parse_list(h: str) -> list[dict]:
    out = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", h, re.S):
        m = re.search(r'href="(/287/partTimeJobInfo\.do\?q=[^"]+)"', tr)
        if not m:
            continue
        tds = [T.N(T.clean_html(x)) for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if len(tds) < 5:
            continue
        out.append({"href": html.unescape(m.group(1)), "org": tds[0],
                    "title": re.sub(r"\s*출처\s*:.*$", "", tds[1]).strip(),
                    "region_raw": tds[2], "date": tds[3], "status": tds[4]})
    return out


def _jne_decode_seq(href: str) -> str:
    m = re.search(r"q=([^&]+)", href)
    if not m:
        return ""
    try:
        s = urllib.parse.unquote(base64.b64decode(urllib.parse.unquote(m.group(1))).decode())
    except Exception:  # noqa: BLE001
        return ""
    mm = re.search(r"seq=(\d+)", s)
    return mm.group(1) if mm else ""


def _jne_one(ctx: Ctx, cand: dict) -> tuple[dict | None, str]:
    url = cand["url"]
    r = ctx.fetcher.get(url)
    body = T.text_of(r.text)
    k = body.find("기간제교사 채용정보")
    k2 = body.find("공고일자", k if k >= 0 else 0)
    seg = _cut_footer(body[max(0, k2 - 200):k2 + 8000]) if k2 >= 0 else _cut_footer(body[:8000])
    dl = ""
    m = re.search(r"마감일자\s*(\d{4}-\d{2}-\d{2}(?:\s+\d{1,2}:\d{2})?)", seg)
    if m:
        dl = m.group(1)
    if not dl:
        dl = _parse_deadline_text(seg, ctx)
    dl = _plausible(dl, ctx)
    title = cand["title"]
    typ = _infer_type(title)
    sp = T.fix_sports(T.classify(title + " " + seg[:800]), typ)
    pay = T.clean_pay(T.extract_pay(seg)) or "공고문 참고"
    apply_ = T.make_apply("", seg)
    days = T.extract_days(seg) or ""
    area = _area_for(ctx, "전남", cand["org"], cand.get("region_raw", ""), text=cand["title"])
    if not cand["org"] or not title:
        return None, "parse"
    return _row("전남", area, sp, typ, cand["org"], title, pay, dl, apply_, url, days), ""


def collect_jne(ctx: Ctx) -> PortalResult:
    t0 = time.time()
    res = PortalResult("jne")
    cutoff = _cutoff(ctx)
    today = ctx.today.isoformat()
    cands: list[dict] = []
    seen: set[str] = set()
    for page in range(1, JNE_MAX_PAGES + 1):
        r = ctx.fetcher.get(_jne_list_url(page))
        res.http = r.status
        res.list_pages = page
        items = _jne_parse_list(r.text)
        if not items:
            break
        posted_page = []
        for it in items:
            href = it["href"]
            if href in seen:
                continue
            seen.add(href)
            posted = _norm_date(it["date"])
            if not posted:
                continue
            posted_page.append(posted)
            reg_raw = it["region_raw"]
            is_gj = "광주" in reg_raw
            if is_gj:
                continue  # 광주는 GEN 포털에서 수집 (이 포털은 전남만)
            seq = _jne_decode_seq(href)
            url = _jne_view_url(seq) if seq else ("https://www.g-riseon.or.kr" + href)
            if url in ctx.existing_urls:
                continue
            if posted < cutoff:
                continue
            if not _relevant_title(it["title"]):
                res.skipped["filter"] += 1
                continue
            rr = reg_raw.replace("전체", "").strip()
            cands.append({"sn": seq or href, "url": url, "org": it["org"], "title": it["title"],
                          "region_raw": rr, "posted": posted})
        if posted_page and max(posted_page) < cutoff:
            break
    res.list_items = len(seen)
    res.candidates = len(cands)
    _finish_details(ctx, res, cands, lambda c: _jne_one(ctx, c))
    res.elapsed_s = round(time.time() - t0, 1)
    res.status = "ok" if res.details_failed == 0 else "partial"
    return res


# ============================================================
# 13) 전북특별자치도교육청 (JBE) — office.jbedu.kr 전북방과후학교지원센터
# ============================================================
JBE_BASE = "https://office.jbedu.kr"
JBE_BOARDS = [("M01060202", "초등개인위탁"), ("M01060101", "중등개인위탁"), ("M01060201", "돌봄전담사")]
JBE_LIST = JBE_BASE + "/afterschool/{code}/list.do?s_idx={p}"
JBE_DET = JBE_BASE + "/afterschool/{code}/view/{sid}.do"
JBE_MAX_PAGES = 30


def _jbe_parse_list(h: str) -> list[dict]:
    out = []
    for m in re.finditer(r'<td class="tch-tit">\s*<a href="([^"]+)"[^>]*>(.*?)</a>', h, re.S):
        href = html.unescape(m.group(1))
        title = T.N(html.unescape(re.sub(r"<[^>]+>", " ", m.group(2))))
        mm = re.search(r"/view/(\d+)\.do", href)
        if not mm:
            continue
        out.append({"sid": mm.group(1), "title": title, "href": href})
    dates = re.findall(r'<td class="tch-dte">\s*([0-9]{2}\.[0-9]{2}\.[0-9]{2})\s*</td>', h)
    for it, d in zip(out, dates):
        it["posted"] = "20" + d.replace(".", "-")
    return out


def _jbe_one(ctx: Ctx, cand: dict) -> tuple[dict | None, str]:
    url = cand["url"]
    r = ctx.fetcher.get(url)
    h = r.text
    body = T.text_of(h)
    k = body.find("첨부파일")
    seg = _cut_footer(body[k:k + 16000]) if k >= 0 else _cut_footer(body[:16000])
    atts = list(dict.fromkeys(
        JBE_BASE + html.unescape(a) for a in re.findall(r'/_cmm/fileDownload/[^"\']+', h)
    ))
    att = _att(ctx, [("GET", a, None) for a in atts[:3]], url)
    dl = _parse_deadline_text(seg, ctx) or _parse_deadline_text(att, ctx)
    dl = _plausible(dl, ctx)
    title = cand["title"]
    org = cand["org"]
    if not org:
        mm = _SCHOOL_RE.search(seg[:500])
        org = mm.group(1) if mm else _org_from_title(title)
    typ = _infer_type(title)
    sp = T.fix_sports(T.classify(title + " " + att[:500] + " " + seg[:600]), typ)
    pay = T.clean_pay(T.extract_pay(att)) or T.clean_pay(T.extract_pay(seg)) or "공고문 참고"
    apply_ = T.make_apply("", seg + " " + att)
    days = T.extract_days(att) or T.extract_days(seg) or ""
    area = _area_for(ctx, "전북", org, text=title)
    if not org or not title:
        return None, "parse"
    return _row("전북", area or "전북", sp, typ, org, title, pay, dl, apply_, url, days), ""


def collect_jbe(ctx: Ctx) -> PortalResult:
    t0 = time.time()
    res = PortalResult("jbe")
    cutoff = _cutoff(ctx)
    cands: list[dict] = []
    seen: set[str] = set()
    for code, bname in JBE_BOARDS:
        for page in range(1, JBE_MAX_PAGES + 1):
            r = ctx.fetcher.get(JBE_LIST.format(code=code, p=page))
            res.http = r.status
            res.list_pages += 1
            items = _jbe_parse_list(r.text)
            if not items:
                break
            posted_page = []
            for it in items:
                sid = it["sid"]
                if sid in seen:
                    continue
                seen.add(sid)
                posted = it.get("posted", "")
                if posted:
                    posted_page.append(posted)
                url = JBE_DET.format(code=code, sid=sid)
                if url in ctx.existing_urls:
                    continue
                if posted and posted < cutoff:
                    continue
                cands.append({"sid": sid, "url": url, "title": it["title"],
                              "org": _org_from_title(it["title"]), "board": bname})
            if posted_page and max(posted_page) < cutoff:
                break
    res.list_items = len(seen)
    res.candidates = len(cands)
    _finish_details(ctx, res, cands, lambda c: _jbe_one(ctx, c))
    res.elapsed_s = round(time.time() - t0, 1)
    res.status = "ok" if res.details_failed == 0 else "partial"
    return res


# ============================================================
# 14) 강원특별자치도교육청 (GWE) — www.gwe.go.kr 학교인력채용
# ============================================================
GWE_KEY = "bTIzMDcyMTA1ODU2MzM="
GWE_LIST = "https://www.gwe.go.kr/main/bbs/list.do?key=" + GWE_KEY + "&pageIndex={p}"
GWE_DET = "https://www.gwe.go.kr/main/bbs/view.do?key=" + GWE_KEY + "&bbsSn={sn}&pageIndex=1"
GWE_BASE = "https://www.gwe.go.kr"
GWE_MAX_PAGES = 25
_GWE_BRACKET = re.compile(
    r"^\[(?:기간제교사|방과후교사|기타|영양사|조리사|조리사 및 조리실무사|시설관리|사서|돌봄|행정|"
    r"보건|특수|사립유치원|유치원|교육공무직|체육|버스|배움터지킴이|[^\]]*교사)\]\s*")


def _gwe_parse_list(h: str) -> list[dict]:
    out = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", h, re.S):
        if "goView(" not in tr:
            continue
        m = re.search(r"goView\('(\d+)'\s*,\s*'([^']*)'\)", tr)
        if not m:
            continue
        title_m = re.search(r'<a[^>]*onclick="goView\([^)]*\)"[^>]*title="([^"]*)"', tr)
        tds = [T.N(T.clean_html(x)) for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        title = T.N(html.unescape(title_m.group(1))) if title_m else (tds[1] if len(tds) > 1 else "")
        out.append({"sn": m.group(1), "title": title, "tds": tds})
    return out


def _gwe_clean_title(t: str) -> str:
    t = _clean_title_base(t)
    t = _GWE_BRACKET.sub("", t).strip()
    return t


def _gwe_one(ctx: Ctx, cand: dict) -> tuple[dict | None, str]:
    url = cand["url"]
    r = ctx.fetcher.get(url)
    h = r.text
    body = T.text_of(h)
    k = body.find("작성자")
    seg = _cut_footer(body[k:k + 14000]) if k >= 0 else _cut_footer(body[:14000])
    atts = list(dict.fromkeys(
        GWE_BASE + html.unescape(a) for a in re.findall(r'/cmm/fileDown\.do\?[^"\']+', h)
    ))
    att = _att(ctx, [("GET", a, None) for a in atts[:2]], url)
    dl = cand["dl"] or _parse_deadline_text(seg, ctx) or _parse_deadline_text(att, ctx)
    dl = _plausible(dl, ctx)
    title = _gwe_clean_title(cand["title"])
    org = cand["org"]
    if not org:
        mm = re.search(r"기관명\s*([^\s]+)", seg)
        org = mm.group(1) if mm else _org_from_title(title)
    typ = _infer_type(title)
    sp = T.fix_sports(T.classify(title + " " + att[:500] + " " + seg[:400]), typ)
    pay = T.clean_pay(T.extract_pay(att)) or T.clean_pay(T.extract_pay(seg)) or "공고문 참고"
    apply_ = T.make_apply("", seg + " " + att, phone=cand.get("phone", ""))
    days = T.extract_days(att) or T.extract_days(seg) or ""
    area = _area_for(ctx, "강원", org, text=title)
    if not org or not title:
        return None, "parse"
    return _row("강원", area or "강원", sp, typ, org, title, pay, dl, apply_, url, days), ""


def collect_gwe(ctx: Ctx) -> PortalResult:
    t0 = time.time()
    res = PortalResult("gwe")
    cutoff = _cutoff(ctx)
    today = ctx.today.isoformat()
    cands: list[dict] = []
    seen: set[str] = set()
    for page in range(1, GWE_MAX_PAGES + 1):
        r = ctx.fetcher.get(GWE_LIST.format(p=page))
        res.http = r.status
        res.list_pages += 1
        items = _gwe_parse_list(r.text)
        if not items:
            break
        posted_page = []
        for it in items:
            sn = it["sn"]
            if sn in seen:
                continue
            seen.add(sn)
            tds = it["tds"]
            posted = status = org = dl_raw = ""
            for i, x in enumerate(tds):
                if re.match(r"^\d{4}-\d{2}-\d{2}$", x):
                    posted = x
                    if i + 1 < len(tds):
                        status = tds[i + 1]
                    if i + 2 < len(tds):
                        org = tds[i + 2]
                    for y in tds[i + 3:]:
                        if re.search(r"20\d{2}", y):
                            dl_raw = y
                            break
                    break
            if posted:
                posted_page.append(posted)
            if posted and posted < cutoff:
                continue
            if status and "채용완료" in status:
                res.skipped["closed"] += 1
                continue
            dl = _norm_date(dl_raw) if dl_raw else ""
            if dl and dl[:10] < today:
                res.skipped["expired"] += 1
                continue
            url = GWE_DET.format(sn=sn)
            if url in ctx.existing_urls:
                continue
            if not _relevant_title(_gwe_clean_title(it["title"])):
                res.skipped["filter"] += 1
                continue
            cands.append({"sn": sn, "url": url, "title": it["title"], "org": org, "dl": dl})
        if posted_page and max(posted_page) < cutoff:
            break
    res.list_items = len(seen)
    res.candidates = len(cands)
    _finish_details(ctx, res, cands, lambda c: _gwe_one(ctx, c))
    res.elapsed_s = round(time.time() - t0, 1)
    res.status = "ok" if res.details_failed == 0 else "partial"
    return res


# ============================================================
# 15) 광주광역시교육청 (GEN) — after.gen.go.kr 광주늘봄지원센터 (옛 TLS)
# ============================================================
GEN_HOST = "after.gen.go.kr"
GEN_BASE = "https://" + GEN_HOST
GEN_CATES = ["003001001001", "003001002001", "003001002002"]
GEN_LIST = GEN_BASE + "/index.php?cate={cate}&currentPage={p}"
GEN_MAX_PAGES = 12


def _gen_parse_list(h: str) -> list[dict]:
    out = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", h, re.S):
        if "type=view" not in tr:
            continue
        m = re.search(r'href="([^"]*type=view[^"]*num=(\d+)[^"]*)"[^>]*>(.*?)</a>', tr, re.S)
        if not m:
            continue
        tds = [T.N(T.clean_html(x)) for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        title = T.N(html.unescape(re.sub(r"<[^>]+>", " ", m.group(3)))).rstrip(".").strip()
        out.append({"num": m.group(2), "title": title, "href": html.unescape(m.group(1)),
                    "tds": tds})
    return out


def _gen_one(ctx: Ctx, cand: dict) -> tuple[dict | None, str]:
    url = cand["url"]
    r = ctx.fetcher.get(url, referer=GEN_BASE + "/")
    h = r.text
    body = T.text_of(h)
    k = body.find("등록일 :")
    seg = _cut_footer(body[k:k + 14000]) if k >= 0 else _cut_footer(body[:14000])
    title = cand["title"]
    # 목록 제목은 잘려 있을 수 있어 상세의 제목 줄(등록일 줄 위 두 번째 줄)을 우선한다.
    if k >= 0:
        lines = [x.strip() for x in body.split("\n") if x.strip()]
        for i, ln in enumerate(lines):
            if ln.startswith("등록일 :") and i >= 2:
                t2 = lines[i - 2]
                if len(t2) > len(title) and "목록" not in t2 and t2 not in ("기본", "모집공고"):
                    title = t2
                break
    atts = list(dict.fromkeys(
        GEN_BASE + html.unescape(a) for a in re.findall(r'/addon/system/download\.php\?[^"\']+', h)
    ))
    att = _att(ctx, [("GET", a, None) for a in atts[:3]], url)
    dl = _parse_deadline_text(seg, ctx) or _parse_deadline_text(att, ctx)
    dl = _plausible(dl, ctx)
    org = cand["org"]
    typ = _infer_type(title)
    sp = T.fix_sports(T.classify(title + " " + att[:500] + " " + seg[:500]), typ)
    pay = T.clean_pay(T.extract_pay(att)) or T.clean_pay(T.extract_pay(seg)) or "공고문 참고"
    apply_ = T.make_apply("", seg + " " + att)
    days = T.extract_days(att) or T.extract_days(seg) or ""
    area = _area_for(ctx, "광주", org, text=title)
    if not org or not title:
        return None, "parse"
    return _row("광주", area or "광주", sp, typ, org, title, pay, dl, apply_, url, days), ""


def collect_gen(ctx: Ctx) -> PortalResult:
    t0 = time.time()
    res = PortalResult("gen")
    cutoff = _cutoff(ctx)
    cands: list[dict] = []
    seen: set[str] = set()
    for cate in GEN_CATES:
        for p in range(1, GEN_MAX_PAGES + 1):
            r = ctx.fetcher.get(GEN_LIST.format(cate=cate, p=p))
            res.http = r.status
            res.list_pages += 1
            items = _gen_parse_list(r.text)
            if not items:
                break
            posted_page = []
            for it in items:
                num = it["num"]
                if num in seen:
                    continue
                seen.add(num)
                posted = ""
                for x in it["tds"]:
                    mm = re.search(r"(\d{2})\.(\d{2})\.(\d{2})", x)
                    if mm and not posted:
                        posted = f"20{mm.group(1)}-{mm.group(2)}-{mm.group(3)}"
                if posted:
                    posted_page.append(posted)
                url = GEN_BASE + it["href"]
                if url in ctx.existing_urls:
                    continue
                if posted and posted < cutoff:
                    continue
                if not _relevant_title(it["title"]):
                    res.skipped["filter"] += 1
                    continue
                writer = ""
                for x in it["tds"]:
                    if x and x not in it["title"] and not re.match(r"^[\d,.]+$", x) and len(x) <= 20 \
                            and not re.search(r"\d{2}\.\d{2}\.\d{2}", x):
                        writer = x
                        break
                org = _org_from_title(it["title"]) or writer
                cands.append({"num": num, "url": url, "title": it["title"], "org": org,
                              "posted": posted})
            if posted_page and max(posted_page) < cutoff:
                break
    res.list_items = len(seen)
    res.candidates = len(cands)
    _finish_details(ctx, res, cands, lambda c: _gen_one(ctx, c))
    res.elapsed_s = round(time.time() - t0, 1)
    res.status = "ok" if res.details_failed == 0 else "partial"
    return res


# ============================================================
# 16) 울산광역시교육청 (USE) — afschool.use.go.kr 강사모집공고
# ============================================================
USE_BASE = "https://afschool.use.go.kr"
USE_LIST = USE_BASE + "/usPrivateApply"
USE_DET = USE_BASE + "/usPrivateApply/{sn}"


def _use_parse_list(h: str) -> list[dict]:
    out = []
    for m in re.finditer(r'<a href="https://afschool\.use\.go\.kr/usPrivateApply/(\d+)" class="list_row">(.*?)</a>',
                         h, re.S):
        sn, blk = m.group(1), m.group(2)
        tm = re.search(r'<h3 class="title"[^>]*>(.*?)</h3>', blk, re.S)
        title = T.N(html.unescape(re.sub(r"<[^>]+>", " ", tm.group(1)))) if tm else ""
        attr_m = re.search(r'<h3 class="title"[^>]*title="([^"]*)"', blk)
        title_attr = T.N(html.unescape(attr_m.group(1))) if attr_m else ""
        body = T.N(T.text_of(blk))  # 접수기간이 여러 줄이라 한 줄로 펼쳐서 읽는다
        sch = re.search(r"학교명\s*:\s*([^\s]+)", body)
        org = sch.group(1) if sch else ""
        reg = re.search(r"등록일\s*:\s*(\d{4}-\d{2}-\d{2})", body)
        posted = reg.group(1) if reg else ""
        period = re.search(r"접수기간\s*:\s*(.*)", body)
        ptxt = period.group(1) if period else ""
        dd = re.findall(r"(\d{4}-\d{2}-\d{2})\s*(?:(\d{1,2})\s*시\s*(\d{1,2})\s*분)?", ptxt)
        dl = ""
        if dd:
            last = dd[-1]
            dl = last[0]
            if last[1] != "" and last[2] != "":
                hh, mm2 = int(last[1]), int(last[2])
                if hh < 24 and mm2 < 60:
                    dl = f"{dl} {hh:02d}:{mm2:02d}"
        out.append({"sn": sn, "title": title, "title_attr": title_attr, "org": org,
                    "posted": posted, "deadline": dl})
    return out


def _use_one(ctx: Ctx, cand: dict) -> tuple[dict | None, str]:
    url = cand["url"]
    r = ctx.fetcher.get(url)
    h = r.text
    body = _cut_footer(T.text_of(h))
    rcrt = []
    rt = re.search(r'id="rcrtText"[^>]*value="([^"]*)"', h)
    if rt:
        try:
            rcrt = json.loads(html.unescape(rt.group(1)))
        except Exception:  # noqa: BLE001
            rcrt = []
    fields_parts, days_parts, pay_parts = [], [], []
    for row in rcrt:
        if not isinstance(row, list) or len(row) < 9:
            continue
        field, _cnt, _grades, _cls_n, days_n, hours, _tot_h, pay_type, pay_amt = row[:9]
        if str(field).strip():
            fields_parts.append(str(field).strip())
        if hours and days_n:
            hrs = T.N(str(hours)).replace("\n", " ")
            days_parts.append(f"{str(field).strip()}: {hrs} ({days_n}회)")
        if pay_type and pay_amt:
            try:
                amt = int(str(pay_amt).replace(",", "").strip())
                pay_parts.append(f"{pay_type} {amt:,}원")
            except ValueError:
                pay_parts.append(f"{pay_type} {pay_amt}")
    title = cand["title"]
    typ = _infer_type(title)
    sp = T.fix_sports(T.classify(title + " " + cand.get("title_attr", "") + " " +
                                 " ".join(fields_parts) + " " + body[:600]), typ)
    days = T.clip_days(" / ".join(days_parts)) or T.extract_days(body)
    pay = T.clean_pay(pay_parts[0] if pay_parts else "") or T.clean_pay(T.extract_pay(body)) or "공고문 참고"
    dl = _fallback_dl(cand["dl"], body[:600])
    apply_ = T.make_apply("", body)
    org = cand["org"] or _org_from_title(title)
    area = _area_for(ctx, "울산", org, text=title)
    if not org or not title:
        return None, "parse"
    return _row("울산", area or "울산", sp, typ, org, title, pay, dl, apply_, url, days), ""


def collect_use(ctx: Ctx) -> PortalResult:
    t0 = time.time()
    res = PortalResult("use")
    today = ctx.today.isoformat()
    r = ctx.fetcher.get(USE_LIST)
    res.http = r.status
    res.list_pages = 1
    items = _use_parse_list(r.text)
    cands: list[dict] = []
    for it in items:
        url = USE_DET.format(sn=it["sn"])
        if url in ctx.existing_urls:
            continue
        dl = it["deadline"]
        if dl and dl[:10] < today:
            res.skipped["expired"] += 1
            continue
        if not _relevant_title(it["title"]):
            res.skipped["filter"] += 1
            continue
        cands.append({"sn": it["sn"], "url": url, "title": it["title"], "org": it["org"],
                      "title_attr": it.get("title_attr", ""), "dl": dl})
    res.list_items = len(items)
    res.candidates = len(cands)
    _finish_details(ctx, res, cands, lambda c: _use_one(ctx, c))
    res.elapsed_s = round(time.time() - t0, 1)
    res.status = "ok" if res.details_failed == 0 else "partial"
    return res


COLLECTORS = {
    "ice": collect_ice,
    "pen": collect_pen,
    "dge": collect_dge,
    "cne": collect_cne,
    "gbe": collect_gbe,
    "jne": collect_jne,
    "jbe": collect_jbe,
    "gwe": collect_gwe,
    "gen": collect_gen,
    "use": collect_use,
}


def probe_dge(fetcher):
    """--probe 용: 대구 늘봄 개인외부강사 목록 POST 요청 (SSO 리다이렉트 추적)."""
    r = fetcher.get(DGE_EXT_LIST)
    if len(r.text) < 800 and "location.href" in r.text:
        m = re.search(r'location\.href\s*=\s*["\']([^"\']+)["\']', r.text)
        if m and m.group(1).startswith("/"):
            fetcher.get(DGE_BASE + m.group(1))
    return fetcher.post(DGE_EXT_LIST, data=dict(DGE_EXT_DATA))
