# 프리잡스 채용공고 자동 수집기 (`scripts/jobs_updater/`)

Pickle 없이 **GitHub Actions 만으로** `tax/jobs.json` 을 하루 3번 갱신하는 독립 수집기입니다.
비밀키(API 키·토큰)는 하나도 필요 없습니다. 공개된 교육청 채용 게시판만 읽습니다.

## 1. 언제, 무엇이 도나요?

- **자동 실행**: 매일 한국시간 `08:30 · 12:30 · 18:30` (`.github/workflows/update-jobs.yml` 의 cron)
- **수집 포털 16곳** (기존 6곳 + 2026-12-26 추가 10곳)

  **기존 6곳 — `portals.py`**

  | 키 | 포털 | 게시판 |
  |---|---|---|
  | `sen` | 서울특별시교육청 | work.sen.go.kr 채용정보 |
  | `goe` | 경기도교육청 | www.goe.go.kr 채용공고 (기간제 A · 시간강사 B · 교육공무직 C) |
  | `gne` | 경상남도교육청 | www.gne.go.kr 구인·구직포털 |
  | `dje` | 대전광역시교육청 | as.dje.go.kr 방과후·돌봄 위탁 모집공고 |
  | `cbe` | 충청북도교육청 | www.cbe.go.kr 방과후학교 게시판 2개 |
  | `jje` | 제주특별자치도교육청 | www.jje.go.kr 채용공고 |

  **추가 10곳 — `portals_extra.py`**

  | 키 | 포털 | 게시판 | 특이사항 |
  |---|---|---|---|
  | `ice` | 인천광역시교육청 | www.ice.go.kr 채용공고 (`mi=10994&bbsId=1981`) | 기관위치 → 시·군·구, 신설구 포함 |
  | `pen` | 부산광역시교육청 | www.pen.go.kr 학교인력채용 (`mi=30367&bbsId=2364`) | 목록 접수기간이 빈 공고는 상세에서 마감일 추출 |
  | `dge` | 대구광역시교육청 | 늘봄 개인외부강사 공모(POST) + 기간제교사·강사(학교) | 첫 요청에서 JS(`location.href`) SSO 리다이렉트를 따라 쿠키 확보 |
  | `cne` | 충청남도교육청 | boardCnts 게시판 5종 + 계약제교원 지원 시스템(POST) | 계약제교원은 개별 상세 URL 이 없어 `apply/list.do?...&empmn_realm_no=<번호>` 목록 링크 사용 |
  | `gbe` | 경상북도교육청 | www.gbe.kr 채용 게시판 3종 (기간제 · 방과후 · 영어회화전문강사) | `gbe.go.kr` 아님 → **`www.gbe.kr`** · 첨부 3.5MB 초과는 건너뜀 |
  | `jne` | 전남 (전남광주통합특별시교육청) | 광주앵커 g-riseon `기간제교사 채용정보` 경유 | `jne.go.kr` 직접 연결 불가 → g-riseon 중계 게시판. **광주 지역 글은 제외**(GEN 담당) |
  | `jbe` | 전북특별자치도교육청 | office.jbedu.kr 전북방과후학교지원센터 (초등 · 중등 개인위탁 · 돌봄전담사) | `www.jbe.go.kr` 아님 |
  | `gwe` | 강원특별자치도교육청 | www.gwe.go.kr 학교인력채용(구인) | 첨부 `/cmm/fileDown.do` |
  | `gen` | 광주광역시교육청 | after.gen.go.kr 광주늘봄지원센터 3개 게시판 | 옛 TLS(`DH_KEY_TOO_SMALL`) → `config.LEGACY_TLS_HOSTS` |
  | `use` | 울산광역시교육청 | afschool.use.go.kr 강사모집공고 | 인증서 체인 불완전 → `config.INSECURE_TLS_HOSTS`, 상세 `rcrtText` JSON |

- **한 포털이 막혀도(403 차단·타임아웃) 나머지 포털은 그대로 진행**합니다. 막힌 포털은 실행 요약에 `blocked` / `timeout` 으로 표시됩니다.

### 한 번 돌 때 하는 일

1. 포털별 **목록**을 읽고, `tax/jobs.json` 에 이미 있는 URL(공고번호)은 건너뜁니다.
   추가 10곳은 목록을 **최근 21일(`config.LIST_LOOKBACK_DAYS`)** 범위까지만 내려가며 읽습니다.
