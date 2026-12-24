package io.github.yyz3154.freejobs;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.ContentValues;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Insets;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.provider.MediaStore;
import android.util.Base64;
import android.util.Log;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.webkit.GeolocationPermissions;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.Toast;

import androidx.webkit.WebViewAssetLoader;

import org.json.JSONObject;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.Map;

/**
 * 프리잡스(tax/index.html)를 WebView로 감싼 앱.
 * - 화면은 https://appassets.androidplatform.net/assets/ 로 제공해 fetch/localStorage/geolocation이 정상 동작한다.
 * - 거리순 정렬을 위한 위치 권한, CSV/백업 파일 저장, 백업 파일 선택을 처리한다.
 */
public class MainActivity extends Activity {

    private static final String TAG = "FreeJobs";
    private static final String START_URL = "https://appassets.androidplatform.net/assets/index.html";
    /** 홈 화면 위젯에서 앱을 열 때 어느 화면을 보여 줄지 지정하는 Intent extra */
    static final String EXTRA_OPEN_VIEW = "open_view";
    static final String OPEN_VIEW_SCHEDULE = "schedule";
    static final String OPEN_VIEW_SCHEDULE_SETTINGS = "schedule_settings";
    /** 앱의 '내 시간표' 화면을 여는 JS: 서랍의 '내 시간표' 메뉴와 같은 동작을 실행한다. */
    private static final String OPEN_SCHEDULE_JS =
            "(function(){try{var b=document.querySelector('.drawer-item[data-dview=\"viewSchedule\"]');"
            + "if(b){b.click();return 'ok';}return 'missing';}catch(e){return 'err';}})()";
    /** 앱의 '내 시간표' + 위젯 테마 설정 시트를 바로 여는 JS (위젯 ⚙️ 버튼). */
    private static final String OPEN_SCHEDULE_SETTINGS_JS =
            "(function(){try{"
            + "if(typeof window.__fjOpenScheduleSettings==='function'){window.__fjOpenScheduleSettings();return 'ok';}"
            + "var b=document.querySelector('.drawer-item[data-dview=\"viewSchedule\"]');if(b)b.click();"
            + "var g=document.getElementById('schSettingsBtn');if(g){g.click();return 'fallback';}return 'missing';"
            + "}catch(e){return 'err';}})()";
    /** 채용공고 목록은 앱에 번들된 사본 대신 항상 최신 웹 데이터를 우선 사용한다(실패하면 번들 사본). */
    private static final String REMOTE_JOBS_URL = "https://yyz3154.github.io/youngjun101/tax/jobs.json";
    private static final String JOBS_PATH = "/assets/jobs.json";
    private static final int REMOTE_JOBS_TIMEOUT_MS = 5000;
    private static final int REQ_LOCATION = 4101;
    private static final int REQ_PICK_FILE = 4102;
    private static final int REQ_NOTIF = 4103;
    /** v1.0.15: 관심 지역 새 공고 알림을 눌러 열 때 필터로 걸 지역 키 JSON 배열(예: ["서울::도봉구","서울::노원구"]) */
    static final String EXTRA_ALERT_REGIONS = "alert_regions";
    static final String EXTRA_ALERT_ID = "alert_id";
    private static final int BG_COLOR = 0xFFF2F4F6;
    /** 뒤로가기를 두 번 눌러 종료할 때의 간격 */
    private static final long BACK_EXIT_WINDOW_MS = 2000;
    /**
     * 뒤로가기 판단은 페이지(JS)에 먼저 물어본다.
     * 'closed' = 열린 팝업·바텀시트·필터를 닫았다 / 'confirm' = 첫 누름(안내만) / 'exit' = 종료.
     * WebView의 canGoBack()만 보면 pushState로 쌓은 이력을 놓쳐 앱이 바로 꺼질 수 있다.
     */
    private static final String BACK_JS =
            "(function(){try{return (window.__fjNativeBack?window.__fjNativeBack():'unknown');}catch(e){return 'unknown';}})()";

    private static final String[] LOCATION_PERMISSIONS = {
            Manifest.permission.ACCESS_FINE_LOCATION,
            Manifest.permission.ACCESS_COARSE_LOCATION
    };

