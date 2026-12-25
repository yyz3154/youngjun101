# App Review Notes — FreeJobs (프리잡스) · v1.0.16 (다음 iOS 버전)

> 사용법
> 1. 아래 **English** 부분을 App Store Connect → 앱 정보 → **App Review Information → Notes** 에 붙여넣습니다.
> 2. 같은 화면의 **Sign-In Information**(User name / Password)에 **심사용 테스트 계정**을 입력합니다.
> 3. 테스트 계정은 제출 전에 앱에서 직접 만들어 둡니다(아래 "테스트 계정 안내" 참고). `[TEST ACCOUNT]` 자리는 Notes 안에서 지우거나 그대로 둬도 됩니다(계정 정보는 Notes 가 아닌 Sign-In Information 칸에만 적습니다).

---

## English (paste into App Review Notes)

Hello App Review Team,

FreeJobs (프리잡스) is a Korean job-board, timetable and pay-settlement app for after-school
instructors, sports coaches and freelancers. It is built with SwiftUI and a bundled WKWebView.
All screens (HTML, CSS, JavaScript, images and the bundled job list) are inside the app bundle
and are read directly from the bundle through a custom in-app URL scheme (`freejobs://app/...`)
handled by a `WKURLSchemeHandler`. The app does not run a web server, does not open any network
listener or local port, and has no App Transport Security exceptions.

### 1. Signing in — and the demo account for App Review

This version adds an account so that the user's timetable, settlement records, favourites and
community posts can be kept and synced across devices. The app opens on a login screen
(`프리잡스` — ID/email + password, 회원가입 / sign up, or a social login button). Every feature
is available immediately after signing in; there is no invitation code, approval step or hidden
menu.

Login options shown on the login screen:
- ID (or email) + password — `아이디 또는 이메일` / `비밀번호` fields and a `로그인` button;
  new users can create an account with the `회원가입` link (any ID of 6–20 characters and a
  password of 8+ characters; no e-mail verification is required).
- Kakao — `카카오로 시작하기`
- Google — `Google로 계속하기`
- Sign in with Apple — the black circular Apple-logo button (iOS only; see §2)

**Demo account (please use this for review):** `[TEST ACCOUNT — enter the demo ID and password in App Review Information → Sign-In Information]`
The demo account is an ordinary account created through the app's own sign-up (ID + password); it
has no special privileges and contains no other users' data. You may also create a new account
yourself with the `회원가입` link — sign-up is open to everyone.

### 2. Sign in with Apple (Guideline 4.8)

On iOS the login screen shows Sign in with Apple alongside the other login options. It uses the
native `ASAuthorizationAppleIDProvider` sheet (no web page is shown for Apple). The app sends a
SHA-256-hashed nonce in the Apple request, and passes the returned identity token and the original
nonce to our authentication backend (Supabase Auth, `grant_type=id_token`, provider `apple`) over
HTTPS. Apple only returns the user's name on first sign-in, so the app saves that name to the
user's profile at first sign-in. The app does not collect the user's Apple password and does not
use any web-based Apple OAuth flow.

### 3. Account deletion (Guideline 5.1.1(v))

Users can delete their account and all associated data from inside the app:

1. Open the bottom tab **`내 정보`** (My Info).
2. Scroll to the bottom of the screen. Under the settings card, just above the bottom tab bar,
   there is a small gray link **`계정 탈퇴`** (Delete account).
3. A confirmation sheet opens: **`정말 탈퇴하시겠어요?`**. It lists what will be deleted (timetable,
   settlement records, favourite jobs, notification settings, substitute-teacher posts and
   applications, instructor profile, profile and login account).
4. Tick **`위 내용을 확인했고, 탈퇴에 동의해요`** and tap **`탈퇴하기`** (the button is enabled only
   after ticking).
