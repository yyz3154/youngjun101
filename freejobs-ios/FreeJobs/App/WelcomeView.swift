import SwiftUI

/// 첫 실행 때 한 번 보여 주는 네이티브 소개 화면.
struct WelcomeView: View {

    var onStart: () -> Void

    private let brand = Color(red: 0.192, green: 0.510, blue: 0.965)

    var body: some View {
        VStack(spacing: 0) {
            Spacer(minLength: 12)

            RoundedRectangle(cornerRadius: 26, style: .continuous)
                .fill(brand)
                .frame(width: 88, height: 88)
                .overlay(
                    Text("FJ")
                        .font(.system(size: 38, weight: .heavy, design: .rounded))
                        .foregroundColor(.white)
                )
                .padding(.bottom, 22)

            Text("프리잡스")
                .font(.system(size: 28, weight: .heavy))
                .foregroundColor(Color(red: 0.098, green: 0.122, blue: 0.157))

            Text("방과후·강사·프리랜서 채용공고 & 실수령 정산")
                .font(.subheadline)
                .foregroundColor(Color(red: 0.306, green: 0.349, blue: 0.408))
                .multilineTextAlignment(.center)
                .padding(.top, 6)

            VStack(alignment: .leading, spacing: 18) {
                feature(icon: "list.bullet.rectangle.portrait.fill",
                        title: "전국 채용공고 한 번에",
                        detail: "교육청·학교의 방과후·강사 공고를 매일 모아 지역·종목으로 골라 봅니다.")
                feature(icon: "wonsign.circle.fill",
                        title: "3.3% · 2.2% 실수령 정산",
                        detail: "학교별 단가와 공제율을 저장해 두고 인원·일수만 바꿔 계산합니다.")
                feature(icon: "arrow.down.circle.fill",
                        title: "오프라인에서도 열림",
                        detail: "공고와 정산 기록을 기기에 담아 두어 인터넷이 없어도 확인할 수 있습니다.")
            }
            .padding(.top, 34)
            .padding(.horizontal, 4)

            Spacer(minLength: 20)

            Text("회원가입·로그인이 없고, 입력한 수입 기록은 이 기기에만 저장됩니다.")
                .font(.footnote)
                .foregroundColor(Color(red: 0.545, green: 0.584, blue: 0.631))
                .multilineTextAlignment(.center)
                .padding(.horizontal, 8)

            Button(action: onStart) {
                Text("시작하기")
                    .font(.headline)
                    .foregroundColor(.white)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 15)
                    .background(
                        RoundedRectangle(cornerRadius: 14, style: .continuous)
                            .fill(brand)
                    )
            }
            .padding(.top, 18)
        }
        .padding(.horizontal, 26)
        .padding(.bottom, 28)
        .padding(.top, 10)
        .background(Color(red: 0.949, green: 0.957, blue: 0.965).ignoresSafeArea())
    }

    private func feature(icon: String, title: String, detail: String) -> some View {
        HStack(alignment: .top, spacing: 14) {
            Image(systemName: icon)
                .font(.system(size: 22, weight: .semibold))
                .foregroundColor(brand)
                .frame(width: 32)
            VStack(alignment: .leading, spacing: 3) {
                Text(title)
                    .font(.subheadline.weight(.bold))
                    .foregroundColor(Color(red: 0.098, green: 0.122, blue: 0.157))
                Text(detail)
                    .font(.footnote)
                    .foregroundColor(Color(red: 0.420, green: 0.459, blue: 0.518))
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}
