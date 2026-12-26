# -*- coding: utf-8 -*-
"""16개 시·도 교육청 채용공고 사이트 수집기.

기존 6곳: 서울(SEN) · 경기(GOE) · 경남(GNE) · 대전(DJE) · 충북(CBE) · 제주(JJE)
추가 10곳: 인천·부산·대구·충남·경북·전남·전북·강원·광주·울산 → portals_extra.py
각 포털은 완전히 독립적으로 동작한다: 한 포털이 차단(403)·타임아웃으로 실패해도
PortalResult 로 상태만 남기고 나머지 포털은 계속 진행한다.
"""
from __future__ import annotations

import concurrent.futures
import datetime as dt
import html
import re
import time
from collections import Counter
from dataclasses import dataclass, field

from . import textutil as T
from .attach import download_and_extract
from .config import MAX_ATTACHMENTS_PER_POSTING, MAX_ATT_TEXT
from .net import Fetcher, FetchError


@dataclass
class Ctx:
    fetcher: Fetcher
    existing_urls: set[str]
    existing_url_blob: str
    today: object  # datetime.date (KST 오늘)
    log: object = print
    workers: int = 4
    org_area: dict = field(default_factory=dict)  # (region, 기관명) -> 기존 공고의 area


def _org_area(ctx: "Ctx", region: str, org: str) -> str:
    key = (region, re.sub(r"\s+", "", org or ""))
    return ctx.org_area.get(key, "")


@dataclass
class PortalResult:
    name: str
    status: str = "ok"            # ok | partial | blocked | timeout | network | error
    http: int | None = None
    list_pages: int = 0
    list_items: int = 0
    candidates: int = 0
    details_ok: int = 0
    details_failed: int = 0
    kept: int = 0
    rows: list = field(default_factory=list)
    skipped: Counter = field(default_factory=Counter)
    errors: list = field(default_factory=list)
    elapsed_s: float = 0.0

    def err(self, msg: str) -> None:
        if len(self.errors) < 12:
            self.errors.append(msg[:300])


def _parallel(fn, items, workers=4):
    """fn(item) 을 workers 개 스레드로 실행하고 입력 순서대로 결과를 반환."""
    if not items:
        return []
    out = [None] * len(items)
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(fn, it): i for i, it in enumerate(items)}
        for fu in concurrent.futures.as_completed(futs):
            i = futs[fu]
            try:
                out[i] = fu.result()
            except FetchError as e:
                out[i] = e
            except Exception as e:  # noqa: BLE001
                out[i] = e
    return out


def _att_text(ctx: Ctx, links: list[tuple[str, str, dict | None]], referer: str) -> str:
    """links: [(method, url, data)] → 첨부 본문 텍스트 합치기."""
    texts = []
    for method, url, data in links[:MAX_ATTACHMENTS_PER_POSTING]:
        _ext, txt = download_and_extract(ctx.fetcher, url, method=method, data=data, referer=referer)
        if txt:
            texts.append(txt)
    return "\n\n".join(texts)[:MAX_ATT_TEXT]


def _fallback_deadline(dl: str, text: str) -> str:
    """마감일을 못 뽑았으면 상시채용 문구라도 확인."""
    if dl:
        return dl
    if any(k in (text or "") for k in ("상시채용", "상시 모집", "채용시까지", "수시채용")):
        return "상시채용"
    return ""


def _row(region, area, sports, typ, org, title, pay, deadline, apply, url, days) -> dict:
    return {
        "region": region, "area": area, "sports": sports, "type": typ, "org": org,
        "title": title, "pay": pay, "deadline": deadline, "apply": apply,
        "url": url, "days": days,
    }


# ============================================================
# 1) 서울특별시교육청 — work.sen.go.kr
# ============================================================
SEN_LIST = "https://work.sen.go.kr/work/search/recInfo/BD_selectSrchRecInfo.do"
SEN_DETAIL = "https://work.sen.go.kr/work/search/recInfo/BD_selectRecDetail.do?q_rcrtSn="


def sen_include(cate: str, title: str) -> bool:
    cat = (cate or "").replace("\n", " ")
    title = title or ""
    if "정규교원" in cat:
        return False
    if cat.startswith("계약제교원"):
        return True
    if any(k in title for k in ("응급위기", "원어민", "코치", "예술강사")):
        return True
    if any(k in title for k in ("방과후", "돌봄", "늘봄", "에듀케어", "기초학력", "맞춤형교실")) and \
            any(k in title for k in ("강사", "코치", "봉사", "대체", "인력", "프로그램")):
        return True
    if "특수교육" in cat and ("강사" in title or "지원인력" in title):
        return True
    return False


