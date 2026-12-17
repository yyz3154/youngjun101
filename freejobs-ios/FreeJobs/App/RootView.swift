import SwiftUI

/// 앱의 첫 화면. 프리잡스 화면(웹) 위에 네이티브 안내를 얹는다.
/// - 처음 실행: 네이티브 소개 시트
/// - 네트워크 끊김: 오프라인 안내 + 다시 시도
/// - 화면을 열지 못함: 오류 안내 + 다시 시도
/// - 공유: 공고 링크·CSV·백업 파일을 iOS 공유 시트로
struct RootView: View {

    @StateObject private var state = AppState()
    @StateObject private var network = NetworkMonitor()

    @AppStorage("fj.welcomeShown") private var hasSeenWelcome = false

    @State private var activeSheet: ActiveSheet?
    @State private var offlineDismissed = false
    @State private var isSyncing = false
    @State private var syncMessage: String?

    private let brand = Color(red: 0.192, green: 0.510, blue: 0.965)
    private let pageBackground = Color(red: 0.949, green: 0.957, blue: 0.965)
    private let ink = Color(red: 0.098, green: 0.122, blue: 0.157)
    private let sub = Color(red: 0.306, green: 0.349, blue: 0.408)

    /// 한 화면에 시트가 겹치지 않도록 하나의 상태로 관리한다.
    private enum ActiveSheet: Identifiable {
        case welcome
        case share(URL)

        var id: String {
            switch self {
            case .welcome: return "welcome"
            case .share(let url): return url.absoluteString
            }
        }
    }

    var body: some View {
        ZStack(alignment: .top) {
            pageBackground.ignoresSafeArea()

            WebContainerView(state: state)
                .ignoresSafeArea()

            if state.isLoading && !state.loadFailed {
                loadingOverlay
            }

            if state.loadFailed {
                errorOverlay
            }

            if !network.isOnline && !offlineDismissed && !state.loadFailed {
                offlineBanner
                    .transition(.move(edge: .top).combined(with: .opacity))
            }

            if let syncMessage {
                VStack {
                    Spacer()
                    Text(syncMessage)
                        .font(.footnote.weight(.medium))
                        .foregroundColor(.white)
                        .padding(.horizontal, 16)
                        .padding(.vertical, 11)
                        .background(Capsule().fill(ink.opacity(0.88)))
                        .padding(.bottom, 34)
                        .padding(.horizontal, 20)
                }
                .transition(.opacity)
                .allowsHitTesting(false)
            }
        }
        .animation(.easeInOut(duration: 0.2), value: network.isOnline)
        .sheet(item: $activeSheet) { sheet in
            switch sheet {
            case .welcome:
                WelcomeView {
                    hasSeenWelcome = true
                    activeSheet = nil
                }
            case .share(let url):
                ShareSheet(items: [url]) {
                    activeSheet = nil
                }
            }
        }
        .onAppear {
            if !hasSeenWelcome {
                activeSheet = .welcome
            }
        }
        .onChange(of: state.shareItem) { item in
            guard let item else { return }
            state.shareItem = nil
            activeSheet = .share(item.url)
        }
        .onChange(of: network.isOnline) { online in
            if online {
                offlineDismissed = false
            }
        }
    }

    // MARK: - 오프라인 안내

    private var offlineBanner: some View {
        HStack(alignment: .center, spacing: 12) {
            Image(systemName: "wifi.slash")
                .font(.system(size: 17, weight: .semibold))
                .foregroundColor(brand)

            VStack(alignment: .leading, spacing: 2) {
                Text("오프라인 상태예요")
                    .font(.subheadline.weight(.bold))
                    .foregroundColor(ink)
                Text("저장해 둔 공고와 정산 기록은 그대로 볼 수 있어요")
                    .font(.caption)
                    .foregroundColor(sub)
            }

            Spacer(minLength: 6)

            Button(action: retry) {
                if isSyncing {
                    ProgressView()
                        .progressViewStyle(.circular)
                } else {
                    Text("다시 시도")
                        .font(.caption.weight(.bold))
                        .foregroundColor(brand)
                }
            }
            .disabled(isSyncing)

            Button {
                offlineDismissed = true
            } label: {
                Image(systemName: "xmark")
                    .font(.system(size: 12, weight: .bold))
                    .foregroundColor(sub.opacity(0.7))
                    .padding(6)
            }
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 11)
        .background(
            RoundedRectangle(cornerRadius: 16, style: .continuous)
                .fill(.ultraThinMaterial)
        )
        .overlay(
            RoundedRectangle(cornerRadius: 16, style: .continuous)
                .stroke(Color.black.opacity(0.07), lineWidth: 1)
        )
        .padding(.horizontal, 12)
        .padding(.top, 4)
    }

    // MARK: - 로딩·오류

    private var loadingOverlay: some View {
        VStack(spacing: 14) {
            RoundedRectangle(cornerRadius: 20, style: .continuous)
                .fill(brand)
                .frame(width: 68, height: 68)
                .overlay(
                    Text("FJ")
                        .font(.system(size: 30, weight: .heavy, design: .rounded))
                        .foregroundColor(.white)
                )
            ProgressView()
                .progressViewStyle(.circular)
                .tint(brand)
            Text("채용공고를 불러오는 중…")
                .font(.footnote)
                .foregroundColor(sub)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(pageBackground)
    }

    private var errorOverlay: some View {
        VStack(spacing: 12) {
            Image(systemName: "exclamationmark.arrow.triangle.2.circlepath")
                .font(.system(size: 34, weight: .semibold))
                .foregroundColor(brand)
            Text("화면을 열지 못했어요")
                .font(.headline)
                .foregroundColor(ink)
            Text("잠시 뒤 다시 시도해 주세요. 계속 안 되면 앱을 껐다 켜 주세요.")
                .font(.footnote)
                .foregroundColor(sub)
                .multilineTextAlignment(.center)
                .padding(.horizontal, 30)
            Button("다시 시도") {
                state.requestReload()
            }
            .font(.subheadline.weight(.bold))
            .foregroundColor(.white)
            .padding(.horizontal, 22)
            .padding(.vertical, 11)
            .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(brand))
            .padding(.top, 6)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(pageBackground)
    }

    // MARK: - 동작

    private func retry() {
        guard !isSyncing else { return }
        isSyncing = true
        JobSync.fetchLatest { count, _ in
            DispatchQueue.main.async {
                isSyncing = false
                if let count {
                    showMessage("채용공고 \(count)건을 새로 받았어요")
                    state.requestReload()
                } else {
                    showMessage("새 공고를 받지 못했어요. 저장된 공고를 보여드려요.")
                }
            }
        }
    }

    private func showMessage(_ text: String) {
        syncMessage = text
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.4) {
            if syncMessage == text {
                syncMessage = nil
            }
        }
    }
}

#if DEBUG
struct RootView_Previews: PreviewProvider {
    static var previews: some View {
        RootView()
    }
}
#endif
