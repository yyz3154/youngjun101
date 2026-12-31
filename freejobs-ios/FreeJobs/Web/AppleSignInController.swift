import AuthenticationServices
import CryptoKit
import UIKit

/// Sign in with Apple 네이티브 브리지 (v1.0.16+).
///
/// 번들 화면(`freejobs://app/index.html`)의 `window.FreeJobsIOS.signInWithApple()` ·
/// `window.FreeJobsIOS.reauthorizeApple()` 요청을 `WebContainerView.Coordinator` 가 받아
/// 이 컨트롤러로 시스템 Apple 시트를 띄운다. 결과는 `window.__fjAppleResult(id, payload)` 로 되돌린다.
///
/// - `signIn`: `ASAuthorizationAppleIDProvider` 요청에 SHA-256 `nonce` 를 붙여
///   `identityToken`(JWT)·`authorizationCode`·원문 `nonce`·이름/이메일(첫 로그인만)을 돌려준다.
///   웹 화면은 이 값으로 Supabase `POST /auth/v1/token?grant_type=id_token` 을 호출한다.
/// - `reauthorize`: 계정 탈퇴 직전 Apple 재인증. 새 `authorizationCode` 만 받아
///   Edge Function `delete-account` 가 Apple 토큰을 회수(revoke)한 뒤 계정을 삭제한다.
///
/// 외부 OAuth 페이지·로컬 서버·ATS 예외를 쓰지 않고, 시스템 Apple 시트만 사용한다. (Guideline 5.6 유지)
final class AppleSignInController: NSObject, ASAuthorizationControllerDelegate, ASAuthorizationControllerPresentationContextProviding {

    /// 네이티브 → 웹으로 넘기는 결과. `ok == false` 이면 `error`·`message` 가 채워진다.
    struct Result {
        var ok: Bool
        var identityToken: String? = nil
        var authorizationCode: String? = nil
        var nonce: String? = nil
        var fullName: String? = nil
        var email: String? = nil
        var error: String? = nil
        var message: String? = nil
    }

    private var completion: ((Result) -> Void)?
    private var rawNonce: String?
    private var anchor: ASPresentationAnchor?

    // MARK: - 요청

    /// Apple 로그인 시트를 띄운다. 결과는 `completion` 으로 한 번만 전달된다.
    func signIn(anchor: ASPresentationAnchor?, completion: @escaping (Result) -> Void) {
        start(withNonce: true, anchor: anchor, completion: completion)
    }

    /// 계정 탈퇴 전 Apple 재인증 — `authorizationCode` 만 필요하다.
    func reauthorize(anchor: ASPresentationAnchor?, completion: @escaping (Result) -> Void) {
        start(withNonce: false, anchor: anchor, completion: completion)
    }

    private func start(withNonce: Bool, anchor: ASPresentationAnchor?, completion: @escaping (Result) -> Void) {
        // 앞선 요청이 아직 떠 있으면 먼저 실패로 마무리한다(덮어쓰기 방지).
        if let previous = self.completion {
            self.completion = nil
            previous(Result(ok: false, error: "failed", message: "Apple 인증이 다시 시작됐어요"))
        }
        self.completion = completion
        self.anchor = anchor

        let request = ASAuthorizationAppleIDProvider().createRequest()
        request.requestedScopes = withNonce ? [.fullName, .email] : []
        if withNonce {
            // Apple 에는 SHA-256 hex 를, Supabase 에는 원문 nonce 를 보낸다.
            let rawNonce = Self.makeNonce()
            self.rawNonce = rawNonce
            request.nonce = Self.sha256Hex(rawNonce)
        } else {
            self.rawNonce = nil
        }

        let controller = ASAuthorizationController(authorizationRequests: [request])
        controller.delegate = self
        controller.presentationContextProvider = self
        controller.performRequests()
    }

    // MARK: - ASAuthorizationControllerDelegate

    func authorizationController(controller: ASAuthorizationController,
                                 didCompleteWithAuthorization authorization: ASAuthorization) {
        guard let credential = authorization.credential as? ASAuthorizationAppleIDCredential else {
            finish(Result(ok: false, error: "failed", message: "Apple 인증 정보를 받지 못했어요"))
            return
        }
        let identityToken = credential.identityToken.flatMap { String(data: $0, encoding: .utf8) }
        let authorizationCode = credential.authorizationCode.flatMap { String(data: $0, encoding: .utf8) }
        let fullName = Self.displayName(from: credential.fullName)
        let email = (credential.email ?? "").trimmingCharacters(in: .whitespacesAndNewlines)

        finish(Result(ok: true,
                      identityToken: identityToken,
                      authorizationCode: authorizationCode,
                      nonce: rawNonce,
                      fullName: fullName.isEmpty ? nil : fullName,
                      email: email.isEmpty ? nil : email))
    }

    func authorizationController(controller: ASAuthorizationController, didCompleteWithError error: Error) {
        let nsError = error as NSError
        if nsError.domain == ASAuthorizationError.errorDomain {
            switch nsError.code {
            case ASAuthorizationError.canceled.rawValue:
                finish(Result(ok: false, error: "canceled", message: "Apple 인증을 취소했어요"))
                return
            case ASAuthorizationError.notHandled.rawValue:
                // 기기에 Apple 계정이 로그인돼 있지 않거나 요청을 처리할 수 없는 경우
                finish(Result(ok: false, error: "failed",
                              message: "이 기기에서 Apple 로그인을 사용할 수 없어요. 설정에서 Apple 계정을 확인해 주세요"))
                return
            default:
                break
            }
        }
        finish(Result(ok: false, error: "failed", message: "Apple 인증에 실패했어요"))
    }

    // MARK: - ASAuthorizationControllerPresentationContextProviding

    func presentationAnchor(for controller: ASAuthorizationController) -> ASPresentationAnchor {
        if let anchor { return anchor }
        return ASPresentationAnchor(frame: .zero)
    }

    // MARK: - Helpers

    private func finish(_ result: Result) {
        let completion = self.completion
        self.completion = nil
        self.rawNonce = nil
        self.anchor = nil
        DispatchQueue.main.async {
            completion?(result)
        }
    }

    /// 32자리 난수 nonce. Apple 예시와 같은 영문·숫자·기호 집합을 쓴다.
    private static func makeNonce() -> String {
        let alphabet = Array("0123456789ABCDEFGHIJKLMNOPQRSTUVXYZabcdefghijklmnopqrstuvwxyz-._")
        var generator = SystemRandomNumberGenerator()
        var out = ""
        out.reserveCapacity(32)
        for _ in 0..<32 {
            let index = Int.random(in: 0..<alphabet.count, using: &generator)
            out.append(alphabet[index])
        }
        return out
    }

    private static func sha256Hex(_ input: String) -> String {
        let digest = SHA256.hash(data: Data(input.utf8))
        return digest.map { String(format: "%02x", $0) }.joined()
    }

    /// Apple 은 첫 로그인에만 이름(`fullName`)을 준다. 한국어 표기를 우선하고, 비면 붙여 쓴다.
    private static func displayName(from components: PersonNameComponents?) -> String {
        guard let components else { return "" }
        let formatter = PersonNameComponentsFormatter()
        formatter.locale = Locale(identifier: "ko_KR")
        let formatted = formatter.string(from: components).trimmingCharacters(in: .whitespacesAndNewlines)
        if !formatted.isEmpty { return formatted }
        return [components.familyName, components.givenName, components.middleName]
            .compactMap { $0 }
            .joined()
            .trimmingCharacters(in: .whitespacesAndNewlines)
    }
}
