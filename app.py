"""티앤리 예약 서버의 입구.

내 컴퓨터에서 실행:  .venv/bin/python app.py   →  http://localhost:5000  (손님)  /  http://localhost:5000/owner  (관리자)
버셀에서는 api/index.py가 이 파일의 app을 불러와서 실행해요.

기능은 파일을 나눠 두었어요 (모두 routes/ 폴더):
  booking.py      손님 예약           my_booking.py  내 예약 확인·변경·취소
  reviews.py      리뷰                designs.py     디자인 사진
  waitlist.py     빈자리 알림         admin_auth.py  관리자 로그인
  admin.py        관리자 예약 장부    admin_content.py  관리자 리뷰·QR
  admin_menu.py   시술 관리           system.py      설정 점검·보안·상태 확인
  admin_daysoff.py  쉬는 날·휴가 등록
여러 기능이 같이 쓰는 도구는 core.py(설정·시간·시도 제한)와 booking_logic.py(빈 시간 계산·예약 만들기)에 있어요.
"""

import os
from datetime import datetime, timedelta  # noqa: F401  (자동 검사가 app.datetime 으로 써요)

from flask import Flask

import ai_fill  # noqa: F401  (자동 검사가 app.ai_fill 처럼 써요)
import ai_review  # noqa: F401
import core
import database  # noqa: F401
import menus
import sms  # noqa: F401
from middleware import RestoreApiPath
from booking_logic import open_days  # noqa: F401  (자동 검사가 쓰는 이름)
from config import SHOP, menu_of  # noqa: F401
from core import KST, STATIC_DIR, fill_missing_codes, now_kst, purge_old_data  # noqa: F401
from routes import (admin, admin_auth, admin_content, admin_daysoff, admin_menu, booking, designs, my_booking, reviews, system, waitlist)
from routes.my_booking import booking_start_dt  # noqa: F401
from routes.reviews import REVIEW_PAGE  # noqa: F401

menus.reset_cache()  # 서버가 (다시) 켜지면 관리자가 고친 메뉴를 처음부터 다시 읽어요

app = Flask(__name__, static_folder=STATIC_DIR, static_url_path="/static")
app.wsgi_app = RestoreApiPath(app.wsgi_app)
app.secret_key = core.configure()
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=core.ON_SERVER or os.environ.get("COOKIE_SECURE") == "1",  # 인터넷(HTTPS)에서는 보안 쿠키
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),  # 쿠키 최대 수명 (실제 유지 시간은 로그인 때 정해요)
    MAX_CONTENT_LENGTH=32 * 1024,  # 너무 큰 요청은 받지 않아요
)

# 요청 앞뒤에서 도는 규칙(system)을 먼저 붙이고, 그다음 기능들을 붙여요
for module in (system, booking, my_booking, reviews, designs, waitlist, admin_auth, admin, admin_content, admin_menu, admin_daysoff):
    app.register_blueprint(module.bp)


if __name__ == "__main__":
    if not os.environ.get("OWNER_PASSWORD"):
        print("⚠️  연습용 관리자 비밀번호(practice1234)를 쓰고 있어요. 실제 운영 전에 OWNER_PASSWORD를 꼭 바꾸세요.")
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)), debug=False)