5. For accounts created with **Sign in with Apple**, the native Apple sheet appears one more time
   (re-authorization — required by Apple so that the app can revoke the user's Apple tokens via
   the Sign in with Apple REST API). After that the account is deleted. For other accounts
   (ID, Kakao, Google) deletion runs right away after step 4.
6. On success the app clears its local data and returns to the login screen. Deletion is
   permanent and cannot be undone.

What is deleted: the login account (auth user, identities and sessions), profile, synced
timetable / settlements / favourites / settings, substitute-teacher posts and applications,
instructor profile, reports and blocks. One moderation record — job postings hidden by an
administrator (`hidden_jobs`) — is kept but is de-identified (no link to the deleted account).
If the user closes the Apple sheet or a deletion request fails, the account stays intact and the
button becomes available again.

### 4. Data, sync and privacy

- Account data is stored in our backend (Supabase — PostgreSQL with Row-Level Security) so the
  user's own records can be restored on another device: account identifier/e-mail (or Apple's
  private relay address), nickname, login provider; the user's timetable, settlement records,
  favourite jobs/tabs, notification settings; and community content the user creates
  (substitute-teacher posts and applications, instructor profile, reports and blocks).
- Each user can read or change only their own records (Row-Level Security policies); community
  posts are shown publicly with school names masked, and blocked users' content is hidden.
- No ads, no analytics/tracking SDKs, no payments, no purchase.
- Settlement records and timetable entries are stored on the device in WebView storage as well,
  and synced to the user's account when signed in.
- Location is requested only when the user turns on distance sorting, with a Korean purpose
  string (`NSLocationWhenInUseUsageDescription`); it is used on-device only for distance
  calculation and is never sent to a server. Denying it leaves every feature usable.
- The app downloads only the public job-list JSON over HTTPS
  (`https://yyz3154.github.io/youngjun101/tax/jobs.json`) on launch and on pull-to-refresh.
  The response is treated as data only: the app keeps job-listing fields (title, organization,
  region, subject, pay, deadline, contact, source URL, posted date, coordinates, days) and
  discards everything else. No HTML, JavaScript, configuration, feature flags or update prompts
  are ever downloaded or executed.

### 5. Everything is visible — Guideline 5.6 (no hidden features)

- Launch always shows the same login screen. After sign-in the app opens the job board
  (`채용공고`) with the bottom tabs `채용공고` (job board), `시간표` (timetable), `정산`
  (settlement: home / add income / report) and `내 정보` (my info). The `대체강사·구직`
  (substitute-teacher / instructor board) button sits on the job-board header. Every screen is
  reachable immediately; nothing depends on language, region, time, device or a remote setting.
- The login screen is not a gate that hides content from review: it is the app's normal start
  screen, the same for every user, and the demo account above opens all features.
- The web view loads only bundled `freejobs://app/...` pages from a fixed file whitelist.
  External links (job postings) are cancelled inside the web view and handed to
  `SFSafariViewController` or the iOS share sheet.
- For Kakao and Google sign-in, the app opens the provider's sign-in page in the system
  authentication session (`ASWebAuthenticationSession`) and returns to the app through its
  callback URL (`freejobs://auth/callback`). No other external page is opened inside the app.
- The iOS app has no remote-config switch, no feature flags and no "new version" popup.
- User-generated content (substitute-teacher posts, instructor profiles) can be reported and
  users can be blocked; our administrator reviews reports and can hide posts.
- CSV export and JSON backup are written to a temporary file and presented with the iOS share
  sheet.

### 6. What changed since build 2 (response to the Guideline 5.6 notice for build 1)

- Build 2: removed the in-app loopback HTTP server (127.0.0.1) and the App Transport Security
  exceptions; bundled pages are served by `WKURLSchemeHandler` (`freejobs://app/...`); the
  downloaded job JSON is reduced to job-listing fields only; the remote update popup is disabled
  on iOS.
