# App Store Connect 등록 준비 (프리잡스 iOS)

애플 개발자 계정이 활성화되면 아래 순서대로 하면 됩니다. 값은 그대로 복사해 넣을 수 있게 정리했습니다.

## 0. 계정 활성화 확인

- Apple Developer Program 가입 승인 메일 확인, **2단계 인증(2FA)** 켜져 있어야 함.
- developer.apple.com → Account → **Agreements** 에서 유료 앱 계약(Paid Apps)은 필요 없고, 기본 계약이 활성 상태인지 확인.
- Team ID(10자리) 확인: developer.apple.com → Membership details.

## 1. Bundle ID 등록

developer.apple.com → Certificates, Identifiers & Profiles → **Identifiers** → `+`

- 유형: App IDs → App
- Description: `FreeJobs`
- Bundle ID: **explicit** → `io.github.yyz3154.freejobs`
- Capabilities: 따로 켤 것 없음(위치 권한은 Info.plist 문구로 처리)

## 2. App Store Connect 에 앱 만들기

appstoreconnect.apple.com → 나의 앱 → `+` → 신규 앱

| 항목 | 값 |
| --- | --- |
| 플랫폼 | iOS |
| 이름 | `프리잡스 - 방과후·강사 채용공고` |
| 기본 언어 | 한국어 |
| 번들 ID | `io.github.yyz3154.freejobs` |
| SKU | `freejobs-ios` |
| 사용자 액세스 | 전체 액세스 |

## 3. App Store Connect API 키 발급

appstoreconnect.apple.com → **사용자 및 액세스** → 통합(Integrations) → **App Store Connect API** → 팀 키 → `+`

- 이름: `freejobs-ci`
- 액세스: **관리자(Admin)** — TestFlight 업로드의 클라우드 배포 서명(`xcodebuild -exportArchive`)은 **Admin 키에서만** 동작합니다. App Manager·Developer 키는 `error: exportArchive Cloud signing permission error` 로 실패합니다(2026-12 확인). 키의 역할은 만든 뒤 바꿀 수 없으니 처음부터 Admin 으로 만듭니다.
- 생성 후 **`.p8` 파일은 한 번만 내려받을 수 있음** → 안전한 곳에 보관
- 화면의 **키 ID**, **발급자 ID(Issuer ID)** 를 기록

GitHub 저장소 → Settings → Secrets and variables → Actions 에 4개 등록:

```bash
# .p8 을 base64 로
base64 -i AuthKey_XXXXXXXXXX.p8 | tr -d '\n' > asc_key_base64.txt
```

| 시크릿 | 값 |
| --- | --- |
| `ASC_KEY_ID` | 키 ID (10자) |
| `ASC_ISSUER_ID` | 발급자 ID (UUID) |
| `ASC_KEY_P8_BASE64` | `.p8` base64 문자열 |
| `APPLE_TEAM_ID` | 팀 ID (10자) |

> 등록된 기기가 없는 팀이라 아카이브 단계는 서명 없이(`CODE_SIGNING_ALLOWED=NO`) 돌리고, 배포 인증서·App Store 프로파일은 내보내기 단계에서 클라우드 서명으로 자동 생성합니다. 시크릿 이름이 `ASC_KEY_P_BASE64` 로 등록되어 있어도 워크플로우가 함께 읽습니다.

## 4. 빌드·업로드

1. `.github/workflows/ios-build.yml` 을 저장소 `.github/workflows/` 에 추가 (GitHub 웹에서 파일 추가).
2. Actions → **iOS Build (프리잡스)** → Run workflow (`testflight` 작업까지 실행).
3. App Store Connect → TestFlight 에서 빌드 처리(10~30분) 확인.

## 5. 앱 정보(한국어)

**이름(30자)** `프리잡스 - 방과후·강사 채용공고`

**부제(30자)** `채용공고 모아보기와 실수령 정산`

**프로모션 텍스트(170자)**
```
겨울방학·2027학년도 방과후 강사 공고가 매일 올라옵니다. 지역·종목으로 골라 보고, 3.3%·2.2% 실수령액까지 한 앱에서 정리하세요.
```

**키워드(100자, 쉼표 구분)**
```
방과후,강사,채용공고,배드민턴,코치,구인,정산,3.3%,프리랜서,늘봄,교육청
```

