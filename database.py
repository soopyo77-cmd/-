"""예약 장부(데이터베이스).

- 내 컴퓨터에서 연습할 때: 파이썬에 들어 있는 SQLite 파일(salon.db)을 써요.
- 버셀에 올렸을 때: 환경변수 DATABASE_URL이 있으면 인터넷 데이터베이스(Postgres, 예: Neon)를 써요.
  버셀은 서버를 잠깐 켰다 끄는 방식이라 파일에 저장하면 예약이 사라지기 때문이에요.

코드의 다른 부분은 어떤 데이터베이스인지 몰라도 되도록, 아래 DB 클래스가 차이를 감춰줘요.
"""

import os
import sqlite3

# "end"는 Postgres에서 특별한 단어라서 항상 따옴표로 감싸요
SCHEMA_SQLITE = """
CREATE TABLE IF NOT EXISTS bookings (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    date        TEXT    NOT NULL,
    start       INTEGER NOT NULL,
    "end"       INTEGER NOT NULL,
    designer    TEXT    NOT NULL,
    menu        TEXT    NOT NULL,
    name        TEXT    NOT NULL,
    phone       TEXT    NOT NULL,
    memo        TEXT    NOT NULL DEFAULT '',
    source      TEXT    NOT NULL,
    status      TEXT    NOT NULL,
    created_at  TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bookings_date ON bookings(date);
CREATE TABLE IF NOT EXISTS messages (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_id  INTEGER NOT NULL,
    kind        TEXT    NOT NULL,
    phone       TEXT    NOT NULL,
    text        TEXT    NOT NULL,
    status      TEXT    NOT NULL,
    sent_at     TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_booking ON messages(booking_id);
CREATE TABLE IF NOT EXISTS rate_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    kind        TEXT    NOT NULL,   -- 'login_fail' / 'booking' / 'booking_phone'
    key         TEXT    NOT NULL,   -- 누가 했는지 (IP나 번호를 알아볼 수 없게 바꾼 값)
    at          INTEGER NOT NULL    -- 언제 (초)
);
CREATE INDEX IF NOT EXISTS idx_rate_events ON rate_events(kind, key, at);
"""