    /** WebView 안의 'CSV 내보내기 / 백업 파일 저장'은 blob: 링크라서 다운로드가 되지 않는다. 클릭을 가로채 네이티브로 저장한다. */
    private static final String DOWNLOAD_SHIM =
            "(function(){"
            + "if(window.__fjDownloadShim) return; if(!window.FreeJobsAndroid) return; window.__fjDownloadShim = 1;"
            + "function handle(a){"
            + "  var href = a.getAttribute('href') || '';"
            + "  if(href.indexOf('blob:') !== 0) return false;"
            + "  var name = a.getAttribute('download') || '프리잡스.txt';"
            + "  fetch(href).then(function(r){ return r.blob(); }).then(function(b){"
            + "    var fr = new FileReader();"
            + "    fr.onload = function(){"
            + "      try { FreeJobsAndroid.saveFile(name, b.type || 'application/octet-stream', String(fr.result)); } catch(e){}"
            + "    };"
            + "    fr.readAsDataURL(b);"
            + "  }).catch(function(){});"
            + "  return true;"
            + "}"
            + "document.addEventListener('click', function(e){"
            + "  var t = e.target;"
            + "  var a = t && t.closest ? t.closest('a[download]') : null;"
            + "  if(!a) return;"
            + "  if(handle(a)){ e.preventDefault(); e.stopPropagation(); }"
            + "}, true);"
            + "})();";

