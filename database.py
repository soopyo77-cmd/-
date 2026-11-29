"""예약 장부(데이터베이스). 파이썬에 기본으로 들어 있는 SQLite를 써요."""

import os
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS bookings (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    date        TEXT    NOT NULL,   -- 예약 날짜 '2026-12-01'
    start       INTEGER NOT NULL,   -- 시작 시각(분) 840 = 오후 2시
    end         INTEGER NOT NULL,   -- 끝나는 시각(분)
    designer    TEXT    NOT NULL,
    menu        TEXT    NOT NULL,
    name        TEXT    NOT NULL,
    phone       TEXT    NOT NULL,
    memo        TEXT    NOT NULL DEFAULT '',
    source      TEXT    NOT NULL,   -- 'online'(손님이 직접) / 'phone'(전화 예약)
    status      TEXT    NOT NULL,   -- 'booked'(예약됨) / 'canceled'(취소)
    created_at  TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bookings_date ON bookings(date);

CREATE TABLE IF NOT EXISTS messages (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_id  INTEGER NOT NULL,
    kind        TEXT    NOT NULL,   -- 'confirm' / 'cancel' / 'remind'
    phone       TEXT    NOT NULL,
    text        TEXT    NOT NULL,
    status      TEXT    NOT NULL,   -- 'practice'(연습: 실제로 안 보냄) / 'sent' / 'failed'
    sent_at     TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_booking ON messages(booking_id);
"""


def db_path():
    return os.environ.get("DB_PATH", os.path.join(os.path.dirname(__file__), "salon.db"))


def connect():
    # isolation_level=None: 우리가 직접 BEGIN/COMMIT으로 묶어서 관리해요
    conn = sqlite3.connect(db_path(), isolation_level=None, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = connect()
    conn.executescript(SCHEMA)
    conn.close()
