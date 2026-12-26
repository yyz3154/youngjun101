#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""프리잡스 채용공고 자동 수집기 — GitHub Actions 에서 하루 3번 실행된다.

사용 예:
    python scripts/jobs_updater/update_jobs.py --dry-run          # jobs.json 은 안 건드리고 결과만 확인
    python scripts/jobs_updater/update_jobs.py                    # 실제로 tax/jobs.json 갱신
    python scripts/jobs_updater/update_jobs.py --probe            # 포털 16곳 접속 가능 여부만 확인
    python scripts/jobs_updater/update_jobs.py --only sen,goe     # 특정 포털만

종료 코드: 0 = 정상(변경 없음 포함), 2 = 요청한 포털 모두 실패, 1 = 치명적 오류
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from collections import Counter
from pathlib import Path
from zoneinfo import ZoneInfo

# `python scripts/jobs_updater/update_jobs.py` 로 직접 실행해도 패키지 import 가 되게
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from jobs_updater import portals as P  # type: ignore[no-redef]
    from jobs_updater import portals_extra as PX  # type: ignore[no-redef]
    from jobs_updater import store as S  # type: ignore[no-redef]
    from jobs_updater.config import (  # type: ignore[no-redef]
        INSECURE_TLS_HOSTS, LEGACY_TLS_HOSTS, MAX_NEW_ROWS, PORTALS, PRUNE_AFTER_DAYS,
    )
    from jobs_updater.geocode import Geocoder  # type: ignore[no-redef]
    from jobs_updater.net import Fetcher, FetchError, public_ip  # type: ignore[no-redef]
else:
    from . import portals as P
    from . import portals_extra as PX
    from . import store as S
    from .config import INSECURE_TLS_HOSTS, LEGACY_TLS_HOSTS, MAX_NEW_ROWS, PORTALS, PRUNE_AFTER_DAYS
    from .geocode import Geocoder
    from .net import Fetcher, FetchError, public_ip

KST = ZoneInfo("Asia/Seoul")
# 추가 10개 시·도 수집기 합치기 (portals.py + portals_extra.py = 16개 포털)
P.COLLECTORS.update(PX.COLLECTORS)
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_JOBS = REPO_ROOT / "tax" / "jobs.json"

PORTAL_LABEL = {
    "sen": "서울(SEN)", "goe": "경기(GOE)", "gne": "경남(GNE)",
    "dje": "대전(DJE)", "cbe": "충북(CBE)", "jje": "제주(JJE)",
    "ice": "인천(ICE)", "pen": "부산(PEN)", "dge": "대구(DGE)",
    "cne": "충남(CNE)", "gbe": "경북(GBE)", "jne": "전남(JNE)",
    "jbe": "전북(JBE)", "gwe": "강원(GWE)", "gen": "광주(GEN)", "use": "울산(USE)",
}


def log(msg: str) -> None:
    print(f"[{dt.datetime.now(KST).strftime('%H:%M:%S')}] {msg}", flush=True)


