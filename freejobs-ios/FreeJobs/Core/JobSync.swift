import Foundation

/// 채용공고 목록(jobs.json)만 웹에서 새로 받아 앱 안 사본을 갱신한다.
/// 화면·정산 로직은 앱에 들어 있으므로, 공고 갱신은 앱 업데이트 없이 반영된다.
enum JobSync {

    static let remoteJobsURL = URL(string: "https://yyz3154.github.io/youngjun101/tax/jobs.json")!

    /// 성공하면 갱신된 공고 수를 돌려준다.
    static func fetchLatest(completion: @escaping (Int?, Error?) -> Void) {
        var request = URLRequest(url: remoteJobsURL)
        request.cachePolicy = .reloadIgnoringLocalCacheData
        request.timeoutInterval = 10
        request.setValue("FreeJobs-iOS/1.0 (iOS)", forHTTPHeaderField: "User-Agent")

        URLSession.shared.dataTask(with: request) { data, _, error in
            if let error {
                completion(nil, error)
                return
            }
            guard let data, data.count < 8 * 1024 * 1024 else {
                completion(nil, JobSyncError.invalidResponse)
                return
            }
            guard
                let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                let jobs = object["jobs"] as? [Any],
                !jobs.isEmpty
            else {
                completion(nil, JobSyncError.invalidResponse)
                return
            }

            let destination = LocalWebServer.shared.webRootURL.appendingPathComponent("jobs.json")
            do {
                try data.write(to: destination, options: .atomic)
                completion(jobs.count, nil)
            } catch {
                completion(nil, error)
            }
        }.resume()
    }

    enum JobSyncError: Error {
        case invalidResponse
    }
}
