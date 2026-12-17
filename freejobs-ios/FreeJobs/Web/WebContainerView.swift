import SafariServices
import SwiftUI
import WebKit

/// 프리잡스 화면(WKWebView) + 네이티브 기능을 잇는 뷰.
///
/// 네이티브로 처리하는 것
/// - 번들 화면을 기기 안 루프백 서버로 열기 (오프라인에서도 동작)
/// - 당겨서 새로고침 → 최신 채용공고(jobs.json) 내려받고 다시 그리기
/// - 공고 원문 링크 → Safari(앱 안 Safari 화면)로 열기 / 공유 시트
/// - CSV·백업 파일 저장 → 파일 앱에 저장·공유
/// - 거리순 정렬 위치 권한 → iOS 한국어 권한 창
struct WebContainerView: UIViewRepresentable {

    @ObservedObject var state: AppState

    func makeCoordinator() -> Coordinator {
        Coordinator(state: state)
    }

    @MainActor
    func makeUIView(context: Context) -> WKWebView {
        let contentController = WKUserContentController()
        contentController.addUserScript(
            WKUserScript(source: WebScripts.bridge,
                         injectionTime: .atDocumentStart,
                         forMainFrameOnly: true)
        )
        contentController.addUserScript(
            WKUserScript(source: WebScripts.layout,
                         injectionTime: .atDocumentEnd,
                         forMainFrameOnly: true)
        )
        contentController.add(context.coordinator, name: "freejobs")

        let configuration = WKWebViewConfiguration()
        configuration.userContentController = contentController
        configuration.websiteDataStore = .default()
        configuration.defaultWebpagePreferences.allowsContentJavaScript = true
        configuration.allowsInlineMediaPlayback = true

        let webView = WKWebView(frame: .zero, configuration: configuration)
        webView.navigationDelegate = context.coordinator
        webView.uiDelegate = context.coordinator
        webView.allowsBackForwardNavigationGestures = true
        webView.scrollView.contentInsetAdjustmentBehavior = .never
        webView.backgroundColor = UIColor(red: 0.949, green: 0.957, blue: 0.965, alpha: 1)
        webView.scrollView.backgroundColor = UIColor(red: 0.949, green: 0.957, blue: 0.965, alpha: 1)

        let refreshControl = UIRefreshControl()
        refreshControl.tintColor = UIColor(red: 0.192, green: 0.510, blue: 0.965, alpha: 1)
        refreshControl.addTarget(context.coordinator,
                                 action: #selector(Coordinator.pullToRefresh(_:)),
                                 for: .valueChanged)
        webView.scrollView.refreshControl = refreshControl

        context.coordinator.attach(webView: webView)
        state.webView = webView
        context.coordinator.load()

        return webView
    }

    @MainActor
    func updateUIView(_ webView: WKWebView, context: Context) {
        if context.coordinator.handledReloadTicket != state.reloadTicket {
            context.coordinator.handledReloadTicket = state.reloadTicket
            webView.reload()
        }
    }

    // MARK: - Coordinator

    final class Coordinator: NSObject, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler {

        private let state: AppState
        private weak var webView: WKWebView?
        var handledReloadTicket = 0
        private var didStartInitialLoad = false

        init(state: AppState) {
            self.state = state
        }

        @MainActor
        func attach(webView: WKWebView) {
            self.webView = webView
        }

        @MainActor
        func load() {
            LocalWebServer.shared.start { [weak self] url in
                Task { @MainActor in
                    guard let self else { return }
                    guard let url else {
                        self.state.isLoading = false
                        self.state.loadFailed = true
                        return
                    }
                    self.beginInitialLoad(url)
                }
            }
        }

        /// 실행할 때 최신 공고를 먼저 받아 두되, 2.5초를 넘기면 번들 사본으로 바로 연다.
        @MainActor
        private func beginInitialLoad(_ url: URL) {
            JobSync.fetchLatest { [weak self] _, _ in
                Task { @MainActor in
                    self?.loadInitialPage(url)
                }
            }
            Task { @MainActor [weak self] in
                try? await Task.sleep(nanoseconds: 2_500_000_000)
                self?.loadInitialPage(url)
            }
        }

        @MainActor
        private func loadInitialPage(_ url: URL) {
            guard !didStartInitialLoad else { return }
            didStartInitialLoad = true
            webView?.load(URLRequest(url: url))
        }

        @MainActor @objc
        func pullToRefresh(_ sender: UIRefreshControl) {
            JobSync.fetchLatest { [weak self] _, _ in
                Task { @MainActor in
                    self?.webView?.reload()
                    sender.endRefreshing()
                }
            }
        }

        // MARK: - WKScriptMessageHandler

        func userContentController(_ userContentController: WKUserContentController,
                                   didReceive message: WKScriptMessage) {
            guard let body = message.body as? [String: Any],
                  let type = body["type"] as? String else { return }

            switch type {
            case "geo":
                guard let id = body["id"] as? String else { return }
                Task { @MainActor in
                    self.requestLocation(id: id)
                }
            case "file":
                saveSharedFile(body)
            default:
                break
            }
        }