def _sen_one(ctx: Ctx, cand: dict) -> tuple[dict | None, str]:
    sn = cand["sn"]
    url = SEN_DETAIL + sn
    r = ctx.fetcher.get(url)
    h = r.text

    def row_after(label: str) -> str:
        m = re.search(r"<dt[^>]*>\s*" + re.escape(label) + r"\s*</dt>\s*<dd[^>]*>(.*?)</dd>", h, re.S)
        return T.clean_html(m.group(1)) if m else ""

    m1 = re.search(r"job-opening-modal-tit-area__company[^>]*>\s*(?:<span[^>]*></span>)?\s*([^<]+)<", h)
    m2 = re.search(r"job-opening-modal-tit-area__tit[^>]*>\s*([^<]+)<", h)
    org = html.unescape(m1.group(1)).strip() if m1 else ""
    title = html.unescape(m2.group(1)).strip() if m2 else ""
    subj = row_after("과목 (담당업무)")
    if not subj:
        mm = re.search(r"과목\s*(?:<br\s*/?>)?\s*\(담당업무\)\s*</dt>\s*<dd[^>]*>(.*?)</dd>", h, re.S)
        subj = T.clean_html(mm.group(1)) if mm else ""
    cate = row_after("채용직종")
    if not sen_include(cate, title):
        return None, "filter"
    ma = re.search(r'id="bassAdres2"\s+value="([^"]*)"', h)
    addr = html.unescape(ma.group(1)) if ma else ""

    links = list(dict.fromkeys(
        "https://work.sen.go.kr" + html.unescape(m.group(1))
        for m in re.finditer(r'href="(/component/file/ND_fileDownload\.do\?[^"]+)"', h)
    ))
    att = _att_text(ctx, [("GET", lk, None) for lk in links], url)

    mm = re.match(r"서울(?:특별시)?\s+(\S+구)", addr)
    area = ("서울 " + mm.group(1)) if mm else "서울"
    text = title + " " + subj + " " + att
    sp = T.fix_sports(T.classify(title + " " + subj + " " + att[:300]), "")
    if "시간강사" in cate:
        typ = "시간강사"
    elif ("계약제교원" in cate) or ("기간제교원" in cate):
        typ = "기간제"
    else:
        typ = "방과후"
    sp = T.fix_sports(sp, typ)
    pay = T.clean_pay(row_after("보수/임금")) or T.clean_pay(T.extract_pay(att or text)) or "공고문 참고"
    access = row_after("접수기간")
    m = re.search(r"(\d{4})\.(\d{2})\.(\d{2})\s+(\d{1,2}):(\d{2})\s*~\s*(\d{4})\.(\d{2})\.(\d{2})\s+(\d{1,2}):(\d{2})", access)
    dl = f"{m.group(6)}-{m.group(7)}-{m.group(8)} {int(m.group(9)):02d}:{m.group(10)}" if m else ""
    dl = _fallback_deadline(dl, access)
    apply_ = T.make_apply(row_after("접수방법"), att or text)
    hours = row_after("근무시간")
    days = T.extract_days(att) or T.extract_days(hours) or ""
    if not org or not title:
        return None, "parse"
    return _row("서울", area, sp, typ, org, title, pay, dl, apply_, url, days), ""


def collect_sen(ctx: Ctx) -> PortalResult:
    t0 = time.time()
    res = PortalResult("sen")
    cands: list[dict] = []
    seen: set[str] = set()
    for page in range(1, 16):
        r = ctx.fetcher.get(SEN_LIST, params={
            "q_currPage": page, "q_rowPerPage": 50, "q_recClosed": "N",
            "q_sortBy": "REG_DT", "q_sortOrder": "DESC",
        })
        res.http = r.status
        res.list_pages = page
        items = list(re.finditer(r'href="([^"]*BD_selectRecDetail\.do\?q_rcrtSn=(\d+)[^"]*)"[^>]*>(.*?)</a>', r.text, re.S))
        if not items:
            break
        for m in items:
            sn = m.group(2)
            if sn in seen:
                continue
            seen.add(sn)
            t = T.N(html.unescape(re.sub(r"<[^>]+>", " ", m.group(3))))
            dm = re.search(r"등록일\s*:\s*(\d{4}-\d{2}-\d{2})", t)
            cands.append({"sn": sn, "reg": dm.group(1) if dm else "", "list_text": t})
        if len(items) < 50:
            break
    res.list_items = len(cands)
    cands = [c for c in cands if f"q_rcrtSn={c['sn']}" not in ctx.existing_url_blob]
    res.candidates = len(cands)

    results = _parallel(lambda c: _sen_one(ctx, c), cands, ctx.workers)
    for c, out in zip(cands, results):
        if isinstance(out, FetchError):
            res.details_failed += 1
            res.err(f"sen {c['sn']}: {out}")
            continue
        if isinstance(out, Exception):
            res.details_failed += 1
            res.err(f"sen {c['sn']}: {type(out).__name__}: {out}")
            continue
        row, why = out
        res.details_ok += 1
        if row is None:
            res.skipped[why] += 1
            continue
        res.rows.append(row)
    res.kept = len(res.rows)
    res.elapsed_s = round(time.time() - t0, 1)
    res.status = "ok" if res.details_failed == 0 else "partial"
    return res


# ============================================================
# 2) 경기도교육청 — www.goe.go.kr
# ============================================================
GOE_LIST = "https://www.goe.go.kr/recruit/ad/func/pb/hnfpPbancList.do"
GOE_DETAIL = "https://www.goe.go.kr/recruit/ad/func/pb/hnfpPbancInfoView.do?mi=10502&pbancSn="
GOE_FILE = "https://www.goe.go.kr/recruit/comm/fileDownload.do?fileKey="
GOE_TABS = ["A", "B", "C"]
GOE_C_INCLUDE = ("강사", "코치", "지도자", "방과후", "특성화")
GOE_EXCLUDE_TITLE = ("교장 공개", "교육자원봉사", "자원봉사자", "전담사", "배움터지킴이")