    private FrameLayout root;
    private WebView webView;
    private WebViewAssetLoader assetLoader;
    private ValueCallback<Uri[]> pendingFileCallback;
    private GeolocationPermissions.Callback pendingGeoCallback;
    private String pendingGeoOrigin;
    private byte[] remoteJobsCache;
    private long remoteJobsCacheAt;
    private long lastBackAt;
    private boolean pageLoaded;
    private boolean pendingOpenSchedule;
    private boolean pendingOpenScheduleSettings;
    /** v1.0.12: OAuth 딥링크(freejobs://auth/callback...) 복귀 URL — 페이지 로드 전이면 onPageFinished 에서 전달한다. */
    private String pendingOAuthUrl;
    private int oauthRetryCount;
    /** v1.0.15: 알림을 눌러 열었을 때 적용할 관심 지역 키 — 페이지 로드 전이면 onPageFinished 에서 전달한다. */
    private String pendingAlertRegions;
    private int alertRetryCount;
    /** 알림 스위치가 꺼짐→켜짐으로 바뀔 때만 Android 13+ 알림 권한을 요청하기 위한 직전 상태 */
    private volatile boolean alertWasOn;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        root = new FrameLayout(this);
        root.setBackgroundColor(BG_COLOR);
        root.setLayoutParams(new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        webView = new WebView(this);
        webView.setBackgroundColor(BG_COLOR);
        root.addView(webView, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        setContentView(root);

        setupWindow();
        setupWebView();
        // v1.0.12: OAuth 딥링크(freejobs://auth/callback#access_token=... 또는 ?code=...)로 앱이 열린 경우
        boolean authCallback = consumeAuthDeepLink(getIntent());
        // v1.0.15: 관심 지역 새 공고 알림을 눌러 열린 경우 — 그 지역 필터를 걸도록 페이지에 전달한다
        pendingAlertRegions = authCallback ? null : consumeAlertIntent(getIntent());
        pendingOpenScheduleSettings = !authCallback && wantsOpenScheduleSettings(getIntent());
        pendingOpenSchedule = !authCallback && !pendingOpenScheduleSettings && wantsOpenSchedule(getIntent());
        alertWasOn = JobAlert.prefs(this).getBoolean("on", false);

        if (savedInstanceState != null && webView.restoreState(savedInstanceState) != null) {
            // 이전 상태 복원됨 — 복원 직후에는 onPageFinished 가 다시 오지 않을 수 있어 잠시 뒤 OAuth 복귀를 전달한다.
            if (authCallback) {
                webView.postDelayed(() -> { pageLoaded = true; flushPendingOAuth(); }, 600);
            }
            if (pendingAlertRegions != null) {
                webView.postDelayed(() -> { pageLoaded = true; flushPendingAlert(); }, 600);
            }
        } else {
            webView.loadUrl(START_URL);
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        // 앱을 다시 열면 날짜(요일)가 바뀌었을 수 있으니 홈 화면 시간표 위젯을 최신 상태로 다시 그린다.
        ScheduleWidgetProvider.refreshAll(this);
        // v1.0.15: 앱이 다시 앞으로 나오면 관심 지역 새 공고가 있는지 조용히 확인한다(2분 스로틀·실패 시 무시).
        if (webView != null && pageLoaded) {
            webView.evaluateJavascript(
                    "(function(){try{if(typeof window.__fjJobsCheckNow==='function'){window.__fjJobsCheckNow();return 'ok';}return 'no';}catch(e){return 'err';}})()",
                    null);
        }
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        // v1.0.12: Chrome Custom Tab 에서 OAuth 로그인을 마치고 freejobs://auth/callback 으로 돌아오면
        //   기존 앱(WebView)을 그대로 둔 채 JS(FJAuth.handleOAuthCallback)로 URL 을 넘긴다.
        if (consumeAuthDeepLink(intent)) {
            return;
        }
        // v1.0.15: 관심 지역 알림을 누르면(이미 열려 있는 앱) 그 지역으로 필터를 건다
        String alertRegions = consumeAlertIntent(intent);
        if (alertRegions != null) {
            pendingAlertRegions = alertRegions;
            pendingOpenSchedule = false;
            pendingOpenScheduleSettings = false;
            if (pageLoaded) {
                flushPendingAlert();
            }
            return;
        }
        if (wantsOpenScheduleSettings(intent)) {
            pendingOpenScheduleSettings = true;
            pendingOpenSchedule = false;
            if (pageLoaded) {
                openScheduleSettingsView();
            }
        } else if (wantsOpenSchedule(intent)) {
            pendingOpenSchedule = true;
            pendingOpenScheduleSettings = false;
            if (pageLoaded) {
                openScheduleView();
            }
        }
    }

    private static boolean wantsOpenSchedule(Intent intent) {
        return intent != null
                && OPEN_VIEW_SCHEDULE.equals(intent.getStringExtra(EXTRA_OPEN_VIEW));
    }

    private static boolean wantsOpenScheduleSettings(Intent intent) {
        return intent != null
                && OPEN_VIEW_SCHEDULE_SETTINGS.equals(intent.getStringExtra(EXTRA_OPEN_VIEW));
    }

    /**
     * v1.0.12: OAuth 딥링크 복귀 처리.
     * Intent data 가 freejobs://auth/callback... 이면 전체 URL(해시 포함)을 pendingOAuthUrl 에 담아 두고,
     * 인텐트의 data 는 초기화해 같은 복귀가 다시 처리되지 않게 한다.
     */
    private boolean consumeAuthDeepLink(Intent intent) {
        if (intent == null) {
            return false;
        }
        Uri data = intent.getData();
        if (data == null) {
            return false;
        }
        String scheme = data.getScheme() == null ? "" : data.getScheme().toLowerCase();
        String host = data.getHost() == null ? "" : data.getHost().toLowerCase();
        String path = data.getPath();
        if (!"freejobs".equals(scheme) || !"auth".equals(host) || path == null || !path.startsWith("/callback")) {
            return false;
        }
        String url = data.toString();
        intent.setData(null);
        pendingOAuthUrl = url;
        oauthRetryCount = 0;
        if (pageLoaded) {
            flushPendingOAuth();
        }
        return true;
    }

    /**
     * v1.0.15: 관심 지역 알림 Intent 에서 지역 키 JSON 을 꺼낸다.
     * 알림 PendingIntent 는 extra(EXTRA_ALERT_REGIONS)로, freejobs://jobs?alert_regions=... 딥링크는 data 로 넘어온다.
     * 같은 인텐트로 두 번 적용되지 않도록 extra/data 를 비운다.
     */
    private static String consumeAlertIntent(Intent intent) {
        if (intent == null) {
            return null;
        }
        String extra = intent.getStringExtra(EXTRA_ALERT_REGIONS);
        if (extra != null && !extra.trim().isEmpty()) {
            intent.removeExtra(EXTRA_ALERT_REGIONS);
            return extra.trim();
        }
        Uri data = intent.getData();
        if (data == null) {
            return null;
        }
        String scheme = data.getScheme() == null ? "" : data.getScheme().toLowerCase();
        String host = data.getHost() == null ? "" : data.getHost().toLowerCase();
        if (!"freejobs".equals(scheme) || !"jobs".equals(host)) {
            return null;
        }
        String q = data.getQueryParameter(EXTRA_ALERT_REGIONS);
        intent.setData(null);
        if (q != null && !q.trim().isEmpty()) {
            return q.trim();
        }
        return null;
    }

    /** pendingAlertRegions 를 페이지의 window.__fjOpenAlertRegions(...) 로 전달한다. 페이지 JS 가 아직 없으면 잠시 뒤 재시도. */
    private void flushPendingAlert() {
        if (pendingAlertRegions == null || webView == null) {
            return;
        }
        final String regions = pendingAlertRegions;
        String js = "(function(){try{"
                + "if(typeof window.__fjOpenAlertRegions==='function'){"
                + "return String(window.__fjOpenAlertRegions(" + JSONObject.quote(regions) + "));"
                + "}return 'pending';}catch(e){return 'err';}})()";
        webView.evaluateJavascript(js, value -> {
            String r = normalizeJsResult(value);
            if (("pending".equals(r) || "err".equals(r)) && alertRetryCount < 8 && webView != null) {
                alertRetryCount++;
                pendingAlertRegions = regions;
                webView.postDelayed(MainActivity.this::flushPendingAlert, 500);
            } else {
                alertRetryCount = 0;
                pendingAlertRegions = null;
                Log.i(TAG, "Alert regions delivered: " + r);
            }
        });
    }

    /** 사용자가 알림 스위치를 껐다 켰을 때(꺼짐→켜짐) Android 13+ 알림 권한을 정중히 요청한다. */
    private void maybeRequestNotifPermission(boolean on) {
        boolean was = alertWasOn;
        alertWasOn = on;
        if (!on || was) {
            return;
        }
        runOnUiThread(() -> {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU
                    && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
                requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, REQ_NOTIF);
            }
        });
    }

