"""AI 없이 통화 내용(받아 적은 말)에서 예약 칸을 찾는 기본 채우기.

ANTHROPIC_API_KEY가 없을 때 쓰여요. AI만큼 똑똑하진 않지만, 사장님이 말하는 흔한 모양은 알아들어요.
  "내일 오후 2시 김민지 손님 젤네일 원장님으로 번호 010 1234 5678"
  "12월 10일 세 시 반 이서연 고객님 속눈썹 펌, 공일공 일이삼사 오육칠팔"
확실하지 않은 칸은 비워 두고, 사장님이 예약 칸에서 직접 고르게 해요.
"""
import re
from datetime import date, timedelta

from config import MENU, SHOP

KOR_DIGIT = {"공": "0", "영": "0", "일": "1", "이": "2", "삼": "3", "사": "4", "오": "5", "육": "6", "륙": "6", "칠": "7", "팔": "8", "구": "9"}
HOUR_WORD = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9, "열": 10, "열한": 11, "열두": 12}
WEEKDAY = "월화수목금토일"
SURNAMES = set("김이박최정강조윤장임한오서신권황안송류유홍전고문양손배백허남심노하곽성차주우구민진나지엄채원천방공현함변염여추도소석선설마길연위표명기반왕금옥육인맹제모탁국어은편용예봉경")
NOT_NAME = {"원장", "실장", "선생", "고객", "손님", "예약", "사장", "부장", "팀장", "언니"}

PHONE = re.compile(r"(?<!\d)(01[016789])(\d{3,4})(\d{4})(?!\d)")
TIME = re.compile(r"(오전|오후|아침|낮|저녁|밤)?\s*(\d{1,2}|열두|열한|다섯|여섯|일곱|여덟|아홉|열|한|두|세|네)\s*시(?![술간면작])\s*(반|(\d{1,2})\s*분)?")


def find_phone(text):
    # 숫자로 적힌 번호 (010 1234 5678, 010-1234-5678)
    m = PHONE.search(re.sub(r"(?<=\d)[\s.\-]+(?=\d)", "", text))
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    # 말로 적힌 번호 (공일공 일이삼사 오육칠팔)
    for run in re.finditer(r"[0-9공영일이삼사오육륙칠팔구][0-9공영일이삼사오육륙칠팔구\s\-]{9,}", text):
        digits = "".join(KOR_DIGIT.get(c, c) for c in run.group(0) if c.isdigit() or c in KOR_DIGIT)
        m = PHONE.search(digits)
        if m:
            return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return ""


