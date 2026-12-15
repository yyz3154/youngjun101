# 프리잡스 Android 앱 (WebView 래퍼)

`tax/index.html`(프리잡스 웹 앱)을 그대로 번들해 Play Store용 `.aab`와 테스트용 `.apk`를 만든다.

- 앱 이름: `프리잡스`
- 패키지: `io.github.yyz3154.freejobs`
- versionCode `1` / versionName `1.0.0`
- minSdk 24 / targetSdk 36 (2026년 8월 31일부터 Play 신규 앱은 API 36 이상 필수)
- 권한: INTERNET, ACCESS_COARSE_LOCATION, ACCESS_FINE_LOCATION (거리순 정렬)

## 빌드

로컬에 JDK 17과 Android SDK가 있고, 업로드 키스토어가 환경변수로 준비된 경우:

```bash
cd android
export ANDROID_KEYSTORE_PATH=/절대경로/freejobs-upload.jks
export ANDROID_KEYSTORE_PASS=...
export ANDROID_KEY_ALIAS=freejobs
export ANDROID_KEY_PASS=...
gradle bundleRelease assembleRelease
```

산출물:

- `app/build/outputs/bundle/release/app-release.aab` → Play Console 업로드용
- `app/build/outputs/apk/release/app-release.apk` → 폰 직접 설치용

웹 앱 자산은 `tax/index.html`, `tax/jobs.json`, `tax/privacy.html`에서 빌드 시점에 `app/src/main/assets/`로 자동 복사된다(`syncWebAssets`). 저장소에 사본을 두지 않으므로 웹 화면을 고치고 커밋하면 다음 빌드에 그대로 반영된다.

## GitHub Actions (아직 저장소에 추가하지 않음)

워크플로우 파일은 `play_store_assets/build-freejobs-android.yml`에 준비되어 있다. Pickle의 GitHub 연결에 워크플로우 파일 쓰기 권한이 없어 저장소에 직접 올리지 못했으니, GitHub 웹에서 `.github/workflows/build-freejobs-android.yml`로 추가하면 된다. `main`에 `android/**` 또는 `tax/**`가 푸시될 때 자동 빌드하고, 저장소 Secrets의 업로드 키로 서명해 `freejobs-android` 아티팩트로 올린다. 시크릿이 없으면 빌드하지 않고 경고만 남기고 끝난다.

필요한 Secrets(공개 저장소이므로 키스토어는 절대 커밋 금지):

| 이름 | 설명 |
| --- | --- |
| `ANDROID_KEYSTORE_BASE64` | upload keystore(.jks)의 base64 |
| `ANDROID_KEYSTORE_PASS` | 키스토어 비밀번호 |
| `ANDROID_KEY_ALIAS` | 키 별칭 (`freejobs`) |
| `ANDROID_KEY_PASS` | 키 비밀번호 (PKCS12라 키스토어와 동일) |

## 웹 앱과 다른 점

- 외부 채용공고 링크·지원 링크는 앱 안이 아니라 기본 브라우저로 열린다.
- `CSV 내보내기`/`백업 파일 저장`은 blob 링크라서 브라우저 대신 앱이 직접 다운로드 폴더에 저장한다.
- `백업 파일 불러오기`는 안드로이드 파일 선택창을 띄운다.
- 위치 권한을 허용하면 '내 위치' 기준 거리순 정렬이 동작한다(거부해도 출발 지역 선택은 그대로 사용 가능).
