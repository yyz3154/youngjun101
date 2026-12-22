/*
 * 프리잡스(Freejobs) v1.0.11 — Supabase 연결 설정 자리
 * ---------------------------------------------------------------------------
 * 여기에는 공개되어도 되는 값만 넣습니다. index.html 은 GitHub Pages 공개 주소에
 * 올라가므로 소스 전체가 공개됩니다. 실제 데이터 보호는
 * documents/freejobs-supabase/schema.sql 의 RLS 정책이 담당합니다.
 *
 *  ✅ 넣어도 되는 것 : Project URL, Publishable key (sb_publishable_...)
 *  ❌ 절대 금지      : sb_secret_... (구 service_role) 키, DB 비밀번호
 *                     → RLS 를 무시하고 모든 데이터에 접근할 수 있습니다.
 *                       Edge Function·관리 스크립트 등 서버에서만 사용하세요.
 *
 *  값 확인: Supabase Dashboard → 프로젝트 상단 [Connect] 또는
 *           Project Settings(⚙️) → API Keys → Publishable and secret API keys
 *
 *  schema (documents/freejobs-supabase/schema.sql, 2026-12-22 PostgreSQL 16.2 검증):
 *    user_sync_data (fav_jobs, fav_subs, timetable, settlements, settings)
 *    substitute_posts (기본 테이블 · 글쓰기/수정/마감)  /  substitute_posts_public (뷰 · 목록 조회, 학교명 마스킹·차단 숨김)
 *    substitute_applications (지원)  /  instructor_profiles (강사 구직, user_id unique)
 *    ugc_reports (신고)  /  ugc_blocks (차단)  /  profiles (가입 트리거 자동 생성)
 *
 *  로그인 제공자
 *    · 자체 아이디 : GoTrue 이메일+비밀번호. '아이디' → '아이디@freejobs.local' 로 매핑 (Confirm email OFF 전제)
 *    · Google      : Providers > Google (WebView 는 403 disallowed_useragent 가능 → Custom Tabs/ASWebAuthenticationSession)
 *    · Kakao       : Providers > Kakao (REST API 키 + Client Secret, 이메일 미동의면 Allow users without an email ON)
 *    · Naver       : ⚠ 2단계(출시 후) — Supabase 기본 제공자 없음. Custom OAuth2 Provider('custom:naver') +
 *                    Edge Function 프록시(naver-userinfo) 배포 후 열림 (SETUP_GUIDE.md 부록 A)
 *
 *  Redirect URLs (Authentication → URL Configuration) 에 아래 주소가 있어야 돌아옵니다.
 *    https://yyz3154.github.io/youngjun101/tax/index.html
 *    https://yyz3154.github.io/youngjun101/tax/index.html*
 *    freejobs://auth/callback   (v1.0.12 안드로이드 앱 OAuth 딥링크 복귀 — 앱 WebView 에서만 사용)
 */
window.FREEJOBS_SUPABASE = {
  url: 'https://ljmkpaxavnolymwcomjv.supabase.co',
  anonKey: 'sb_publishable_aPW-LiFeVkfNaGEbHCbOuA_qEEnBdOE',   // Publishable key (❌ sb_secret_... 금지)
  redirectTo: ''    // 비우면 location.origin + location.pathname 사용
};