def _goe_one(ctx: Ctx, cand: dict) -> tuple[dict | None, str]:
    sn = cand["sn"]
    tab = cand["tab"]
    url = GOE_DETAIL + sn
    r = ctx.fetcher.get(url)
    h = r.text
    i = h.find('<div class="recruit_sub_wrap">')
    seg = h[i:] if i >= 0 else h
    fields: dict[str, str] = {}
    for m in re.finditer(r"<strong[^>]*>\s*([^<]+?)\s*</strong>\s*(?:<span[^>]*>)?(.*?)(?:</span>)?\s*</li>", seg, re.S):
        k = T.clean_html(m.group(1)).strip()
        v = T.clean_html(m.group(2)).strip()
        if k and k not in fields:
            fields[k] = T.N(v)
    org_m = re.search(r'<span class="schl_name">([^<]+)</span>', seg)
    tit_m = re.search(r'<h3 class="tit1">(.*?)</h3>', seg, re.S)
    t = T.text_of(seg)
    org = html.unescape(org_m.group(1)).strip() if org_m else ""
    title = T.N(T.clean_html(tit_m.group(1))) if tit_m else ""

    if tab == "C" and not any(k in title for k in GOE_C_INCLUDE):
        return None, "filter"
    if any(k in title for k in GOE_EXCLUDE_TITLE):
        return None, "filter"

    keys = []
    for m in re.finditer(r'data-filelist-filekey="(\d+)"', h):
        if m.group(1) not in keys:
            keys.append(m.group(1))
    att = _att_text(ctx, [("GET", GOE_FILE + fk, None) for fk in keys[:MAX_ATTACHMENTS_PER_POSTING]], url)

    # 근무지역 → 시·군·구
    area = ""
    m = re.search(r"근무지역\s*\n\s*주소\s*(경기[^\n]*)", t)
    if not m:
        m = re.search(r"근무지역\s*\n\s*(경기[^\n]*)", t)
    if m:
        mm = re.search(r"(경기\s+\S+?(?:시|군)(?:\s+\S+?구)?)", m.group(1))
        if mm:
            area = re.sub(r"\s+", " ", mm.group(1))
    if not area:
        mm = re.search(r"\|\s*(\S+?(?:시|군)(?:\s+\S+구)?)\s*채용인원", cand.get("list_text", ""))
        if mm:
            area = "경기 " + mm.group(1)
    if not area:
        mm = re.search(r"(수원시|성남시|용인시|안양시|부천시|안산시|고양시|의정부시|평택시|이천시|화성시|광명시|군포시|오산시|여주시|양평군|가평군|남양주시|파주시|시흥시|안성시|김포시|광주시|과천시|하남시|포천시|양주시|동두천시|구리시)", cand.get("list_text", ""))
        if mm:
            area = "경기 " + mm.group(1)
    if not area:
        area = "경기"

    jikjong = fields.get("채용직종", "")
    if tab == "C" or ("특성화" in title and "기간제" not in title):
        typ = "방과후"
    elif "기간제교원" in jikjong or "기간제교원" in title or "기간제교사" in title or "기간제 교사" in title:
        typ = "기간제"
    elif "시간강사" in title or "시간강사" in fields.get("과목", "") or "스포츠강사" in title or "스포츠클럽" in title:
        typ = "시간강사"
    elif "협력수업" in title:
        typ = "협력강사"
    else:
        typ = "방과후"
    sp = T.fix_sports(T.classify(title + " " + fields.get("과목", "") + " " + att[:300]), typ)
    pay = T.clean_pay(T.extract_pay(att)) or T.clean_pay(T.extract_pay(t)) or "공고문 참고"
    ap = fields.get("접수기간", "")
    mm = re.match(r"(\d{4})/(\d{2})/(\d{2})\s*~\s*(\d{4})/(\d{2})/(\d{2})", ap)
    dl = f"{mm.group(4)}-{mm.group(5)}-{mm.group(6)}" if mm else ""
    dl = _fallback_deadline(dl, ap + " " + t[:800])
    apply_ = T.make_apply(fields.get("접수방법", ""), att or t, phone=fields.get("연락처", ""))
    days = T.extract_days(att) or T.extract_days(t) or ""
    if not org or not title:
        return None, "parse"
    return _row("경기", area, sp, typ, org, title, pay, dl, apply_, url, days), ""


def collect_goe(ctx: Ctx) -> PortalResult:
    t0 = time.time()
    res = PortalResult("goe")
    cands: list[dict] = []
    seen: set[str] = set()
    for tab in GOE_TABS:
        for page in range(1, 15):
            items = []
            data = {"mi": "10502", "currPage": page, "srchEcptDl": "Y",
                    "srchOcptCd": tab, "pageIndex": 50, "orderbyType": "reg"}
            tries = 0
            while True:
                r = ctx.fetcher.post(GOE_LIST, data=data)
                res.http = r.status
                items = re.findall(r'data-pbanclist-pbancsn="(\d+)"[^>]*>(.*?)</a>', r.text, re.S)
                if items or tries >= 2:
                    break
                tries += 1
                time.sleep(1.5)
            res.list_pages += 1
            if not items:
                break
            for sn, inner in items:
                if sn in seen:
                    continue
                seen.add(sn)
                text = T.N(html.unescape(re.sub(r"<[^>]+>", " ", inner)))
                if tab == "C":
                    # 교육공무직 게시판: 강사·코치·지도자 공고만 미리 걸러 상세를 받지 않는다.
                    if not any(k in text for k in GOE_C_INCLUDE):
                        res.skipped["filter"] += 1
                        continue
                cands.append({"sn": sn, "tab": tab, "list_text": text})
            if len(items) < 50:
                break
    res.list_items = len(seen)
    cands = [c for c in cands if f"pbancSn={c['sn']}" not in ctx.existing_url_blob]
    res.candidates = len(cands)

    results = _parallel(lambda c: _goe_one(ctx, c), cands, ctx.workers)
    for c, out in zip(cands, results):
        if isinstance(out, FetchError):
            res.details_failed += 1
            res.err(f"goe {c['sn']}: {out}")
            continue
        if isinstance(out, Exception):
            res.details_failed += 1
            res.err(f"goe {c['sn']}: {type(out).__name__}: {out}")
            continue
        row, why = out
        res.details_ok += 1
        if row is None:
            res.skipped[why] += 1
            continue
        res.rows.append(row)
    res.kept = len(res.rows)
    res.elapsed_s = round(time.time() - t0, 1)
    res.status = "ok" if res.details_failed == 0 else "partial"
    return res


