import Combine
import Foundation
import Network

/// 네트워크가 끊겼는지 지켜보고, 끊기면 네이티브 오프라인 안내를 띄운다.
/// 화면과 정산 기록은 앱 안에 있어 오프라인에서도 그대로 동작한다.
final class NetworkMonitor: ObservableObject {

    @Published private(set) var isOnline = true

    private let monitor = NWPathMonitor()
    private let queue = DispatchQueue(label: "io.github.yyz3154.freejobs.network")

    init() {
        monitor.pathUpdateHandler = { [weak self] path in
            let online = path.status == .satisfied
            DispatchQueue.main.async {
                guard let self else { return }
                if self.isOnline != online {
                    self.isOnline = online
                }
            }
        }
        monitor.start(queue: queue)
    }

    deinit {
        monitor.cancel()
    }
}