# ------------------------------------------------------------
# 접속 확인 (--probe)
# ------------------------------------------------------------
def probe_all(fetcher: Fetcher) -> dict:
    probes = {
        "sen": lambda: fetcher.get(P.SEN_LIST, params={"q_currPage": 1, "q_rowPerPage": 50, "q_recClosed": "N", "q_sortBy": "REG_DT", "q_sortOrder": "DESC"}),
        "goe": lambda: fetcher.post(P.GOE_LIST, data={"mi": "10502", "currPage": 1, "srchEcptDl": "Y", "srchOcptCd": "A", "pageIndex": 50, "orderbyType": "reg"}),
        "gne": lambda: fetcher.get(P.GNE_LIST, params={"q_rowPerPage": 50, "q_currPage": 1}),
        "dje": lambda: fetcher.post(P.DJE_LIST, data={"pageIndex": 1}),
        "cbe": lambda: fetcher.get(P.CBE_LIST, params={"mi": "10216", "bbsId": "1890", "currPage": 1}),
        "jje": lambda: fetcher.get(P.JJE_LIST + "1"),
        "ice": lambda: fetcher.get(PX.ICE_LIST, params={"currPage": 1}),
        "pen": lambda: fetcher.get(PX.PEN_LIST, params={"currPage": 1}),
        "dge": lambda: PX.probe_dge(fetcher),
        "cne": lambda: fetcher.get(PX.CNE_LIST.format(bid="643", p=1)),
        "gbe": lambda: fetcher.get(PX.GBE_LIST.format(mi=3626, bbs=1887), params={"currPage": 1}),
        "jne": lambda: fetcher.get(PX._jne_list_url(1)),
        "jbe": lambda: fetcher.get(PX.JBE_LIST.format(code="M01060202", p=1)),
        "gwe": lambda: fetcher.get(PX.GWE_LIST.format(p=1)),
        "gen": lambda: fetcher.get(PX.GEN_LIST.format(cate="003001001001", p=1)),
        "use": lambda: fetcher.get(PX.USE_LIST),
    }
    out = {}
    for name, fn in probes.items():
        t0 = time.time()
        try:
            r = fn()
            out[name] = {"ok": True, "http": r.status, "bytes": len(r.text), "elapsed_s": round(time.time() - t0, 2)}
            log(f"probe {name}: HTTP {r.status} ({len(r.text)} bytes, {out[name]['elapsed_s']}s)")
        except FetchError as e:
            out[name] = {"ok": False, "kind": e.kind, "http": e.status, "error": str(e), "elapsed_s": round(time.time() - t0, 2)}
            log(f"probe {name}: FAILED {e} (kind={e.kind})")
        except Exception as e:  # noqa: BLE001
            out[name] = {"ok": False, "kind": "unknown", "error": f"{type(e).__name__}: {e}", "elapsed_s": round(time.time() - t0, 2)}
            log(f"probe {name}: FAILED {type(e).__name__}: {e}")
    return out


