# App Review Notes — FreeJobs (프리잡스)

Paste the English part into App Store Connect → App Review Information → Notes.

---

FreeJobs (프리잡스) is a job-board and pay-estimate app for Korean after-school instructors,
sports coaches and freelancers. It is built with SwiftUI and a bundled WKWebView. All screens
(HTML, CSS, JavaScript, images and the bundled job list) are inside the app bundle and are
read directly from the bundle through a custom in-app URL scheme (`freejobs://app/...`) handled
by a `WKURLSchemeHandler`. The app does not run a web server, does not open any network
listener or local port, and has no App Transport Security exceptions.

What the app does at runtime (everything is visible; nothing is hidden or gated):
- Launch shows the job-board screen (채용공고) directly. The hamburger button (☰) at the top-left opens
the menu with every other screen: Timetable (내 시간표), Home / this month's pay settlement
(홈 · 이번 달 정산), Add income (정산하기 · 입력) and Report / income tax (리포트 · 종소세).
From Home, the bottom tab bar also shows Home, Add income and Report. Nothing depends on
language, region, time, device or a remote setting.
- On launch and on pull-to-refresh the app sends one HTTPS GET to
  https://yyz3154.github.io/youngjun101/tax/jobs.json to download the latest public job list.
  The response is treated as data only: the app accepts only job-listing fields (title,
  organization, region, subject, pay, deadline, contact, source URL, posted date, coordinates,
  days) and discards everything else. No HTML, JavaScript, settings, feature flags or version
  prompts are downloaded or executed. If the request fails, the bundled job list is shown.
- All settlement records, favourites and timetable entries are stored only on the device in
  WebView storage. There is no account, no login, no analytics, no ads and no payments.
- Job posting links open in SFSafariViewController or the iOS share sheet; the web view itself
  only ever loads the bundled `freejobs://` pages.
- CSV export and JSON backup are written to a temporary file and presented with the iOS share
  sheet.
- Distance sorting requests location with a native Korean purpose string
  (NSLocationWhenInUseUsageDescription). Location is used on-device only; denying it leaves
  every feature usable.
- A native SwiftUI onboarding screen explains the three main features on first launch.

What changed in build 2 (in response to the Guideline 5.6 notice for build 1):
- Removed the in-app loopback HTTP server (127.0.0.1) that build 1 used to serve its bundled
  pages. The bundled pages are now loaded directly with `WKURLSchemeHandler`, so the app no
  longer listens on any socket or port.
- Removed the App Transport Security exceptions (`NSAllowsLocalNetworking` and the `localhost`
  exception). The app now makes only standard HTTPS requests.
- Removed any possibility of the downloaded job file changing app behaviour: runtime download
  is validated and reduced to job-listing fields only, and the app has no remote config,
  remote UI switch or update popup.
- Updated the bundled screens to the same version as the public web app and refreshed the
  bundled job list.

Privacy policy: https://yyz3154.github.io/youngjun101/tax/privacy.html
Contact: yyz3154@daum.net

---

한국어 요약(내부용): 웹 화면을 번들하고 `WKURLSchemeHandler`(freejobs://app)로 여는
SwiftUI + WKWebView 하이브리드 앱. 로컬 서버·소켓·ATS 예외 없음. 런타임에는 공개 공고 목록
JSON만 HTTPS로 받아 공고 필드만 추려 기기에 저장하며, 원격 HTML/JS/설정/업데이트 팝업 없음.
계정·서버·데이터 수집 없고 정산 기록은 기기에만 저장된다.
