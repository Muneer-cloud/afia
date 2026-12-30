import logging
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from clinics.booking import BookingStore, book, cancel
from clinics.reminders import normalise_phone, send_reminders
from clinics.slots import Clinic

BAGHDAD = ZoneInfo("Asia/Baghdad")
DHAKA = ZoneInfo("Asia/Dhaka")

DUHOK = Clinic("DUH-1", "Duhok", "Asia/Baghdad", time(8, 0), time(16, 0))
DUHOK_2 = Clinic("DUH-2", "Duhok 2", "Asia/Baghdad", time(8, 0), time(16, 0))
DHAKA_CLINIC = Clinic("DHK-1", "Dhaka", "Asia/Dhaka", time(8, 0), time(16, 0))
NEW_YORK = Clinic("NYC-1", "New York", "America/New_York", time(8, 0), time(16, 0))
CLINICS = [DUHOK, DUHOK_2, DHAKA_CLINIC, NEW_YORK]


class FakeSms:
    """Records messages instead of sending them."""

    def __init__(self, fail=False):
        self.sent = []
        self.fail = fail

    def send(self, to, text):
        if self.fail:
            raise ConnectionError("SMS provider is down")
        self.sent.append((to, text))


def test_normalise_iraqi_number():
    assert normalise_phone("0750 123 4567") == "+9647501234567"


def test_keeps_international_number():
    assert normalise_phone("+964 770 765 4321") == "+9647707654321"


def test_sends_reminder_for_tomorrow():
    store = BookingStore()
    tomorrow = datetime(2026, 11, 17, 9, 0, tzinfo=BAGHDAD)
    book(store, "DUH-1", tomorrow, "Layla Hassan", "0750 123 4567")
    now = datetime(2026, 11, 16, 10, 0, tzinfo=BAGHDAD)

    sms = FakeSms()
    assert send_reminders(store.appointments.values(), sms, now, CLINICS) == 1
    assert sms.sent[0][0] == "+9647501234567"


# ---------------------------------------------------------------
# YOUR TESTS: add your three unusual inputs below.
# Example ideas: a phone number from Bangladesh, an SMS provider
# that is down, or an appointment that was cancelled.
# Run with:  python -m pytest tests/test_reminders.py -v
# ---------------------------------------------------------------

NOW = datetime(2026, 11, 16, 10, 0, tzinfo=BAGHDAD)
TOMORROW = datetime(2026, 11, 17, 9, 0, tzinfo=BAGHDAD)


def test_failed_sms_is_not_counted_or_marked():
    store = BookingStore()
    appointment = book(store, "DUH-1", TOMORROW, "Layla Hassan", "0750 123 4567")

    sms = FakeSms(fail=True)
    assert send_reminders(store.appointments.values(), sms, NOW, CLINICS) == 0
    assert appointment.reminder_sent is False


def test_one_failure_does_not_stop_other_reminders():
    class FailsForOneNumber(FakeSms):
        def send(self, to, text):
            if to == "+9647501234567":
                raise ConnectionError("SMS provider rejected the request")
            super().send(to, text)

    store = BookingStore()
    failed = book(store, "DUH-1", TOMORROW, "Layla Hassan", "0750 123 4567")
    succeeded = book(store, "DUH-2", TOMORROW, "Sara Ali", "0770 765 4321")

    sms = FailsForOneNumber()
    assert send_reminders(store.appointments.values(), sms, NOW, CLINICS) == 1
    assert [to for to, _ in sms.sent] == ["+9647707654321"]
    assert failed.reminder_sent is False
    assert succeeded.reminder_sent is True


def test_retry_after_failure_is_counted_once():
    store = BookingStore()
    book(store, "DUH-1", TOMORROW, "Layla Hassan", "0750 123 4567")
    sms = FakeSms(fail=True)

    assert send_reminders(store.appointments.values(), sms, NOW, CLINICS) == 0
    sms.fail = False
    assert send_reminders(store.appointments.values(), sms, NOW, CLINICS) == 1
    assert send_reminders(store.appointments.values(), sms, NOW, CLINICS) == 0
    assert len(sms.sent) == 1