        @MainActor
        private func requestLocation(id: String) {
            LocationService.shared.request(id: id) { [weak self] granted, latitude, longitude in
                Task { @MainActor in
                    let script = "window.__fjGeoResult && window.__fjGeoResult('\(id)', "
                        + (granted ? "true" : "false") + ", \(latitude), \(longitude));"
                    self?.webView?.evaluateJavaScript(script, completionHandler: nil)
                }
            }
        }

        /// CSV·백업 파일(blob)을 임시 파일로 저장한 뒤 공유 시트로 넘긴다.
        private func saveSharedFile(_ body: [String: Any]) {
            guard let dataURL = body["data"] as? String,
                  let name = body["name"] as? String,
                  let encoded = dataURL.components(separatedBy: "base64,").last,
                  let data = Data(base64Encoded: encoded) else { return }

            let folder = FileManager.default.temporaryDirectory
                .appendingPathComponent("FreeJobsShare", isDirectory: true)
            try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
            let safeName = name
                .replacingOccurrences(of: "/", with: "_")
                .replacingOccurrences(of: ":", with: "_")
            let fileURL = folder.appendingPathComponent(safeName)
            guard (try? data.write(to: fileURL, options: .atomic)) != nil else { return }

            Task { @MainActor in
                self.state.share(url: fileURL)
            }
        }

        // MARK: - WKNavigationDelegate

        func webView(_ webView: WKWebView,
                     decidePolicyFor navigationAction: WKNavigationAction,
                     decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
            guard let url = navigationAction.request.url else {
                decisionHandler(.allow)
                return
            }
            if isLocal(url) {
                decisionHandler(.allow)
                return
            }
            switch url.scheme?.lowercased() {
            case "http", "https":
                if navigationAction.navigationType == .linkActivated {
                    decisionHandler(.cancel)
                    Task { @MainActor in self.presentLinkActions(url) }
                } else {
                    decisionHandler(.allow)
                }
            case "mailto", "tel":
                decisionHandler(.cancel)
                Task { @MainActor in UIApplication.shared.open(url) }
            default:
                decisionHandler(.cancel)
            }
        }

        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
            Task { @MainActor in
                self.state.isLoading = false
                self.state.loadFailed = false
            }
        }

        func webView(_ webView: WKWebView,
                     didFail navigation: WKNavigation!,
                     withError error: Error) {
            Task { @MainActor in
                self.state.isLoading = false
                self.state.loadFailed = true
            }
        }

        func webView(_ webView: WKWebView,
                     didFailProvisionalNavigation navigation: WKNavigation!,
                     withError error: Error) {
            // 같은 화면을 다시 읽는 도중 취소된 경우는 오류로 보지 않는다.
            if (error as NSError).code == NSURLErrorCancelled { return }
            Task { @MainActor in
                self.state.isLoading = false
                self.state.loadFailed = true
            }
        }

        // MARK: - WKUIDelegate (target=_blank 공고 원문)

        func webView(_ webView: WKWebView,
                     createWebViewWith configuration: WKWebViewConfiguration,
                     for navigationAction: WKNavigationAction,
                     windowFeatures: WKWindowFeatures) -> WKWebView? {
            if let url = navigationAction.request.url, !isLocal(url) {
                Task { @MainActor in self.presentLinkActions(url) }
            }
            return nil
        }

        // MARK: - Helpers

        private func isLocal(_ url: URL) -> Bool {
            if url.isFileURL { return true }
            guard let host = url.host else { return false }
            return host == "127.0.0.1" || host == "localhost"
        }

        /// 공고 원문을 앱 안 Safari 로 열지, 공유할지 고르는 네이티브 액션 시트.
        @MainActor
        private func presentLinkActions(_ url: URL) {
            guard let presenter = UIApplication.topViewController() else { return }
            guard !(presenter is UIAlertController) else { return }

            let alert = UIAlertController(title: url.host, message: nil, preferredStyle: .actionSheet)
            alert.addAction(UIAlertAction(title: "Safari로 열기", style: .default) { _ in
                let safari = SFSafariViewController(url: url)
                safari.preferredControlTintColor = UIColor(red: 0.192, green: 0.510, blue: 0.965, alpha: 1)
                UIApplication.topViewController()?.present(safari, animated: true)
            })
            alert.addAction(UIAlertAction(title: "공유하기", style: .default) { [weak self] _ in
                self?.state.share(url: url)
            })
            alert.addAction(UIAlertAction(title: "취소", style: .cancel))

            if let popover = alert.popoverPresentationController {
                popover.sourceView = presenter.view
                popover.sourceRect = CGRect(x: presenter.view.bounds.midX,
                                            y: presenter.view.bounds.maxY - 60,
                                            width: 1,
                                            height: 1)
                popover.permittedArrowDirections = []
            }
            presenter.present(alert, animated: true)
        }
    }
}

extension UIApplication {
    /// 지금 화면에 떠 있는 최상위 뷰 컨트롤러(공유 시트·Safari·알림을 띄울 대상).
    @MainActor
    static func topViewController() -> UIViewController? {
        let scenes = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }
        let windows = scenes.flatMap { $0.windows }
        let keyWindow = windows.first(where: { $0.isKeyWindow }) ?? windows.first
        var top = keyWindow?.rootViewController
        while let presented = top?.presentedViewController {
            top = presented
        }
        return top
    }
}
