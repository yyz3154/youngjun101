# WebView 안의 JS 인터페이스(파일 저장)는 이름으로 호출되므로 유지한다.
-keepclassmembers class io.github.yyz3154.freejobs.MainActivity$AndroidBridge {
    @android.webkit.JavascriptInterface <methods>;
}
