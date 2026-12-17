# App Review Notes — FreeJobs (프리잡스)

Paste the English part into App Store Connect → App Review Information → Notes.

---

FreeJobs (프리잡스) is a job-board and pay-estimate app for Korean after-school instructors,
sports coaches and freelancers. It is built with SwiftUI and a bundled WKWebView. All app screens
are shipped inside the app bundle and served from a loopback-only local web server on the device
(127.0.0.1); nothing is loaded from a website at runtime except the daily job list JSON.

What is native (not a website wrapper):
- The app runs fully offline: bundled screens, saved settlements and job postings all open without
  a network. When the network drops, a native offline banner with a "retry" button appears.
- Pull-to-refresh downloads the latest job postings JSON and re-renders with a native progress
  indicator.
- Job posting links open in SFSafariViewController, or can be shared with the iOS share sheet
  (native action sheet: "Open in Safari" / "Share").
- CSV export and JSON backup are written to a temporary file and presented with the iOS share
  sheet, so users can save them to the Files app.
- The "sort by distance" feature requests location with a native Korean purpose string
  (NSLocationWhenInUseUsageDescription). Location is used on-device only for distance sorting;
  denying it leaves every feature usable.
- A native SwiftUI onboarding screen explains the three main features on first launch.

Account and data:
- No account, no login, no server. Settlement records are stored only in the on-device WebView
  storage. We do not collect any data (App Privacy: Data Not Collected).
- Job postings are collected from publicly published Korean education office / school notices and
  are refreshed daily; the JSON is hosted at
  https://yyz3154.github.io/youngjun101/tax/jobs.json

Privacy policy: https://yyz3154.github.io/youngjun101/tax/privacy.html
Contact: yyz3154@daum.net

---

한국어 요약(내부용): 웹 화면을 번들해 기기 안 루프백 서버로 여는 하이브리드 앱이며, 오프라인 동작·
당겨서 새로고침·Safari 열기·공유 시트·위치 권한·네이티브 소개 화면을 갖추고 있다. 계정·서버·데이터
수집이 없고 정산 기록은 기기에만 저장된다.
