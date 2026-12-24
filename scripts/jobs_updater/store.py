# -*- coding: utf-8 -*-
"""tax/jobs.json 읽기 · 정리(마감 지난 공고 삭제) · 병합 · 검증 · 저장."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
from collections import Counter

from .config import ALLOWED_SPORTS_SET, ALLOWED_TYPES, PRUNE_AFTER_DAYS

JOB_FIELDS = ("id", "region", "area", "sports", "type", "org", "title", "pay",
              "deadline", "apply", "url", "posted", "days", "lat", "lng")


def load_store(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def deadline_date(value: str | None) -> dt.date | None:
    """'2026-12-28 14:00' 또는 '2026-12-28' → date. '상시채용' 등은 None."""
    m = re.match(r"^\s*(\d{4})-(\d{2})-(\d{2})", value or "")
    if not m:
        return None
    try:
        return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def prune_expired(jobs: list[dict], today: dt.date) -> tuple[list[dict], list[dict]]:
    """마감일이 today - PRUNE_AFTER_DAYS 보다 이전인 공고를 뺀다."""
    cutoff = today - dt.timedelta(days=PRUNE_AFTER_DAYS)
    keep, removed = [], []
    for j in jobs:
        d = deadline_date(j.get("deadline"))
        if d is not None and d < cutoff:
            removed.append(j)
            continue
        keep.append(j)
    return keep, removed


def next_id_base(jobs: list[dict]) -> int:
    mx = 0
    for j in jobs:
        m = re.match(r"^j(\d+)$", str(j.get("id", "")))
        if m:
            mx = max(mx, int(m.group(1)))
    return mx


def _nurl(u: str) -> str:
    return (u or "").strip()


def existing_url_set(jobs: list[dict]) -> set[str]:
    return {_nurl(j.get("url", "")) for j in jobs if j.get("url")}


def existing_title_keys(jobs: list[dict]) -> set[tuple[str, str]]:
    """(기관, 제목) 정규화 키 — 같은 공고의 중복 등록 방지."""
    out = set()
    for j in jobs:
        out.add((_title_key(j.get("org", "")), _title_key(j.get("title", ""))))
    return out


def _title_key(s: str) -> str:
    s = re.sub(r"[\s\"'“”‘’\[\]()<>·•,.\-~]", "", s or "")
    return s.lower()


def dedupe_key(org: str, title: str) -> tuple[str, str]:
    return (_title_key(org), _title_key(title))


def merge_jobs(existing: list[dict], new_rows: list[dict], today: dt.date,
               run_at_kst: str, max_new: int | None = None) -> tuple[dict, dict]:
    """기존 + 신규 병합. 반환: (결과 통계, 새로 쓸 store dict 구성요소)."""
    kept, pruned = prune_expired(existing, today)

    urls = existing_url_set(kept)
    tkeys = existing_title_keys(kept)
    base = next_id_base(kept)

    accepted, rejected = [], []
    for r in new_rows:
        u = _nurl(r.get("url", ""))
        if not u:
            rejected.append((r, "url 없음"))
            continue
        if u in urls:
            rejected.append((r, "이미 있는 URL"))
            continue
        tk = dedupe_key(r.get("org", ""), r.get("title", ""))
        if tk in tkeys:
            rejected.append((r, "같은 기관·제목 중복"))
            continue
        if max_new is not None and len(accepted) >= max_new:
            rejected.append((r, "이번 실행 최대 건수 초과"))
            continue
        urls.add(u)
        tkeys.add(tk)
        accepted.append(r)

    new_objs = []
    for i, r in enumerate(accepted):
        obj = {
            "id": f"j{base + 1 + i}",
            "region": r["region"],
            "area": r["area"],
            "sports": list(r["sports"]),
            "type": r["type"],
            "org": r["org"],
            "title": r["title"],
            "pay": r["pay"],
            "deadline": r["deadline"],
            "apply": r["apply"],
            "url": r["url"],
            "posted": r.get("posted") or today.isoformat(),
            "days": r.get("days", ""),
            "lat": round(float(r["lat"]), 5),
            "lng": round(float(r["lng"]), 5),
        }
        new_objs.append({k: obj[k] for k in JOB_FIELDS})

    all_jobs = [{k: j.get(k) for k in JOB_FIELDS} for j in kept] + new_objs
    all_jobs.sort(key=lambda j: (j.get("posted") or "", int(re.sub(r"\D", "", j["id"]) or 0)), reverse=True)

    stats = {
        "before_total": len(existing),
        "pruned": len(pruned),
        "accepted_new": len(new_objs),
        "rejected": [(r.get("url"), why) for r, why in rejected],
        "after_total": len(all_jobs),
        "new_by_region": dict(Counter(j["region"] for j in new_objs)),
    }
    return stats, {"jobs": all_jobs, "new_objs": new_objs}


def validate_jobs(jobs: list[dict], new_objs: list[dict], existing_urls: set[str],
                  today: dt.date) -> list[str]:
    """문제 목록 반환 (빈 리스트 = 통과)."""
    errs: list[str] = []
    seen_urls: set[str] = set()
    for j in new_objs:
        if not j.get("sports"):
            errs.append(f"{j['id']}: sports 비어 있음")
        bad = [s for s in j.get("sports", []) if s not in ALLOWED_SPORTS_SET]
        if bad:
            errs.append(f"{j['id']}: 허용되지 않은 종목 라벨 {bad}")
        if j.get("type") not in ALLOWED_TYPES:
            errs.append(f"{j['id']}: 알 수 없는 유형 {j.get('type')!r}")
        if re.search(r"cafe\.naver\.com|cafe\.daum\.net|blog\.naver\.com", j.get("url", "")):
            errs.append(f"{j['id']}: 카페/블로그 URL {j['url']}")
        if j["url"] in existing_urls:
            errs.append(f"{j['id']}: 기존 URL 과 중복 {j['url']}")
        if j["url"] in seen_urls:
            errs.append(f"{j['id']}: 신규 URL 중복 {j['url']}")
        seen_urls.add(j["url"])
        try:
            lat, lng = float(j["lat"]), float(j["lng"])
            if not (-90 <= lat <= 90 and -180 <= lng <= 180):
                errs.append(f"{j['id']}: 좌표 범위 이상 {lat},{lng}")
        except Exception:  # noqa: BLE001
            errs.append(f"{j['id']}: 좌표 없음")
        dl = j.get("deadline") or ""
        if dl != "상시채용":
            d = deadline_date(dl)
            if d is None:
                errs.append(f"{j['id']}: 마감일 형식 이상 {dl!r}")
            elif d < today:
                errs.append(f"{j['id']}: 이미 마감된 공고 {dl}")
        for f in ("region", "area", "org", "title", "pay", "apply"):
            if not j.get(f):
                errs.append(f"{j['id']}: {f} 비어 있음")
    # 전체 데이터 방어 검사
    for j in jobs:
        if re.search(r"cafe\.naver\.com|cafe\.daum\.net|blog\.naver\.com", j.get("url") or ""):
            errs.append(f"{j['id']}: 카페/블로그 URL {j['url']}")
    return errs


def build_store(store: dict, jobs: list[dict], run_at_kst: str) -> dict:
    """최상위 메타(latestAppVersion·updateMessage 등)는 그대로 보존한다."""
    out = dict(store)  # 기존 키 순서·기타 키 보존
    out["updatedAt"] = run_at_kst
    out["latestAppVersion"] = store.get("latestAppVersion")
    out["updateMessage"] = store.get("updateMessage")
    out["jobs"] = jobs
    return out


def write_store(path: str, store: dict) -> bool:
    """내용이 기존과 다를 때만 원자적으로 저장."""
    text = json.dumps(store, ensure_ascii=False, indent=2) + "\n"
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return False
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)
    return True
