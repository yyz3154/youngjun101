import Foundation
import WebKit

/// 앱 번들 안의 프리잡스 화면(HTML·JS·CSS·이미지)을 WKWebView 에 제공하는 저장소.
///
/// WKWebView 는 `freejobs://app/index.html` 같은 앱 전용 URL 스킴 요청을
/// `FreeJobsSchemeHandler` 로 넘긴다. 핸들러는 앱 번들에 들어 있는 파일만 읽어
/// 응답하므로, 네트워크 소켓이나 로컬 HTTP 서버를 전혀 열지 않는다.
/// - `freejobs://app/index.html` : 번들 화면 (항상 앱에 들어 있는 그대로)
/// - `freejobs://app/jobs.json`   : 기기에 저장된 최신 공고 사본이 있으면 그것을,
///                                  없으면 번들 사본을 돌려준다
/// 모든 파일이 같은 `freejobs://app` 출처이므로 `localStorage`(정산·시간표 기록)와
/// 상대 경로 `fetch('./jobs.json')` 이 정상 동작한다.
enum WebAssetStore {

    /// WKWebView 에서 앱 화면을 여는 주소.
    static let startURL = URL(string: "\(FreeJobsSchemeHandler.scheme)://\(FreeJobsSchemeHandler.host)/index.html")!

    /// 스킴 핸들러가 응답할 수 있는 번들 파일 목록. 목록 밖의 요청은 응답하지 않는다.
    static let bundledFiles: [String] = [
        "index.html",
        "supabase-config.js",
        "jobs.json",
        "privacy.html",
        "delete-account.html",
        "manifest.webmanifest",
        "icon-192.png",
        "icon-512.png",
        "apple-touch-icon.png"
    ]

    /// 내려받은 최신 공고(jobs.json)를 보관하는 기기 안 폴더.
    static let cacheDirectoryURL: URL = {
        let fileManager = FileManager.default
        let support = (try? fileManager.url(for: .applicationSupportDirectory,
                                            in: .userDomainMask,
                                            appropriateFor: nil,
                                            create: true)) ?? fileManager.temporaryDirectory
        let directory = support.appendingPathComponent("FreeJobsWeb", isDirectory: true)
        try? fileManager.createDirectory(at: directory, withIntermediateDirectories: true)
        return directory
    }()

    static var jobsCacheURL: URL {
        cacheDirectoryURL.appendingPathComponent("jobs.json")
    }

    /// 파일 이름을 받아 (데이터, MIME 타입)을 돌려준다.
    /// `jobs.json` 은 내려받아 둔 사본이 있으면 그 파일을 먼저 쓴다.
    static func data(forFile name: String) -> (data: Data, mime: String)? {
        guard bundledFiles.contains(name) else { return nil }
        if name == "jobs.json", let cached = try? Data(contentsOf: jobsCacheURL), !cached.isEmpty {
            return (cached, mimeType(for: name))
        }
        let ns = name as NSString
        guard let url = Bundle.main.url(forResource: ns.deletingPathExtension,
                                        withExtension: ns.pathExtension),
              let data = try? Data(contentsOf: url) else { return nil }
        return (data, mimeType(for: name))
    }

    static func mimeType(for name: String) -> String {
        switch (name as NSString).pathExtension.lowercased() {
        case "html", "htm": return "text/html; charset=utf-8"
        case "json": return "application/json; charset=utf-8"
        case "js": return "text/javascript; charset=utf-8"
        case "css": return "text/css; charset=utf-8"
        case "png": return "image/png"
        case "jpg", "jpeg": return "image/jpeg"
        case "svg": return "image/svg+xml"
        case "webmanifest", "jsonmanifest": return "application/manifest+json"
        case "ico": return "image/x-icon"
        case "woff2": return "font/woff2"
        default: return "application/octet-stream"
        }
    }

    /// 공고 데이터 중 앱이 화면에 보여 주는 필드. 이 밖의 값은 저장하지 않는다.
    static let jobKeys: Set<String> = [
        "id", "region", "area", "sports", "type", "org", "title",
        "pay", "deadline", "apply", "url", "posted", "lat", "lng", "days"
    ]

    /// 내려받은 JSON 을 검증해 공고 목록 데이터만 남긴 JSON 으로 돌려준다.
    /// 화면·설정·버전 안내처럼 앱 동작을 바꾸는 값은 받지 않는다. 형식이 맞지 않으면 nil.
    static func sanitizeJobsPayload(_ data: Data) -> (data: Data, count: Int)? {
        guard !data.isEmpty, data.count < 8 * 1024 * 1024,
              let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let jobs = object["jobs"] as? [[String: Any]] else { return nil }

        var cleaned: [[String: Any]] = []
        cleaned.reserveCapacity(jobs.count)
        for job in jobs {
            guard let id = job["id"] as? String, !id.isEmpty,
                  let title = job["title"] as? String, !title.isEmpty else { continue }
            var item: [String: Any] = [:]
            for key in jobKeys {
                if let value = job[key], !(value is NSNull) {
                    item[key] = value
                }
            }
            cleaned.append(item)
        }
        guard !cleaned.isEmpty else { return nil }

        var result: [String: Any] = ["jobs": cleaned]
        if let updatedAt = object["updatedAt"] as? String {
            result["updatedAt"] = updatedAt
        }
        guard let out = try? JSONSerialization.data(withJSONObject: result, options: []) else { return nil }
        return (out, cleaned.count)
    }
}

/// `freejobs://` 요청을 앱 번들 파일과 기기 안 공고 사본으로 응답하는 WKURLSchemeHandler.
/// 외부로 나가는 소켓을 열지 않으며, 정해진 파일 이름만 응답한다.
/// 요청은 WKWebView 가 부른 자리(메인 스레드)에서 바로 읽어 응답한다.
final class FreeJobsSchemeHandler: NSObject, WKURLSchemeHandler {

    static let scheme = "freejobs"
    static let host = "app"

    func webView(_ webView: WKWebView, start urlSchemeTask: WKURLSchemeTask) {
        guard let url = urlSchemeTask.request.url else {
            urlSchemeTask.didFailWithError(URLError(.badURL))
            return
        }
        guard url.scheme?.lowercased() == Self.scheme,
              url.host?.lowercased() == Self.host else {
            urlSchemeTask.didFailWithError(URLError(.unsupportedURL))
            return
        }

        var name = url.path
        if name.isEmpty || name == "/" { name = "/index.html" }
        name = String(name.dropFirst())
        guard let file = WebAssetStore.data(forFile: name) else {
            urlSchemeTask.didFailWithError(URLError(.fileDoesNotExist))
            return
        }

        let response = URLResponse(url: url,
                                   mimeType: file.mime,
                                   expectedContentLength: file.data.count,
                                   textEncodingName: nil)
        urlSchemeTask.didReceive(response)
        urlSchemeTask.didReceive(file.data)
        urlSchemeTask.didFinish()
    }

    func webView(_ webView: WKWebView, stop urlSchemeTask: WKURLSchemeTask) {
        // 응답을 바로 마치므로 취소 시 따로 정리할 것이 없다.
    }
}
