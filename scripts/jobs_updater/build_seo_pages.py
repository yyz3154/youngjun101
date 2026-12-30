#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""프리잡스(FreeJobs) 지역×종목 정적 SEO 랜딩페이지 생성기 — 2026-12-31

`tax/jobs.json` 하나만 읽어서 "서울 도봉구 배드민턴 강사 채용공고" 같은
**지역×종목 조합**의 가벼운 정적 HTML(`tax/seo/<slug>.html`)과 허브(`tax/seo/index.html`)를
만들고, 루트 `sitemap.xml` 에 새 페이지를 더한다.

기본은 **dry-run**(아무 파일도 쓰지 않음). 실제로 쓰려면 `--apply`.

사용 예:
    python3 scripts/jobs_updater/build_seo_pages.py                 # dry-run: 후보 통계 + 샘플 요약만 출력
    python3 scripts/jobs_updater/build_seo_pages.py --apply         # tax/seo/*.html 생성 + sitemap.xml 갱신
    python3 scripts/jobs_updater/build_seo_pages.py --print-sample seoul-dobong-badminton   # 샘플 HTML 전체 출력

원칙
  - **공고가 1건 이상 있는 조합만** 페이지를 만든다(빈 페이지·얇은 중복 페이지 금지).
  - 지역 단위 = 17개 시·도 + 서울 25개 자치구 + 비서울 주요 시·군·구(기본: 공고 20건 이상).
  - 종목 단위 = 주요 13개(배드민턴·체육·뉴스포츠·놀이체육·컴퓨터·코딩·음악줄넘기·축구·영어·미술·클레이·
    과학·레고·로봇·악기·오케스트라·주산·수학·맞춤형·늘봄·기간제·시간강사).
  - 같은 공고가 두 종목 페이지에 겹치지 않게 '놀이체육'은 체육·뉴스포츠 중 제목에 '놀이'가 있는 공고만,
    '체육·뉴스포츠'는 그 나머지만 담는다.
  - 페이지는 JS 없이 HTML+CSS 만으로 뜬다(빠름·크롤링 친화). 앱으로는 `../index.html?job=<id>` 딥링크.
  - sitemap.xml 은 기존 항목을 보존하고 `/tax/seo/` 항목만 새로 쓴다(멱등).
