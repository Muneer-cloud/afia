from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from clinics.booking import BookingStore, book, cancel
from clinics.reminders import normalise_phone, send_reminders

BAGHDAD = ZoneInfo("Asia/Baghdad")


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
    assert send_reminders(store.appointments.values(), sms, now) == 1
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
    assert send_reminders(store.appointments.values(), sms, NOW) == 0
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
    assert send_reminders(store.appointments.values(), sms, NOW) == 1
    assert [to for to, _ in sms.sent] == ["+9647707654321"]
    assert failed.reminder_sent is False
    assert succeeded.reminder_sent is True


def test_retry_after_failure_is_counted_once():
    store = BookingStore()
    book(store, "DUH-1", TOMORROW, "Layla Hassan", "0750 123 4567")
    sms = FakeSms(fail=True)

    assert send_reminders(store.appointments.values(), sms, NOW) == 0
    sms.fail = False
    assert send_reminders(store.appointments.values(), sms, NOW) == 1
    assert send_reminders(store.appointments.values(), sms, NOW) == 0
    assert len(sms.sent) == 1


def test_failure_log_has_id_but_no_patient_details(caplog):
    class LeakyErrorSms(FakeSms):
        def send(self, to, text):
            raise ConnectionError(f"could not send to {to} for Layla Hassan")

    store = BookingStore()
    appointment = book(store, "DUH-1", TOMORROW, "Layla Hassan", "0750 123 4567")

    send_reminders(store.appointments.values(), LeakyErrorSms(), NOW)

    assert appointment.appointment_id in caplog.text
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
    assert send_reminders(store.appointments.values(), sms, NOW) == 0
    assert sms.sent == []
    assert appointment.reminder_sent is False


def test_already_reminded_appointment_is_skipped():
    store = BookingStore()
    appointment = book(store, "DUH-1", TOMORROW, "Layla Hassan", "0750 123 4567")
    appointment.reminder_sent = True

    sms = FakeSms()
    assert send_reminders(store.appointments.values(), sms, NOW) == 0
    assert sms.sent == []


def _remind_for_start(starts_at):
    store = BookingStore()
    appointment = book(store, "DUH-1", starts_at, "Layla Hassan", "0750 123 4567")
    sms = FakeSms()
    count = send_reminders(store.appointments.values(), sms, NOW)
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
