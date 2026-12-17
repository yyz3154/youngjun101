import SwiftUI
import UIKit

/// 파일(CSV·백업)이나 공고 링크를 iOS 공유 시트로 넘긴다.
/// 공유 시트에서 '파일에 저장'을 고르면 파일 앱에 그대로 저장된다.
struct ShareSheet: UIViewControllerRepresentable {

    let items: [Any]
    var onComplete: (() -> Void)? = nil

    func makeUIViewController(context: Context) -> UIActivityViewController {
        let controller = UIActivityViewController(activityItems: items, applicationActivities: nil)
        controller.completionWithItemsHandler = { _, _, _, _ in
            onComplete?()
        }
        return controller
    }

    func updateUIViewController(_ uiViewController: UIActivityViewController, context: Context) {}
}