def find_date(text, today, open_dates):
    """마지막에 말한 날짜 하나 (영업하는 날만)."""
    found = []  # (위치, 날짜)
    for word, plus in (("내일모레", 2), ("오늘", 0), ("내일", 1), ("모레", 2), ("글피", 3)):
        for m in re.finditer(word, text):
            if word == "내일" and text[m.end():m.end() + 2] == "모레":
                continue
            found.append((m.start(), today + timedelta(days=plus)))
    for m in re.finditer(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일", text):
        mo, d = int(m.group(1)), int(m.group(2))
        for y in (today.year, today.year + 1):
            try:
                cand = date(y, mo, d)
            except ValueError:
                break
            if cand >= today:
                found.append((m.start(), cand))
                break
    for m in re.finditer(r"(?<![\d월])(?<!월\s)(\d{1,2})\s*일(?!\s*\d)", text):
        if re.search(r"\d\s*월\s*$", text[:m.start()]):
            continue
        d = int(m.group(1))
        y, mo = today.year, today.month
        for _ in range(2):
            try:
                cand = date(y, mo, d)
                if cand >= today:
                    found.append((m.start(), cand))
                    break
            except ValueError:
                pass
            y, mo = (y + 1, 1) if mo == 12 else (y, mo + 1)
    for m in re.finditer(r"(다다음\s*주|다음\s*주|담주|이번\s*주)?\s*([월화수목금토일])\s*요일", text):
        target = WEEKDAY.index(m.group(2))
        week = re.sub(r"\s", "", m.group(1) or "")
        monday = today - timedelta(days=today.weekday())
        if week in ("다음주", "담주"):
            cand = monday + timedelta(days=7 + target)
        elif week == "다다음주":
            cand = monday + timedelta(days=14 + target)
        elif week == "이번주":
            cand = monday + timedelta(days=target)
        else:
            cand = today + timedelta(days=(target - today.weekday()) % 7)
        if cand >= today:
            found.append((m.start(), cand))
    for _, d in sorted(found, key=lambda x: x[0], reverse=True):
        if d.isoformat() in open_dates:
            return d.isoformat()
    return ""


def find_time(text):
    """마지막에 말한 시간 → 분 (예: 오후 2시 반 → 870). 영업시간 안, 30분 단위만."""
    open_h = SHOP["open"] // 60
    for m in reversed(list(TIME.finditer(text))):
        word = m.group(2)
        h = int(word) if word.isdigit() else HOUR_WORD[word]
        part = m.group(1)
        if part in ("오후", "낮", "저녁", "밤") and h < 12:
            h += 12
        elif not part and h < open_h:   # "2시" → 영업시간 안의 14시
            h += 12
        minute = 30 if m.group(3) == "반" else int(m.group(4) or 0)
        start = h * 60 + minute
        if minute % SHOP["step"] == 0 and SHOP["open"] <= start < SHOP["close"]:
            return start
    return None


def find_name(text):
    m = re.search(r"(?:이름|성함)(?:은|이|:)?\s*([가-힣]{2,4})", text)
    cands = [m.group(1)] if m else []
    cands += [x.group(1) for x in re.finditer(r"([가-힣]{2,4})\s*(?:손님|고객님|고객|님|씨)", text)]
    for c in cands:
        if c[0] in SURNAMES and c not in NOT_NAME and not any(c.endswith(w) or c.startswith(w) for w in NOT_NAME):
            return c
    return ""


def find_menu(text):
    t = re.sub(r"\s+", "", text)
    art = re.search(r"([456])(?:[.점쩜]|쩜)?9", t)
    if ("아트" in t or "이달" in t) and art:
        return {"4": "art49", "5": "art59", "6": "art69"}[art.group(1)]
    rules = [
        (r"그라데|그러데", "gel_grad"), (r"프렌치", "gel_french"),
        (r"풋케어|발각질", "footcare"), (r"발케어", "foot"), (r"손케어|큐티클", "handcare"),
        (r"패디|발젤|발네일", "pedi"),
        (r"바이탈|속눈썹펌|래쉬펌|눈썹펌|펌", "lash_pp_vital"), (r"퍼스널", "lash_personal"),
        (r"속눈썹|래쉬|연장", "lash_pp_ext"), (r"왁싱|제모", "wax_face"),
        (r"원컬러|단색|젤네일|젤|네일", "gel_one"),
    ]
    ids = {m["id"] for m in MENU if not m.get("hidden")}
    for pattern, menu_id in rules:
        if re.search(pattern, t) and menu_id in ids:
            return menu_id
    return ""


def parse(text, today_iso, days):
    """AI의 parse_call과 같은 모양으로 돌려줘요: {"fields": {...}, "missing": [...]}"""
    text = str(text or "").strip()
    today = date.fromisoformat(today_iso)
    open_dates = [d["date"] for d in days if not d["closed"]]
    fields = {}
    name = find_name(text)
    if name:
        fields["name"] = name
    phone = find_phone(text)
    if phone:
        fields["phone"] = phone
    menu_id = find_menu(text)
    menu = next((m for m in MENU if m["id"] == menu_id), None)
    if menu:
        fields["menu"] = menu["id"]
    fields["designer"] = "any"  # 선생님은 고르지 않고 빈 선생님을 자동으로 배정해요 (AI와 같아요)
    day = find_date(text, today, open_dates)
    if day:
        fields["date"] = day
    start = find_time(text)
    if start is not None and (not menu or start + menu["min"] <= SHOP["close"]):
        fields["start"] = start
    labels = [("name", "이름"), ("phone", "휴대폰 번호"), ("menu", "시술"), ("date", "날짜"), ("start", "시간")]
    return {"fields": fields, "missing": [label for key, label in labels if key not in fields]}
