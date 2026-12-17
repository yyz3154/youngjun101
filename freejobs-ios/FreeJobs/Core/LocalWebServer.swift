import Foundation
import Network

/// 프리잡스 화면(번들된 index.html) 기기 안에서만 여는 초소형 HTTP 서버.
///
/// WKWebView 는 `file://` 로 열면 `fetch('./jobs.json')`, `localStorage`, 위치 정보가
/// 제대로 동작하지 않는다. 그래서 127.0.0.1 루프백에만 열린 임시 포트로 번들 파일을
/// 제공한다. 외부 네트워크로 노출되지 않으며, 정산 기록은 여전히 기기 안 WKWebView
/// 저장소에만 남는다.
final class LocalWebServer {

    static let shared = LocalWebServer()

    /// 번들에서 꺼내 서비스 폴더로 복사하는 파일 목록.
    /// (jobs.json 은 앱 업데이트 때 덮어쓰지 않고 최신 내려받은 사본을 유지한다)
    private static let bundledFiles = [
        "index.html",
        "jobs.json",
        "privacy.html",
        "manifest.webmanifest",
        "icon-192.png",
        "icon-512.png",
        "apple-touch-icon.png"
    ]

    private let queue = DispatchQueue(label: "io.github.yyz3154.freejobs.localserver")
    private var listener: NWListener?

    private(set) var baseURL: URL?
    private(set) var port: UInt16 = 0

    /// 최신 공고(jobs.json)를 내려받아 두는 폴더. 서버가 이 폴더를 그대로 서비스한다.
    let webRootURL: URL

    private init() {
        let fileManager = FileManager.default
        let support = (try? fileManager.url(for: .applicationSupportDirectory,
                                           in: .userDomainMask,
                                           appropriateFor: nil,
                                           create: true)) ?? fileManager.temporaryDirectory
        let root = support.appendingPathComponent("FreeJobsWeb", isDirectory: true)
        try? fileManager.createDirectory(at: root, withIntermediateDirectories: true)
        webRootURL = root
        seedBundledFiles()
    }

    // MARK: - 번들 → 서비스 폴더

    private func seedBundledFiles() {
        let fileManager = FileManager.default
        for name in Self.bundledFiles {
            let ext = (name as NSString).pathExtension
            let base = (name as NSString).deletingPathExtension
            guard let source = Bundle.main.url(forResource: base, withExtension: ext) else { continue }
            let destination = webRootURL.appendingPathComponent(name)
            if name == "jobs.json", fileManager.fileExists(atPath: destination.path) {
                continue // 앱을 열 때마다 내려받은 최신 공고를 유지
            }
            if fileManager.fileExists(atPath: destination.path) {
                try? fileManager.removeItem(at: destination)
            }
            try? fileManager.copyItem(at: source, to: destination)
        }
    }

    // MARK: - 서버 시작

    /// 성공하면 화면 주소를, 서버를 열지 못하면 nil 을 돌려준다.
    func start(completion: @escaping (URL?) -> Void) {
        if let url = baseURL {
            completion(url)
            return
        }

        do {
            let parameters = NWParameters.tcp
            parameters.allowLocalEndpointReuse = true
            parameters.requiredLocalEndpoint = NWEndpoint.hostPort(host: .ipv4(.loopback), port: .any)

            let listener = try NWListener(using: parameters)
            self.listener = listener
            listener.stateUpdateHandler = { [weak self] state in
                guard let self else { return }
                guard case .ready = state, let rawPort = self.listener?.port?.rawValue else { return }
                self.port = rawPort
                guard let url = URL(string: "http://127.0.0.1:\(rawPort)/index.html") else { return }
                self.baseURL = url
                completion(url)
            }
            listener.newConnectionHandler = { [weak self] connection in
                self?.handle(connection)
            }
            listener.start(queue: queue)
        } catch {
            // 루프백 서버를 열지 못하면 화면도 열 수 없다. 오류 화면에서 다시 시도한다.
            NSLog("FreeJobs local server failed: \(error)")
            completion(nil)
        }
    }

    // MARK: - 요청 처리

    private func handle(_ connection: NWConnection) {
        connection.start(queue: queue)
        receive(on: connection, buffer: Data())
    }

    private func receive(on connection: NWConnection, buffer: Data) {
        connection.receive(minimumIncompleteLength: 1, maximumLength: 64 * 1024) { [weak self] data, _, isComplete, error in
            guard let self else {
                connection.cancel()
                return
            }
            var accumulated = buffer
            if let data, !data.isEmpty {
                accumulated.append(data)
            }
            if let headerEnd = accumulated.range(of: Data("\r\n\r\n".utf8)) {
                let headerData = accumulated.subdata(in: 0..<headerEnd.lowerBound)
                let header = String(decoding: headerData, as: UTF8.self)
                self.respond(to: connection, header: header)
                return
            }
            if error != nil || isComplete || accumulated.count > 128 * 1024 {
                connection.cancel()
                return
            }
            self.receive(on: connection, buffer: accumulated)
        }
    }

    private func respond(to connection: NWConnection, header: String) {
        guard let requestLine = header.components(separatedBy: "\r\n").first else {
            connection.cancel()
            return
        }
        let parts = requestLine.split(separator: " ")
        guard parts.count >= 2 else {
            connection.cancel()
            return
        }
        let method = String(parts[0]).uppercased()
        guard method == "GET" || method == "HEAD" else {
            send(status: "405 Method Not Allowed", body: Data(), to: connection)
            return
        }

        var path = String(parts[1])
        if let queryStart = path.firstIndex(where: { $0 == "?" || $0 == "#" }) {
            path = String(path[..<queryStart])
        }
        path = path.removingPercentEncoding ?? path
        if path.isEmpty || path == "/" {
            path = "/index.html"
        }
        guard path.hasPrefix("/") else {
            send(status: "400 Bad Request", body: Data(), to: connection)
            return
        }

        let relative = String(path.dropFirst())
        let fileURL = webRootURL.appendingPathComponent(relative).standardizedFileURL
        let rootPath = webRootURL.standardizedFileURL.path
        guard fileURL.path == rootPath || fileURL.path.hasPrefix(rootPath + "/") else {
            send(status: "403 Forbidden", body: Data(), to: connection)
            return
        }
        guard let body = try? Data(contentsOf: fileURL) else {
            let notFound = Data("<h1>404</h1>".utf8)
            send(status: "404 Not Found", body: notFound, to: connection)
            return
        }

        let mime = LocalWebServer.mimeType(forExtension: fileURL.pathExtension)
        let head = "HTTP/1.1 200 OK\r\n"
            + "Content-Type: \(mime)\r\n"
            + "Content-Length: \(body.count)\r\n"
            + "Cache-Control: no-store\r\n"
            + "Connection: close\r\n\r\n"
        send(rawHeader: head, body: method == "HEAD" ? Data() : body, to: connection)
    }

    private func send(status: String, body: Data, to connection: NWConnection) {
        let head = "HTTP/1.1 \(status)\r\n"
            + "Content-Type: text/plain; charset=utf-8\r\n"
            + "Content-Length: \(body.count)\r\n"
            + "Connection: close\r\n\r\n"
        send(rawHeader: head, body: body, to: connection)
    }

    private func send(rawHeader: String, body: Data, to connection: NWConnection) {
        var payload = Data(rawHeader.utf8)
        payload.append(body)
        connection.send(content: payload, completion: .contentProcessed { _ in
            connection.cancel()
        })
    }

    private static func mimeType(forExtension ext: String) -> String {
        switch ext.lowercased() {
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
}
