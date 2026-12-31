# -*- coding: utf-8 -*-
"""HTML 정리·종목 분류·급여/요일/연락처 추출 등 텍스트 유틸.

프리잡스 기존 수집기(research/r28)에서 검증된 규칙을 그대로 옮긴 것이다.
"""
from __future__ import annotations

import html
import re

from .config import ALLOWED_SPORTS_SET


def N(s: str | None) -> str:
    """공백 정규화."""
    return re.sub(r"\s+", " ", s or "").strip()


def clean_html(s: str | None) -> str:
    """태그를 제거하고 줄 단위로 정리."""
    s = re.sub(r"<br\s*/?>", "\n", s or "", flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    lines = [re.sub(r"[ \t\xa0]+", " ", x).strip() for x in s.split("\n")]
    return "\n".join(l for l in lines if l)


def text_of(h: str | None) -> str:
    """HTML 문서 → 줄 단위 본문 텍스트."""
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", h or "", flags=re.S | re.I)
    t = re.sub(r"<br\s*/?>", "\n", t, flags=re.I)
    t = re.sub(r"</(p|div|tr|li|td|th|h[1-6])>", "\n", t, flags=re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    t = html.unescape(t)
    lines = [re.sub(r"[ \t\xa0]+", " ", x).strip() for x in t.split("\n")]
    return "\n".join(l for l in lines if l)


# ============================================================
# 종목 분류 — 결과는 반드시 ALLOWED_SPORTS 안에서만 나온다.
# ============================================================
def classify(t: str | None) -> list[str]:
    t = t or ""
    t = t.replace("특수학교", "특수교").replace("특수학급", "특수반").replace("관악", "관O")
    out: list[str] = []

    def add(x: str) -> None:
        if x not in out:
            out.append(x)

    def has(*ks: str) -> bool:
        return any(k in t for k in ks)

    if has("배드민턴"):
        add("배드민턴")
    if has("음악줄넘기"):
        add("음악줄넘기")
    if has("축구"):
        add("축구")
    if has("농구"):
        add("농구")
    if has("탁구"):
        add("탁구")
    if has("수영"):
        add("수영·생존수영")
    if has("체육", "뉴스포츠", "신체놀이", "신체활동", "창의신체놀이", "스포츠", "배구",
           "태권도", "유도", "씨름", "골프", "줄넘기", "놀이체육"):
        add("체육·뉴스포츠")
    if has("영어", "원어민"):
        add("영어")
    if has("논술", "독서", "토론", "그림책", "동화구연", "글쓰기", "인문", "책놀이"):
        add("논술·독서")
    if has("주산", "수학", "암산"):
        add("주산·수학")
    if has("한자", "한국사", "역사"):
        add("한자·한국사")
    if has("과학", "레고", "로봇", "드론", "발명", "항공우주", "생명탐구"):
        add("과학·레고·로봇")
    if has("컴퓨터", "코딩", "소프트웨어", "SW", "3D"):
        add("컴퓨터·코딩")
    if has("미술", "클레이", "공예", "목공", "샌드아트", "캘리", "수묵화", "도예", "토탈",
           "종이접기", "만들기", "그리기", "아트", "목공놀이", "생활공예"):
        add("미술·클레이")
    if has("서예", "캘리"):
        add("서예·캘리")
    if has("방송댄스", "댄스", "무용"):
        add("방송댄스·피아노")
    if has("피아노"):
        add("방송댄스·피아노")
    if has("악기", "오케스트라", "바이올린", "첼로", "가야금", "해금", "국악", "사물놀이",
           "우쿨렐레", "우크렐레", "리코더", "오카리나", "오르프", "통기타", "드럼", "관현악",
           "합창", "음악", "장구", "플루트", "클라리넷", "색소폰", "트럼펫", "하모니카", "피리",
           "대금", "아코디언", "비올라", "난타", "밴드", "현악", "음악줄넘기"):
        if "음악줄넘기" not in t:
            add("악기·오케스트라")
    if has("연극", "뮤지컬"):
        add("기타 방과후")
    if has("보드게임", "체스", "바둑", "큐브", "마술", "전래놀이", "창의활동", "창의놀이", "보드"):
        add("보드게임·창의")
    if has("바둑", "체스"):
        add("바둑·체스")
    if has("요리", "제과", "쿠킹", "제빵", "빵"):
        add("요리·제과")
    if has("돌봄", "맞춤형", "늘봄", "에듀케어", "틈새"):
        add("맞춤형·늘봄")
    if has("협력강사"):
        add("협력강사")
    return out


def fix_sports(sp: list[str], typ: str) -> list[str]:
    """종목 목록 보정: 중복 제거 · 유형에 맞는 라벨 보강 · 비면 '기타 방과후'."""
    sp = list(dict.fromkeys([s for s in sp if s]))
    if typ in ("기간제", "시간강사") and "기간제·시간강사" not in sp:
        sp.append("기간제·시간강사")
    if typ == "협력강사" and "협력강사" not in sp:
        sp.append("협력강사")
    # 24개 허용 라벨 밖의 값이 섞이면 버린다 (방어적)
    sp = [s for s in sp if s in ALLOWED_SPORTS_SET]
    if not sp:
        sp = ["기타 방과후"]
    return sp


# ============================================================
# 급여 · 요일 · 연락처 · 접수방법
# ============================================================
def extract_pay(t: str | None) -> str:
    t = N(t)
    pats = [
        r"(?:시간당|시급)\s*(?:강사료\s*)?[0-9,]+\s*원(?:\s*\([^)]{0,30}\))?",
        r"(?:차시당|1\s*차시당|차시\s*당|회당|1\s*회당|1\s*인\s*1회|1인당|학생\s*1인당)\s*[0-9,]+\s*원(?:\s*\([^)]{0,30}\))?",
        r"(?:수강료|수용비|월\s*강사료|강사료)[^.<>]{0,20}?[0-9,]+\s*원(?:\s*\([^)]{0,25}\))?",
        r"[0-9,]{4,}\s*원\s*\((?:[^)<>]{0,20})\)",
        r"(?:일급|월급)\s*[0-9,]+\s*원",
        r"공무원보수규정[^.<>]{0,25}",
        r"호봉\s*(?:봉급|지급)[^.<>]{0,15}",
    ]
    for p in pats:
        m = re.search(p, t)
        if m:
            v = N(m.group(0))
            v = re.sub(r"^[\s,:：]+", "", v)
            if "<" in v or ">" in v:
                continue
            return v[:60]
    return ""


def clean_pay(p: str | None) -> str:
    p = N(p)
    if not p or p in ("월급", "시급", "월급 월급", "시급 시급", "호봉제"):
        return ""
    if "공무원보수규정" in p:
        return "공무원보수규정 호봉 봉급(고정급)"
    if "호봉제" in p:
        return "공무원보수규정 호봉 봉급(고정급)"
    m = re.fullmatch(r"(?:시급|월급)?\s*([\d,]+)", p)
    if m and len(m.group(1)) >= 4:
        return "시급 " + format(int(m.group(1).replace(",", "")), ",") + "원"
    if p in ("월급", "시급"):
        return ""
    return p


# 요일 표현: '월요일', '월·화', '화~목', '월-금', '수' (요일 하나) 모두 요일로 본다.
#   · 예전에는 '·', ',', '/' 세 구분자만 인정해서 '화~목 7,8교시(14:25~15:50)' 처럼 흔한 표기를 놓쳤고,
#     그러면 마지막 TR_RE(시간대 앞 15자·뒤 8자를 그냥 잘라내기)로 떨어져
#     '록 1 화~목 7,8교시 …' / '고 1 당구 5~6학년 월 14:40~15:20 …' 처럼 앞글자가 잘린 값이 나왔다.
#   · 단일 요일은 뒤에 한글·숫자가 이어지면('수업', '5월') 요일이 아니므로 제외한다.
_DAY_SEP = r"[·,/∼~\-–]"
_DAY = r"[월화수목금토]"
_DAYEXPR = rf"(?:{_DAY}(?:\s*{_DAY_SEP}\s*{_DAY})*\s*(?:요일)?)(?![가-힣0-9])"
TD_RE = re.compile(
    r"(?<![가-힣0-9])" + _DAYEXPR +
    r"\s*[^.<>\n]{0,18}?\d{1,2}:\d{2}\s*[~∼\-–]\s*\d{1,2}:\d{2}\)?"
)
TD2_RE = re.compile(
    r"(?<![가-힣0-9])(?:" + _DAY + r"(?:\s*" + _DAY_SEP + r"\s*" + _DAY + r")+\s*(?:요일)?|" +
    _DAY + r"요일)\s*[^.<>\n]{0,22}"
)
TR_RE = re.compile(r"\d{1,2}:\d{2}\s*[~∼\-–]\s*\d{1,2}:\d{2}")
# 날짜(예: '1월 29일', '2027.1.4')는 요일이 아니다 — 요일 자리에 '월'이 있어도 걸러 낸다.
DATE_RE = re.compile(r"\d{1,2}\s*월\s*\d{1,2}\s*일|\d{4}\s*[.\-/]\s*\d{1,2}\s*[.\-/]\s*\d{1,2}")
BADDAY = ("접수", "공고", "마감", "발표", "면접", "심사", "제출", "등록", "시험", "개강",
          "운영기간", "근무기간", "계약", "만료", "시작", "종료", "선발", "합격", "문의",
          "상담", "연락", "방문", "평일", "이후", "예정", "통보", "도착", "1차", "2차",
          "합격자", "근무시간", "휴일")


def clip_days(s: str | None, limit: int = 150) -> str:
    """days 문자열을 limit 자 안에서 ' / ' 항목이나 단어 경계에서 자른다(뒤가 잘려 깨지지 않게)."""
    s = (s or "").strip()
    if len(s) <= limit:
        return s
    cut = s[:limit]
    for sep in (" / ", " "):
        k = cut.rfind(sep)
        if k >= limit // 3:
            return cut[:k].rstrip(" ,·/;")
    return cut


def _word_window(t: str, start: int, end: int, left: int = 15, right: int = 8) -> str:
    """시간대 앞뒤를 단어 경계까지만 넓혀(잘린 글자 없이) 창을 만든다."""
    s = max(0, start - left)
    while s > 0 and not t[s - 1].isspace():
        s -= 1
    e = min(len(t), end + right)
    while e < len(t) and not t[e].isspace():
        e += 1
    return t[s:e].strip()


def extract_days(t: str | None) -> str:
    t = N(t).replace("><", " ").replace("> <", " ")
    res: list[str] = []
    for m in TD_RE.finditer(t):
        s = m.group(0).strip()
        if DATE_RE.search(s) or any(x in s for x in BADDAY):
            continue
        if s not in res:
            res.append(s)
        if len(res) >= 3:
            break
    if not res:
        for m in TD2_RE.finditer(t):
            s = m.group(0).strip()
            if any(x in s for x in BADDAY):
                continue
            if len(s) < 5:
                continue
            if s not in res:
                res.append(s)
            if len(res) >= 2:
                break
    if not res:
        for m in TR_RE.finditer(t):
            s = _word_window(t, m.start(), m.end())
            if DATE_RE.search(s) or any(x in s for x in BADDAY):
                continue
            if s not in res:
                res.append(s)
            if len(res) >= 2:
                break
    return clip_days(" / ".join(res))


def extract_contacts(t: str | None) -> tuple[list[str], list[str]]:
    t = N(t)
    em: list[str] = []
    for m in re.finditer(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", t):
        e = m.group(0)
        if "HWPHYPERLINK" in e or "mailto" in e:
            e = e.split("HWPHYPERLINK")[0].split("mailto")[0]
        e = e.rstrip(".")
        if e not in em:
            em.append(e)
    ph: list[str] = []
    for m in re.finditer(r"(?:0\d{1,2}|070)[\-\s.)]?\s?\d{3,4}[\-\s]?\d{4}", t):
        p = re.sub(r"\s", "", m.group(0))
        if p not in ph:
            ph.append(p)
    return em[:2], ph[:2]


def clean_how(how: str | None) -> str:
    h = N(how or "")
    h = re.sub(r"\(\s*[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\s*\)", "", h)
    h = re.sub(r"\(\s*\)", "", h)
    h = re.sub(r"\s+", " ", h).strip(" ,()·")
    return h


def make_apply(how: str | None, text: str | None, phone: str = "") -> str:
    """접수방법 · 이메일 · 문의전화를 한 줄로."""
    em, ph = extract_contacts(text or "")
    hem = re.findall(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", (how or "").replace(" ", ""))
    e = hem[0].rstrip(".") if hem else (em[0] if em else "")
    p = ph[0] if ph else (phone or "")
    h = clean_how(how)
    h = re.sub(r"이메일\s*\(\s*\)", "이메일", h).strip(" ,()·")
    parts: list[str] = []
    if h:
        parts.append(h)
    if e and ("이메일 접수 (" + e + ")") not in h:
        parts.append("이메일 접수 (" + e + ")")
    parts = list(dict.fromkeys(parts))
    if any(x.startswith("이메일 접수 (") for x in parts):
        parts = [x for x in parts if x != "이메일 접수"]
    if p:
        parts.append("문의 " + p)
    return " · ".join(parts) if parts else "공고문 참조"
