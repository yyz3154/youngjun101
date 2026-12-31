# 프리잡스 iOS (FreeJobs)

프리잡스(`io.github.yyz3154.freejobs`)의 iPhone 앱입니다. 웹 앱(`tax/index.html`)을 앱 안에 번들하고, 그 위에 네이티브 기능을 얹은 **SwiftUI + WKWebView** 구조입니다. 맥 없이 GitHub Actions(macOS 러너)에서 서명·업로드할 수 있게 준비되어 있습니다.

- 앱 이름(홈 화면): **프리잡스**
- Bundle Identifier: `io.github.yyz3154.freejobs`
- 버전: `1.0.0` (build 2) → **`ios-next-siwa` 브랜치에서 다음 버전(v1.0.16 UI + 로그인/Apple 로그인/계정 탈퇴) 준비 중** (아직 App Store Connect 미제출), iOS 16.0 이상, iPhone 전용(세로)
- 언어: 한국어

## 폴더 구조

```
freejobs-ios/
├── project.yml                     # XcodeGen 프로젝트 정의 (FreeJobs.xcodeproj 는 생성물)
├── scripts/sync_web_assets.sh      # tax/ 의 웹 화면을 앱 번들로 복사
├── .github/workflows/ios-build.yml # macOS 빌드 + TestFlight 업로드(초안)
├── docs/                           # App Store Connect·심사 메모
├── FreeJobs/
│   ├── Info.plist                  # 위치 권한 한국어 문구, 암호화 미사용 (ATS 예외 없음)
│   ├── PrivacyInfo.xcprivacy       # 개인정보 매니페스트(추적 없음·수집 없음)
│   ├── App/                        # SwiftUI 진입점·첫 화면·소개 시트·앱 상태
│   ├── Core/                       # 번들 스킴 핸들러·공고 동기화·네트워크 감시·위치
│   ├── Web/                        # WKWebView 연결, 공유 시트, 주입 스크립트, Sign in with Apple 브리지
│   ├── FreeJobs.entitlements       # Sign in with Apple (com.apple.developer.applesignin = Default)
│   └── Resources/
│       ├── Assets.xcassets         # AppIcon 1024(투명도 없음)·AccentColor·LaunchBackground
│       └── Web/                    # index.html, supabase-config.js, jobs.json, privacy.html, 아이콘들
└── (docs/APP_STORE_CONNECT_KO.md)  # 계정 활성화 후 할 일 체크리스트
```

## 빌드

### 1) 맥에서

```bash
brew install xcodegen
cd freejobs-ios
xcodegen generate
open FreeJobs.xcodeproj      # Xcode에서 실행하거나
xcodebuild -project FreeJobs.xcodeproj -scheme FreeJobs \
  -configuration Release -destination 'generic/platform=iOS' build
```

`DEVELOPMENT_TEAM` 에 애플 개발자 팀 ID를 넣으면 자동 서명으로 실행·아카이브할 수 있습니다.

### 2) GitHub Actions (맥 없이)

워크플로우: `.github/workflows/ios-build.yml`

- **build** — 푸시·PR 마다 서명 없이 컴파일만 확인합니다(시크릿 불필요).
- **testflight** — `workflow_dispatch`(수동 실행)에서만 동작하고, 아래 시크릿이 모두 있을 때 아카이브 → IPA → App Store Connect 업로드까지 합니다.

| 시크릿 | 설명 |
| --- | --- |
| `ASC_KEY_ID` | App Store Connect API 키 ID (예: `2X9ABCDEFG`) |
| `ASC_ISSUER_ID` | 발급자 ID (UUID) |
| `ASC_KEY_P8_BASE64` | `AuthKey_XXXX.p8` 파일을 base64로 인코딩한 값 |
| `APPLE_TEAM_ID` | 애플 개발자 팀 ID (10자리) |

> 키의 액세스는 **Admin** 이어야 합니다. 배포 인증서·App Store 프로파일을 클라우드 서명으로 만들기 때문입니다(App Manager 키는 `exportArchive Cloud signing permission error`). 시크릿 이름이 `ASC_KEY_P_BASE64` 여도 워크플로우가 함께 읽습니다.

> 이 저장소는 공개 저장소이므로 `.p8` 키·인증서는 절대 커밋하지 말고 Secrets 에만 넣습니다.

워크플로우 파일은 저장소 루트의 `.github/workflows/ios-build.yml` 에 두면 됩니다. 이 폴더(`freejobs-ios/`)가 저장소 루트가 되면 파일을 그대로 쓰면 되고, 기존 `gh-youngjun101` 저장소 안에 하위 폴더로 들어가면 파일을 저장소 루트로 옮기세요(스크립트가 프로젝트 위치를 자동으로 찾습니다).

## 웹 화면과의 관계

