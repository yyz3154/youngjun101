# -*- coding: utf-8 -*-
"""공통 상수 설정."""
from __future__ import annotations

# 앱(tax/index.html)이 사용하는 종목 라벨 — 이 24개 외에는 절대 쓰지 않는다.
ALLOWED_SPORTS = [
    "배드민턴", "음악줄넘기", "축구", "농구", "탁구", "수영·생존수영", "체육·뉴스포츠",
    "영어", "논술·독서", "주산·수학", "한자·한국사", "과학·레고·로봇", "컴퓨터·코딩",
    "미술·클레이", "방송댄스·피아노", "악기·오케스트라", "보드게임·창의", "요리·제과",
    "바둑·체스", "서예·캘리", "맞춤형·늘봄", "기간제·시간강사", "협력강사", "기타 방과후",
]
ALLOWED_SPORTS_SET = set(ALLOWED_SPORTS)

# 허용되는 채용 유형
ALLOWED_TYPES = {"방과후", "기간제", "시간강사", "협력강사", "코치·센터"}

# 절대 넣지 않는 URL (카페·블로그 글)
FORBIDDEN_URL_RE = r"cafe\.naver\.com|cafe\.daum\.net|blog\.naver\.com"

# 마감이 지난 공고는 이 일수가 지나면 목록에서 삭제
PRUNE_AFTER_DAYS = 14

# 이 실행에서 한 번에 추가할 수 있는 최대 신규 공고 수 (형식이 깨졌을 때 대량 오염 방지)
MAX_NEW_ROWS = 400

# 실행할 포털 목록 (순서 = 요약 출력 순서)
PORTALS = ["sen", "goe", "gne", "dje", "cbe", "jje"]

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")

HTTP_TIMEOUT = 30
HTTP_RETRIES = 2

# 첨부파일 처리 한도
MAX_ATTACHMENTS_PER_POSTING = 3
MAX_ATTACHMENT_BYTES = 15 * 1024 * 1024
MAX_ATT_TEXT = 8000