# ============================================================
# 3) 경상남도교육청 — www.gne.go.kr
# ============================================================
GNE_LIST = "https://www.gne.go.kr/works/user/recruitment/BD_recruitmentList.do"
GNE_DETAIL = "https://www.gne.go.kr/works/user/recruitment/BD_recruitmentDetail.do?regSn="
GNE_AREAS = ["창원시", "진주시", "통영시", "사천시", "김해시", "밀양시", "거제시", "양산시",
             "의령군", "함안군", "창녕군", "고성군", "남해군", "하동군", "산청군", "함양군",
             "거창군", "합천군"]
GNE_NONTEACH = ("자원봉사", "배움터지킴이", "학생보호인력", "보조인력", "당직", "조리",
                "도서관", "안전지킴이", "아이로지킴이", "영양", "사서", "봉사", "돌봄전담사")


def gne_prefilter(cat: str, title: str) -> bool:
    title = title or ""
    if not cat:
        return False
    if any(k in title for k in GNE_NONTEACH):
        return False
    if cat.startswith("안전요원"):
        return False
    if cat.startswith("지방공무원") or cat.startswith("교육공무직원"):
        return False
    if cat == "사립유치원":
        return any(k in title for k in ("방과후", "강사", "특성화", "돌봄", "프로그램"))
    if cat == "기타":
        if any(k in title for k in GNE_NONTEACH):
            return False
        return any(k in title for k in ("강사", "코치", "특성화", "프로그램"))
    if cat.startswith("기간제교원"):
        return not any(k in title for k in ("시설관리", "행정", "조리", "당직"))
    if cat == "결원대체강사":
        return not any(k in title for k in ("영양", "보건", "사서"))
    return True


def _gne_one(ctx: Ctx, cand: dict) -> tuple[dict | None, str]:
    sn = cand["sn"]
    url = GNE_DETAIL + sn
    r = ctx.fetcher.get(url)
    h = r.text
    t = T.text_of(h)
    mp = re.search(r"전화번호\s*\n\s*([0-9\-() ]+)", t)
    phone = mp.group(1).strip() if mp else ""

    links = list(dict.fromkeys(
        html.unescape(m.group(1))
        for m in re.finditer(r'(?:href|data-[a-z]+)="([^"]*(?:FileDown|fileDown|download)[^"]*)"', h)
    ))
    norm_links = []
    for lk in links:
        if lk.startswith("/"):
            lk = "https://www.gne.go.kr" + lk
        if lk.startswith("http"):
            norm_links.append(lk)
    att = _att_text(ctx, [("GET", lk, None) for lk in norm_links[:2]], url)

    title = re.sub(r"^제외\)\s*", "", cand["title"])
    if "중등기간제교사" in title:
        title = re.sub(r"^중등기간제교사\s+", "", title)
    reg = cand.get("area_name", "")
    ar = ""
    for a in GNE_AREAS:
        if a.startswith(reg) or (reg and reg in a) or reg == a[:2]:
            ar = a
            break
    if not ar:
        ar = reg + "시" if reg else ""
    mm = re.search(r"과목 및 분야\s*\n\s*([^\n]+)", t)
    field_txt = mm.group(1) if mm and mm.group(1) not in ("지역",) else ""
    cat = cand.get("cat", "")
    if "기간제교원" in cat or "기간제" in cat or "기간제교사" in title or "기간제교원" in title:
        typ = "기간제"
    elif "결원대체강사" in cat:
        typ = "방과후"
    elif "시간강사" in title or "스포츠클럽" in title or "운동부" in title:
        typ = "시간강사"
    else:
        typ = "방과후"
    sp = T.fix_sports(T.classify(title + " " + field_txt + " " + att[:300]), typ)
    pay = T.clean_pay(T.extract_pay(att)) or T.clean_pay(T.extract_pay(t)) or "공고문 참고"
    dl = _fallback_deadline(cand.get("end", ""), t[:800] + " " + att[:400])
    apply_ = T.make_apply("", att or t, phone=phone)
    days = T.extract_days(att) or T.extract_days(t) or ""
    if not title:
        return None, "parse"
    return _row("경남", "경남 " + ar if ar else "경남", sp, typ, cand.get("org", ""), title,
                pay, dl, apply_, url, days), ""


