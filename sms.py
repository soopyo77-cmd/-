"""문자 보내기.

1단계(지금): 실제로 보내지 않고 '연습'으로 기록만 남겨요.
실제 업체 연결은 sms_providers/ 쪽에서 해요 (docs/sms-provider.md). 이 파일은 문구와 기록만 맡아요.
"""

from datetime import datetime

from config import SHOP, designer_of, menu_of
from sms_providers import SendResult, get_provider

WEEK = ["월", "화", "수", "목", "금", "토", "일"]  # 파이썬 weekday() 순서


def date_label(date_str):
    d = datetime.strptime(date_str, "%Y-%m-%d")
    return f"{d.month}월 {d.day}일({WEEK[d.weekday()]})"


def time_label(minutes):
    h, m = divmod(minutes, 60)
    ampm = "오전" if h < 12 else "오후"
    return f"{ampm} {h % 12 or 12}:{m:02d}"


def won(n):
    return f"{n:,}원"


def my_link_line(b):
    """손님만의 예약 확인 링크 한 줄 (예전 예약처럼 링크가 없으면 빈 줄)."""
    return f"예약 내역 확인하기 👉🏻 {SHOP['site_url']}/my/{b['token']}" if b.get("token") else ""


# 손님에게 가는 문자에는 가게 전화번호를 넣지 않아요 (전화 대신 링크·카카오톡 채널로 안내)
INQUIRY_LINE = "문의는 카카오톡 채널로 남겨 주세요."


# 아래 문장은 카카오 알림톡 템플릿(심사용)과 똑같이 맞춰 두었어요.
# 글자를 바꾸면 카카오에 템플릿을 다시 심사받아야 해요.
def confirm_text(b):
    menu = menu_of(b["menu"])
    lines = [
        f"[{SHOP['name']}] 예약 확정 안내",
        "",
        f"{b['name']} 고객님, 예약이 확정되었습니다.",
        "",
        f"▶ 일시: {date_label(b['date'])} {time_label(b['start'])}",
        f"▶ 시술: {menu['name']} ({designer_of(b['designer'])['name']})",
    ]  # 금액은 시술 중 바뀔 수 있어서 안내 문자에 넣지 않아요
    if b.get("code"):
        lines.append(f"▶ 예약번호: {b['code']}")
    lines += [f"▶ 주소: {SHOP['address']}", ""]
    if b.get("token"):
        lines += [my_link_line(b), "변경·취소는 위 링크에서 직접 하실 수 있어요."]
    lines.append(INQUIRY_LINE)
    return "\n".join(lines)


def cancel_text(b):
    return (
        f"[{SHOP['name']}] {b['name']} 고객님, "
        f"{date_label(b['date'])} {time_label(b['start'])} 예약이 취소되었어요.\n"
        f"다시 예약하시려면 {SHOP['site_url']} 를 이용해주세요."
    )


def change_text(b, old):
    """손님이 직접 예약을 바꿨을 때. old: 바꾸기 전 예약."""
    menu = menu_of(b["menu"])
    lines = [
        f"[{SHOP['name']}] 예약 변경 안내",
        "",
        f"{b['name']} 고객님, 예약이 변경되었습니다.",
        "",
        f"▶ 변경 전: {date_label(old['date'])} {time_label(old['start'])}",
        f"▶ 변경 후: {date_label(b['date'])} {time_label(b['start'])}",
        f"▶ 시술: {menu['name']} ({designer_of(b['designer'])['name']})",
    ]
    if b.get("code"):
        lines.append(f"▶ 예약번호: {b['code']}")
    if b.get("token"):
        lines += ["", my_link_line(b)]
    lines.append(INQUIRY_LINE)
    return "\n".join(lines)


def remind_text(b):
    lines = [
        f"[{SHOP['name']}] 방문 안내",
        "",
        f"{b['name']} 고객님, {date_label(b['date'])} {time_label(b['start'])} {menu_of(b['menu'])['name']} 예약이 있습니다.",
        "늦지 않게 방문 부탁드립니다.",
    ]
    if b.get("token"):
        lines += ["", my_link_line(b)]
    return "\n".join(lines)


def waitlist_text(w, start=None):
    """빈자리 알림. start: 원하던 시간 (아무 시간이나면 None)."""
    when = f"{date_label(w['date'])} {time_label(start)}" if start is not None else date_label(w["date"])
    link = f"{SHOP['site_url']}/book?date={w['date']}&menu={w['menu']}" + (f"&time={start}" if start is not None else "")
    return "\n".join([
        f"[{SHOP['name']}] 빈자리 알림",
        "",
        f"{w['name']} 고객님, 신청하신 {when}에 빈자리가 생겼어요.",
        "먼저 예약하시는 분께 자리가 돌아가요.",
        "",
        f"예약하기 👉🏻 {link}",
        INQUIRY_LINE,
    ])


def mask_phone(phone):
    """010-1234-5678 → 010-****-5678"""
    parts = str(phone).split("-")
    return f"{parts[0]}-****-{parts[-1]}" if len(parts) == 3 else "***"


def send_sms(conn, booking_id, kind, phone, text, now, send_at=None):
    """문자를 보내고 기록을 남겨요. 어떤 업체로 보낼지는 sms_providers가 정해요 (기본: 연습 모드, 기록만)."""
    provider = get_provider()
    try:
        result = provider.send_text(phone, text, send_at)
    except Exception as e:  # 문자 실패가 예약 자체를 막으면 안 돼요
        result = SendResult(status="failed", error=type(e).__name__)
    conn.execute(
        "INSERT INTO messages (booking_id, kind, phone, text, status, sent_at, error) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (booking_id, kind, phone, text, result.status, now.isoformat(timespec="seconds"),
         (result.error or "")[:200] or None),
    )
    # 서버 기록(로그)에는 번호를 가리고 문자 내용은 남기지 않아요 (개인정보 보호)
    label = "문자 연습" if result.status == "practice" else f"문자 {result.status}"
    print(f"[{label}] {kind} → {mask_phone(phone)}", flush=True)
    return result.status