SCHEMA_POSTGRES = [
    """CREATE TABLE IF NOT EXISTS bookings (
        id          BIGSERIAL PRIMARY KEY,
        date        TEXT    NOT NULL,
        start       INTEGER NOT NULL,
        "end"       INTEGER NOT NULL,
        designer    TEXT    NOT NULL,
        menu        TEXT    NOT NULL,
        name        TEXT    NOT NULL,
        phone       TEXT    NOT NULL,
        memo        TEXT    NOT NULL DEFAULT '',
        source      TEXT    NOT NULL,
        status      TEXT    NOT NULL,
        created_at  TEXT    NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_bookings_date ON bookings(date)",
    """CREATE TABLE IF NOT EXISTS messages (
        id          BIGSERIAL PRIMARY KEY,
        booking_id  BIGINT  NOT NULL,
        kind        TEXT    NOT NULL,
        phone       TEXT    NOT NULL,
        text        TEXT    NOT NULL,
        status      TEXT    NOT NULL,
        sent_at     TEXT    NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_messages_booking ON messages(booking_id)",
    """CREATE TABLE IF NOT EXISTS rate_events (
        id          BIGSERIAL PRIMARY KEY,
        kind        TEXT    NOT NULL,
        key         TEXT    NOT NULL,
        at          BIGINT  NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_rate_events ON rate_events(kind, key, at)",
]

# 예약 장부를 잠글 때 쓰는 번호 (아무 숫자나 괜찮아요, 늘 같은 숫자면 돼요)
BOOKING_LOCK_ID = 20261201


def database_url():
    # 버셀 + Neon은 보통 DATABASE_URL 또는 POSTGRES_URL이라는 이름으로 주소를 넣어줘요
    return os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL")


def database_region():
    """데이터베이스가 있는 지역 이름만 알려줘요 (예: ap-southeast-1). 비밀번호 같은 건 절대 보여주지 않아요."""
    import re
    url = database_url() or ""
    m = re.search(r"\.([a-z]{2}-[a-z]+-\d)\.aws\.neon\.tech", url) or re.search(r"\.([a-z]+-[a-z]+\d?)\.azure\.neon\.tech", url)
    return m.group(1) if m else ""


def sqlite_path():
    return os.environ.get("DB_PATH", os.path.join(os.path.dirname(__file__), "salon.db"))


class DB:
    """SQLite와 Postgres를 같은 방법으로 쓰게 해주는 작은 도우미."""

    def __init__(self):
        url = database_url()
        self.postgres = bool(url)
        if self.postgres:
            import psycopg
            from psycopg.rows import dict_row
            self.conn = psycopg.connect(url, autocommit=True, row_factory=dict_row, connect_timeout=10)
        else:
            self.conn = sqlite3.connect(sqlite_path(), isolation_level=None, timeout=10)
            self.conn.row_factory = sqlite3.Row
        self.in_transaction = False

    def _sql(self, sql):
        # SQLite는 ? 를, Postgres는 %s 를 써서 값을 넣어요
        return sql.replace("?", "%s") if self.postgres else sql

    def execute(self, sql, params=()):
        return self.conn.execute(self._sql(sql), params)

    def fetchall(self, sql, params=()):
        return [dict(r) for r in self.execute(sql, params).fetchall()]

    def fetchone(self, sql, params=()):
        r = self.execute(sql, params).fetchone()
        return dict(r) if r else None

    def insert(self, sql, params=()):
        """새 줄을 넣고, 그 줄의 번호(id)를 돌려줘요."""
        if self.postgres:
            return self.execute(sql + " RETURNING id", params).fetchone()["id"]
        return self.execute(sql, params).lastrowid

    def begin_locked(self):
        """예약 장부를 잠그고 시작해요. 두 사람이 동시에 같은 시간을 눌러도 한 명만 예약돼요."""
        if self.postgres:
            self.conn.execute("BEGIN")
            self.conn.execute("SELECT pg_advisory_xact_lock(%s)", (BOOKING_LOCK_ID,))
        else:
            self.conn.execute("BEGIN IMMEDIATE")
        self.in_transaction = True

    def commit(self):
        if self.in_transaction:
            self.conn.execute("COMMIT")
            self.in_transaction = False

    def rollback(self):
        if self.in_transaction:
            self.conn.execute("ROLLBACK")
            self.in_transaction = False

    def close(self):
        self.rollback()
        self.conn.close()


def connect():
    return DB()


_initialized = False


def init_db():
    """표(테이블)가 없으면 만들어요. 서버가 켜질 때 한 번만 해요."""
    global _initialized
    if _initialized:
        return
    db = DB()
    try:
        if db.postgres:
            for stmt in SCHEMA_POSTGRES:
                db.conn.execute(stmt)
        else:
            db.conn.executescript(SCHEMA_SQLITE)
        add_lookup_columns(db)
        add_reviews_table(db)
        add_extra_tables(db)
        add_message_error_column(db)
    finally:
        db.close()
    _initialized = True


def add_lookup_columns(db):
    """손님이 내 예약을 찾을 때 쓰는 칸(예약번호 code, 확인 링크 token)을 기존 장부에도 추가해요."""
    for col in ("code", "token"):
        try:
            if db.postgres:
                db.conn.execute(f"ALTER TABLE bookings ADD COLUMN IF NOT EXISTS {col} TEXT")
            else:
                db.conn.execute(f"ALTER TABLE bookings ADD COLUMN {col} TEXT")
        except Exception:
            pass  # SQLite: 이미 있으면 여기로 와요
    db.conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_bookings_token ON bookings(token)")
    db.conn.execute("CREATE INDEX IF NOT EXISTS idx_bookings_code ON bookings(code)")


def add_message_error_column(db):
    """문자가 안 나갔을 때 이유를 적어 두는 칸(error)을 기존 장부에도 추가해요."""
    try:
        if db.postgres:
            db.conn.execute("ALTER TABLE messages ADD COLUMN IF NOT EXISTS error TEXT")
        else:
            db.conn.execute("ALTER TABLE messages ADD COLUMN error TEXT")
    except Exception:
        pass  # SQLite: 이미 있으면 여기로 와요


def add_reviews_table(db):
    """손님 리뷰 표. 예약 1건에 리뷰 1개. 이름은 가린 이름(김*지)만 저장해요.
    예약 정보가 3개월 뒤 지워져도 리뷰는 남아요 (휴대폰 번호 같은 개인정보는 리뷰에 없어요)."""
    idcol = "BIGSERIAL PRIMARY KEY" if db.postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
    db.conn.execute(f"""CREATE TABLE IF NOT EXISTS reviews (
        id          {idcol},
        booking_id  BIGINT  NOT NULL UNIQUE,
        menu        TEXT    NOT NULL,
        menu_name   TEXT    NOT NULL,
        visit_month TEXT    NOT NULL,
        name        TEXT    NOT NULL,
        rating      INTEGER NOT NULL,
        text        TEXT    NOT NULL,
        hidden      INTEGER NOT NULL DEFAULT 0,
        created_at  TEXT    NOT NULL
    )""")
    db.conn.execute("CREATE INDEX IF NOT EXISTS idx_reviews_visible ON reviews(hidden, id)")
    # 리뷰 사진 (리뷰 1개에 3장까지). 사진은 깨끗한 JPEG로 다시 만들어 저장해요 (위치 정보 없음)
    blob = "BYTEA" if db.postgres else "BLOB"
    db.conn.execute(f"""CREATE TABLE IF NOT EXISTS review_photos (
        id          {idcol},
        review_id   BIGINT  NOT NULL,
        pos         INTEGER NOT NULL,
        data        {blob}  NOT NULL,
        created_at  TEXT    NOT NULL
    )""")
    db.conn.execute("CREATE INDEX IF NOT EXISTS idx_review_photos_review ON review_photos(review_id, pos)")
    # 손님이 직접 바꾸거나 취소한 기록 (관리자 화면 알림용)
    db.conn.execute(f"""CREATE TABLE IF NOT EXISTS booking_changes (
        id          {idcol},
        booking_id  BIGINT  NOT NULL,
        kind        TEXT    NOT NULL,
        detail      TEXT    NOT NULL DEFAULT '',
        at          TEXT    NOT NULL
    )""")
    # 디자인 사진 (사장님이 관리자 화면에서 올려요 → 동탄호수점 첫 화면 슬라이드). menu: 이 디자인의 시술 (없으면 '')
    db.conn.execute(f"""CREATE TABLE IF NOT EXISTS design_photos (
        id          {idcol},
        menu        TEXT    NOT NULL DEFAULT '',
        data        {blob}  NOT NULL,
        created_at  TEXT    NOT NULL
    )""")


def add_extra_tables(db):
    """관리자 메뉴 설정, 빈자리 알림 신청."""
    idcol = "BIGSERIAL PRIMARY KEY" if db.postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
    # 관리자 화면에서 고친 메뉴 (id = 메뉴 id, data = 고친 값 JSON). config.py의 메뉴 위에 덮어써요
    db.conn.execute("""CREATE TABLE IF NOT EXISTS menu_settings (
        id          TEXT    PRIMARY KEY,
        data        TEXT    NOT NULL
    )""")
    # 빈자리 알림: 원하는 날(·시간)이 꽉 찼을 때 신청 → 자리가 나면 문자
    # start: 원하는 시작 시간(분). NULL이면 그날 아무 시간이나
    # status: waiting(기다리는 중) / notified(문자 보냄) / canceled
    db.conn.execute(f"""CREATE TABLE IF NOT EXISTS waitlist (
        id          {idcol},
        date        TEXT    NOT NULL,
        menu        TEXT    NOT NULL,
        start       INTEGER,
        name        TEXT    NOT NULL,
        phone       TEXT    NOT NULL,
        status      TEXT    NOT NULL,
        created_at  TEXT    NOT NULL,
        notified_at TEXT
    )""")
    db.conn.execute("CREATE INDEX IF NOT EXISTS idx_waitlist_date ON waitlist(date, status)")
    # 쉬는 날·휴가: 관리자가 등록. designer가 ''면 가게 전체, 선생님 id면 그 선생님만. 날짜는 start_date~end_date (둘 다 포함)
    db.conn.execute(f"""CREATE TABLE IF NOT EXISTS days_off (
        id          {idcol},
        designer    TEXT    NOT NULL DEFAULT '',
        start_date  TEXT    NOT NULL,
        end_date    TEXT    NOT NULL,
        reason      TEXT    NOT NULL DEFAULT '',
        created_at  TEXT    NOT NULL
    )""")
    db.conn.execute("CREATE INDEX IF NOT EXISTS idx_days_off_end ON days_off(end_date)")