"""
from __future__ import annotations

import argparse
import datetime as _dt
import html
import json
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import urlparse

# ── 경로 기본값 (이 파일 = scripts/jobs_updater/build_seo_pages.py) ──
ROOT = Path(__file__).resolve().parents[2]
DEFAULT_JOBS = ROOT / "tax" / "jobs.json"
DEFAULT_OUT_DIR = ROOT / "tax" / "seo"
DEFAULT_SITEMAP = ROOT / "sitemap.xml"
DEFAULT_BASE_URL = "https://yyz3154.github.io/youngjun101"

SEO_PATH = "/tax/seo/"
SITE_NAME = "프리잡스"
SITE_DESC = "전국 방과후·강사·프리랜서 채용공고를 한 곳에서"

# ── 지역 단위 ─────────────────────────────────────────────────────────────
# (slug, jobs.json 의 region 값, 화면에 쓸 이름)
SIDO = [
    ("seoul", "서울", "서울"),
    ("busan", "부산", "부산"),
    ("daegu", "대구", "대구"),
    ("incheon", "인천", "인천"),
    ("gwangju", "광주", "광주"),
    ("daejeon", "대전", "대전"),
    ("ulsan", "울산", "울산"),
    ("sejong", "세종", "세종"),
    ("gyeonggi", "경기", "경기"),
    ("gangwon", "강원", "강원"),
    ("chungbuk", "충북", "충북"),
    ("chungnam", "충남", "충남"),
    ("jeonbuk", "전북", "전북"),
    ("jeonnam", "전남", "전남"),
    ("gyeongbuk", "경북", "경북"),
    ("gyeongnam", "경남", "경남"),
    ("jeju", "제주", "제주"),
]

# jobs.json 의 area 문자열 → slug 접두어. 서울 25개 자치구는 전부, 비서울은 공고가 많은 주요 시·군·구.
DISTRICT_SLUG = {
    # 서울 25개 자치구
    "서울 강남구": "seoul-gangnam", "서울 강동구": "seoul-gangdong", "서울 강북구": "seoul-gangbuk",
    "서울 강서구": "seoul-gangseo", "서울 관악구": "seoul-gwanak", "서울 광진구": "seoul-gwangjin",
    "서울 구로구": "seoul-guro", "서울 금천구": "seoul-geumcheon", "서울 노원구": "seoul-nowon",
    "서울 도봉구": "seoul-dobong", "서울 동대문구": "seoul-dongdaemun", "서울 동작구": "seoul-dongjak",
    "서울 마포구": "seoul-mapo", "서울 서대문구": "seoul-seodaemun", "서울 서초구": "seoul-seocho",
    "서울 성동구": "seoul-seongdong", "서울 성북구": "seoul-seongbuk", "서울 송파구": "seoul-songpa",
    "서울 양천구": "seoul-yangcheon", "서울 영등포구": "seoul-yeongdeungpo", "서울 용산구": "seoul-yongsan",
    "서울 은평구": "seoul-eunpyeong", "서울 종로구": "seoul-jongno", "서울 중구": "seoul-jung",
    "서울 중랑구": "seoul-jungnang",
    # 비서울 주요 시·군·구 (2026-12-30 기준 공고 20건 이상)
    "경남 창원시": "gyeongnam-changwon", "경남 김해시": "gyeongnam-gimhae", "경남 진주시": "gyeongnam-jinju",
    "경남 양산시": "gyeongnam-yangsan", "경남 거제시": "gyeongnam-geoje", "경남 밀양시": "gyeongnam-miryang",
    "인천 남동구": "incheon-namdong", "인천 부평구": "incheon-bupyeong", "인천 연수구": "incheon-yeonsu",
    "인천 제물포구": "incheon-jemulpo", "인천 서해구": "incheon-seohae", "인천 미추홀구": "incheon-michuhol",
    "제주 제주시": "jeju-jeju",
    "경기 평택시": "gyeonggi-pyeongtaek", "경기 시흥시": "gyeonggi-siheung", "경기 이천시": "gyeonggi-icheon",
    "경기 안양시 동안구": "gyeonggi-anyang-dongan", "경기 안양시 만안구": "gyeonggi-anyang-manan",
    "경기 남양주시": "gyeonggi-namyangju", "경기 군포시": "gyeonggi-gunpo", "경기 광명시": "gyeonggi-gwangmyeong",
    "경기 용인시 처인구": "gyeonggi-yongin-cheoin", "경기 파주시": "gyeonggi-paju",
    "대전 유성구": "daejeon-yuseong", "대전 서구": "daejeon-seo",
    "경북 포항시": "gyeongbuk-pohang", "경북 김천시": "gyeongbuk-gimcheon", "경북 안동시": "gyeongbuk-andong",
    "경북 구미시": "gyeongbuk-gumi",
    "충북 청주시": "chungbuk-cheongju",
    "충남 아산시": "chungnam-asan",
}

# ── 종목 단위 ─────────────────────────────────────────────────────────────
# (slug, 화면 라벨, 페이지 제목에 쓸 말, sports 라벨 중 하나, 제목에 이 단어가 있으면 포함, 제목에 이 단어가 있으면 제외)
SPORTS = [
    ("badminton", "배드민턴", "배드민턴 강사 채용공고", ["배드민턴"], [], []),
    ("pe", "체육·뉴스포츠", "체육·뉴스포츠 강사 채용공고", ["체육·뉴스포츠"], [], ["놀이"]),
    ("plaype", "놀이체육", "놀이체육 강사 채용공고", ["체육·뉴스포츠"], ["놀이"], []),
    ("computer", "컴퓨터·코딩", "컴퓨터·코딩 강사 채용공고", ["컴퓨터·코딩"], [], []),
    ("jumprope", "음악줄넘기", "음악줄넘기 강사 채용공고", ["음악줄넘기"], [], []),
    ("soccer", "축구", "축구 강사 채용공고", ["축구"], [], []),
    ("english", "영어", "영어 강사 채용공고", ["영어"], [], []),
    ("art", "미술·클레이", "미술·클레이 강사 채용공고", ["미술·클레이"], [], []),
    ("science", "과학·레고·로봇", "과학·레고·로봇 강사 채용공고", ["과학·레고·로봇"], [], []),
    ("music", "악기·오케스트라", "악기·오케스트라 강사 채용공고", ["악기·오케스트라"], [], []),
    ("math", "주산·수학", "주산·수학 강사 채용공고", ["주산·수학"], [], []),
    ("neulbom", "맞춤형·늘봄", "맞춤형·늘봄 강사 채용공고", ["맞춤형·늘봄"], [], []),
    ("teacher", "기간제·시간강사", "기간제·시간강사 채용공고", ["기간제·시간강사"], [], []),
]

DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")
CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩"


# ── 작은 도우미 ───────────────────────────────────────────────────────────
def esc(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def norm(s) -> str:
    """비교용 정규화(NFKC + 공백 정리)."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(s or ""))).strip()


def parse_date(s):
    """'2027-01-04 09:30' / '2027-01-05' → date. '상시채용' 등은 None."""
    m = DATE_RE.match(str(s or "").strip())
    if not m:
        return None
    try:
        return _dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def safe_url(u) -> str:
    try:
        p = urlparse(str(u or "").strip())
        if p.scheme in ("http", "https") and p.netloc:
            return str(u).strip()
    except Exception:
        pass
    return ""


def slugify_ok(slug: str) -> bool:
    return bool(re.match(r"^[a-z0-9]+(?:-[a-z0-9]+)*$", slug or ""))


def dday_info(deadline, base_date):
    """(정렬키, 배지문구, css 클래스) — 마감 지난 공고는 None."""
    d = parse_date(deadline)
    if d is None:
        if "상시" in str(deadline or ""):
            return (1, "상시모집", "always")   # 날짜 없는 상시모집은 활성 공고 맨 뒤
        return (0, "", "")
    days = (d - base_date).days
    if days < 0:
        return None
    if days == 0:
        return (2, "D-DAY", "urgent")
    cls = "urgent" if days <= 3 else ("soon" if days <= 7 else "normal")
    return (3 + days, "D-" + str(days), cls)


