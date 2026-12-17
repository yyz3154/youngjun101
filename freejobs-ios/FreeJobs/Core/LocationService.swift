import CoreLocation
import Foundation

/// '거리순' 정렬을 켰을 때 현재 위치를 한 번 받아 웹 화면에 넘긴다.
/// 권한을 거부하면 웹 화면은 출발 지역을 직접 고르는 방식으로 넘어간다.
final class LocationService: NSObject, CLLocationManagerDelegate {

    static let shared = LocationService()

    private let manager = CLLocationManager()
    private var pending: (id: String, completion: (Bool, Double, Double) -> Void)?

    private override init() {
        super.init()
        manager.delegate = self
        manager.desiredAccuracy = kCLLocationAccuracyHundredMeters
    }

    func request(id: String, completion: @escaping (Bool, Double, Double) -> Void) {
        // 이미 응답을 기다리는 요청이 있으면 실패로 정리한다.
        if let old = pending {
            old.completion(false, 0, 0)
            pending = nil
        }

        switch manager.authorizationStatus {
        case .notDetermined:
            pending = (id, completion)
            manager.requestWhenInUseAuthorization()
        case .authorizedWhenInUse, .authorizedAlways:
            pending = (id, completion)
            manager.requestLocation()
        default:
            completion(false, 0, 0)
        }
    }

    // MARK: - CLLocationManagerDelegate

    func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
        guard let current = pending else { return }
        switch manager.authorizationStatus {
        case .notDetermined:
            break
        case .authorizedWhenInUse, .authorizedAlways:
            manager.requestLocation()
        default:
            pending = nil
            current.completion(false, 0, 0)
        }
    }

    func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        guard let current = pending else { return }
        pending = nil
        guard let location = locations.last else {
            current.completion(false, 0, 0)
            return
        }
        current.completion(true, location.coordinate.latitude, location.coordinate.longitude)
    }

    func locationManager(_ manager: CLLocationManager, didFailWithError error: Error) {
        guard let current = pending else { return }
        pending = nil
        current.completion(false, 0, 0)
    }
}