def collect_gne(ctx: Ctx) -> PortalResult:
    t0 = time.time()
    res = PortalResult("gne")
    cands: list[dict] = []
    seen: set[str] = set()
    for page in range(1, 10):
        r = ctx.fetcher.get(GNE_LIST, params={"q_rowPerPage": 50, "q_currPage": page})
        res.http = r.status
        res.list_pages = page
        rows = list(re.finditer(r"<tr[^>]*>(.*?)</tr>", r.text, re.S))
        added = 0
        for trm in rows:
            tr = trm.group(1)
            m = re.search(r"openDetail\('(\d+)'\);\s*\"?\s*title=\"([^\"]*)\"", tr)
            if not m:
                m = re.search(r"openDetail\('(\d+)'\)", tr)
            if not m:
                continue
            sn = m.group(1)
            if sn in seen:
                continue
            seen.add(sn)
            added += 1
            title = html.unescape(m.group(2)) if (m.lastindex and m.lastindex >= 2) else ""
            cells = [T.clean_html(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
            c0 = cells[0] if cells else ""
            if "｜" in c0:
                left, rest = c0.split("｜", 1)
                area_name = left.strip()
                parts = rest.split("\n", 1)
                cat = parts[0].strip()
                c0title = parts[1].strip() if len(parts) > 1 else ""
            else:
                area_name = cat = c0title = ""
            if not title:
                title = c0title
            org = cells[1].replace("모집기관", "").strip() if len(cells) > 1 else ""
            per = cells[2].replace("접수기간", "").strip() if len(cells) > 2 else ""
            mm2 = re.search(r"(\d{4})\.(\d{2})\.(\d{2})\s*~\s*(\d{4})\.(\d{2})\.(\d{2})", per)
            start = f"{mm2.group(1)}-{mm2.group(2)}-{mm2.group(3)}" if mm2 else ""
            end = f"{mm2.group(4)}-{mm2.group(5)}-{mm2.group(6)}" if mm2 else ""
            if f"regSn={sn}" in ctx.existing_url_blob:
                continue
            if not gne_prefilter(cat, title):
                res.skipped["filter"] += 1
                continue
            cands.append({"sn": sn, "area_name": area_name, "cat": cat, "title": title,
                          "org": org, "start": start, "end": end})
        if added == 0:
            break
    res.list_items = len(seen)
    # 새 공고 번호가 큰 쪽이 최신 → 같은 기관·제목 중복이면 최신만 남기도록 큰 번호부터
    cands.sort(key=lambda c: int(c["sn"]) if c["sn"].isdigit() else 0, reverse=True)
    # 이 실행 안에서의 (기관, 제목) 중복 제거
    uniq, tkeys = [], set()
    for c in cands:
        k = (re.sub(r"\s+", "", c["org"]), re.sub(r"\s+", "", c["title"]))
        if k in tkeys:
            res.skipped["dup-in-run"] += 1
            continue
        tkeys.add(k)
        uniq.append(c)
    res.candidates = len(uniq)

    results = _parallel(lambda c: _gne_one(ctx, c), uniq, ctx.workers)
    for c, out in zip(uniq, results):
        if isinstance(out, FetchError):
            res.details_failed += 1
            res.err(f"gne {c['sn']}: {out}")
            continue
        if isinstance(out, Exception):
            res.details_failed += 1
            res.err(f"gne {c['sn']}: {type(out).__name__}: {out}")
            continue
        row, why = out
        res.details_ok += 1
        if row is None:
            res.skipped[why] += 1
            continue
        res.rows.append(row)
    res.kept = len(res.rows)
    res.elapsed_s = round(time.time() - t0, 1)
    res.status = "ok" if res.details_failed == 0 else "partial"
    return res


# ============================================================
# 4) 대전광역시교육청 — as.dje.go.kr (방과후·돌봄 위탁 모집공고 게시판)
# ============================================================
DJE_LIST = "https://as.dje.go.kr/prog/joPbanc/kr/sub04_01/list.do"
DJE_DETAIL = "https://as.dje.go.kr/prog/joPbanc/kr/sub04_01/view.do?pbancNo="
DJE_LABELS = ["등록학교", "담당자(연락처)", "주소", "모집정원", "대상학년", "모집분야", "지원조건",
              "근무기간", "근무요일", "모집기간", "첨부파일", "미리보기"]
DJE_MARKERS = ("모집중", "모집예정", "모집마감", "접수예정", "접수중", "접수마감", "마감")


def _dje_one(ctx: Ctx, cand: dict) -> tuple[dict | None, str]:
    sn = cand["sn"]
    url = DJE_DETAIL + sn
    r = ctx.fetcher.get(url)
    h = r.text
    t = T.text_of(h)
    lines = t.split("\n")
    title = ""
    for j, l in enumerate(lines):
        if l == "등록학교" and j >= 1:
            title = lines[j - 1]
            break
    if not title:
        for j, l in enumerate(lines):
            if l in DJE_MARKERS:
                if j + 1 < len(lines):
                    title = lines[j + 1]
                break

    def get(lbl: str) -> str:
        for j, l in enumerate(lines):
            if l == lbl:
                vals = []
                for k2 in range(j + 1, len(lines)):
                    if lines[k2] in DJE_LABELS:
                        break
                    vals.append(lines[k2])
                return " / ".join(vals).strip()
        return ""

    mx = re.search(r"<title>\s*(.*?)\s*</title>", h, re.S)
    if not title and mx:
        title = T.N(html.unescape(mx.group(1)))
    fields = get("모집분야").replace("\n", " ")
    addr = T.N(get("주소"))
    dl_raw = get("모집기간")
    links = list(dict.fromkeys(
        html.unescape(m.group(1)) for m in re.finditer(r'data-link="([^"]+)"', h) if "FileDown" in m.group(1)
    ))
    norm_links = []
    for lk in links:
        if lk.startswith("/"):
            lk = "https://as.dje.go.kr" + lk
        if lk.startswith("http"):
            norm_links.append(lk)
    att = _att_text(ctx, [("GET", lk, None) for lk in norm_links[:2]], url)

    mm = re.match(r"(?:대전광역시|대전시|대전)\s*(\S+구)", addr)
    org_name = get("등록학교")
    if mm:
        area = "대전 " + mm.group(1)
    else:
        area = _org_area(ctx, "대전", org_name) or "대전"
    m = re.search(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2})\s*~\s*(\d{4}-\d{2}-\d{2} \d{2}:\d{2})", dl_raw)
    dl = m.group(2) if m else ""
    if not dl:
        m = re.search(r"~\s*(\d{4}-\d{2}-\d{2})(?:\s+(\d{2}:\d{2}))?", dl_raw)
        dl = (m.group(1) + (" " + m.group(2) if m.group(2) else "")) if m else ""
    dl = _fallback_deadline(dl, dl_raw + " " + t[:400])
    typ = "방과후"
    if "시간강사" in title:
        typ = "시간강사"
    elif "기간제" in title:
        typ = "기간제"
    sp = T.fix_sports(T.classify(title + " " + fields + " " + att[:300]), typ)
    pay = T.clean_pay(T.extract_pay(att)) or T.clean_pay(T.extract_pay(t)) or "공고문 참고"
    apply_ = T.make_apply("", att or t, phone=get("담당자(연락처)"))
    days = T.extract_days(att) or T.extract_days(t) or ""
    if not title:
        return None, "parse"
    return _row("대전", area, sp, typ, org_name, title, pay, dl, apply_, url, days), ""


def collect_dje(ctx: Ctx) -> PortalResult:
    t0 = time.time()
    res = PortalResult("dje")
    cands: list[dict] = []
    seen: set[str] = set()
    for page in range(1, 10):
        r = ctx.fetcher.post(DJE_LIST, data={"pageIndex": page})
        res.http = r.status
        res.list_pages = page
        h = r.text
        tb_start = h.find("<tbody")
        tb_end = h.find("</tbody>")
        tb = h[tb_start:tb_end] if tb_start >= 0 and tb_end > 0 else h
        added = 0
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", tb, re.S):
            key = re.search(r'data-key-no="(\d+)"', tr)
            if not key:
                continue
            sn = key.group(1)
            if sn in seen:
                continue
            seen.add(sn)
            added += 1
            tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
            cells = [T.clean_html(x) for x in tds]
            if f"pbancNo={sn}" in ctx.existing_url_blob:
                continue
            cands.append({"sn": sn, "cells": cells})
        if added == 0:
            break
    res.list_items = len(seen)
    res.candidates = len(cands)

    results = _parallel(lambda c: _dje_one(ctx, c), cands, ctx.workers)
    for c, out in zip(cands, results):
        if isinstance(out, FetchError):
            res.details_failed += 1
            res.err(f"dje {c['sn']}: {out}")
            continue
        if isinstance(out, Exception):
            res.details_failed += 1
            res.err(f"dje {c['sn']}: {type(out).__name__}: {out}")
            continue
        row, why = out
        res.details_ok += 1
        if row is None:
            res.skipped[why] += 1
            continue
        res.rows.append(row)
    res.kept = len(res.rows)
    res.elapsed_s = round(time.time() - t0, 1)
    res.status = "ok" if res.details_failed == 0 else "partial"
    return res


# ============================================================
# 5) 충청북도교육청 — www.cbe.go.kr (방과후학교 게시판 2개)
# ============================================================
CBE_BOARDS = [("1890", "10216", "1890"), ("1999", "14200", "1999")]
CBE_LIST = "https://www.cbe.go.kr/after/na/ntt/selectNttList.do"
CBE_DETAIL = "https://www.cbe.go.kr/after/na/ntt/selectNttInfo.do"


def _cbe_one(ctx: Ctx, cand: dict) -> tuple[dict | None, str]:
    sn = cand["sn"]
    mi, bbs = cand["mi"], cand["bbs"]
    url = f"{CBE_DETAIL}?mi={mi}&bbsId={bbs}&nttSn={sn}"
    r = ctx.fetcher.get(url)
    h = r.text
    t = T.text_of(h)
    i = t.find("조회수")
    body = t[i:] if i > 0 else t
    for cut in ("개인정보처리방침", "목록\n다음글"):
        k = body.find(cut)
        if k > 0:
            body = body[:k]

    def fld(lbl: str) -> str:
        m = re.search(re.escape(lbl) + r"\s*\n\s*([^\n]+)", t)
        return m.group(1).strip() if m else ""

    mt = re.search(r"\n([^\n]+)\n지역\n", t)
    title = mt.group(1).strip() if mt else fld("제목")
    if not title and cand.get("list_title"):
        title = cand["list_title"]
    org = fld("학교명") or cand.get("list_org", "")
    area_city = fld("지역") or cand.get("list_area", "")
    if not area_city:
        oa = _org_area(ctx, "충북", org)
        if oa:
            area_city = oa.replace("충북", "").strip()

    keys = []
    for m in re.finditer(r"goFileDown\('([0-9a-f]+)'\)", h):
        if m.group(1) not in keys:
            keys.append(m.group(1))
    fields: dict[str, str] = {}
    for m in re.finditer(r'<input[^>]+name="([^"]+)"[^>]*value="([^"]*)"', h):
        fields[m.group(1)] = html.unescape(m.group(2))
    for m in re.finditer(r'<input[^>]+value="([^"]*)"[^>]*name="([^"]+)"', h):
        fields[m.group(2)] = html.unescape(m.group(1))
    links = [("POST", "https://www.cbe.go.kr/comm/nttFileDownload.do?fileKey=" + fk, fields)
             for fk in keys[:2]]
    att = _att_text(ctx, links, url)

    end_raw = fld("모집기간종료일") or cand.get("end", "")
    m = re.match(r"(\d{4})[/.\-](\d{1,2})[/.\-](\d{1,2})", end_raw)
    dl = f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}" if m else ""
    dl = _fallback_deadline(dl, t[:800])
    typ = "방과후"
    if "기간제" in title:
        typ = "기간제"
    elif "시간강사" in title:
        typ = "시간강사"
    sp = T.fix_sports(T.classify(title + " " + att[:400] + " " + body[:500]), typ)
    pay = T.clean_pay(T.extract_pay(att)) or T.clean_pay(T.extract_pay(body)) or "공고문 참고"
    apply_ = T.make_apply("", att or body, "")
    days = T.extract_days(att) or ""
    area = "충북 " + (area_city or "충북")
    if not title:
        return None, "parse"
    return _row("충북", area, sp, typ, org, title, pay, dl, apply_, url, days), ""


