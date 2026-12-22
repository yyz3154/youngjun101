import SafariServices
import SwiftUI
import WebKit

/// 프리잡스 화면(WKWebView) + 네이티브 기능을 잇는 뷰.
///
/// 네이티브로 처리하는 것
/// - 번들 화면을 앱 전용 URL 스킴(freejobs://)으로 열기 (오프라인에서도 동작, 서버·소켓 없음)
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
        // 번들 파일은 앱 전용 스킴(freejobs://app/...)으로만 제공한다. 소켓을 열지 않는다.
        configuration.setURLSchemeHandler(context.coordinator.schemeHandler,
                                          forURLScheme: FreeJobsSchemeHandler.scheme)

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
        let schemeHandler = FreeJobsSchemeHandler()
        var handledReloadTicket = 0
        private var didStartInitialLoad = false
        private var didReloadAfterSync = false
        private var pendingSyncReload = false

        init(state: AppState) {
            self.state = state
        }

        @MainActor
        func attach(webView: WKWebView) {
            self.webView = webView
        }

        /// 번들 화면을 바로 연다. 실행 직후 최신 공고를 빠르게 받으면(2.5초 안) 한 번 다시 읽는다.
        /// 받지 못하거나 늦어지면 번들·기기에 저장된 공고 그대로 화면을 보여 준다.
        @MainActor
        func load() {
            guard !didStartInitialLoad else { return }
            didStartInitialLoad = true
            webView?.load(URLRequest(url: WebAssetStore.startURL))
            reloadAfterQuickSync()
        }

        @MainActor
        private func reloadAfterQuickSync() {
            let startedAt = Date()
            JobSync.fetchLatest { [weak self] count, _ in
                guard let count, count > 0 else { return }
                DispatchQueue.main.async {
                    guard let self else { return }
                    guard Date().timeIntervalSince(startedAt) < 2.5 else { return }
                    guard !self.didReloadAfterSync else { return }
                    if self.state.isLoading {
                        // 첫 화면이 끝난 뒤(didFinish) 한 번 다시 읽는다.
                        self.pendingSyncReload = true
                    } else {
                        self.didReloadAfterSync = true
                        self.webView?.reload()
                    }
                }
            }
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
            let safeID = id.filter { $0.isLetter || $0.isNumber }
            LocationService.shared.request(id: safeID) { [weak self] granted, latitude, longitude in
                Task { @MainActor in
                    let grantedJS = granted ? "true" : "false"
                    let script = "window.__fjGeoResult && window.__fjGeoResult('\(safeID)', \(grantedJS), \(latitude), \(longitude));"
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
                // 앱 화면은 번들(freejobs://)만 연다. 공고 원문 같은 외부 주소는
                // 웹뷰 안에서 이동시키지 않고 Safari·공유 액션 시트로 넘긴다.
                decisionHandler(.cancel)
                Task { @MainActor in self.presentLinkActions(url) }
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
                if self.pendingSyncReload && !self.didReloadAfterSync {
                    self.pendingSyncReload = false
                    self.didReloadAfterSync = true
                    webView.reload()
                }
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

        /// 앱 번들 화면(freejobs://)인지 확인한다. 이 스킴만 웹뷰 안에서 연다.
        private func isLocal(_ url: URL) -> Bool {
            url.scheme?.lowercased() == FreeJobsSchemeHandler.scheme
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