- 실행하면 번들된 `Resources/Web/index.html` 을 앱 전용 URL 스킴 **`freejobs://app/index.html`** 로 엽니다. `WKURLSchemeHandler`(`FreeJobsSchemeHandler`)가 앱 번들 파일만 응답하므로 HTTP 서버·소켓·포트를 열지 않고, 같은 출처(`freejobs://app`)라서 `fetch('./jobs.json')`·`localStorage`·위치가 정상 동작합니다. ATS 예외도 없습니다.
- 실행할 때와 당겨서 새로고침할 때 `https://yyz3154.github.io/youngjun101/tax/jobs.json` 을 HTTPS로 받아 **공고 목록 필드만** 추려 기기에 저장합니다. 내려받은 HTML·JS·설정값·업데이트 안내는 받지 않으며, 앱 업데이트 없이 새 공고만 반영됩니다.
- 화면(HTML/CSS/JS)을 고치면 `scripts/sync_web_assets.sh` 로 번들을 갱신하고 새 빌드를 올려야 합니다. (안드로이드와 같은 방식)

## 애플 심사(Guideline 4.2) 대응 — 웹뷰만 있는 앱이 아니게 만든 것

| 네이티브 요소 | 동작 |
| --- | --- |
| 번들 화면 + 오프라인 동작 | 인터넷이 없어도 공고·정산 기록이 열립니다. 끊기면 네이티브 오프라인 안내 바 + 다시 시도 |
| 당겨서 새로고침 | 최신 공고를 내려받아 다시 그립니다(웹뷰 자체 새로고침이 아님) |
| 공고 원문 열기 | `SFSafariViewController`(앱 안 Safari) 또는 공유 시트 선택 — 네이티브 액션 시트 |
| 공유 시트 | 공고 링크 공유, CSV·백업 파일을 파일 앱에 저장/공유 |
| 위치 권한 | iOS 한국어 권한 창(`NSLocationWhenInUseUsageDescription`) → CoreLocation 으로 거리순 정렬 |
| Sign in with Apple | iOS 네이티브 `ASAuthorizationAppleIDProvider` + SHA-256 nonce → Supabase `grant_type=id_token` (Apple 웹 OAuth 없음) · 탈퇴 전 재인증(`reauthorizeApple`) |
| 카카오·Google 로그인 | `ASWebAuthenticationSession` 으로 Supabase 승인 페이지 열기 → `freejobs://auth/callback` 복귀 → `FJAuth.handleOAuthCallback(url)` |
| 첫 실행 소개 | 네이티브 SwiftUI 소개 화면(기능 3가지·개인정보 안내) |
| 오류 화면 | 화면을 열지 못하면 네이티브 안내 + 다시 시도 |

## 개인정보

- v1.0.16(다음 버전, `ios-next-siwa`): 강제 로그인 게이트(아이디/이메일·카카오·Google·Apple)와 Supabase 계정 동기화,
  대체강사·구직 게시판, `내 정보 → 계정 탈퇴`가 들어 있다. `supabase-config.js` 는 공개(publishable) 키만 담는다.
- 빌드 2(현재 심사 중 버전): 회원가입·로그인 없음, 정산 기록은 WKWebView 저장소(기기 안)에만 남는다.
- 위치는 거리순 정렬을 켤 때만, 기기 안 거리 계산에만 쓴다.
- `PrivacyInfo.xcprivacy`: 추적 없음, 수집하는 데이터 없음, UserDefaults 사용 사유만 신고. (v1.0.16 에서는 계정·동기화
  데이터가 생겨 이 파일과 `tax/privacy.html` 도 함께 갱신해야 한다.)
- 개인정보처리방침: https://yyz3154.github.io/youngjun101/tax/privacy.html

## TestFlight 실기기 확인 목록

| 확인 | 기대 동작 |
| --- | --- |
| 앱 실행 | 1~2초 안에 채용공고 화면, 첫 실행이면 소개 시트 |
| 공고 목록 | 상단 '기준' 시각이 오늘, 총 건수가 400건 이상 |
| 당겨서 새로고침 | 목록이 다시 그려지고 공고 수가 최신으로 |
| 공고 상세 → 원문 열기 | 'Safari로 열기 / 공유하기 / 취소' 액션 시트 |
| 정산하기 → 인원·일수 입력 | 실수령액이 바로 계산 |
| 리포트 → CSV 내보내기 | 공유 시트 → '파일에 저장' 가능 |
| 백업 파일 저장 / 불러오기 | 공유 시트 저장, 파일 선택 동작 |
| 정렬: 거리순 | 첫 사용 시 한국어 위치 권한 창, 허용하면 가까운 순 |
| 위치 거부 | '출발 지역을 골라주세요'로 대체, 앱은 정상 |
| 비행기 모드 | 오프라인 안내 바 + 저장된 공고·정산 기록 열림 |
| 다크 모드 | 글자·카드가 읽히는지(웹 CSS 대응) |

## 남은 일

1. 애플 개발자 계정 활성화 확인 (2단계 인증·협정 서명 포함)
2. App Store Connect 에 앱 레코드 생성(`io.github.yyz3154.freejobs`) — [docs/APP_STORE_CONNECT_KO.md](docs/APP_STORE_CONNECT_KO.md)
3. App Store Connect API 키 발급 → 위 시크릿 4개 등록
4. 워크플로우 파일 저장소에 추가 → `workflow_dispatch` 로 실행 → TestFlight 빌드 도착 확인
5. TestFlight 실기기 확인(위치 권한·파일 저장·원문 열기·오프라인) 후 심사 제출
