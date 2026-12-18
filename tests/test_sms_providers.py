"""문자 업체 끼워넣기 구조 검사."""

import os
import sys
from datetime import datetime

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import sms_providers
from sms_providers import SendResult, SmsProvider, get_provider
from sms_providers.practice import PracticeProvider


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    sms_providers._cache.clear()
    monkeypatch.delenv("SMS_PROVIDER", raising=False)
    yield
    sms_providers._cache.clear()


class FakeConn:
    def __init__(self):
        self.rows = []

    def execute(self, sql, params):
        self.rows.append(params)


NOW = datetime(2026, 12, 18, 12, 0, 0)


def test_default_is_practice():
    assert isinstance(get_provider(), PracticeProvider)


@pytest.mark.parametrize("value", ["practice", "PRACTICE", " practice ", "", "unknown-vendor", "solapi"])
def test_unknown_or_unregistered_falls_back_to_practice(monkeypatch, value):
    monkeypatch.setenv("SMS_PROVIDER", value)
    assert isinstance(get_provider(), PracticeProvider)


def test_provider_with_missing_keys_falls_back_to_practice(monkeypatch):
    class NeedsKeys(SmsProvider):
        def __init__(self):
            raise RuntimeError("키 없음")

    monkeypatch.setitem(sms_providers.REGISTRY, "vendor", NeedsKeys)
    monkeypatch.setenv("SMS_PROVIDER", "vendor")
    assert isinstance(get_provider(), PracticeProvider)


def test_practice_returns_practice_for_text_and_alimtalk():
    p = PracticeProvider()
    assert p.send_text("010-1234-5678", "hi").status == "practice"
    assert p.send_alimtalk("010-1234-5678", "T1", {"이름": "a"}, "hi", send_at=NOW).status == "practice"


def test_send_sms_records_status_and_masks_log(capsys):
    import sms
    conn = FakeConn()
    status = sms.send_sms(conn, 1, "confirm", "010-1234-5678", "본문", NOW)
    assert status == "practice"
    assert conn.rows[0][4] == "practice"
    out = capsys.readouterr().out
    assert "010-****-5678" in out and "1234" not in out and "본문" not in out


def test_registered_vendor_is_used_and_gets_send_at(monkeypatch):
    import sms
    calls = []

    class Fake(SmsProvider):
        def send_text(self, phone, text, send_at=None):
            calls.append((phone, text, send_at))
            return SendResult("scheduled", provider_message_id="M1")

    monkeypatch.setitem(sms_providers.REGISTRY, "fake", Fake)
    monkeypatch.setenv("SMS_PROVIDER", "fake")
    conn = FakeConn()
    assert sms.send_sms(conn, 2, "remind", "010-1111-2222", "t", NOW, send_at=NOW) == "scheduled"
    assert calls == [("010-1111-2222", "t", NOW)]
    assert conn.rows[0][4] == "scheduled"


def test_vendor_error_does_not_break_booking_and_logs_failed(monkeypatch, capsys):
    import sms

    class Boom(SmsProvider):
        def send_text(self, phone, text, send_at=None):
            raise ValueError("010-1234-5678 보내기 실패")

    monkeypatch.setitem(sms_providers.REGISTRY, "boom", Boom)
    monkeypatch.setenv("SMS_PROVIDER", "boom")
    conn = FakeConn()
    assert sms.send_sms(conn, 3, "confirm", "010-1234-5678", "t", NOW) == "failed"
    assert conn.rows[0][4] == "failed"
    assert "1234" not in capsys.readouterr().out


def test_solapi_example_makes_no_calls_and_needs_env(monkeypatch):
    from sms_providers.solapi_example import SolapiProvider
    for k in ("SOLAPI_API_KEY", "SOLAPI_API_SECRET", "SMS_SENDER_NUMBER"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(RuntimeError):
        SolapiProvider()
    for k in ("SOLAPI_API_KEY", "SOLAPI_API_SECRET", "SMS_SENDER_NUMBER"):
        monkeypatch.setenv(k, "x")
    with pytest.raises(NotImplementedError):
        SolapiProvider().send_text("010-0000-0000", "t")