    /** pendingOAuthUrl 을 WebView 의 window.FJAuth.handleOAuthCallback(url) 로 전달한다. 페이지 JS 가 아직 없으면 잠시 뒤 재시도. */
    private void flushPendingOAuth() {
        if (pendingOAuthUrl == null || webView == null) {
            return;
        }
        final String url = pendingOAuthUrl;
        pendingOAuthUrl = null;
        String js = "(function(){try{"
                + "if(window.FJAuth&&typeof window.FJAuth.handleOAuthCallback==='function'){"
                + "return String(window.FJAuth.handleOAuthCallback(" + JSONObject.quote(url) + "));"
                + "}return 'pending';}catch(e){return 'err';}})()";
        webView.evaluateJavascript(js, value -> {
            String r = normalizeJsResult(value);
            if (("pending".equals(r) || "err".equals(r)) && oauthRetryCount < 8 && webView != null) {
                oauthRetryCount++;
                pendingOAuthUrl = url;
                webView.postDelayed(MainActivity.this::flushPendingOAuth, 500);
            } else {
                oauthRetryCount = 0;
                Log.i(TAG, "OAuth callback delivered: " + r);
            }
        });
    }

    /** 홈 화면 위젯의 격자를 눌러 앱이 열리면 '내 시간표'로 이동한다. */
    private void openScheduleView() {
        pendingOpenSchedule = false;
        pendingOpenScheduleSettings = false;
        if (webView != null) {
            webView.evaluateJavascript(OPEN_SCHEDULE_JS, null);
        }
    }

    /** 홈 화면 위젯의 ⚙️를 눌러 앱이 열리면 '내 시간표'의 위젯 테마 설정 시트를 바로 연다. */
    private void openScheduleSettingsView() {
        pendingOpenSchedule = false;
        pendingOpenScheduleSettings = false;
        if (webView != null) {
            webView.evaluateJavascript(OPEN_SCHEDULE_SETTINGS_JS, null);
        }
    }

    @Override
    protected void onSaveInstanceState(Bundle outState) {
        super.onSaveInstanceState(outState);
        if (webView != null) {
            webView.saveState(outState);
        }
    }

