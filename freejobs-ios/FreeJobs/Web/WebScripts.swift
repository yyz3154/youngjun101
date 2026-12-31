import Foundation

/// 웹 화면(index.html)에 문서 시작 시점에 넣는 네이티브 연결 스크립트.
///
/// 1. 위치: `navigator.geolocation.getCurrentPosition` 을 네이티브 CoreLocation 으로 연결.
///    (WKWebView 기본 위치 프롬프트 대신, 한국어 안내 문구가 붙은 iOS 권한 창을 쓴다)
/// 2. 파일 저장: `CSV 내보내기`·`백업 파일 저장` 은 blob 링크라 WKWebView 에서 저장이 안 되므로
///    클릭을 가로채 네이티브 공유 시트(파일 앱에 저장·공유)로 넘긴다.
/// 3. Apple 로그인(v1.0.16+): `window.FreeJobsIOS.signInWithApple()` · `reauthorizeApple()` 를
///    제공한다. 웹 화면은 이 객체가 있을 때만 Apple 로그인 버튼(html.fj-ios-native)을 보여 준다.
///    요청은 `appleSignIn` · `appleReauth` 메시지로 올라가고, 결과는 `window.__fjAppleResult` 로 받는다.
enum WebScripts {

    static let bridge = #"""
(function () {
  if (!window.webkit || !window.webkit.messageHandlers || !window.webkit.messageHandlers.freejobs) return;
  var handler = window.webkit.messageHandlers.freejobs;

  // --- 1. 위치 (거리순 정렬) ---
  var seq = 0;
  var pendingGeo = {};

  window.__fjGeoResult = function (id, granted, lat, lng) {
    var p = pendingGeo[id];
    if (!p) return;
    delete pendingGeo[id];
    try {
      if (granted) {
        p.ok({
          coords: {
            latitude: lat,
            longitude: lng,
            accuracy: 50,
            altitude: null,
            altitudeAccuracy: null,
            heading: null,
            speed: null
          },
          timestamp: Date.now()
        });
      } else {
        p.err({ code: 1, message: 'denied' });
      }
    } catch (e) {}
  };

  try {
    navigator.geolocation.getCurrentPosition = function (ok, err, opts) {
      var id = 'g' + (++seq);
      pendingGeo[id] = { ok: ok || function () {}, err: err || function () {} };
      try {
        handler.postMessage({ type: 'geo', id: id });
      } catch (e) {
        window.__fjGeoResult(id, false, 0, 0);
      }
      var ms = (opts && opts.timeout) || 10000;
      setTimeout(function () {
        var p = pendingGeo[id];
        if (!p) return;
        delete pendingGeo[id];
        try { p.err({ code: 3, message: 'timeout' }); } catch (e) {}
      }, ms);
    };
  } catch (e) {}

  // --- 2. CSV·백업 파일 저장 ---
  function saveBlobLink(anchor) {
    var href = anchor.getAttribute('href') || '';
    if (href.indexOf('blob:') !== 0) return false;
    var name = anchor.getAttribute('download') || '프리잡스.txt';
    fetch(href).then(function (response) {
      return response.blob();
    }).then(function (blob) {
      var reader = new FileReader();
      reader.onload = function () {
        try {
          handler.postMessage({
            type: 'file',
            name: name,
            mime: blob.type || 'application/octet-stream',
            data: String(reader.result)
          });
        } catch (e) {}
      };
      reader.readAsDataURL(blob);
    }).catch(function () {});
    return true;
  }

  document.addEventListener('click', function (event) {
    var target = event.target;
    var anchor = target && target.closest ? target.closest('a[download]') : null;
    if (!anchor) return;
    if (saveBlobLink(anchor)) {
      event.preventDefault();
      event.stopPropagation();
    }
  }, true);

  // --- 3. Apple 로그인 (Sign in with Apple · 계정 탈퇴 재인증) ---
  var appleSeq = 0;
  var pendingApple = {};

  window.__fjAppleResult = function (id, payload) {
    var p = pendingApple[id];
    if (!p) return;
    delete pendingApple[id];
    clearTimeout(p.timer);
    var res = payload || {};
    if (res.ok) {
      p.resolve(res);
    } else {
      var msg = res.message || (res.error === 'canceled' ? 'Apple 인증을 취소했어요' : 'Apple 인증에 실패했어요');
      var err = new Error(msg);
      err.code = res.error || 'failed';
      p.reject(err);
    }
  };

  function appleRequest(type) {
    return new Promise(function (resolve, reject) {
      var id = 'a' + (++appleSeq);
      var timer = setTimeout(function () {
        var p = pendingApple[id];
        if (!p) return;
        delete pendingApple[id];
        var err = new Error('Apple 인증 응답이 없어요. 다시 시도해 주세요');
        err.code = 'timeout';
        reject(err);
      }, 300000);
      pendingApple[id] = { resolve: resolve, reject: reject, timer: timer };
      try {
        handler.postMessage({ type: type, id: id });
      } catch (e) {
        delete pendingApple[id];
        clearTimeout(timer);
        var err = new Error('Apple 인증을 시작하지 못했어요');
        err.code = 'failed';
        reject(err);
      }
    });
  }

  window.FreeJobsIOS = {
    signInWithApple: function () { return appleRequest('appleSignIn'); },
    reauthorizeApple: function () { return appleRequest('appleReauth'); }
  };
})();
"""#

    /// iPhone 상단(노치·다이나믹 아일랜드) 안전 영역만큼 첫 화면 여백을 늘린다.
    /// 웹 화면은 안드로이드와 같은 파일이라, iOS 앱에서만 이 한 줄을 더한다.
    static let layout = #"""
(function () {
  if (document.getElementById('fj-ios-layout')) return;
  var style = document.createElement('style');
  style.id = 'fj-ios-layout';
  style.textContent = '.app{padding-top:calc(12px + env(safe-area-inset-top)) !important}';
  if (document.head) { document.head.appendChild(style); }
})();
"""#
}
