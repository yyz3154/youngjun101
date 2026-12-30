/* 프리잡스(FreeJobs) 서비스 워커 — 2026-12-31
 *
 * 목적: 지하철·운전 중처럼 인터넷이 잠깐 끊겨도 앱 셸(index.html)과 마지막으로 받아 둔
 *       공고 목록(jobs.json)을 보여 주는 "가벼운 오프라인 캐시". 오프라인 전용 보조 장치다.
 *
 * 원칙
 *  - index.html · jobs.json 은 항상 **네트워크 우선(network-first)**.
 *      온라인이면 새 파일을 그대로 쓰고 캐시만 갱신한다 → 구버전 화면에 갇히지 않는다.
 *      오프라인(또는 3.5초 안에 응답이 없을 때)에만 캐시로 넘어간다.
 *  - 아이콘 · 매니페스트 · og-image 같은 정적 셸은 cache-first(stale-while-revalidate).
 *  - admin/ 아래, 교차 출처(supabase 등), GET 이 아닌 요청은 가로채지 않는다.
 *  - 캐시 이름에 버전을 넣고 activate 때 옛 버전 캐시를 지운다.
 */
'use strict';

var VERSION = 'v1';
var CACHE_PREFIX = 'freejobs-shell-';
var CACHE = CACHE_PREFIX + VERSION;
var NET_TIMEOUT_MS = 3500;

// 정적 셸(같은 출처) — cache-first 대상. 경로는 서비스 워커 위치(tax/) 기준 상대 경로.
var SHELL_ASSETS = [
  'manifest.webmanifest',
  'icon-192.png',
  'icon-512.png',
  'apple-touch-icon.png',
  'og-image.png'
];

function absUrl(rel) {
  return new URL(rel, self.registration.scope).href;
}

function isOk(res) {
  return !!(res && res.ok && res.type !== 'opaque');
}

function putSafe(cache, key, res) {
  try {
    // async 이지만 실패해도 본 응답에는 영향이 없게 한다.
    var p = cache.put(key, res);
    if (p && p.catch) p.catch(function () {});
  } catch (e) {}
}

// ── install: 정적 셸 + index.html 미리 받아 두기(하나라도 실패해도 설치는 계속) ──
self.addEventListener('install', function (event) {
  event.waitUntil(
    caches.open(CACHE).then(function (cache) {
      var list = ['index.html'].concat(SHELL_ASSETS);
      return Promise.all(list.map(function (rel) {
        return fetch(absUrl(rel), { cache: 'reload' }).then(function (res) {
          if (isOk(res)) return cache.put(absUrl(rel), res);
        }).catch(function () {});
      }));
    }).then(function () {
      return self.skipWaiting();
    })
  );
});

// ── activate: 옛 버전 캐시 삭제 + 바로 제어 ──
self.addEventListener('activate', function (event) {
  event.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(keys.filter(function (k) {
        return k.indexOf(CACHE_PREFIX) === 0 && k !== CACHE;
      }).map(function (k) { return caches.delete(k); }));
    }).then(function () {
      return self.clients.claim();
    })
  );
});