**설명**
```
방과후 강사, 스포츠 코치, 학원·예체능 강사, 프리랜서를 위한 채용공고 모아보기와 정산 관리 앱입니다.

■ 전국 방과후·강사 채용공고를 한 번에
- 교육청·학교·기관이 공개한 방과후·기간제·강사 채용공고를 매일 아침 새로 모아 보여 줍니다.
- 17개 시·도와 시·군·구, 종목·분야(체육·스포츠, 교과·어학·코딩, 예체능·창의, 돌봄·기간제 등)로 골라 볼 수 있습니다.
- 마감 임박순, 거리순으로 정렬하고, 공고를 누르면 원문 공고와 지원 안내로 바로 이동합니다.
- 관심 지역을 저장해 두면 다음에 열 때도 그 지역 공고부터 확인할 수 있습니다.

■ 방과후 강사 맞춤 정산
- '인원 × 월 단가(4회 기준) × (수업 일수 ÷ 4)', '차시당(회당) 급여', '수강료 × 인원 × 배분율' 방식을 모두 지원합니다.
- 학교마다 다른 단가와 공제율을 한 번 저장하면 다음 달에는 인원·일수만 바꿔 계산합니다.
- 실제 통장에 들어온 금액을 넣으면 그 학교의 실제 공제율(%)을 자동으로 역산해 줍니다.
- 입금 완료·입금 대기 건을 나눠 이번 달 실수령액을 정확히 보여 줍니다.

■ 프리랜서 원천징수 3.3% / 2027년 2.2%
- 3.3%(소득세 3% + 지방소득세 0.3%)와 2027년 지급분부터 적용되는 2.2%를 미리 계산해 볼 수 있습니다.
- 0%·2.2%·3.3% 선택과 10원 미만 절사까지 실제 입금액과 맞춰 줍니다.

■ 리포트와 백업
- 월간·연간 실수령 요약, 수입원별 비중, 5월 종합소득세 추정치를 한눈에 보여 줍니다.
- 종합소득세 신고용 CSV 내보내기와 JSON 백업·복원을 지원합니다.

■ 개인정보 걱정 없이
- 회원가입·로그인이 없고, 입력한 수입·학교 기록은 내 휴대폰 안에만 저장됩니다. 서버로 보내지 않습니다.
- 위치 권한은 '거리순' 정렬을 켤 때만 쓰고, 기기 안에서 거리 계산에만 사용합니다. 허용하지 않아도 모든 기능을 쓸 수 있습니다.
- 인터넷이 없어도 저장된 공고와 정산 기록을 볼 수 있습니다.
```

**URL**
- 지원 URL: `https://yyz3154.github.io/youngjun101/tax/privacy.html`
- 마케팅 URL(선택): `https://yyz3154.github.io/youngjun101/tax/`

**카테고리** 비즈니스 (보조: 생산성) · **연령 등급** 4+ · **가격** 무료
**저작권** `2026 유영준`

**스크린샷**: `ios_store_assets/` 의 1290×2796 PNG 5장 (6.7인치 슬롯). 6.5인치 슬롯은 비워도 됨(최신 규정상 6.7인치만 있으면 됨).

**App Privacy**: "데이터 수집 안 함(Data Not Collected)" — 위치는 기기 안에서만 쓰고 전송하지 않습니다.

**빌드**: TestFlight 에 올라온 빌드 선택.

## 6. 심사 메모(App Review Information → Notes)

`docs/APP_REVIEW_NOTES.md` 의 영문 문단을 붙여 넣습니다.

## 6-1. 빌드 환경 (2026-12 확인)

- 러너는 **`macos-26`** (Xcode 26.6 / iOS 26.5 SDK). `macos-15`(Xcode 16, iOS 18.5 SDK)로 올리면 업로드가 `SDK version issue … must be built with the iOS 26 SDK or later` 로 거부됩니다.
- 빌드·아카이브·IPA 내보내기·업로드를 **한 잡**에서 처리합니다. 잡을 둘로 나누면 두 번째 잡이 macOS 러너 대기열에서 기다리다 취소되는 일이 있습니다(2026-12 실제 발생).
- 업로드 성공 로그: `UPLOAD SUCCEEDED with no errors` + `Delivery UUID`. TestFlight 처리까지 보통 5~20분.

## 7. 흔한 반려 사유 대비

| 반려 | 대비 |
| --- | --- |
| 4.2 Minimum Functionality (웹뷰만) | 오프라인 동작·당겨서 새로고침·Safari 열기·공유 시트·위치 권한·네이티브 소개 화면이 있음. 심사 메모에 명시 |
| 2.1 정보 부족 | 심사 메모에 공고 출처(교육청 공개 공고), 계정 없음, 데이터가 기기에만 저장됨을 기재 |
| 5.1.1 개인정보 | 위치 권한 문구가 목적·범위를 한국어로 설명, 거부해도 모든 기능 사용 가능 |
| 2.3.1 숨겨진 기능 | 웹뷰가 `freejobs://` 번들 화면만 열고, 외부 URL 은 Safari 로 나감(앱 안에서 임의 사이트 탐색 없음) |
| 5.6 숨겨진 기능·비정상 동작 | 로컬 서버·소켓 없음(`WKURLSchemeHandler`), ATS 예외 없음, 원격 HTML/JS/설정/업데이트 팝업 없음. 실행 시 공개 공고 JSON의 공고 필드만 받음 |
