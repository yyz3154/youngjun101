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
PRUNE_AFTER_DAYS = 5

# 이 실행에서 한 번에 추가할 수 있는 최대 신규 공고 수 (형식이 깨졌을 때 대량 오염 방지)
MAX_NEW_ROWS = 400

# 실행할 포털 목록 (순서 = 요약 출력 순서)
# 기존 6곳(서울·경기·경남·대전·충북·제주) + 추가 10곳(인천·부산·대구·충남·경북·전남·전북·광주·강원·울산)
PORTALS = ["sen", "goe", "gne", "dje", "cbe", "jje",
           "ice", "pen", "dge", "cne", "gbe", "jne", "jbe", "gwe", "gen", "use"]

# 목록 페이지를 앞에서부터 읽을 때 "게시일" 기준으로 어디까지 내려갈지 (일)
LIST_LOOKBACK_DAYS = 21

# 마감일로 인정할 최대 미래 일수 (운영기간·계약기간 날짜를 마감일로 잘못 집는 것 방지)
DEADLINE_MAX_DAYS = 180

# 호스트별 TLS 예외 (기본 포털에는 영향 없음)
#  - after.gen.go.kr: 옛 TLS(DH_KEY_TOO_SMALL) → SECLEVEL=1
#  - afschool.use.go.kr: 인증서 체인 불완전 → 검증 생략
LEGACY_TLS_HOSTS = ("after.gen.go.kr",)
INSECURE_TLS_HOSTS = ("afschool.use.go.kr",)

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")

HTTP_TIMEOUT = 30
HTTP_RETRIES = 2

# 첨부파일 처리 한도
MAX_ATTACHMENTS_PER_POSTING = 3
MAX_ATTACHMENT_BYTES = 15 * 1024 * 1024
MAX_ATT_TEXT = 8000
