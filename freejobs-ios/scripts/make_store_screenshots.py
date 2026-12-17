#!/usr/bin/env python3
"""프리잡스 iOS 스토어 스크린샷 생성 (1290×2796, iPhone 6.7인치).

실제 라이브 화면을 iPhone 크기로 띄워 그대로 캡처한다.
필요: pip install playwright && playwright install chromium

사용법:
    python3 scripts/make_store_screenshots.py [출력폴더]
기본 출력: ../ios_store_assets
"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

LIVE_URL = "https://yyz3154.github.io/youngjun101/tax/?v=49"
VIEWPORT = {"width": 430, "height": 932}  # 430×932 @3x = 1290×2796
DEVICE_SCALE = 3

# 정산 화면이 비어 보이지 않도록, 앱이 기본으로 넣는 '샘플초' 학교 기준의 예시 기록 1건을 넣는다.
SEED_SCRIPT = """
try {
  if (!localStorage.getItem('ft_demo_records_v1')) {
    var month = new Date().toISOString().slice(0, 7);
    localStorage.setItem('ft_demo_records_v1', JSON.stringify([
      {
        id: 1766200000000,
        kind: 'inc',
        date: month + '-01',
        memo: '샘플초(인원제) (15명 · 4회)',
        gross: 450000,
        tax: 16330,
        net: 433670,
        rate: 0.0363
      }
    ]));
  }
} catch (e) {}
"""

# iOS 사파리는 월 선택 칸을 '2026년 12월'로 한국어 표기한다.
# 헤드리스 Chromium 은 이 칸만 영어(en-US)로 그리기 때문에, 스크린샷에서만
# 칸 안의 글자를 앱 폰트로 같은 자리에 다시 그려 iOS 화면과 같게 맞춘다.
LOCALIZE_MONTH_JS = """
(function () {
  var el = document.getElementById('monthFilter');
  if (!el || document.getElementById('fjMonthLabel')) return;
  var cs = getComputedStyle(el);
  var rect = el.getBoundingClientRect();
  var parts = (el.value || '').split('-');
  if (parts.length !== 2) return;
  var label = document.createElement('span');
  label.id = 'fjMonthLabel';
  label.textContent = parts[0] + '년 ' + parseInt(parts[1], 10) + '월';
  label.style.position = 'fixed';
  label.style.left = (rect.left + parseFloat(cs.paddingLeft)) + 'px';
  label.style.top = rect.top + 'px';
  label.style.height = rect.height + 'px';
  label.style.display = 'flex';
  label.style.alignItems = 'center';
  label.style.fontFamily = getComputedStyle(document.body).fontFamily;
  label.style.fontSize = cs.fontSize;
  label.style.fontWeight = cs.fontWeight;
  label.style.color = cs.color;
  label.style.pointerEvents = 'none';
  label.style.zIndex = '9999';
  document.body.appendChild(label);
  el.style.color = 'transparent';
})();
"""


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent.parent / "ios_store_assets"
    out.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--lang=ko-KR", "--accept-lang=ko-KR,ko"])
        context = browser.new_context(
            viewport=VIEWPORT,
            device_scale_factor=DEVICE_SCALE,
            is_mobile=True,
            has_touch=True,
            locale="ko-KR",
            timezone_id="Asia/Seoul",
            user_agent=(
                "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) "
                "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
            ),
        )
        context.add_init_script(SEED_SCRIPT)
        page = context.new_page()

        page.goto(LIVE_URL, wait_until="networkidle")
        page.wait_for_timeout(1500)

        # 01 공고 목록
        page.screenshot(path=str(out / "01_공고목록.png"))

        # 02 지역 선택 (서울 · 강남구)
        page.click("#jobRegionBtn")
        page.wait_for_timeout(500)
        page.locator("#jobRegionChips button", has_text="서울").first.click()
        page.wait_for_timeout(500)
        page.locator("#jobSubRegionChips button", has_text="강남구").first.click()
        page.wait_for_timeout(600)
        page.screenshot(path=str(out / "02_지역선택.png"))

        # 03 공고 상세 (선택한 지역의 첫 공고)
        page.click("#jrsApplyBtn")
        page.wait_for_timeout(900)
        page.locator("#viewJobs a", has_text="공고 자세히 보기").first.click()
        page.wait_for_timeout(900)
        page.screenshot(path=str(out / "03_공고상세.png"))

        page.click("#jdmCloseBtn")
        page.wait_for_timeout(400)

        # 04 이번 달 정산
        page.click("#menuOpenBtn")
        page.wait_for_timeout(500)
        page.locator('.drawer-item[data-dview="viewHome"]').click()
        page.wait_for_timeout(1200)
        page.evaluate(LOCALIZE_MONTH_JS)
        page.screenshot(path=str(out / "04_이번달정산.png"))

        # 05 리포트
        page.locator('.nav-btn[data-view="viewReport"]').click()
        page.wait_for_timeout(1200)
        page.evaluate(LOCALIZE_MONTH_JS)
        page.screenshot(path=str(out / "05_리포트.png"))

        browser.close()

    for path in sorted(out.glob("*.png")):
        print(f"{path} ({path.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