    /** 상태바·내비게이션바 뒤까지 화면을 쓰고(Android 15 edge-to-edge), 시스템 바 높이만큼 안쪽 여백을 준다. */
    private void setupWindow() {
        Window window = getWindow();
        window.setStatusBarColor(Color.TRANSPARENT);
        window.setNavigationBarColor(Color.TRANSPARENT);

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            window.setDecorFitsSystemWindows(false);
            WindowInsetsController controller = window.getInsetsController();
            if (controller != null) {
                int mask = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
                        | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
                controller.setSystemBarsAppearance(mask, mask);
            }
            root.setOnApplyWindowInsetsListener((v, insets) -> {
                Insets bars = insets.getInsets(
                        WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
                Insets ime = insets.getInsets(WindowInsets.Type.ime());
                v.setPadding(bars.left, bars.top, bars.right, Math.max(bars.bottom, ime.bottom));
                return insets;
            });
        } else {
            window.addFlags(WindowManager.LayoutParams.FLAG_DRAWS_SYSTEM_BAR_BACKGROUNDS);
            int flags = View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR;
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                flags |= View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR;
            }
            window.getDecorView().setSystemUiVisibility(flags);
        }

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            WindowManager.LayoutParams params = window.getAttributes();
            params.layoutInDisplayCutoutMode =
                    WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
            window.setAttributes(params);
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    private void setupWebView() {
        assetLoader = new WebViewAssetLoader.Builder()
                .addPathHandler("/assets/", new WebViewAssetLoader.AssetsPathHandler(this))
                .build();

        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        settings.setGeolocationEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setSupportZoom(false);
        settings.setBuiltInZoomControls(false);
        settings.setDisplayZoomControls(false);
        settings.setTextZoom(100);
        settings.setJavaScriptCanOpenWindowsAutomatically(false);
        settings.setMediaPlaybackRequiresUserGesture(true);
        settings.setCacheMode(WebSettings.LOAD_DEFAULT);
        settings.setUserAgentString(settings.getUserAgentString() + " FreeJobs/" + BuildConfig.VERSION_NAME);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            settings.setSafeBrowsingEnabled(true);
        }

