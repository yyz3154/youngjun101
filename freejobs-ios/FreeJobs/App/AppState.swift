import Foundation
import SwiftUI
import WebKit

/// 화면과 네이티브 기능이 함께 쓰는 앱 상태.
/// - `shareItem`: 공유 시트로 넘길 파일(CSV·백업) 또는 공고 링크
/// - `reloadTicket`: '다시 시도'를 누를 때마다 올라가 웹뷰를 다시 읽게 한다
final class AppState: ObservableObject {
    @Published var isLoading = true
    @Published var loadFailed = false
    @Published var shareItem: ShareItem?
    @Published var reloadTicket = 0

    weak var webView: WKWebView?

    func requestReload() {
        loadFailed = false
        isLoading = true
        reloadTicket += 1
    }

    func share(url: URL) {
        shareItem = ShareItem(url: url)
    }
}

struct ShareItem: Identifiable, Equatable {
    let id = UUID()
    let url: URL
}
