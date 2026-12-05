"""문자 보내기.

1단계(지금): 실제로 보내지 않고 '연습'으로 기록만 남겨요.
4단계: send_sms() 안쪽만 문자 발송 회사(솔라피 등) 코드로 바꾸면 돼요.
"""

from datetime import datetime

from config import SHOP, designer_of, menu_of, price_text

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


def confirm_text(b):
    menu = menu_of(b["menu"])
    return (
        f"[{SHOP['name']}] {b['name']} 고객님, 예약이 확정되었어요.\n\n"
        f"📅 {date_label(b['date'])} {time_label(b['start'])}\n"
        f"💅 {menu['name']} ({designer_of(b['designer'])['name']})\n"
        f"💳 {price_text(menu)}\n"
        f"📍 {SHOP['address']}\n\n"
        + (f"🔖 예약번호: {b['code']}\n내 예약 확인: {SHOP['site_url']}/my/{b['token']}\n\n" if b.get("token") else "")
        + f"변경·취소는 {SHOP['phone']}로 연락 주세요."
    )


def cancel_text(b):
    return (
        f"[{SHOP['name']}] {b['name']} 고객님, "
        f"{date_label(b['date'])} {time_label(b['start'])} 예약이 취소되었어요.\n"
        f"다시 예약하시려면 {SHOP['site_url']} 를 이용해주세요."
    )


def remind_text(b):
    return (
        f"[{SHOP['name']}] {b['name']} 고객님, "
        f"{date_label(b['date'])} {time_label(b['start'])} {menu_of(b['menu'])['name']} 예약이 있어요.\n"
        f"📍 {SHOP['address']}\n늦으시면 {SHOP['phone']}로 꼭 알려 주세요. 😊"
    )


def mask_phone(phone):
    """010-1234-5678 → 010-****-5678"""
    parts = str(phone).split("-")
    return f"{parts[0]}-****-{parts[-1]}" if len(parts) == 3 else "***"


def send_sms(conn, booking_id, kind, phone, text, now):
    """문자를 보내고 기록을 남겨요. 지금은 연습 모드라 기록만 해요."""
    status = "practice"
    conn.execute(
        "INSERT INTO messages (booking_id, kind, phone, text, status, sent_at) VALUES (?, ?, ?, ?, ?, ?)",
        (booking_id, kind, phone, text, status, now.isoformat(timespec="seconds")),
    )
    # 서버 기록(로그)에는 번호를 가리고 문자 내용은 남기지 않아요 (개인정보 보호)
    print(f"[문자 연습] {kind} → {mask_phone(phone)}", flush=True)
    return status