def test_failure_log_has_reason_but_no_patient_details(caplog):
    class LeakyErrorSms(FakeSms):
        def send(self, to, text):
            raise ConnectionError(f"could not send to {to} for Layla Hassan")

    store = BookingStore()
    appointment = book(store, "DUH-1", TOMORROW, "Layla Hassan", "0750 123 4567")

    send_reminders(store.appointments.values(), LeakyErrorSms(), NOW, CLINICS)

    assert "SMS failed" in caplog.text
    assert appointment.appointment_id not in caplog.text
    assert "Layla" not in caplog.text
    assert "7501234567" not in caplog.text


# ---------------------------------------------------------------
# Step 2: cancelled / already-reminded appointments and window edges
# ---------------------------------------------------------------


def test_cancelled_appointment_gets_no_reminder():
    store = BookingStore()
    appointment = book(store, "DUH-1", TOMORROW, "Layla Hassan", "0750 123 4567")
    cancel(store, appointment.appointment_id)

    sms = FakeSms()
    assert send_reminders(store.appointments.values(), sms, NOW, CLINICS) == 0
    assert sms.sent == []
    assert appointment.reminder_sent is False


def test_already_reminded_appointment_is_skipped():
    store = BookingStore()
    appointment = book(store, "DUH-1", TOMORROW, "Layla Hassan", "0750 123 4567")
    appointment.reminder_sent = True

    sms = FakeSms()
    assert send_reminders(store.appointments.values(), sms, NOW, CLINICS) == 0
    assert sms.sent == []


def _remind_for_start(starts_at):
    store = BookingStore()
    appointment = book(store, "DUH-1", starts_at, "Layla Hassan", "0750 123 4567")
    sms = FakeSms()
    count = send_reminders(store.appointments.values(), sms, NOW, CLINICS)
    return count, appointment, sms


def test_appointment_exactly_now_is_included():
    count, appointment, sms = _remind_for_start(NOW)
    assert count == 1
    assert appointment.reminder_sent is True
    assert len(sms.sent) == 1


def test_appointment_exactly_24_hours_ahead_is_included():
    count, appointment, sms = _remind_for_start(NOW + timedelta(hours=24))
    assert count == 1
    assert appointment.reminder_sent is True
    assert len(sms.sent) == 1


def test_appointment_just_before_now_is_skipped():
    count, appointment, sms = _remind_for_start(NOW - timedelta(seconds=1))
    assert count == 0
    assert appointment.reminder_sent is False
    assert sms.sent == []


def test_appointment_just_after_24_hours_is_skipped():
    count, appointment, sms = _remind_for_start(NOW + timedelta(hours=24, seconds=1))
    assert count == 0
    assert appointment.reminder_sent is False
    assert sms.sent == []


# ---------------------------------------------------------------
# Step 3: clinic-based phone normalisation
# ---------------------------------------------------------------

DHAKA_TOMORROW = datetime(2026, 11, 17, 12, 0, tzinfo=DHAKA)


def test_normalise_bangladeshi_local_number():
    assert normalise_phone("01712 345 678", "+880") == "+8801712345678"


def test_normalise_defaults_to_iraq_without_country_code():
    assert normalise_phone("0750 123 4567") == "+9647501234567"


def test_normalise_keeps_international_numbers_for_any_country_code():
    assert normalise_phone("+964 770 765 4321", "+880") == "+9647707654321"
    assert normalise_phone("00964 770 765 4321", "+880") == "+9647707654321"
    assert normalise_phone("+880 1712 345 678", "+964") == "+8801712345678"
    assert normalise_phone("00880 1712 345 678", "+964") == "+8801712345678"


def test_dhaka_clinic_local_number_gets_880():
    store = BookingStore()
    appointment = book(store, "DHK-1", DHAKA_TOMORROW, "Rina Akter", "01712 345 678")

    sms = FakeSms()
    assert send_reminders(store.appointments.values(), sms, NOW, CLINICS) == 1
    assert sms.sent[0][0] == "+8801712345678"
    assert appointment.reminder_sent is True