2. 새 공고만 **상세 페이지**와 **첨부파일(hwp·hwpx·pdf)** 을 받아 제목·기관·지역·유형·종목·급여·요일·마감일·접수방법을 뽑습니다.
3. 앱에 맞지 않는 공고(행정직·시설관리·조리·배움터지킴이·합격자 발표 등)는 거릅니다.
4. 좌표는 **기존 `jobs.json` 에서 재사용**합니다 (같은 기관·지역 → 기관·시도 → `geo_seed.json` → 지역 중심 → 시·도 중심). 외부 지오코딩 API 호출 없음.
   `geo_seed.json` 은 2026-12-25 연구 단계에서 지오코딩해 둔 추가 10개 시·도 기관 295곳의 지역·좌표 시드입니다.
5. 병합하면서
   - 이미 있는 URL / 같은 기관·제목의 공고는 다시 넣지 않고,
   - 마감일이 **오늘보다 5일 넘게 지난** 공고는 삭제하고,
   - 바뀐 내용이 있을 때만 `tax/jobs.json` 을 다시 씁니다 (`latestAppVersion` · `updateMessage` 는 그대로 보존).
6. 쓰기 전에 검증합니다: 종목은 앱의 **24개 라벨만**, 카페·블로그 URL 금지, 신규 URL 중복 금지, 좌표·마감일 형식 확인. 실패하면 파일을 쓰지 않습니다.
7. 변경이 있으면 `github-actions[bot]` 이름으로 `tax/jobs.json` 을 커밋·푸시합니다.
   메시지 예: `jobs: 2026-12-25 08:30 업데이트 — 신규 38건 추가(경기18·서울11·…), 총 3181건`

### 추가 10곳의 표기·정합성 규칙

- 지역(area)은 `"<시·도> <시·군·구>"` — 앱 `SUB_REGIONS` 의 공식 명칭을 씁니다 (`부산 진구` → `부산 부산진구`, 인천 신설구 `제물포구`·`검단구`·`서해구`·`영종구` 포함). 구를 못 찾으면 `"부산"` 처럼 시·도만 둡니다.
- 마감일은 원문의 접수·모집 기간에서만 뽑고, 운영기간·계약기간 날짜는 제외합니다. 180일 넘게 미래인 날짜(`config.DEADLINE_MAX_DAYS`)는 버립니다. 오타로 연도가 1년 전으로 적힌 경우(예: `2026/01/08`)는 최근 공고에 한해 다음 해로 보정합니다.
- `days` 는 상세 본문·첨부에서 확인되는 요일·시간만 적습니다(추측 금지). `월·수`·`화~목`·`월-금` 같은 범위와 `수 14:40~15:20` 같은 요일 하나도 요일로 인식하고, 날짜(`1월 29일`, `2027.1.4`)는 요일로 보지 않습니다. 150자에서 항목(` / `)·단어 경계로 자릅니다.
- `sports` 는 앱의 24개 라벨만, `type` 은 `방과후·기간제·시간강사·협력강사·코치·센터` 만.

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

# 1) 포털 16곳에 접속되는지만 빠르게 확인 (상세 페이지는 안 받음)
python scripts/jobs_updater/update_jobs.py --probe

# 2) 전체 수집을 해 보되 jobs.json 은 건드리지 않기
python scripts/jobs_updater/update_jobs.py --dry-run --summary-md summary.md

# 3) 특정 포털만
python scripts/jobs_updater/update_jobs.py --dry-run --only sen,goe,ice