# ------------------------------------------------------------
# 메인 수집
# ------------------------------------------------------------
def run(args) -> int:
    now_kst = dt.datetime.now(KST)
    run_at = now_kst.strftime("%Y-%m-%d %H:%M")
    today = dt.date.fromisoformat(args.today) if args.today else now_kst.date()
    jobs_path = Path(args.jobs).resolve()
    if not jobs_path.exists():
        log(f"jobs.json 이 없습니다: {jobs_path}")
        return 1

    only = [p.strip() for p in args.only.split(",") if p.strip()] if args.only else list(PORTALS)
    only = [p for p in only if p in PORTALS]
    if not only:
        log("실행할 포털이 없습니다.")
        return 1

    fetcher = Fetcher(timeout=args.timeout, retries=args.retries,
                      legacy_tls_hosts=LEGACY_TLS_HOSTS, insecure_hosts=INSECURE_TLS_HOSTS)
    ip = public_ip()
    log(f"run_at={run_at} KST, today={today}, dry_run={args.dry_run}, portals={only}, egress_ip={ip or '?'}")

    if args.probe:
        probes = probe_all(fetcher)
        summary = {
            "mode": "probe", "run_at_kst": run_at, "today": today.isoformat(),
            "dry_run": True, "runner_ip": ip, "probes": probes,
        }
        write_summaries(args, summary, render_probe_md(summary))
        return 0 if any(v.get("ok") for v in probes.values()) else 2

    store = S.load_store(str(jobs_path))
    existing = store.get("jobs") or []
    existing_urls = S.existing_url_set(existing)
    blob = "\n".join(existing_urls)
    log(f"기존 공고 {len(existing)}건 (updatedAt={store.get('updatedAt')})")

    # 같은 기관의 기존 공고에서 지역(area) 힌트를 모아 둔다 (예: 제주 게시판은 주소가 없음)
    from collections import defaultdict
    import re as _re
    _oa = defaultdict(Counter)
    for j in existing:
        _oa[(j.get("region", ""), _re.sub(r"\s+", "", j.get("org", "")))][j.get("area", "")] += 1
    org_area = {k: v.most_common(1)[0][0] for k, v in _oa.items()}

    ctx = P.Ctx(fetcher=fetcher, existing_urls=existing_urls, existing_url_blob=blob,
                today=today, log=log, workers=args.workers, org_area=org_area)
    geocoder = Geocoder(existing)

    portal_summaries: dict = {}
    all_rows: list[dict] = []
    for name in only:
        fn = P.COLLECTORS[name]
        log(f"--- {name} 수집 시작 ---")
        try:
            res = fn(ctx)
        except FetchError as e:
            res = P.PortalResult(name=name, status=e.kind, http=e.status, errors=[str(e)[:300]])
            log(f"{name}: 실패 ({e.kind}) {e}")
        except Exception as e:  # noqa: BLE001
            res = P.PortalResult(name=name, status="error", errors=[f"{type(e).__name__}: {e}"[:300]])
            log(f"{name}: 오류 {type(e).__name__}: {e}")
        log(f"{name}: status={res.status} http={res.http} list={res.list_items} cand={res.candidates} "
            f"ok={res.details_ok} fail={res.details_failed} kept={res.kept} skipped={dict(res.skipped)} "
            f"({res.elapsed_s}s)")
        for e in res.errors[:3]:
            log(f"  {name} err: {e}")

        # 건당 검증 · 좌표 · posted
        valid_rows = []
        for row in res.rows:
            dl = row.get("deadline") or ""
            d = S.deadline_date(dl)
            if dl == "상시채용" or (d is not None and d >= today):
                pass
            elif d is None:
                res.skipped["no-deadline"] += 1
                continue
            else:
                res.skipped["expired"] += 1
                continue
            if not row.get("url") or not row.get("title"):
                res.skipped["parse"] += 1
                continue
            lat, lng, kind = geocoder.resolve(row["org"], row["area"], row["region"])
            row["lat"], row["lng"], row["geo_kind"] = lat, lng, kind
            row["posted"] = today.isoformat()
            row["portal"] = name
            valid_rows.append(row)
        all_rows.extend(valid_rows)

        portal_summaries[name] = {
            "label": PORTAL_LABEL[name],
            "status": res.status,
            "http": res.http,
            "list_pages": res.list_pages,
            "list_items": res.list_items,
            "candidates": res.candidates,
            "details_ok": res.details_ok,
            "details_failed": res.details_failed,
            "kept_before_merge": len(valid_rows),
            "skipped": dict(res.skipped),
            "errors": res.errors,
            "elapsed_s": res.elapsed_s,
        }

    # 병합 · 정리 · 검증 (유효한 row 만)
    stats, merged = S.merge_jobs(existing, all_rows, today, run_at, max_new=args.max_new)
    # 신규 확정 건의 포털별 건수 (중복 제거 후)
    url_to_portal = {r["url"]: r.get("portal", "") for r in all_rows}
    accepted_urls = {j["url"] for j in merged["new_objs"]}
    per_portal_new = Counter(url_to_portal[u] for u in accepted_urls if u in url_to_portal)
    for name, ps in portal_summaries.items():
        ps["new_rows"] = per_portal_new.get(name, 0)

    errs = S.validate_jobs(merged["jobs"], merged["new_objs"], existing_urls, today)
    changed = stats["accepted_new"] > 0 or stats["pruned"] > 0

    # 커밋 메시지
    commit_message = ""
    if stats["accepted_new"] > 0:
        by_region = Counter(j["region"] for j in merged["new_objs"])
        breakdown = "·".join(f"{rg}{n}" for rg, n in by_region.most_common())
        commit_message = f"jobs: {run_at} 업데이트 — 신규 {stats['accepted_new']}건 추가({breakdown}), 총 {stats['after_total']}건"
    elif stats["pruned"] > 0:
        commit_message = f"jobs: {run_at} 정리 — 마감 지난 공고 {stats['pruned']}건 삭제, 총 {stats['after_total']}건"

    wrote = False
    if changed and not errs:
        if args.dry_run:
            log("DRY-RUN: jobs.json 에 쓰지 않습니다.")
        else:
            out_store = S.build_store(store, merged["jobs"], run_at)
            wrote = S.write_store(str(jobs_path), out_store)
            log(f"jobs.json 저장: {'변경 반영' if wrote else '변경 없음(동일)'} ({len(out_store['jobs'])}건)")

    # 결과 요약
    portal_statuses = [v["status"] for v in portal_summaries.values()]
    ok_count = sum(1 for st in portal_statuses if st in ("ok", "partial"))
    overall = "ok" if ok_count == len(only) else ("partial" if ok_count > 0 else "failed")

    summary = {
        "mode": "dry-run" if args.dry_run else "live",
        "run_at_kst": run_at,
        "today": today.isoformat(),
        "dry_run": bool(args.dry_run),
        "runner_ip": ip,
        "portals_requested": only,
        "overall_status": overall,
        "before_total": stats["before_total"],
        "after_total": stats["after_total"],
        "pruned": stats["pruned"],
        "new_total": stats["accepted_new"],
        "new_by_region": stats["new_by_region"],
        "rejected_count": len(stats["rejected"]),
        "rejected": [[u, why] for u, why in stats["rejected"][:100]],
        "changed": changed,
        "written": wrote,
        "commit_message": commit_message,
        "validation_ok": not errs,
        "validation_errors": errs,
        "portals": portal_summaries,
        "new_rows": [
            {k: j.get(k) for k in ("id", "region", "area", "sports", "type", "org", "title",
                                    "pay", "deadline", "apply", "url", "posted", "days", "lat", "lng")}
            for j in merged["new_objs"]
        ],
    }
    write_summaries(args, summary, render_summary_md(summary))

    if errs:
        log(f"검증 실패 {len(errs)}건 — jobs.json 을 쓰지 않았습니다.")
        for e in errs[:10]:
            log("  " + e)
        return 1
    return 0 if ok_count > 0 else 2


