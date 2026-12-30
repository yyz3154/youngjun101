#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tax/jobs.json 의 깨진 `days`(운영 요일·시간) 값을 보정하는 일회성 도구.

배경
----
2026-12-31 이전 수집기의 `extract_days()` 는 요일 구분자로 `· , /` 만 인정해서
`화~목 7,8교시 (14:25~15:50)` 같은 흔한 표기를 놓쳤고, 그러면 마지막 폴백이
시간대 앞 15자·뒤 8자를 그냥 잘라내 `록 1 화~목 7,8교시 …` / `고 1 당구 …` 처럼
앞뒤가 잘린 `days` 를 만들었다. (P0 커밋에서 파서 자체는 고쳤지만 그 전에
저장된 행은 jobs.json 미수정 원칙상 그대로 남아 있다.)

이 스크립트는 저장된 `days` 문자열에 **고쳐진 `extract_days()` 를 다시 돌려**
깨끗하게 다시 뽑을 수 있는 행만 골라 바꾼다.

안전 규칙
---------
1. 기본은 **dry-run** — 파일을 쓰지 않고 결과 요약만 출력한다.
   실제 수정은 `--apply` 를 줬을 때만.
2. 후보 조건을 모두 만족해야 바꾼다.
   - 기존 값에 손상 신호가 있을 것 (`detect_damage`)
     (단어 중간 시작, 잘린 금액 `40,`, 잘린 시간 `~14`, 괄호 불일치, 구두점 시작 등)
   - 새 `extract_days()` 결과가 비어 있지 않고 기존 값과 다를 것
   - 새 결과가 `looks_clean()` 검사를 통과할 것
     (괄호 균형, ` / ` 중복·빈 항목 없음, 잘린 시간·금액 없음, 각 항목이 요일/주N 로 시작, 시간 표기 포함)
3. 교체 대상이 아닌 행은 그대로 둔다. (re-extract 결과가 비어 있거나,
   깨끗하지 않거나, 이미 정상인 값)
4. `tax/jobs.json` 의 다른 키(`latestAppVersion`, `updateMessage`, `updatedAt`,
   각 공고의 다른 필드)는 건드리지 않는다. `jobs[].days` 문자열만 바꾼다.

사용
----
    # 기본 dry-run (저장소 루트에서)
    python3 scripts/jobs_updater/repair_days.py
    # 실제 적용
    python3 scripts/jobs_updater/repair_days.py --apply
    # 다른 파일 지정
    python3 scripts/jobs_updater/repair_days.py --file path/to/jobs.json
    # 바꿀 값 미리 보기 (최대 N건)
    python3 scripts/jobs_updater/repair_days.py --show 20
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.jobs_updater.textutil import extract_days  # noqa: E402

WEEKDAYS = "월화수목금토"
# 요일처럼 시작해도 되는 머리말 (항목 첫 글자 검사에서 허용)
SEG_START_OK = re.compile(r"^(?:주\s?\d|평일|매일|협의|시간|오전|오후)")

_CUT_AMOUNT = re.compile(r"\d,\s*(?:/|$)")
_SLASH_FRAG = re.compile(r" / ([가-힣]) \d")
_CUT_TIME_END = re.compile(r"\d{1,2}:\d{2}\s*[~∼\-–]\s*\d{1,2}$")
_ANY_CUT_TIME = re.compile(r"\d{1,2}:\d{2}\s*[~∼\-–]\s*\d{1,2}(?=$|[\s/)\]])")
_HAS_TIME = re.compile(r"\d{1,2}:\d{2}")
_MIDWORD_START = re.compile(r"^([가-힣])\s")


def detect_damage(s: str | None) -> list[str]:
    """기존 `days` 값에서 보이는 손상 신호 목록. 비어 있으면 정상으로 본다."""
    t = (s or "").strip()
    if not t:
        return []
    sig: list[str] = []
    m = _MIDWORD_START.match(t)
    # '록 1 …', '고 1 …', '스 수 …' 처럼 앞 글자가 잘린 경우.
    # '월 …', '주 6시간 …' 처럼 정상적으로 시작하는 한 글자(요일·'주')는 제외.
    if m and m.group(1) not in WEEKDAYS and m.group(1) != "주":
        sig.append("midword_start")
    if _CUT_AMOUNT.search(t):
        sig.append("cut_amount")
    m2 = _SLASH_FRAG.search(t)
    if m2 and m2.group(1) not in WEEKDAYS:
        sig.append("slash_fragment")
    if _CUT_TIME_END.search(t):
        sig.append("cut_time_end")
    if t[-1] in ",(:":
        sig.append("cut_end")
    if t.count("(") != t.count(")"):
        sig.append("unbalanced_paren")
    if t[0] in ".,)]":
        sig.append("punct_start")
    return sig