function offlineHtml() {
  var html = '<!doctype html><html lang="ko"><meta charset="utf-8">' +
    '<meta name="viewport" content="width=device-width, initial-scale=1">' +
    '<title>프리잡스 · 오프라인</title>' +
    '<body style="margin:0;font-family:-apple-system,BlinkMacSystemFont,\'Malgun Gothic\',sans-serif;background:#fff;color:#191f28;display:flex;min-height:100vh;align-items:center;justify-content:center;text-align:center;padding:24px;box-sizing:border-box">' +
    '<div><div style="font-size:44px;font-weight:800;color:#3182f6;letter-spacing:-1px">프리잡스</div>' +
    '<p style="margin:14px 0 0;font-size:16px;line-height:1.6;color:#4e5968">지금은 오프라인이라<br>화면을 불러오지 못했어요.<br>인터넷에 연결되면 다시 열어 주세요.</p></div></body></html>';
  return new Response(html, {
    status: 200,
    headers: { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store' }
  });
}

// ── network-first: 온라인이면 최신, 실패/지연이면 캐시 ──
//  · 브라우저 HTTP 캐시(heuristic)에 옛 index.html이 남아 있지 않도록 'no-cache'로 보낸다.
//    (서버에 If-Modified-Since 로 물어보고, 안 바뀌었으면 304 → 빠름 · 바뀌었으면 새 파일)
//  · navigation 요청(mode:'navigate')은 new Request(req, …) 로 복제할 수 없어 URL 로 새 GET 요청을 만든다.
function freshRequest(req) {
  try {
    return new Request(req.url, { cache: 'no-cache', credentials: 'same-origin', redirect: 'follow' });
  } catch (e) {
    return req;
  }
}

function networkFirst(req, key, htmlFallback) {
  return caches.open(CACHE).then(function (cache) {
    return cache.match(key, { ignoreSearch: true }).then(function (cached) {
      var net = fetch(freshRequest(req)).then(function (res) {
        if (isOk(res)) putSafe(cache, key, res.clone());
        return res;
      });
      if (!cached) {
        return net.catch(function () {
          return htmlFallback ? offlineHtml() : new Response('', { status: 504, statusText: 'offline' });
        });
      }
      return new Promise(function (resolve) {
        var done = false;
        var timer = setTimeout(function () {
          if (!done) { done = true; resolve(cached); }   // 느린 네트워크: 캐시로 먼저 그리고, 응답은 계속 받아 캐시만 갱신
        }, NET_TIMEOUT_MS);
        net.then(function (res) {
          if (done) return;
          done = true;
          clearTimeout(timer);
          resolve(isOk(res) ? res : cached);              // 서버 오류(404·5xx)면 캐시로 대체
        }).catch(function () {
          if (done) return;
          done = true;
          clearTimeout(timer);
          resolve(cached);
        });
      });
    });
  });
}

// ── stale-while-revalidate: 캐시 먼저, 뒤에서 갱신 ──
function staleWhileRevalidate(req, key) {
  return caches.open(CACHE).then(function (cache) {
    return cache.match(key).then(function (cached) {
      var net = fetch(req).then(function (res) {
        if (isOk(res)) putSafe(cache, key, res.clone());
        return res;
      }).catch(function () { return cached; });
      return cached || net;
    });
  });
}

self.addEventListener('fetch', function (event) {
  var req = event.request;
  if (req.method !== 'GET') return;

  var url;
  try { url = new URL(req.url); } catch (e) { return; }
  if (url.origin !== self.location.origin) return;                 // supabase 등 교차 출처는 그대로 통과

  var scope;
  try { scope = new URL(self.registration.scope); } catch (e) { return; }
  if (url.pathname.indexOf(scope.pathname) !== 0) return;          // 서비스 워커 범위(tax/) 밖은 손대지 않음
  var rel = url.pathname.slice(scope.pathname.length);             // '', 'index.html', 'jobs.json', 'admin/...'

  if (rel === 'admin' || rel.indexOf('admin/') === 0) return;      // 관리자 페이지는 캐시하지 않음
  if (rel === 'sw.js') return;

  // 1) 앱 셸: 루트('/tax/') 또는 index.html — 네트워크 우선, 오프라인일 때만 캐시
  if (rel === '' || rel === 'index.html') {
    event.respondWith(networkFirst(req, absUrl('index.html'), true));
    return;
  }

  // 2) 공고 데이터: jobs.json(?t=... 쿼리 포함) — 네트워크 우선, 오프라인일 때 마지막 공고
  if (rel === 'jobs.json') {
    event.respondWith(networkFirst(req, absUrl('jobs.json'), false));
    return;
  }

  // 3) 정적 셸(아이콘·매니페스트·og-image) — 캐시 먼저
  if (SHELL_ASSETS.indexOf(rel) !== -1) {
    event.respondWith(staleWhileRevalidate(req, absUrl(rel)));
    return;
  }
  // 그 밖의 요청(privacy.html, seo/*.html, supabase-config.js 등)은 브라우저 기본 처리.
});

// 페이지에서 새 버전으로 바로 바꾸고 싶을 때: navigator.serviceWorker.controller.postMessage({type:'SKIP_WAITING'})
self.addEventListener('message', function (event) {
  if (event && event.data && event.data.type === 'SKIP_WAITING') self.skipWaiting();
});
