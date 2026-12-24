# 프리잡스 채용공고 자동 수집기 (`scripts/jobs_updater/`)

Pickle 없이 **GitHub Actions 만으로** `tax/jobs.json` 을 하루 3번 갱신하는 독립 수집기입니다.
비밀키(API 키·토큰)는 하나도 필요 없습니다. 공개된 교육청 채용 게시판만 읽습니다.

## 1. 언제, 무엇이 도나요?

- **자동 실행**: 매일 한국시간 `08:30 · 12:30 · 18:30` (`.github/workflows/update-jobs.yml` 의 cron)
- **수집 포털 6곳**
  | 키 | 포털 | 게시판 |
  |---|---|---|
  | `sen` | 서울특별시교육청 | work.sen.go.kr 채용정보 |
  | `goe` | 경기도교육청 | www.goe.go.kr 채용공고 (기간제 A · 시간강사 B · 교육공무직 C) |
  | `gne` | 경상남도교육청 | www.gne.go.kr 구인·구직포털 |
  | `dje` | 대전광역시교육청 | as.dje.go.kr 방과후·돌봄 위탁 모집공고 |
  | `cbe` | 충청북도교육청 | www.cbe.go.kr 방과후학교 게시판 2개 |
  | `jje` | 제주특별자치도교육청 | www.jje.go.kr 채용공고 |
- **한 포털이 막혀도(403 차단·타임아웃) 나머지 포털은 그대로 진행**합니다. 막힌 포털은 실행 요약에 `blocked` / `timeout` 으로 표시됩니다.

### 한 번 돌 때 하는 일

1. 포털별 **목록**을 읽고, `tax/jobs.json` 에 이미 있는 URL(공고번호)은 건너뜁니다.
2. 새 공고만 **상세 페이지**와 **첨부파일(hwp·hwpx·pdf)** 을 받아 제목·기관·지역·유형·종목·급여·요일·마감일·접수방법을 뽑습니다.
3. 앱에 맞지 않는 공고(행정직·시설관리·조리·배움터지킴이 등)는 거릅니다.
4. 좌표는 **기존 `jobs.json` 에서 재사용**합니다 (같은 기관·지역 → 기관·시도 → 지역 중심 → 시·도 중심). 외부 지오코딩 API 호출 없음.
5. 병합하면서
   - 이미 있는 URL / 같은 기관·제목의 공고는 다시 넣지 않고,
   - 마감일이 **오늘보다 14일 넘게 지난** 공고는 삭제하고,
   - 바뀐 내용이 있을 때만 `tax/jobs.json` 을 다시 씁니다 (`latestAppVersion` · `updateMessage` 는 그대로 보존).
6. 쓰기 전에 검증합니다: 종목은 앱의 **24개 라벨만**, 카페·블로그 URL 금지, 신규 URL 중복 금지, 좌표·마감일 형식 확인. 실패하면 파일을 쓰지 않습니다.
7. 변경이 있으면 `github-actions[bot]` 이름으로 `tax/jobs.json` 을 커밋·푸시합니다.
   메시지 예: `jobs: 2026-12-25 08:30 업데이트 — 신규 38건 추가(경기18·서울11·…), 총 3181건`

## 2. 수동으로 돌려 보기 (GitHub 화면)

> `schedule` 과 **Run workflow** 버튼은 이 워크플로 파일이 **기본 브랜치(main)** 에 있을 때 동작합니다.

1. GitHub 저장소 → **Actions** 탭 → 왼쪽에서 **채용공고 자동 업데이트 (프리잡스)**
2. 오른쪽 **Run workflow** 클릭
3. `dry_run` 을 **체크**하면 → `tax/jobs.json` 을 커밋하지 않고 결과만 확인합니다 (처음엔 이걸로 테스트)
4. 실행이 끝나면
   - **Summary** 화면에 포털별 표(목록·후보·상세 성공/실패·신규·건너뜀·시간)가 보이고,
   - **Artifacts** 의 `update-jobs-summary-…` 에 `update-summary.json` · `new-rows.json` 이 남습니다.
5. 문제없으면 다음엔 `dry_run` 을 끄고 실행하면 실제로 반영됩니다.

## 3. 내 컴퓨터(로컬)에서 돌려 보기

```bash
pip install -r scripts/jobs_updater/requirements.txt

# 1) 포털 6곳에 접속되는지만 빠르게 확인 (상세 페이지는 안 받음)
python scripts/jobs_updater/update_jobs.py --probe

# 2) 전체 수집을 해 보되 jobs.json 은 건드리지 않기
python scripts/jobs_updater/update_jobs.py --dry-run --summary-md summary.md

# 3) 특정 포털만
python scripts/jobs_updater/update_jobs.py --dry-run --only sen,goe

# 4) 실제로 jobs.json 갱신 (보통은 GitHub Actions 가 대신 함)
python scripts/jobs_updater/update_jobs.py
```