        webView.setOverScrollMode(View.OVER_SCROLL_NEVER);
        webView.addJavascriptInterface(new AndroidBridge(), "FreeJobsAndroid");
        webView.addJavascriptInterface(new WidgetBridge(), "FreeJobsWidget");
        webView.setWebViewClient(new AppWebViewClient());
        webView.setWebChromeClient(new AppChromeClient());
        webView.setDownloadListener((url, userAgent, contentDisposition, mimetype, contentLength) -> {
            if (url != null && (url.startsWith("http://") || url.startsWith("https://"))) {
                openExternally(Uri.parse(url));
            }
        });
    }

    private class AppWebViewClient extends WebViewClient {

        @Override
        public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
            Uri url = request.getUrl();
            if (url != null && JOBS_PATH.equals(url.getPath())) {
                byte[] fresh = fetchRemoteJobs();
                if (fresh != null) {
                    return jsonResponse(fresh);
                }
            }
            WebResourceResponse local = assetLoader.shouldInterceptRequest(url);
            if (local != null) {
                return local;
            }
            return super.shouldInterceptRequest(view, request);
        }

        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            Uri url = request.getUrl();
            if (url == null) {
                return true;
            }
            if ("appassets.androidplatform.net".equals(url.getHost())) {
                return false;
            }
            String scheme = url.getScheme() == null ? "" : url.getScheme().toLowerCase();
            if ("http".equals(scheme) || "https".equals(scheme)
                    || "mailto".equals(scheme) || "tel".equals(scheme) || "sms".equals(scheme)) {
                openExternally(url);
            }
            return true;
        }

        @Override
        public void onPageFinished(WebView view, String url) {
            super.onPageFinished(view, url);
            view.evaluateJavascript(DOWNLOAD_SHIM, null);
            pageLoaded = true;
            if (pendingOAuthUrl != null) {
                flushPendingOAuth();
            }
            if (pendingAlertRegions != null) {
                flushPendingAlert();
            }
            if (pendingOpenScheduleSettings) {
                openScheduleSettingsView();
            } else if (pendingOpenSchedule) {
                openScheduleView();
            }
        }
    }

    private class AppChromeClient extends WebChromeClient {

        @Override
        public void onGeolocationPermissionsShowPrompt(String origin, GeolocationPermissions.Callback callback) {
            if (hasLocationPermission()) {
                callback.invoke(origin, true, false);
                return;
            }
            pendingGeoCallback = callback;
            pendingGeoOrigin = origin;
            requestPermissions(LOCATION_PERMISSIONS, REQ_LOCATION);
        }

        @Override
        public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> filePathCallback,
                                         FileChooserParams params) {
            if (pendingFileCallback != null) {
                pendingFileCallback.onReceiveValue(null);
                pendingFileCallback = null;
            }
            pendingFileCallback = filePathCallback;
            Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
            intent.addCategory(Intent.CATEGORY_OPENABLE);
            intent.setType(pickMimeType(params == null ? null : params.getAcceptTypes()));
            try {
                startActivityForResult(Intent.createChooser(intent, "백업 파일 선택"), REQ_PICK_FILE);
            } catch (ActivityNotFoundException e) {
                pendingFileCallback = null;
                filePathCallback.onReceiveValue(null);
                return false;
            }
            return true;
        }
    }

    /** 최신 채용공고 JSON을 내려받는다. 5분 캐시, 실패하면 null을 돌렸주어 번들 사본을 쓴다. */
    private byte[] fetchRemoteJobs() {
        long now = System.currentTimeMillis();
        if (remoteJobsCache != null && now - remoteJobsCacheAt < 5 * 60 * 1000L) {
            return remoteJobsCache;
        }
        HttpURLConnection connection = null;
        try {
            connection = (HttpURLConnection) new URL(REMOTE_JOBS_URL).openConnection();
            connection.setConnectTimeout(REMOTE_JOBS_TIMEOUT_MS);
            connection.setReadTimeout(REMOTE_JOBS_TIMEOUT_MS);
            connection.setRequestProperty("Accept", "application/json");
            if (connection.getResponseCode() != HttpURLConnection.HTTP_OK) {
                return null;
            }
            ByteArrayOutputStream buffer = new ByteArrayOutputStream();
            try (InputStream in = connection.getInputStream()) {
                byte[] chunk = new byte[16 * 1024];
                int read;
                while ((read = in.read(chunk)) != -1) {
                    buffer.write(chunk, 0, read);
                }
            }
            byte[] bytes = buffer.toByteArray();
            if (!looksLikeJson(bytes)) {
                return null;
            }
            remoteJobsCache = bytes;
            remoteJobsCacheAt = now;
            return bytes;
        } catch (Exception e) {
            Log.w(TAG, "remote jobs fetch failed: " + e.getMessage());
            return null;
        } finally {
            if (connection != null) {
                connection.disconnect();
            }
        }
    }

    private static boolean looksLikeJson(byte[] bytes) {
        for (int i = 0; i < bytes.length && i < 64; i++) {
            int c = bytes[i] & 0xFF;
            if (c == ' ' || c == '\n' || c == '\r' || c == '\t' || c == 0xEF || c == 0xBB || c == 0xBF) {
                continue;
            }
            return c == '[' || c == '{';
        }
        return false;
    }

    private static WebResourceResponse jsonResponse(byte[] body) {
        WebResourceResponse response = new WebResourceResponse(
                "application/json", "utf-8", new ByteArrayInputStream(body));
        Map<String, String> headers = new HashMap<>();
        headers.put("Cache-Control", "no-store");
        headers.put("Access-Control-Allow-Origin", "*");
        response.setResponseHeaders(headers);
        return response;
    }

    private boolean hasLocationPermission() {        return checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED
                || checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED;
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == REQ_NOTIF) {
            // 알림 권한 결과를 알림 시트의 안내 문구에 바로 반영한다
            if (webView != null) {
                webView.evaluateJavascript(
                        "(function(){try{if(typeof window.__fjAlertPermChanged==='function')window.__fjAlertPermChanged();}catch(e){}})()", null);
            }
            return;
        }
        if (requestCode == REQ_LOCATION && pendingGeoCallback != null) {
            boolean granted = hasLocationPermission();
            pendingGeoCallback.invoke(pendingGeoOrigin, granted, false);
            pendingGeoCallback = null;
            pendingGeoOrigin = null;
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (requestCode == REQ_PICK_FILE) {
            if (pendingFileCallback == null) {
                return;
            }
            Uri[] result = null;
            if (resultCode == RESULT_OK && data != null && data.getData() != null) {
                result = new Uri[]{data.getData()};
            }
            pendingFileCallback.onReceiveValue(result);
            pendingFileCallback = null;
            return;
        }
        super.onActivityResult(requestCode, resultCode, data);
    }

    private static String pickMimeType(String[] acceptTypes) {
        if (acceptTypes != null) {
            for (String raw : acceptTypes) {
                if (raw == null) {
                    continue;
                }
                for (String part : raw.split(",")) {
                    String candidate = part.trim();
                    if (candidate.contains("/")) {
                        return candidate;
                    }
                }
            }
        }
        return "*/*";
    }

    private void openExternally(Uri uri) {
        try {
            Intent intent = new Intent(Intent.ACTION_VIEW, uri);
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(intent);
        } catch (ActivityNotFoundException e) {
            toastLater("이 링크를 열 수 있는 앱이 없어요");
        }
    }

    private void toastLater(final String message) {
        runOnUiThread(() -> Toast.makeText(MainActivity.this, message, Toast.LENGTH_SHORT).show());
    }

    @Override
    public void onBackPressed() {
        if (webView == null) {
            finish();
            return;
        }
        // ① JS에 먼저 물어본다: 열려 있는 팝업·바텀시트·검색어/필터를 닫고, 기본 목록에서만 종료를 판단한다.
        webView.evaluateJavascript(BACK_JS, value -> handleBackResult(normalizeJsResult(value)));
    }

    private static String normalizeJsResult(String value) {
        if (value == null) {
            return "unknown";
        }
        String v = value.trim();
        if (v.length() >= 2 && v.startsWith("\"") && v.endsWith("\"")) {
            v = v.substring(1, v.length() - 1);
        }
        return v;
    }

    private void handleBackResult(String result) {
        if (webView == null) {
            finish();
            return;
        }
        if ("closed".equals(result)) {
            // ① 페이지가 팝업·바텀시트·필터를 닫았다 → 앱은 그대로 둔다.
            return;
        }
        if ("exit".equals(result)) {
            // ③ 두 번째 누름 → 종료
            finish();
            return;
        }
        if ("confirm".equals(result)) {
            // ③ 기본 목록 첫 누름 → 안내만
            Toast.makeText(this, "한 번 더 누르면 종료됩니다", Toast.LENGTH_SHORT).show();
            return;
        }
        // ② 페이지가 아직 준비되지 않았거나 JS가 없을 때의 안전망
        if (webView.canGoBack()) {
            webView.goBack();
            return;
        }
        long now = System.currentTimeMillis();
        if (now - lastBackAt < BACK_EXIT_WINDOW_MS) {
            finish();
            return;
        }
        lastBackAt = now;
        Toast.makeText(this, "한 번 더 누르면 종료됩니다", Toast.LENGTH_SHORT).show();
    }

    @Override
    protected void onDestroy() {
        if (webView != null) {
            webView.setWebChromeClient(null);
            webView.setWebViewClient(null);
            webView.destroy();
            webView = null;
        }
        super.onDestroy();
    }

    /** 웹(assets/index.html)의 시간표가 바뀔 때마다 FreeJobsWidget.syncSchedule(JSON)으로 들어온다. */
    public class WidgetBridge {

        @JavascriptInterface
        public void syncSchedule(final String json) {
            if (json == null) {
                return;
            }
            ScheduleWidgetProvider.saveSchedule(MainActivity.this, json);
            runOnUiThread(() -> ScheduleWidgetProvider.refreshAll(MainActivity.this));
        }

        /** 3개 시간표 전체({activeId, timetables:[{id,name,items}]})를 저장하고 위젯을 바로 다시 그린다. */
        @JavascriptInterface
        public void syncAllSchedules(final String json) {
            if (json == null) {
                return;
            }
            ScheduleWidgetProvider.saveAllSchedules(MainActivity.this, json);
            runOnUiThread(() -> ScheduleWidgetProvider.refreshAll(MainActivity.this));
        }
    }

    /** JS에서 넘어온 파일(CSV·백업 JSON)을 다운로드 폴더에 저장한다. + v1.0.15 관심 지역 알림 상태 브리지. */
    public class AndroidBridge {

        /** v1.0.15: 관심 지역 알림 전체 상태(켜짐·지역·알림함·읽지 않음·이미 본 공고 기준선)를 저장한다. */
        @JavascriptInterface
        public String setAlertState(final String stateJson) {
            boolean on = JobAlert.applyState(MainActivity.this, stateJson);
            maybeRequestNotifPermission(on);
            return "ok";
        }

        /** v1.0.15: 알림 켜짐/끄기와 관심 지역 목록만 저장하고 백그라운드 확인(WorkManager)을 켜고 끈다. */
        @JavascriptInterface
        public String setAlertConfig(final boolean enabled, final String regionsJson) {
            boolean on = JobAlert.applyConfig(MainActivity.this, enabled, regionsJson);
            maybeRequestNotifPermission(on);
            return "ok";
        }

        /** v1.0.15: 앱이 백그라운드에서 만든 알림함·기준선을 웹이 읽어 간다. */
        @JavascriptInterface
        public String getAlertState() {
            return JobAlert.readState(MainActivity.this);
        }

        /** v1.0.15: 휴대폰 설정에서 알림이 허용돼 있는지 */
        @JavascriptInterface
        public boolean notificationsAllowed() {
            return JobAlert.notificationsAllowed(MainActivity.this);
        }

        @JavascriptInterface
        public void saveFile(String fileName, String mimeType, String dataUrl) {
            if (dataUrl == null) {
                toastLater("파일을 저장하지 못했어요");
                return;
            }
            int comma = dataUrl.indexOf(',');
            if (comma < 0) {
                toastLater("파일을 저장하지 못했어요");
                return;
            }
            String head = dataUrl.substring(0, comma);
            String body = dataUrl.substring(comma + 1);
            byte[] bytes;
            try {
                bytes = head.contains(";base64")
                        ? Base64.decode(body, Base64.DEFAULT)
                        : body.getBytes(StandardCharsets.UTF_8);
            } catch (Exception e) {
                Log.e(TAG, "decode", e);
                toastLater("파일을 저장하지 못했어요");
                return;
            }

            String name = sanitizeFileName(fileName);
            String mime = (mimeType == null || mimeType.trim().isEmpty()) ? guessMime(name) : mimeType;
            try {
                String where = writeToDownloads(name, mime, bytes);
                toastLater(where + "에 저장했어요");
            } catch (Exception e) {
                Log.e(TAG, "saveFile", e);
                toastLater("파일을 저장하지 못했어요");
            }
        }
    }

    private static String sanitizeFileName(String raw) {
        String name = (raw == null) ? "" : raw.trim();
        name = name.replaceAll("[\\\\/:*?\"<>|\\r\\n\\t]", "_");
        if (name.isEmpty()) {
            name = "프리잡스.txt";
        }
        if (!name.contains(".")) {
            name = name + ".txt";
        }
        if (name.length() > 120) {
            int dot = name.lastIndexOf('.');
            String ext = dot > 0 ? name.substring(dot) : "";
            name = name.substring(0, Math.max(1, 120 - ext.length())) + ext;
        }
        return name;
    }

    private static String guessMime(String name) {
        String lower = name.toLowerCase();
        if (lower.endsWith(".csv")) {
            return "text/csv";
        }
        if (lower.endsWith(".json")) {
            return "application/json";
        }
        if (lower.endsWith(".txt")) {
            return "text/plain";
        }
        return "application/octet-stream";
    }

    private String writeToDownloads(String name, String mime, byte[] bytes) throws IOException {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            ContentValues values = new ContentValues();
            values.put(MediaStore.MediaColumns.DISPLAY_NAME, name);
            values.put(MediaStore.MediaColumns.MIME_TYPE, mime);
            values.put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS);
            values.put(MediaStore.MediaColumns.IS_PENDING, 1);
            Uri target = getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
            if (target == null) {
                throw new IOException("다운로드 항목을 만들 수 없습니다");
            }
            try (OutputStream out = getContentResolver().openOutputStream(target)) {
                if (out == null) {
                    throw new IOException("다운로드 스트림을 열 수 없습니다");
                }
                out.write(bytes);
            }
            ContentValues done = new ContentValues();
            done.put(MediaStore.MediaColumns.IS_PENDING, 0);
            getContentResolver().update(target, done, null, null);
            return "다운로드 폴더";
        }

        File dir = getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS);
        if (dir == null) {
            dir = getFilesDir();
        }
        if (!dir.exists() && !dir.mkdirs()) {
            throw new IOException("저장 폴더를 만들 수 없습니다");
        }
        File outFile = new File(dir, name);
        try (OutputStream out = new FileOutputStream(outFile)) {
            out.write(bytes);
        }
        return dir.getAbsolutePath();
    }
}