def looks_clean(s: str | None) -> bool:
    """새로 뽑은 `days` 가 사람이 읽기 깨끗한지 검사한다."""
    if not s or "\n" in s:
        return False
    if s.count("(") != s.count(")"):
        return False
    if " / / " in s or s.endswith(" /") or s.startswith(" /"):
        return False
    if re.search(r"\s\)", s) or re.search(r"\(\s", s):
        return False
    if _CUT_AMOUNT.search(s):
        return False
    if _CUT_TIME_END.search(s):
        return False
    if s[-1] in ",(":
        return False
    if not _HAS_TIME.search(s):
        return False
    for seg in s.split(" / "):
        seg = seg.strip()
        if not seg:
            return False
        if seg[0] not in WEEKDAYS and not SEG_START_OK.match(seg):
            return False
        if seg[-1] in ",·&/:-":
            return False
        if _ANY_CUT_TIME.search(seg):
            return False
    return True


def plan_repairs(jobs: list[dict]) -> list[dict]:
    """교체 후보 목록 [{id, old, new, signals}] 를 만든다."""
    out: list[dict] = []
    for j in jobs:
        old = j.get("days") or ""
        if not old.strip():
            continue
        sig = detect_damage(old)
        if not sig:
            continue
        new = extract_days(old)
        if not new or new == old:
            continue
        if not looks_clean(new):
            continue
        out.append({"id": str(j.get("id", "")), "old": old, "new": new, "signals": sig})
    return out


def summarize(jobs: list[dict]) -> dict:
    """dry-run 요약 통계."""
    with_days = [j for j in jobs if (j.get("days") or "").strip()]
    damaged = [j for j in with_days if detect_damage(j.get("days"))]
    cands = plan_repairs(jobs)
    cand_ids = {c["id"] for c in cands}
    reasons = {"empty_reextract": 0, "same": 0, "not_clean": 0}
    for j in damaged:
        if str(j.get("id", "")) in cand_ids:
            continue
        old = j.get("days") or ""
        new = extract_days(old)
        if not new:
            reasons["empty_reextract"] += 1
        elif new == old:
            reasons["same"] += 1
        else:
            reasons["not_clean"] += 1
    return {
        "total_jobs": len(jobs),
        "with_days": len(with_days),
        "damaged_detected": len(damaged),
        "repairable": len(cands),
        "unrepairable": reasons,
        "candidates": cands,
    }


def load_jobs(path: Path) -> tuple[dict, list[dict]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    jobs = data.get("jobs")
    if not isinstance(jobs, list):
        raise SystemExit("jobs.json 형식이 올바르지 않아요: jobs 배열이 없습니다")
    return data, jobs


def write_jobs_atomic(path: Path, data: dict) -> None:
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="tax/jobs.json 의 깨진 days 값 보정 (기본 dry-run)")
    ap.add_argument("--file", default=str(ROOT / "tax" / "jobs.json"), help="대상 jobs.json 경로")
    ap.add_argument("--apply", action="store_true", help="실제로 파일에 반영한다 (기본은 dry-run)")
    ap.add_argument("--show", type=int, default=10, help="바꿀 값 미리보기 건수 (0이면 생략)")
    args = ap.parse_args(argv)

    path = Path(args.file)
    if not path.is_file():
        print(f"파일을 찾을 수 없어요: {path}")
        return 2
    data, jobs = load_jobs(path)
    s = summarize(jobs)
    cands = s["candidates"]

    print("== repair_days.py (dry-run)" + ("" if not args.apply else "") + " ==")
    print(f"file={path}")
    print(f"총 공고 {s['total_jobs']}건 · days 값 있는 공고 {s['with_days']}건")
    print(f"손상 신호 감지 {s['damaged_detected']}건")
    print(f"  ├─ 교체 가능(깨끗하게 다시 뽑힘) {s['repairable']}건")
    print(f"  └─ 교체 보류 {s['damaged_detected'] - s['repairable']}건"
          f" (재추출 빈값 {s['unrepairable']['empty_reextract']}"
          f" · 기존과 동일 {s['unrepairable']['same']}"
          f" · 깨끗하지 않음 {s['unrepairable']['not_clean']})")

    if args.show > 0 and cands:
        print(f"\n-- 바꿀 값 미리보기 ({min(args.show, len(cands))}/{len(cands)}) --")
        for c in cands[: args.show]:
            print(f"[{c['id']}] ({','.join(c['signals'])})")
            print(f"  전: {c['old']}")
            print(f"  후: {c['new']}")

    if args.apply:
        if not cands:
            print("\n바꿀 값이 없어요 (파일을 건드리지 않았어요).")
            return 0
        by_id = {c["id"]: c for c in cands}
        for j in jobs:
            c = by_id.get(str(j.get("id", "")))
            if c and j.get("days") == c["old"]:
                j["days"] = c["new"]
        write_jobs_atomic(path, data)
        print(f"\nAPPLIED: {len(cands)}건의 days 를 바꿔 저장했어요 → {path}")
    else:
        print("\nDRY-RUN: 파일을 쓰지 않았어요. 실제 적용은 --apply 를 붙여 주세요.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