def collect_cbe(ctx: Ctx) -> PortalResult:
    t0 = time.time()
    res = PortalResult("cbe")
    cands: list[dict] = []
    seen: set[str] = set()
    for name, mi, bbs in CBE_BOARDS:
        for page in range(1, 6):
            r = ctx.fetcher.get(CBE_LIST, params={"mi": mi, "bbsId": bbs, "currPage": page})
            res.http = r.status
            res.list_pages += 1
            h = r.text
            tb_start = h.find("<tbody")
            tb_end = h.find("</tbody>")
            tb = h[tb_start:tb_end] if tb_start >= 0 and tb_end > 0 else h
            added = 0
            for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", tb, re.S):
                sn_m = re.search(r'data-id="(\d+)"', tr)
                if not sn_m:
                    continue
                sn = sn_m.group(1)
                if sn in seen:
                    continue
                seen.add(sn)
                added += 1
                cells = [T.clean_html(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
                if f"nttSn={sn}" in ctx.existing_url_blob:
                    continue
                list_title = re.sub(r"^새글\s*N\s*", "", cells[1]).strip() if len(cells) > 1 else ""
                list_org = cells[2].strip() if bbs == "1999" and len(cells) > 2 else (cells[3].strip() if bbs == "1890" and len(cells) > 3 else "")
                list_area = cells[1].strip() if bbs == "1890" and len(cells) > 1 else ""
                list_end = cells[3].strip() if bbs == "1999" and len(cells) > 3 else ""
                cands.append({"sn": sn, "mi": mi, "bbs": bbs, "list_title": list_title,
                              "list_org": list_org, "list_area": list_area, "end": list_end})
            if added == 0:
                break
    res.list_items = len(seen)
    res.candidates = len(cands)

    results = _parallel(lambda c: _cbe_one(ctx, c), cands, ctx.workers)
    for c, out in zip(cands, results):
        if isinstance(out, FetchError):
            res.details_failed += 1
            res.err(f"cbe {c['sn']}: {out}")
            continue
        if isinstance(out, Exception):
            res.details_failed += 1
            res.err(f"cbe {c['sn']}: {type(out).__name__}: {out}")
            continue
        row, why = out
        res.details_ok += 1
        if row is None:
            res.skipped[why] += 1
            continue
        res.rows.append(row)
    res.kept = len(res.rows)
    res.elapsed_s = round(time.time() - t0, 1)
    res.status = "ok" if res.details_failed == 0 else "partial"
    return res


# ============================================================
# 6) 제주특별자치도교육청 — www.jje.go.kr (채용공고 게시판)
# ============================================================
JJE_LIST = "https://www.jje.go.kr/board/list.jje?boardId=BBS_0000985&menuCd=DOM_000000103003010000&orderBy=REGISTER_DATE+DESC&paging=ok&startPage="
JJE_DETAIL_BASE = "https://www.jje.go.kr/board/view.jje?boardId=BBS_0000985&menuCd=DOM_000000103003010000&orderBy=REGISTER_DATE+DESC&paging=ok&startPage=1&dataSid="
JJE_INCLUDE_TITLE = ("방과후", "돌봄", "늘봄", "특성화", "오케스트라", "예술강사", "프로그램 강사", "코치")


def jje_include(cat: str, title: str) -> bool:
    cat = (cat or "").strip()
    if cat == "강사":
        return True
    if cat in ("자원봉사자", "기타"):
        return False
    if cat == "기간제교원":
        # 초·중등 교과 기간제교원만 (행정·시설·조리 등 제외)
        if any(k in title for k in ("지방공무원", "시설관리", "행정", "조리", "당직", "배움터지킴이")):
            return False
        return True
    return any(k in title for k in JJE_INCLUDE_TITLE)


def _jje_one(ctx: Ctx, cand: dict) -> tuple[dict | None, str]:
    sid = cand["sid"]
    url = JJE_DETAIL_BASE + sid
    r = ctx.fetcher.get(url)
    h = r.text
    i = h.find("채용공고 상세정보")
    seg = h[max(0, i - 4000):i + 40000] if i >= 0 else h
    t = T.text_of(seg)
    k = t.find("채용공고 상세정보")
    if k >= 0:
        t = t[k + len("채용공고 상세정보"):]
    cut = t.find("이 페이지에서 제공하는 정보에 대하여")
    if cut > 0:
        t = t[:cut]
    lines = t.split("\n")

    def after(lbl: str) -> str:
        for j, l in enumerate(lines):
            if l == lbl and j + 1 < len(lines):
                return lines[j + 1]
        return ""

    title = after("제목") or cand.get("title", "")
    org = after("학교(부서)명") or cand.get("org", "")
    cat = after("직종구분") or cand.get("cat", "")
    access = after("접수기간")
    if not jje_include(cat, title):
        return None, "filter"
    phone = after("연락처")
    subj = after("담당과목(업무)")
    links = list(dict.fromkeys(
        html.unescape(m.group(1)) for m in re.finditer(r'href="(/board/download\.jje\?[^"]+)"', h)
    ))
    att = _att_text(ctx, [("GET", "https://www.jje.go.kr" + lk, None) for lk in links[:2]], url)

    m = re.search(r"(\d{4}-\d{2}-\d{2})\s*(?:(\d{1,2}:\d{2}))?\s*까지", access)
    dl = (m.group(1) + ((" " + m.group(2)) if m.group(2) else "")) if m else ""
    if not dl:
        dl = _fallback_deadline(cand.get("end", ""), access)
    if "기간제" in cat or "기간제" in title:
        typ = "기간제"
    elif "시간" in title:
        typ = "시간강사"
    else:
        typ = "방과후"
    sp = T.fix_sports(T.classify(title + " " + subj + " " + att[:300]), typ)
    pay = T.clean_pay(T.extract_pay(att)) or T.clean_pay(T.extract_pay(t)) or "공고문 참고"
    apply_ = T.make_apply("", att or t, phone=phone)
    days = T.extract_days(att) or T.extract_days(t) or ""
    if not title:
        return None, "parse"
    return _row("제주", _org_area(ctx, "제주", org) or cand.get("area") or "제주", sp, typ, org, title,
                pay, dl, apply_, url, days), ""


def collect_jje(ctx: Ctx) -> PortalResult:
    t0 = time.time()
    res = PortalResult("jje")
    seen_sids: set[str] = set()
    cands: list[dict] = []
    for page in range(1, 16):
        r = ctx.fetcher.get(JJE_LIST + str(page))
        res.http = r.status
        res.list_pages = page
        rows = re.findall(r'<tr[^>]*data-recruit-status="([^"]*)"[^>]*>(.*?)</tr>', r.text, re.S)
        if not rows:
            break
        added = 0
        for status, tr in rows:
            sid_m = re.search(r"dataSid=(\d+)", tr)
            if not sid_m:
                continue
            sid = sid_m.group(1)
            if sid in seen_sids:
                continue
            seen_sids.add(sid)
            added += 1
            tds = [T.clean_html(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
            if len(tds) < 7:
                continue
            cat, title, org, end, state = tds[2], tds[3], tds[4], tds[5], tds[6]
            if f"dataSid={sid}" in ctx.existing_url_blob:
                continue
            if state in ("마감", "접수마감", "마감됨"):
                res.skipped["closed"] += 1
                continue
            if not jje_include(cat, title):
                res.skipped["filter"] += 1
                continue
            cands.append({"sid": sid, "cat": cat, "title": title, "org": org, "end": end, "state": state})
        if added == 0:
            break
    res.list_items = len(seen_sids)
    # 마감일이 이미 지난 후보는 상세를 받지 않는다.
    live = []
    for c in cands:
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})", c.get("end", ""))
        if m:
            try:
                d = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            except ValueError:
                d = None
            if d is not None and d < ctx.today:
                res.skipped["expired"] += 1
                continue
        live.append(c)
    res.candidates = len(live)

    results = _parallel(lambda c: _jje_one(ctx, c), live, ctx.workers)
    for c, out in zip(live, results):
        if isinstance(out, FetchError):
            res.details_failed += 1
            res.err(f"jje {c['sid']}: {out}")
            continue
        if isinstance(out, Exception):
            res.details_failed += 1
            res.err(f"jje {c['sid']}: {type(out).__name__}: {out}")
            continue
        row, why = out
        res.details_ok += 1
        if row is None:
            res.skipped[why] += 1
            continue
        res.rows.append(row)
    res.kept = len(res.rows)
    res.elapsed_s = round(time.time() - t0, 1)
    res.status = "ok" if res.details_failed == 0 else "partial"
    return res


COLLECTORS = {
    "sen": collect_sen,
    "goe": collect_goe,
    "gne": collect_gne,
    "dje": collect_dje,
    "cbe": collect_cbe,
    "jje": collect_jje,
}
# 추가 10개 시·도(인천·부산·대구·충남·경북·전남·전북·강원·광주·울산)는 portals_extra.py 에 있다.
# update_jobs.py 가 시작할 때 COLLECTORS.update(portals_extra.COLLECTORS) 로 합친다.