def test_baghdad_clinic_local_number_gets_964():
    store = BookingStore()
    book(store, "DUH-1", TOMORROW, "Layla Hassan", "0750 123 4567")

    sms = FakeSms()
    assert send_reminders(store.appointments.values(), sms, NOW, CLINICS) == 1
    assert sms.sent[0][0] == "+9647501234567"


def test_international_numbers_are_preserved_whatever_the_clinic():
    store = BookingStore()
    book(store, "DHK-1", DHAKA_TOMORROW, "Rina Akter", "+964 750 123 4567")
    book(store, "DUH-1", TOMORROW, "Layla Hassan", "00880 1712 345 678")
    book(store, "NYC-1", TOMORROW + timedelta(minutes=20), "Sam", "+880 1812 345 678")
    book(store, "XXX-9", TOMORROW + timedelta(minutes=40), "Tom", "00964 770 765 4321")

    sms = FakeSms()
    assert send_reminders(store.appointments.values(), sms, NOW, CLINICS) == 4
    assert sorted(to for to, _ in sms.sent) == sorted(
        ["+9647501234567", "+8801712345678", "+8801812345678", "+9647707654321"]
    )


def test_local_number_for_unknown_clinic_is_skipped_and_logged(caplog):
    store = BookingStore()
    appointment = book(store, "XXX-9", TOMORROW, "Layla Hassan", "0750 123 4567")

    sms = FakeSms()
    with caplog.at_level(logging.WARNING):
        assert send_reminders(store.appointments.values(), sms, NOW, CLINICS) == 0

    assert sms.sent == []
    assert appointment.reminder_sent is False
    assert "unknown clinic or unsupported clinic timezone" in caplog.text
    assert appointment.appointment_id not in caplog.text
    assert "Layla" not in caplog.text
    assert "7501234567" not in caplog.text


def test_local_number_for_unsupported_timezone_is_skipped_and_logged(caplog):
    store = BookingStore()
    appointment = book(store, "NYC-1", TOMORROW, "Sam Carter", "0750 123 4567")

    sms = FakeSms()
    with caplog.at_level(logging.WARNING):
        assert send_reminders(store.appointments.values(), sms, NOW, CLINICS) == 0

    assert sms.sent == []
    assert appointment.reminder_sent is False
    assert "unknown clinic or unsupported clinic timezone" in caplog.text
    assert appointment.appointment_id not in caplog.text
    assert "Sam" not in caplog.text
    assert "7501234567" not in caplog.text


def test_mixed_successful_and_skipped_reminders(caplog):
    store = BookingStore()
    iraqi = book(store, "DUH-1", TOMORROW, "Layla Hassan", "0750 123 4567")
    bangladeshi = book(store, "DHK-1", DHAKA_TOMORROW, "Rina Akter", "01712 345 678")
    international = book(
        store, "XXX-9", TOMORROW + timedelta(minutes=20), "Tom Lee", "+964 770 765 4321"
    )
    unknown = book(
        store, "XXX-9", TOMORROW + timedelta(minutes=40), "Omar Aziz", "0751 111 2222"
    )
    unsupported = book(store, "NYC-1", TOMORROW, "Sam Carter", "0752 333 4444")

    sms = FakeSms()
    with caplog.at_level(logging.WARNING):
        assert send_reminders(store.appointments.values(), sms, NOW, CLINICS) == 3

    assert sorted(to for to, _ in sms.sent) == sorted(
        ["+9647501234567", "+8801712345678", "+9647707654321"]
    )
    assert [a.reminder_sent for a in (iraqi, bangladeshi, international)] == [True] * 3
    assert unknown.reminder_sent is False
    assert unsupported.reminder_sent is False
    assert caplog.text.count("unknown clinic or unsupported clinic timezone") == 2
    assert unknown.appointment_id not in caplog.text
    assert unsupported.appointment_id not in caplog.text
    for private in ("Layla", "Rina", "Tom", "Omar", "Sam", "1112222", "3334444"):
        assert private not in caplog.text