# ── 데이터 준비 ───────────────────────────────────────────────────────────
def load_jobs(path: Path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    jobs = data.get("jobs") or []
    updated_at = str(data.get("updatedAt") or "").strip()
    base_date = parse_date(updated_at) or _dt.date.today()
    return jobs, updated_at, base_date


def build_region_units(jobs):
    """시·도 17개 + 자치구·시(서울 25구 전부 + 비서울 주요 지역) 단위 목록."""
    areas = {}
    for j in jobs:
        a = norm(j.get("area"))
        if a:
            areas[a] = areas.get(a, 0) + 1

    units = []
    for slug, region, label in SIDO:
        units.append({
            "key": slug, "label": label, "short": label, "sido": region, "kind": "sido",
            "match": (lambda j, r=region: norm(j.get("region")) == r),
            "rank": 0,
        })
    order = {region: i for i, (_, region, _) in enumerate(SIDO)}
    districts = []
    for area, slug in DISTRICT_SLUG.items():
        n = areas.get(area, 0)
        if area.startswith("서울 "):
            pass                                  # 서울 25개 자치구는 공고 수와 관계없이 포함
        elif n < 20:
            continue                              # 비서울은 공고 20건 이상만
        parts = area.split(" ")
        sido_label = parts[0]
        short = " ".join(parts[1:])
        districts.append({
            "key": slug, "label": area, "short": short, "sido": sido_label, "kind": "district",
            "match": (lambda j, a=area: norm(j.get("area")) == a),
            "rank": n, "sido_order": order.get(sido_label, 99),
        })
    districts.sort(key=lambda d: (d["sido_order"], -d["rank"], d["key"]))
    for d in districts:
        d.pop("sido_order", None)
    units.extend(districts)
    return units


def sport_matches(job, sport):
    """SPORTS 항목 하나와 공고가 맞는지."""
    _, _, _, labels, inc, exc = sport
    sports = [norm(x) for x in (job.get("sports") or [])]
    if not any(lbl in sports for lbl in labels):
        return False
    title = norm(job.get("title")) + " " + norm(job.get("days"))
    if inc and not any(k in title for k in inc):
        return False
    if exc and any(k in title for k in exc):
        return False
    return True


def collect_groups(jobs, units, base_date):
    """{(region_key, sport_key): [job,...]} — 마감 지난 공고는 뺀다."""
    active = []
    expired = 0
    for j in jobs:
        dd = dday_info(j.get("deadline"), base_date)
        if dd is None:
            expired += 1
            continue
        jj = dict(j)
        jj["_dday"] = dd
        active.append(jj)

    groups = {}
    for u in units:
        for j in active:
            if not u["match"](j):
                continue
            for sp in SPORTS:
                if sport_matches(j, sp):
                    groups.setdefault((u["key"], sp[0]), []).append(j)

    for k, lst in groups.items():
        lst.sort(key=lambda j: (j["_dday"][0], norm(j.get("title"))))
    return groups, active, expired


# ── HTML ──────────────────────────────────────────────────────────────────
CSS = """
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:#f2f4f6;color:#191f28;font-family:-apple-system,BlinkMacSystemFont,'Apple SD Gothic Neo','Malgun Gothic','Noto Sans KR',sans-serif;line-height:1.5;letter-spacing:-.02em;word-break:keep-all}
a{color:inherit;text-decoration:none}
.wrap{max-width:640px;margin:0 auto;padding:0 16px 48px}
header.top{background:#fff;border-bottom:1px solid #e5e8eb;position:sticky;top:0;z-index:5}
header.top .wrap{display:flex;align-items:center;height:54px;padding-bottom:0}
.brand{display:inline-flex;align-items:center;gap:8px;font-weight:800;font-size:17px;letter-spacing:-.03em}
.brand i{display:inline-flex;width:28px;height:28px;border-radius:9px;background:#3182f6;color:#fff;font-style:normal;font-size:12px;font-weight:800;align-items:center;justify-content:center}
nav.crumb{font-size:12.5px;color:#8b95a1;padding:14px 0 6px}
nav.crumb a{color:#4e5968}
nav.crumb strong{color:#3182f6;font-weight:700}
h1{font-size:24px;line-height:1.32;font-weight:800;letter-spacing:-.04em;margin:8px 0 6px}
.lead{margin:0 0 14px;font-size:14px;color:#4e5968}
.lead b{color:#3182f6}
.banner{display:flex;align-items:center;justify-content:space-between;gap:12px;background:#e8f3ff;border-radius:16px;padding:14px 16px;margin:0 0 16px}
.banner p{margin:0;font-size:13.5px;font-weight:600;color:#1b64da;line-height:1.45}
.banner a{flex:0 0 auto;background:#3182f6;color:#fff;font-weight:700;font-size:13px;padding:10px 14px;border-radius:12px;white-space:nowrap}
ol.jobs{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:10px}
li.card{background:#fff;border-radius:18px;padding:16px 16px 14px;box-shadow:0 2px 12px rgba(0,27,55,.05)}
.badges{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:8px}
.badge{font-size:11.5px;font-weight:700;padding:4px 8px;border-radius:8px;background:#f2f4f6;color:#4e5968}
.badge.dday.urgent{background:#fee8e9;color:#d22030}
.badge.dday.soon{background:#fff3d6;color:#b76a00}
.badge.dday.normal{background:#e8f3ff;color:#1b64da}
.badge.dday.always{background:#e6f9f3;color:#00876a}
.badge.sport{background:#e8f3ff;color:#1b64da}
li.card h2{font-size:16px;line-height:1.4;font-weight:700;letter-spacing:-.03em;margin:0 0 4px}
.meta{margin:0 0 10px;font-size:13px;color:#4e5968}
dl.info{margin:0 0 12px;display:grid;grid-template-columns:44px 1fr;row-gap:4px;column-gap:8px;font-size:13px}
dl.info dt{color:#8b95a1;font-weight:600}
dl.info dd{margin:0;color:#191f28}
.actions{display:flex;gap:8px}
.actions a{flex:1;text-align:center;font-size:13.5px;font-weight:700;padding:11px 8px;border-radius:12px}
.actions a.primary{background:#3182f6;color:#fff}
.actions a.ghost{background:#f2f4f6;color:#4e5968}
.more{font-size:13px;color:#4e5968;text-align:center;padding:10px 0 0}
section.related{margin-top:26px}
section.related h2,section.hub h2{font-size:15px;font-weight:800;letter-spacing:-.03em;margin:0 0 10px}
.chips{display:flex;flex-wrap:wrap;gap:8px}
.chips a{background:#fff;border:1px solid #e5e8eb;border-radius:12px;padding:9px 12px;font-size:13px;font-weight:600;color:#333d4b}
.chips a small{color:#8b95a1;font-weight:600;margin-left:4px}
.chips a.on{background:#3182f6;border-color:#3182f6;color:#fff}
.chips a.on small{color:#d9e9ff}
section.notice{margin-top:26px;background:#f9fafb;border:1px solid #e5e8eb;border-radius:14px;padding:14px 16px;font-size:12.5px;color:#4e5968;line-height:1.6}
footer{margin-top:24px;text-align:center;font-size:12px;color:#8b95a1;line-height:1.8}
footer a{text-decoration:underline}
section.hub{margin-top:8px}
section.hub .reg{font-size:14px;font-weight:800;margin:20px 0 8px;letter-spacing:-.03em}
section.hub .reg small{font-weight:600;color:#8b95a1;font-size:12px;margin-left:4px}
""".strip()


def jsonld(obj) -> str:
    s = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return s.replace("</", "<\\/")


def render_page(region, sport, jobs, base_url, updated_at, siblings_region, siblings_sport, total_in_region):
    """지역×종목 페이지 HTML 한 장.

    region: {"key","label"} / sport: SPORTS 항목 튜플 / jobs: 마감임박순 정렬된 공고 목록
    siblings_region: [(slug, sport_label, count)] — 같은 지역의 다른 종목(이 페이지 포함)
    siblings_sport:  [(slug, region_label, count)] — 같은 종목의 다른 지역(이 페이지 포함)
    """
    r_key, r_label = region["key"], region["label"]
    sp_key, sp_label, sp_noun = sport[0], sport[1], sport[2]
    slug = r_key + "-" + sp_key
    n = len(jobs)
    shown = jobs[:30]
    extra = n - len(shown)
    updated_short = updated_at[:10] if updated_at else ""
    url = base_url + SEO_PATH + slug + ".html"
    title = "%s %s %d건 | %s" % (r_label, sp_noun, n, SITE_NAME)
    desc = "%s 기준 %s %s %d건을 마감임박순으로 모았어요. 급여·마감·접수처를 한눈에 보고 원문 공고로 바로 지원하세요." % (
        updated_short, r_label, sp_noun, n)

    out = []
    a = out.append
    a('<!DOCTYPE html>')
    a('<html lang="ko">')
    a('<head>')
    a('<meta charset="utf-8">')
    a('<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">')
    a('<title>%s</title>' % esc(title))
    a('<meta name="description" content="%s">' % esc(desc))
    a('<meta name="robots" content="index,follow">')
    a('<link rel="canonical" href="%s">' % esc(url))
    a('<meta property="og:type" content="website">')
    a('<meta property="og:site_name" content="%s">' % esc(SITE_NAME))
    a('<meta property="og:locale" content="ko_KR">')
    a('<meta property="og:title" content="%s">' % esc(title))
    a('<meta property="og:description" content="%s">' % esc(desc))
    a('<meta property="og:url" content="%s">' % esc(url))
    a('<meta property="og:image" content="%s/tax/og-image.png">' % esc(base_url))
    a('<meta name="twitter:card" content="summary_large_image">')
    a('<meta name="theme-color" content="#3182f6">')
    a('<link rel="icon" type="image/png" sizes="192x192" href="../icon-192.png">')
    a('<link rel="apple-touch-icon" sizes="180x180" href="../apple-touch-icon.png">')
    a('<link rel="manifest" href="../manifest.webmanifest">')
    a('<style>%s</style>' % CSS)

    # 구조화 데이터: 빵부스러기 + 공고 목록(ItemList)
    crumbs = [
        {"@type": "ListItem", "position": 1, "name": SITE_NAME, "item": base_url + "/tax/"},
        {"@type": "ListItem", "position": 2, "name": "지역·종목별 공고", "item": base_url + SEO_PATH + "index.html"},
        {"@type": "ListItem", "position": 3, "name": r_label, "item": url},
        {"@type": "ListItem", "position": 4, "name": sp_label},
    ]
    items = []
    for i, j in enumerate(shown[:20]):
        ext = safe_url(j.get("url"))
        it = {"@type": "ListItem", "position": i + 1, "name": str(j.get("title") or "")}
        if ext:
            it["url"] = ext
        items.append(it)
    ld1 = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": crumbs}
    ld2 = {"@context": "https://schema.org", "@type": "ItemList", "name": title,
           "numberOfItems": n, "itemListElement": items}
    a('<script type="application/ld+json">%s</script>' % jsonld(ld1))
    a('<script type="application/ld+json">%s</script>' % jsonld(ld2))
    a('</head>')
    a('<body>')
    a('<header class="top"><div class="wrap"><a class="brand" href="../index.html"><i>FJ</i>%s</a></div></header>' % esc(SITE_NAME))
    a('<div class="wrap">')
    a('<nav class="crumb" aria-label="breadcrumb"><a href="../index.html">%s</a> › <a href="index.html">지역·종목별 공고</a> › <a href="#related">%s</a> › <strong>%s</strong></nav>' % (esc(SITE_NAME), esc(r_label), esc(sp_label)))
    a('<h1>%s %s</h1>' % (esc(r_label), esc(sp_noun)))
    a('<p class="lead"><b>%d건</b> · %s 기준 · 마감임박순</p>' % (n, esc(updated_short)))
    a('<div class="banner"><p>%s 전체 공고 %d건을<br>지역·종목 필터로 바로 볼 수 있어요.</p><a href="../index.html">전체 공고 보기 →</a></div>' % (esc(SITE_NAME), total_in_region))

    a('<ol class="jobs">')
    for j in shown:
        dd = j["_dday"]
        title_j = str(j.get("title") or "(제목 없음)")
        org = str(j.get("org") or "")
        area = str(j.get("area") or r_label)
        typ = str(j.get("type") or "")
        pay = str(j.get("pay") or "").strip() or "공고문 참고"
        deadline = str(j.get("deadline") or "").strip()
        apply_ = str(j.get("apply") or "").strip()
        if len(apply_) > 70:
            apply_ = apply_[:68].rstrip() + "…"
        ext = safe_url(j.get("url"))
        jid = str(j.get("id") or "")

        a('<li class="card">')
        badges = []
        if dd[1]:
            badges.append('<span class="badge dday %s">%s</span>' % (dd[2], esc(dd[1])))
        badges.append('<span class="badge sport">%s</span>' % esc(sp_label))
        if typ:
            badges.append('<span class="badge">%s</span>' % esc(typ))
        a('<div class="badges">%s</div>' % "".join(badges))
        a('<h2>%s</h2>' % esc(title_j))
        meta = " · ".join([x for x in [area, org] if x])
        if meta:
            a('<p class="meta">%s</p>' % esc(meta))
        a('<dl class="info">')
        a('<dt>급여</dt><dd>%s</dd>' % esc(pay))
        if deadline:
            a('<dt>마감</dt><dd>%s</dd>' % esc(deadline))
        if apply_:
            a('<dt>접수</dt><dd>%s</dd>' % esc(apply_))
        days = str(j.get("days") or "").strip()
        if days:
            if len(days) > 70:
                days = days[:68].rstrip() + "…"
            a('<dt>요일</dt><dd>%s</dd>' % esc(days))
        a('</dl>')
        acts = []
        if jid:
            acts.append('<a class="primary" href="../index.html?job=%s">요약 보기</a>' % esc(jid))
        if ext:
            acts.append('<a class="ghost" href="%s" target="_blank" rel="noopener nofollow">원문 보기 →</a>' % esc(ext))
        if acts:
            a('<div class="actions">%s</div>' % "".join(acts))
        a('</li>')
    a('</ol>')
    if extra > 0:
        a('<p class="more">…외 %d건은 <a href="../index.html" style="color:#3182f6;font-weight:700">%s</a>에서 마감임박순으로 모두 볼 수 있어요.</p>' % (extra, esc(SITE_NAME)))

    # 내부 링크: 같은 지역의 다른 종목 / 같은 종목의 다른 지역
    a('<section class="related" id="related">')
    a('<h2>%s 다른 종목 공고</h2>' % esc(r_label))
    a('<div class="chips">')
    for (s2, lbl2, c2) in siblings_region:
        cls = ' class="on"' if s2 == slug else ''
        a('<a%s href="%s.html">%s<small>%d</small></a>' % (cls, esc(s2), esc(lbl2), c2))
    a('</div>')
    a('<h2 style="margin-top:20px">%s 다른 지역 공고</h2>' % esc(sp_label))
    a('<div class="chips">')
    for (s2, lbl2, c2) in siblings_sport:
        cls = ' class="on"' if s2 == slug else ''
        a('<a%s href="%s.html">%s<small>%d</small></a>' % (cls, esc(s2), esc(lbl2), c2))
    a('</div>')
    a('</section>')

    a('<section class="notice">이 페이지의 공고는 각 시·도교육청과 기관이 공개한 채용공고를 <b>하루 3번(08:30·12:30·18:30)</b> 자동으로 모은 것입니다. '
      '지원 조건·급여·마감은 반드시 <b>원문 공고</b>에서 확인하세요. 마감이 지난 공고는 이 목록에서 빠집니다.</section>')
    a('<footer>%s (FreeJobs) · <a href="../privacy.html">개인정보처리방침</a><br>현직 강사가 직접 만들고 직접 씁니다.</footer>' % esc(SITE_NAME))
    a('</div>')
    a('</body>')
    a('</html>')
    return "\n".join(out) + "\n"


def _chips(links):
    parts = ['<div class="chips">']
    for href, label, count in links:
        parts.append('<a href="%s">%s<small>%d</small></a>' % (esc(href), esc(label), count))
    parts.append('</div>')
    return "".join(parts)


def render_hub(pages, units, base_url, updated_at):
    """tax/seo/index.html — 모든 지역×종목 페이지로 가는 목차(크롤링 통로)."""
    updated_short = updated_at[:10] if updated_at else ""
    url = base_url + SEO_PATH + "index.html"
    by_region = {}
    for p in pages:
        by_region.setdefault(p["region_key"], []).append(p)
    total_jobs = sum(p["count"] for p in pages)

    out = []
    a = out.append
    a('<!DOCTYPE html>')
    a('<html lang="ko">')
    a('<head>')
    a('<meta charset="utf-8">')
    a('<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">')
    a('<title>지역·종목별 강사 채용공고 | %s</title>' % esc(SITE_NAME))
    a('<meta name="description" content="%s 기준 전국 시·도·시·군·구별 배드민턴·체육·컴퓨터·놀이체육 등 방과후·강사 채용공고를 종목별로 모아 보세요.">' % esc(updated_short))
    a('<meta name="robots" content="index,follow">')
    a('<link rel="canonical" href="%s">' % esc(url))
    a('<meta property="og:title" content="지역·종목별 강사 채용공고 | %s">' % esc(SITE_NAME))
    a('<meta property="og:description" content="%s">' % esc(SITE_DESC))
    a('<meta property="og:url" content="%s">' % esc(url))
    a('<meta property="og:image" content="%s/tax/og-image.png">' % esc(base_url))
    a('<meta name="theme-color" content="#3182f6">')
    a('<link rel="icon" type="image/png" sizes="192x192" href="../icon-192.png">')
    a('<style>%s</style>' % CSS)
    a('</head>')
    a('<body>')
    a('<header class="top"><div class="wrap"><a class="brand" href="../index.html"><i>FJ</i>%s</a></div></header>' % esc(SITE_NAME))
    a('<div class="wrap">')
    a('<nav class="crumb" aria-label="breadcrumb"><a href="../index.html">%s</a> › <strong>지역·종목별 공고</strong></nav>' % esc(SITE_NAME))
    a('<h1>지역·종목별 강사 채용공고</h1>')
    a('<p class="lead"><b>%d개</b> 조합 · 공고 <b>%d건</b> · %s 기준</p>' % (len(pages), total_jobs, esc(updated_short)))
    a('<div class="banner"><p>원하는 지역과 종목을 고르면<br>맞는 공고만 모아 볼 수 있어요.</p><a href="../index.html">전체 공고 보기 →</a></div>')

    a('<section class="hub">')
    for u in units:
        ps = by_region.get(u["key"])
        if not ps:
            continue
        ps = sorted(ps, key=lambda p: (p["sport_order"], p["sport_key"]))
        cnt = sum(p["count"] for p in ps)
        a('<div class="reg">%s<small>%d개 종목 · %d건</small></div>' % (esc(u["label"]), len(ps), cnt))
        a(_chips([(p["slug"] + ".html", p["sport_label"], p["count"]) for p in ps]))
    a('</section>')
    a('<footer>%s (FreeJobs) · <a href="../privacy.html">개인정보처리방침</a></footer>' % esc(SITE_NAME))
    a('</div>')
    a('</body>')
    a('</html>')
    return "\n".join(out) + "\n"


# ── sitemap.xml ───────────────────────────────────────────────────────────
def split_sitemap(xml_text):
    """기존 sitemap.xml → (머리말, [항목 xml 블록], 꼬리말). /tax/seo/ 항목은 뺀 목록을 돌려준다."""
    blocks = re.findall(r"[ \t]*<url>.*?</url>\n?", xml_text, flags=re.S)
    kept = []
    removed = 0
    for b in blocks:
        m = re.search(r"<loc>(.*?)</loc>", b)
        loc = m.group(1) if m else ""
        if SEO_PATH in loc:
            removed += 1
            continue
        kept.append(b.strip("\r\n").rstrip())
    head = xml_text[:xml_text.find("<url>")] if "<url>" in xml_text else None
    if head is None:
        head = xml_text.split("</urlset>")[0]
    head = head.rstrip() + "\n" if head.strip() else head
    return head, kept, removed


def build_sitemap(xml_text, pages, base_url, lastmod):
    head, kept, removed = split_sitemap(xml_text)
    new_blocks = []
    # 허브 + 조합 페이지
    entries = [(base_url + SEO_PATH + "index.html", "0.4")] + [
        (base_url + SEO_PATH + p["slug"] + ".html", "0.6") for p in sorted(pages, key=lambda p: p["slug"])
    ]
    for loc, pr in entries:
        new_blocks.append(
            '  <url>\n    <loc>%s</loc>\n    <lastmod>%s</lastmod>\n    <changefreq>daily</changefreq>\n    <priority>%s</priority>\n  </url>'
            % (esc(loc), esc(lastmod), pr))
    body = "\n".join(kept + new_blocks)
    out = head + body + "\n</urlset>\n"
    return out, len(kept), len(new_blocks), removed


# ── main ──────────────────────────────────────────────────────────────────
def main(argv=None):
    ap = argparse.ArgumentParser(description="프리잡스 지역×종목 정적 SEO 랜딩페이지 생성기 (기본 dry-run)")
    ap.add_argument("--apply", action="store_true", help="실제로 tax/seo/*.html 생성 + sitemap.xml 갱신")
    ap.add_argument("--jobs", default=str(DEFAULT_JOBS), help="jobs.json 경로")
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR), help="출력 폴더 (기본 tax/seo)")
    ap.add_argument("--sitemap", default=str(DEFAULT_SITEMAP), help="sitemap.xml 경로")
    ap.add_argument("--base-url", default=DEFAULT_BASE_URL, help="사이트 기본 URL")
    ap.add_argument("--print-sample", nargs="?", const="seoul-dobong-badminton", default=None,
                    help="이 slug 의 페이지 HTML 전체를 출력(파일은 쓰지 않음)")
    ap.add_argument("--max-per-page", type=int, default=30, help="페이지당 표시 공고 수(기본 30)")
    ap.add_argument("--min-jobs", type=int, default=1, help="이 건수 이상인 조합만 페이지 생성(기본 1)")
    args = ap.parse_args(argv)

    base_url = args.base_url.rstrip("/")
    jobs_path = Path(args.jobs)
    out_dir = Path(args.out_dir)
    sitemap_path = Path(args.sitemap)

    if not jobs_path.exists():
        print("[오류] jobs.json 이 없습니다: %s" % jobs_path, file=sys.stderr)
        return 2

    jobs, updated_at, base_date = load_jobs(jobs_path)
    units = build_region_units(jobs)
    groups, active, expired = collect_groups(jobs, units, base_date)

    # 페이지 목록 만들기
    unit_by_key = {u["key"]: u for u in units}
    sport_by_key = {s[0]: s for s in SPORTS}
    sport_order = {s[0]: i for i, s in enumerate(SPORTS)}
    pages = []
    seen_slugs = {}
    for (r_key, sp_key), lst in groups.items():
        if len(lst) < max(1, args.min_jobs):
            continue
        slug = r_key + "-" + sp_key
        if not slugify_ok(slug):
            raise SystemExit("[오류] 잘못된 slug: %r" % slug)
        if slug in seen_slugs:
            raise SystemExit("[오류] slug 충돌: %s" % slug)
        seen_slugs[slug] = 1
        pages.append({
            "slug": slug, "region_key": r_key, "region_label": unit_by_key[r_key]["label"],
            "sport_key": sp_key, "sport_label": sport_by_key[sp_key][1], "sport_order": sport_order[sp_key],
            "count": len(lst), "jobs": lst,
        })
    pages.sort(key=lambda p: p["slug"])

    # 지역별 전체 활성 공고 수(배너 문구용)
    region_totals = {}
    for r_key in unit_by_key:
        u = unit_by_key[r_key]
        region_totals[r_key] = sum(1 for j in active if u["match"](j))

    # 같은 지역 / 같은 종목 형제 링크
    by_region = {}
    by_sport = {}
    for p in pages:
        by_region.setdefault(p["region_key"], []).append(p)
        by_sport.setdefault(p["sport_key"], []).append(p)

    rendered = {}
    for p in pages:
        sib_r = sorted(by_region[p["region_key"]], key=lambda x: x["sport_order"])
        sib_s = sorted(by_sport[p["sport_key"]], key=lambda x: (-x["count"], x["slug"]))[:13]
        rendered[p["slug"]] = render_page(
            unit_by_key[p["region_key"]], sport_by_key[p["sport_key"]], p["jobs"], base_url, updated_at,
            [(x["slug"], x["sport_label"], x["count"]) for x in sib_r],
            [(x["slug"], x["region_label"], x["count"]) for x in sib_s],
            region_totals[p["region_key"]],
        )
    hub_html = render_hub(pages, units, base_url, updated_at)

    # sitemap
    lastmod = updated_at[:10] if updated_at else base_date.isoformat()
    if sitemap_path.exists():
        xml_text = sitemap_path.read_text(encoding="utf-8")
        new_xml, kept_n, new_n, removed_n = build_sitemap(xml_text, pages, base_url, lastmod)
    else:
        new_xml, kept_n, new_n, removed_n = build_sitemap(
            '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n</urlset>\n',
            pages, base_url, lastmod)

    counts_per_page = sorted(p["count"] for p in pages) or [0]
    total_bytes = sum(len(h.encode("utf-8")) for h in rendered.values()) + len(hub_html.encode("utf-8"))
    sido_n = sum(1 for u in units if u["kind"] == "sido")
    dist_n = sum(1 for u in units if u["kind"] == "district")

    # ── 요약 출력 ──
    print("=== 프리잡스 SEO 랜딩페이지 빌드 (%s) ===" % ("APPLY" if args.apply else "DRY-RUN — 파일을 쓰지 않습니다"))
    print("jobs.json: %s" % jobs_path)
    print("기준: updatedAt %s · 공고 %d건 (마감 지남 제외 %d건 → 대상 %d건)" % (updated_at, len(jobs), expired, len(active)))
    print("지역 단위: %d개 (시·도 %d + 자치구·시 %d) / 종목 단위: %d개 / 조합 후보 %d개" % (
        len(units), sido_n, dist_n, len(SPORTS), len(units) * len(SPORTS)))
    print("페이지: 공고 %d건 이상 조합 %d개 (후보 %d개 중 %.1f%%)" % (args.min_jobs, len(pages), len(units) * len(SPORTS), 100.0 * len(pages) / max(1, len(units) * len(SPORTS))))
    print("  페이지당 공고 수: 평균 %.1f · 중앙값 %d · 최대 %d" % (
        (sum(counts_per_page) / float(len(counts_per_page))), counts_per_page[len(counts_per_page) // 2], max(counts_per_page)))
    print("  예상 용량: %.1f KB (평균 %.1f KB/페이지, 허브 포함)" % (total_bytes / 1024.0, total_bytes / 1024.0 / (len(pages) + 1)))
    print("sitemap.xml: 기존 유지 %d개 + 새로 쓸 /tax/seo/ 항목 %d개 (옛 /tax/seo/ 항목 %d개 교체)" % (kept_n, new_n, removed_n))

    # 지역별·종목별 페이지 수
    print("\n[지역별 페이지 수]")
    for u in units:
        ps = by_region.get(u["key"], [])
        if ps and u["kind"] == "sido":
            print("  %-10s %2d개 종목 · 합계 %3d건 (활성 공고 %d건)" % (u["short"], len(ps), sum(p["count"] for p in ps), region_totals[u["key"]]))
    print("  ... 자치구·시 %d곳(서울 25개 자치구 전부 + 비서울 공고 20건 이상 지역)" % dist_n)
    print("\n[종목별 페이지 수]")
    for s in SPORTS:
        ps = by_sport.get(s[0], [])
        print("  %-12s %3d개 지역 · 합계 %4d건" % (s[1], len(ps), sum(p["count"] for p in ps)))

    # ── 샘플 ──
    sample_slug = None
    if args.print_sample:
        if args.print_sample in rendered:
            sample_slug = args.print_sample
        else:
            print("\n[알림] 샘플 %r 페이지가 없습니다. 있는 slug 예: %s" % (args.print_sample, ", ".join(p["slug"] for p in pages[:5])), file=sys.stderr)
    else:
        for cand in ("seoul-dobong-badminton", "seoul-badminton", "gyeonggi-badminton"):
            if cand in rendered:
                sample_slug = cand
                break
        if sample_slug is None and pages:
            sample_slug = pages[0]["slug"]

    if sample_slug:
        p = next(x for x in pages if x["slug"] == sample_slug)
        print("\n[샘플 페이지] %s → %s/%s%s.html (%d건, %.1f KB)" % (
            sample_slug, base_url, SEO_PATH.lstrip("/"), sample_slug, p["count"], len(rendered[sample_slug].encode("utf-8")) / 1024.0))
        print("  <title> %s %s %d건 | %s" % (p["region_label"], sport_by_key[p["sport_key"]][2], p["count"], SITE_NAME))
        print("  H1      %s %s" % (p["region_label"], sport_by_key[p["sport_key"]][2]))
        for i, j in enumerate(p["jobs"][:3]):
            print("  카드%d   [%s] %s · %s · 마감 %s" % (i + 1, j["_dday"][1] or "-", j.get("title", ""), j.get("area", ""), j.get("deadline", "")))
        if args.print_sample:
            print("\n--- HTML ---")
            print(rendered[sample_slug])

    if args.apply:
        out_dir.mkdir(parents=True, exist_ok=True)
        # 옛 /tax/seo/ 페이지 중 이번에 없는 것 정리(멱등)
        want = set(p["slug"] + ".html" for p in pages) | {"index.html"}
        removed_files = 0
        for f in out_dir.glob("*.html"):
            if f.name not in want:
                f.unlink()
                removed_files += 1
        for slug, doc in rendered.items():
            (out_dir / (slug + ".html")).write_text(doc, encoding="utf-8")
        (out_dir / "index.html").write_text(hub_html, encoding="utf-8")
        sitemap_path.write_text(new_xml, encoding="utf-8")
        print("\n[APPLY] %s 에 %d개 페이지 + index.html 저장 · 옛 파일 %d개 삭제 · sitemap.xml 갱신(%d개 URL)" % (
            out_dir, len(rendered), removed_files, kept_n + new_n))
    else:
        print("\n(DRY-RUN) 파일을 쓰지 않았습니다. 실제로 만들려면 --apply 를 붙여 다시 실행하세요.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