# ------------------------------------------------------------
# 요약 출력 (JSON · Markdown)
# ------------------------------------------------------------
def write_summaries(args, summary: dict, md: str) -> None:
    if args.summary_json:
        Path(args.summary_json).write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    if args.summary_md:
        Path(args.summary_md).write_text(md, encoding="utf-8")
    if args.rows_out and "new_rows" in summary:
        Path(args.rows_out).write_text(
            json.dumps({"run_at": summary.get("run_at_kst"), "rows": summary.get("new_rows", [])},
                       ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n" + md, flush=True)


def render_probe_md(s: dict) -> str:
    lines = [f"## 포털 접속 확인 (probe) — {s['run_at_kst']} KST", ""]
    lines.append(f"- 러너 IP: `{s.get('runner_ip') or '?'}`")
    lines.append("")
    lines.append("| 포털 | 결과 | HTTP | 크기 | 시간 | 비고 |")
    lines.append("|---|---|---|---|---|---|")
    for name, v in s["probes"].items():
        ok = "가능" if v.get("ok") else f"불가({v.get('kind')})"
        lines.append(f"| {PORTAL_LABEL.get(name, name)} | {ok} | {v.get('http') or '-'} | {v.get('bytes', '-')} | {v.get('elapsed_s')}s | {v.get('error', '') or ''} |")
    return "\n".join(lines) + "\n"


def render_summary_md(s: dict) -> str:
    title = "DRY-RUN (커밋 안 함)" if s.get("dry_run") else "LIVE"
    lines = [f"## 프리잡스 채용공고 자동 업데이트 — {s['run_at_kst']} KST [{title}]", ""]
    lines.append(f"- 러너 IP: `{s.get('runner_ip') or '?'}` · 오늘(KST): `{s.get('today')}`")
    lines.append(f"- 결과: **신규 {s.get('new_total', 0)}건** · 마감 정리 {s.get('pruned', 0)}건 · "
                 f"총 {s.get('after_total', '-')}건 (이전 {s.get('before_total', '-')}건)")
    if s.get("commit_message"):
        lines.append(f"- 커밋 메시지: `{s['commit_message']}`")
    if s.get("changed") and s.get("dry_run"):
        lines.append(f"- 변경 예정: 있음 (dry-run 이라 파일은 쓰지 않음)")
    elif s.get("changed"):
        lines.append("- 변경: jobs.json 반영됨" if s.get("written") else "- 변경: 계산됐지만 파일 내용 동일")
    else:
        lines.append("- 변경: 없음")
    lines.append("")
    lines.append("| 포털 | 상태 | HTTP | 목록 | 후보 | 상세 성공/실패 | 신규 | 건너뜀 | 시간 |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for name, p in s["portals"].items():
        skipped = ", ".join(f"{k} {v}" for k, v in (p.get("skipped") or {}).items()) or "-"
        lines.append(
            f"| {p.get('label', name)} | {p.get('status')} | {p.get('http') if p.get('http') is not None else '-'} | "
            f"{p.get('list_items', 0)} | {p.get('candidates', 0)} | {p.get('details_ok', 0)}/{p.get('details_failed', 0)} | "
            f"{p.get('new_rows', 0)} | {skipped} | {p.get('elapsed_s', 0)}s |"
        )
    lines.append("")
    lines.append(f"- 검증: {'통과' if s.get('validation_ok') else '실패'}")
    for e in (s.get("validation_errors") or [])[:10]:
        lines.append(f"  - {e}")
    errs = [(n, e) for n, p in s["portals"].items() for e in (p.get("errors") or [])[:3]]
    if errs:
        lines.append("- 포털 오류 메모:")
        for n, e in errs[:12]:
            lines.append(f"  - {n}: {e}")
    if s.get("new_by_region"):
        lines.append("- 신규 지역별: " + ", ".join(f"{k} {v}" for k, v in s["new_by_region"].items()))
    return "\n".join(lines) + "\n"


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="프리잡스 채용공고 자동 수집기")
    ap.add_argument("--jobs", default=str(DEFAULT_JOBS), help="tax/jobs.json 경로")
    ap.add_argument("--dry-run", action="store_true", help="jobs.json 을 쓰지 않고 결과만 계산")
    ap.add_argument("--probe", action="store_true", help="포털 16곳 접속 가능 여부만 확인")
    ap.add_argument("--only", default="", help="쉼표 구분 포털 (sen,goe,gne,dje,cbe,jje,ice,pen,dge,cne,gbe,jne,jbe,gwe,gen,use)")
    ap.add_argument("--today", default="", help="오늘 날짜 강제 지정 (YYYY-MM-DD, 테스트용)")
    ap.add_argument("--max-new", type=int, default=MAX_NEW_ROWS, help="이번 실행 최대 신규 공고 수")
    ap.add_argument("--workers", type=int, default=4, help="포털별 상세 요청 동시 수")
    ap.add_argument("--timeout", type=int, default=30, help="HTTP 타임아웃(초)")
    ap.add_argument("--retries", type=int, default=2, help="HTTP 재시도 횟수")
    ap.add_argument("--summary-json", default="", help="요약 JSON 저장 경로")
    ap.add_argument("--summary-md", default="", help="요약 Markdown 저장 경로")
    ap.add_argument("--rows-out", default="", help="신규 공고 JSON 저장 경로")
    return ap.parse_args(argv)


if __name__ == "__main__":
    sys.exit(run(parse_args()))