# 4) 실제로 jobs.json 갱신 (보통은 GitHub Actions 가 대신 함)
python scripts/jobs_updater/update_jobs.py
```

주요 옵션: `--jobs 경로`(다른 jobs.json 지정) · `--today YYYY-MM-DD`(날짜 강제, 테스트용) ·
`--workers N`(동시 상세 요청 수, 기본 4 — 워크플로는 6) · `--timeout` · `--max-new` · `--summary-json` · `--summary-md` · `--rows-out`.

종료 코드: `0` 정상(변경 없음 포함) · `2` 요청한 포털 모두 실패 · `1` 검증 실패 등 치명적 오류.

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
2. `scripts/jobs_updater/portals.py`(기존 6곳) 또는 `portals_extra.py`(추가 10곳) 에 `collect_xxx(ctx)` 작성
   - `collect_sen` / `collect_cbe` 처럼 **목록 → 기존 URL 제외 → 상세 → 첨부 본문 → `_row(...)` 반환** 흐름을 복사하면 됩니다.
   - 공통 도우미: `T.classify`(종목), `T.extract_pay`, `T.extract_days`, `T.make_apply`, `T.fix_sports`, `_fallback_deadline`, `_org_area(ctx, "지역", org)`
   - 추가 10곳 도우미(`portals_extra.py`): `_canon_area`, `_area_for`, `_parse_deadline_text`, `_relevant_title`, `_infer_type`, `_org_from_title`, `_cut_footer`, `_finish_details`
   - 상세 요청은 `_parallel(fn, cands, ctx.workers)` 로 동시 처리, 실패는 `FetchError` 로 잡혀 `details_failed` 에 집계됩니다.
   - 목록 단계에서 앱 대상이 아닌 공고(행정·시설·조리 등)는 `res.skipped["filter"] += 1` 로 미리 거르면 빠릅니다.
3. `portals.py` 의 `COLLECTORS` 또는 `portals_extra.py` 의 `COLLECTORS` 에 `"busan": collect_busan` 등록
   (기존 `portals.py` 의 `COLLECTORS` 는 `update_jobs.py` 가 시작할 때 `portals_extra.COLLECTORS` 와 합칩니다)
4. `scripts/jobs_updater/update_jobs.py` 의 `PORTAL_LABEL` 과 `probe_all` 에 표시 이름·접속 확인 추가
5. `--dry-run --only busan` 으로 먼저 확인 → 커밋

전제: 목록·상세·첨부 모두 **비밀번호·로그인 없이** 접근 가능한 공개 페이지여야 합니다.
TLS 예외가 필요한 사이트는 `config.py` 의 `LEGACY_TLS_HOSTS`(옛 TLS, SECLEVEL=1) / `INSECURE_TLS_HOSTS`(인증서 체인 불완전)에 호스트를 추가합니다.

## 6. 파일 구성

```
scripts/jobs_updater/
  update_jobs.py     실행 진입점 (CLI · 요약 출력 · 커밋 메시지 생성 · --probe)
  config.py          24개 종목 라벨, 포털 목록(16곳), 한도값, TLS 예외 호스트
  portals.py         기존 6개 시·도 목록/상세/첨부 수집 + 필터 + 행 생성
  portals_extra.py   추가 10개 시·도(인천·부산·대구·충남·경북·전남·전북·강원·광주·울산) 수집기
  textutil.py        HTML 정리 · 종목 분류(classify) · 급여/요일/연락처/접수방법 추출
  attach.py          hwp · hwpx · pdf 첨부 본문 추출 (외부 프로그램 없이 파이썬만으로)
  geocode.py         기존 jobs.json 좌표 재사용 + geo_seed + 지역 중심 fallback
  geo_seed.json      추가 10개 시·도 기관 295곳의 지역·좌표 시드 (2026-12-25 연구 결과)
  store.py           jobs.json 읽기 · 마감 정리 · 병합 · 검증 · 저장
  net.py             HTTP 요청기 (타임아웃·재시도·호스트별 TLS 예외)
  requirements.txt   requests · olefile · pypdf
.github/workflows/update-jobs.yml   GitHub Actions 워크플로 (cron 3회 + 수동 실행)
```

## 7. 문제가 생기면

- **특정 포털만 `blocked`**: GitHub 러너(해외 IP)가 그 사이트에서 차단된 경우입니다. 나머지 포털은 정상 반영됩니다. 사이트 정책이 풀리면 자동으로 다시 들어옵니다.
- **검증 실패로 커밋 안 됨**: Actions 로그의 `검증 실패` 항목과 아티팩트 `update-summary.json` 을 보세요. `tax/jobs.json` 은 바뀌지 않았습니다.
- **잘못된 공고가 들어갔을 때**: 해당 커밋을 GitHub 에서 Revert 하거나 `tax/jobs.json` 에서 그 항목을 지우면 다음 실행부터 다시 들어오지 않습니다(URL 기준 중복 제거).
- **전남(`jne`)**: `jne.go.kr` 직접 연결이 막혀 광주앵커 g-riseon 중계 게시판을 읽습니다. 광주 지역 글은 `gen` 이 수집합니다.
- **충남 계약제교원(`cne` apply)**: 상세가 POST 전용이라 공유 가능한 개별 URL 이 없습니다(2026-12-31 확인: `GET /apply/select.do` 는 404, 목록 행 클릭은 `listAction()` 자바스크립트 POST). `apply/list.do?s=cne&m=032101&empmn_realm_no=<번호>` 로 목록 페이지를 엽니다 — 서버가 GET 에서는 `empmn_realm_no` 를 무시하므로 목록에서 해당 공고를 직접 찾아야 합니다.