- This build: adds the account / login screen (ID + password, Kakao, Google, Sign in with Apple),
  server sync, the substitute-teacher / instructor community board with reporting and blocking,
  and in-app account deletion. All of these are visible on the first screen and under `내 정보`.

Privacy policy: https://yyz3154.github.io/youngjun101/tax/privacy.html
Contact: yyz3154@daum.net · +82 10-5738-3155
Developer: Youngjun Yoo (유영준)

---

## 한국어 요약 (내부용 · Notes 에 붙이지 않음)

- 웹 화면(`tax/index.html` v1.0.16)을 번들하고 `WKURLSchemeHandler`(freejobs://app)로 여는
  SwiftUI + WKWebView 하이브리드 앱. 로컬 서버·소켓·ATS 예외 없음.
- **이번 버전의 변경**: 강제 로그인 게이트(아이디/이메일·카카오·Google·Apple), Supabase 계정·동기화,
  대체강사·구직 게시판(신고·차단·관리자 숨김), 내 정보 맨 아래 `계정 탈퇴`(확인 모달 + Apple 재인증).
- **심사용 테스트 계정**: App Store Connect → App Review Information → Sign-In Information 에
  아이디·비밀번호를 넣는다. Notes 본문에는 계정 값을 적지 않는다.
- **Apple 로그인**: iOS 네이티브 `ASAuthorizationAppleIDProvider` + SHA-256 nonce →
  Supabase `grant_type=id_token`(provider apple). Apple 웹 OAuth 페이지를 쓰지 않는다.
- **계정 탈퇴 경로**: 하단 탭 `내 정보` → 맨 아래 작은 회색 `계정 탈퇴` 링크 → `정말 탈퇴하시겠어요?`
  모달 → 동의 체크 → `탈퇴하기`. Apple 계정이면 Apple 재인증 시트가 한 번 더 뜨고(Apple 토큰
  회수용), 그 외 계정은 바로 삭제된다. 성공하면 로컬 데이터를 지우고 로그인 화면으로 돌아간다.
- **5.6 대응**: 번들 `freejobs://app/...`만 웹뷰에서 열고, 외부 링크는 SFSafariViewController·공유
  시트로 넘김. `jobs.json`은 공고 필드만 추림. iOS 원격 업데이트 팝업 없음. 첫 화면부터 모든 기능이
  보이며 언어·지역·시간·기기·원격 설정에 따른 차등 노출 없음.
- **카카오·Google 로그인(iOS)**: `ASWebAuthenticationSession`으로 Supabase 승인 페이지를 열고
  `redirect_to=freejobs://auth/callback`으로 복귀 → `FJAuth.handleOAuthCallback(url)`.

## 테스트 계정 안내 (제출 전 할 일)

- [ ] 앱(또는 웹)에서 심사용 계정을 하나 만든다 — 예: 아이디 `reviewer01`, 비밀번호 8자 이상.
      (아이디/비밀번호 로그인은 이메일 인증이 필요 없어 앱의 `회원가입`에서 바로 만든다.)
- [ ] App Store Connect → App Review Information → **Sign-In Information** 에 같은 아이디·비밀번호를 입력.
- [ ] Notes 첫 문단의 `[TEST ACCOUNT …]` 자리는 지우거나 "Use the demo account in Sign-In Information" 로 바꾼다.
- [ ] (선택) 심사용 계정으로 Apple 로그인·계정 탈퇴·카카오/Google 로그인을 한 번씩 해 보고 TestFlight 메모를 남긴다.
- [ ] `PrivacyInfo.xcprivacy`(현재 “수집 데이터 없음”)와 App Store Connect 의 **App Privacy** 답변을 이번 버전(계정·이메일·사용자 콘텐츠·진단 없음 등)에 맞게 갱신한다.
- [ ] `tax/privacy.html` 은 main 최신본(로그인·계정 탈퇴·Apple 로그인 문구 포함)을 번들에 넣었다 — 라이브 페이지와 같은 내용인지 한 번 확인한다.
