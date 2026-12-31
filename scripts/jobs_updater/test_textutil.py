# -*- coding: utf-8 -*-
"""요일·시간(days) 추출 회귀 테스트.

실제 jobs.json 에서 앞뒤가 잘려 깨진 값으로 확인된 표본(j5402 전북 · j5171 인천 · j4257 충북 등)을
그대로 재현한다. 실행: 저장소 루트에서

    python3 -m unittest scripts.jobs_updater.test_textutil -v
"""
from __future__ import annotations

import unittest

from scripts.jobs_updater import textutil as T


class ExtractDaysTest(unittest.TestCase):
    def test_range_tilde_is_not_cut_mid_word(self):
        # j5402(전북) 유형 — 예전에는 TD_RE 가 '화~목' 을 놓쳐 TR_RE 로 떨어져 '록 1 화~목 …' 이 나왔다.
        txt = ("스포츠 프로그램 1 화~목 7,8교시 (14:25~15:50) 고등학교 주 4시간 / "
               "프로그램 2 화~목 7,8교시 (14:25~15:50) 전공과 주당 2시간")
        got = T.extract_days(txt)
        parts = got.split(" / ")
        self.assertEqual(parts[0], "화~목 7,8교시 (14:25~15:50)")
        self.assertNotIn("록 1", got)
        self.assertTrue(all(p.startswith("화~목") for p in parts), parts)
        self.assertLessEqual(len(got), 150)

    def test_single_day_with_time_not_cut(self):
        # j5171(인천) 유형 — '월 14:40~15:20' / '화 14:40~15:20' 처럼 요일 하나 + 시간도 요일 표현이다.
        txt = ("1 방과후 당구 5~6학년 월 14:40~15:20 1 방과후 프 / "
               "2 창의미술 1~2학년 화 14:40~15:20 1 맞춤형 프")
        got = T.extract_days(txt)
        self.assertEqual(got, "월 14:40~15:20 / 화 14:40~15:20")
        self.assertNotIn("당구", got)

    def test_single_day_only(self):
        self.assertEqual(T.extract_days("수 13:00~14:20"), "수 13:00~14:20")
        self.assertEqual(T.extract_days("목 16:00~18:00 (3차시)"), "목 16:00~18:00")
        self.assertEqual(T.extract_days("월 13:10 ~ 16:00"), "월 13:10 ~ 16:00")

    def test_day_range_variants(self):
        self.assertEqual(T.extract_days("월-금 09:00~12:00"), "월-금 09:00~12:00")
        self.assertEqual(T.extract_days("월·수 14:00~16:20"), "월·수 14:00~16:20")
        self.assertEqual(T.extract_days("화,목 16:00~17:30"), "화,목 16:00~17:30")
        self.assertEqual(T.extract_days("화~목 7,8교시 (14:25~15:50) 고등학교 주"), "화~목 7,8교시 (14:25~15:50)")
        self.assertEqual(T.extract_days("화요일[2,3,4교시], 시간: 09:35 ~ 12:10"),
                         "화요일[2,3,4교시], 시간: 09:35 ~ 12:10")

    def test_date_is_not_a_weekday(self):
        # j4257(충북) 유형 — '1월 29일 (14:30~15:50)' 의 '월'을 요일로 잡지 않는다.
        txt = "면접: 1월 29일 (14:30~15:50) ※ 외부 / 월 22일, 1월 29일 (14:30~15:50) ※ 외부"
        got = T.extract_days(txt)
        self.assertNotIn("월 22일", got)
        self.assertNotIn("1월 29일", got)

    def test_word_starting_with_day_letter_is_not_weekday(self):
        # '수업 10:00~12:00' 의 '수'를 요일로 보지 않는다(TD_RE 미일치 → TR_RE 창으로만 잡힘)
        self.assertIsNone(T.TD_RE.search("수업 10:00~12:00"))
        self.assertIsNone(T.TD_RE.search("5월 10:00~12:00"))
        self.assertIsNotNone(T.TD_RE.search("수 10:00~12:00"))

    def test_tr_fallback_uses_word_boundaries(self):
        # TR_RE 마지막 수단도 단어 중간에서 자르지 않는다.
        txt = "미술 1명 140분 2개반 1:00~3:50 희망 월 수강"
        got = T.extract_days(txt)
        self.assertTrue(got.startswith("미술 1명 "), got)   # 단어 중간('술 1명…')에서 시작하지 않는다
        self.assertIn("1:00~3:50", got)

    def test_clip_days_cuts_at_boundary(self):
        long = " / ".join("피아노: 월 13:00~14:00" for _ in range(20))
        got = T.clip_days(long)
        self.assertLessEqual(len(got), 150)
        self.assertTrue(got.split(" / ")[-1].endswith("14:00"), got[-40:])
        # 제한 이하면 그대로
        self.assertEqual(T.clip_days("월·수 14:00~16:20"), "월·수 14:00~16:20")
        self.assertEqual(T.clip_days(""), "")

    def test_empty_and_garbage(self):
        self.assertEqual(T.extract_days(""), "")
        self.assertEqual(T.extract_days(None), "")
        self.assertEqual(T.extract_days("특별한 내용 없음"), "")


if __name__ == "__main__":
    unittest.main()
