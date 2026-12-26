# -*- coding: utf-8 -*-
"""좌표(lat/lng) 결정 — 외부 API 키 없이 기존 jobs.json 만 이용한다.

1순위: 같은 (기관, 지역)의 기존 공고 좌표 재사용
2순위: 같은 (기관, 시·도)에 기존 좌표가 하나뿐이면 그 좌표
2.5순위: geo_seed.json (2026-12-25 연구 단계에서 지오코딩해 둔 기관→지역·좌표, 추가 10개 시·도용)
3순위: 지역(시·군·구) 중심 = 그 지역 기존 공고들의 중앙값
4순위: 시·도 중심
"""
from __future__ import annotations

import collections
import json
import re
import statistics
from pathlib import Path

_SEED_PATH = Path(__file__).with_name("geo_seed.json")
_seed: dict | None = None


def geo_seed() -> dict:
    """추가 10개 시·도 기관의 지역·좌표 시드 (런타임 외부 지오코딩 없음)."""
    global _seed
    if _seed is None:
        try:
            _seed = json.loads(_SEED_PATH.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            _seed = {}
    return _seed


def seed_entry(region: str, org: str) -> dict | None:
    return geo_seed().get(f"{(region or '').strip()}|{_norm_org(org)}")


def _norm_org(org: str) -> str:
    s = re.sub(r"\s+", " ", (org or "")).strip()
    s = re.sub(r"^[\[\(（【][^\]\)）】]*[\]\)）】]\s*", "", s)
    s = re.sub(r"\s*[\[\(（【][^\]\)）】]*[\]\)）】]\s*$", "", s)
    return s


def _norm_area(area: str) -> str:
    return re.sub(r"\s+", " ", (area or "")).strip()


def _median(vals: list[float]) -> float:
    return round(float(statistics.median(vals)), 5)


class Geocoder:
    def __init__(self, existing_jobs: list[dict]):
        ex: dict[tuple[str, str], collections.Counter] = collections.defaultdict(collections.Counter)
        org_region: dict[tuple[str, str], collections.Counter] = collections.defaultdict(collections.Counter)
        area_pts: dict[str, list[tuple[float, float]]] = collections.defaultdict(list)
        region_pts: dict[str, list[tuple[float, float]]] = collections.defaultdict(list)
        for j in existing_jobs:
            try:
                lat, lng = float(j.get("lat")), float(j.get("lng"))
            except (TypeError, ValueError):
                continue
            if not (-90 <= lat <= 90 and -180 <= lng <= 180) or (lat == 0 and lng == 0):
                continue
            org = _norm_org(j.get("org", ""))
            area = _norm_area(j.get("area", ""))
            region = (j.get("region") or "").strip()
            key = (org, area)
            ex[key][(round(lat, 5), round(lng, 5))] += 1
            if region:
                org_region[(org, region)][(round(lat, 5), round(lng, 5))] += 1
            if area:
                area_pts[area].append((lat, lng))
            if region:
                region_pts[region].append((lat, lng))
        self.exact = {k: v.most_common(1)[0][0] for k, v in ex.items()}
        self.org_region = {k: v.most_common(1)[0][0] for k, v in org_region.items() if len(v) == 1}
        self.area_center = {
            a: (_median([p[0] for p in pts]), _median([p[1] for p in pts]))
            for a, pts in area_pts.items()
        }
        self.region_center = {
            r: (_median([p[0] for p in pts]), _median([p[1] for p in pts]))
            for r, pts in region_pts.items()
        }
        self._area_keys = sorted(self.area_center.keys(), key=len, reverse=True)

    def _area_lookup(self, area: str) -> tuple[float, float] | None:
        if not area:
            return None
        if area in self.area_center:
            return self.area_center[area]
        # 세부 구가 빠진 지역명 → 그 지역으로 시작하는 기존 지역들의 중앙값
        hits = [self.area_center[k] for k in self._area_keys if k.startswith(area + " ") or area.startswith(k + " ")]
        if hits:
            return (_median([h[0] for h in hits]), _median([h[1] for h in hits]))
        return None

    def resolve(self, org: str, area: str, region: str) -> tuple[float, float, str]:
        org = _norm_org(org)
        area = _norm_area(area)
        region = (region or "").strip()
        hit = self.exact.get((org, area))
        if hit:
            return hit[0], hit[1], "org-area"
        hit = self.org_region.get((org, region))
        if hit:
            return hit[0], hit[1], "org-region"
        sd = seed_entry(region, org)
        if sd and sd.get("lat") is not None:
            return float(sd["lat"]), float(sd["lng"]), "seed"
        hit = self._area_lookup(area)
        if hit:
            return hit[0], hit[1], "area"
        hit = self.region_center.get(region)
        if hit:
            return hit[0], hit[1], "region"
        return 36.0, 127.7, "default"  # 대한민국 중심 (기존 데이터가 전혀 없을 때만)