주요 옵션: `--jobs 경로`(다른 jobs.json 지정) · `--today YYYY-MM-DD`(날짜 강제, 테스트용) ·
`--workers N`(동시 상세 요청 수, 기본 4) · `--timeout` · `--max-new` · `--summary-json` · `--summary-md` · `--rows-out`.

종료 코드: `0` 정상(변경 없음 포함) · `2` 6개 포털 모두 실패 · `1` 검증 실패 등 치명적 오류.

## 4. 실행 요약 읽는 법

| 항목 | 뜻 |
|---|---|
| 상태 `ok` / `partial` | 목록·상세 모두 정상 / 일부 상세만 실패(나머지는 반영) |
| 상태 `blocked` / `timeout` / `network` | 403·429 차단 / 타임아웃 / 연결 실패 — 그 포털은 건너뜀 |
| 목록 | 목록에서 본 공고 수 |
| 후보 | 기존 `jobs.json` 에 없어 이번에 새로 확인한 공고 수 |
| 상세 성공/실패 | 상세 페이지를 받아 파싱한 수 / 실패한 수 |
| 신규 | 중복 제거·마감일 검사를 거쳐 실제로 추가된 수 |
| 건너뜀 | `filter`(앱 대상 아님) · `expired`(이미 마감) · `closed`(접수 마감) · `no-deadline` · `dup-in-run` |

## 5. 나중에 새 지역을 추가하려면

1. `scripts/jobs_updater/config.py` 의 `PORTALS` 에 키 추가 (예: `"busan"`)
2. `scripts/jobs_updater/portals.py` 에 `collect_busan(ctx)` 작성
   - `collect_sen` / `collect_cbe` 처럼 **목록 → 기존 URL 제외 → 상세 → `_att_text()` 로 첨부 본문 → `_row(...)` 반환** 흐름을 복사하면 됩니다.
   - 공통 도우미: `T.classify`(종목), `T.extract_pay`, `T.extract_days`, `T.make_apply`, `T.fix_sports`, `_fallback_deadline`, `_org_area(ctx, "지역", org)`
   - 상세 요청은 `_parallel(fn, cands, ctx.workers)` 로 동시 처리, 실패는 `FetchError` 로 잡혀 `details_failed` 에 집계됩니다.
   - 목록 단계에서 앱 대상이 아닌 공고(행정·시설·조리 등)는 `res.skipped["filter"] += 1` 로 미리 거르면 빠릅니다.
3. 같은 파일 맨 아래 `COLLECTORS` 사전에 `"busan": collect_busan` 등록
4. `scripts/jobs_updater/update_jobs.py` 의 `PORTAL_LABEL` 에 표시 이름 추가
5. `--dry-run --only busan` 으로 먼저 확인 → 커밋

전제: 목록·상세·첨부 모두 **비밀번호·로그인 없이** 접근 가능한 공개 페이지여야 합니다.

## 6. 파일 구성

```
scripts/jobs_updater/
  update_jobs.py   실행 진입점 (CLI · 요약 출력 · 커밋 메시지 생성)
  config.py        24개 종목 라벨, 포털 목록, 한도값
  portals.py       포털 6곳 목록/상세/첨부 수집 + 필터 + 행 생성
  textutil.py      HTML 정리 · 종목 분류(classify) · 급여/요일/연락처/접수방법 추출
  attach.py        hwp · hwpx · pdf 첨부 본문 추출 (외부 프로그램 없이 파이썬만으로)
  geocode.py       기존 jobs.json 좌표 재사용 + 지역 중심 fallback
  store.py         jobs.json 읽기 · 마감 정리 · 병합 · 검증 · 저장
  requirements.txt requests · olefile · pypdf
.github/workflows/update-jobs.yml   GitHub Actions 워크플로 (cron 3회 + 수동 실행)
```

## 7. 문제가 생기면

- **특정 포털만 `blocked`**: GitHub 러너(해외 IP)가 그 사이트에서 차단된 경우입니다. 나머지 포털은 정상 반영됩니다. 사이트 정책이 풀리면 자동으로 다시 들어옵니다.
- **검증 실패로 커밋 안 됨**: Actions 로그의 `검증 실패` 항목과 아티팩트 `update-summary.json` 을 보세요. `tax/jobs.json` 은 바뀌지 않았습니다.
- **잘못된 공고가 들어갔을 때**: 해당 커밋을 GitHub 에서 Revert 하거나 `tax/jobs.json` 에서 그 항목을 지우면 다음 실행부터 다시 들어오지 않습니다(URL 기준 중복 제거).
