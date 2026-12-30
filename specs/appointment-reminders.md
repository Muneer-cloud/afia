# Spec: Task B1 – Appointment Reminders

## Goal
Make Afia's appointment reminders reliable by handling Bangladeshi phone numbers correctly, skipping cancelled appointments, and reporting SMS failures accurately.

## Context
- Reminder logic is in `clinics/reminders.py`. Local numbers currently default to Iraq (+964), cancelled appointments are not excluded, and failed SMS requests are incorrectly counted as sent.
- Use the existing appointment fields in `clinics/booking.py` and clinic IDs and timezones in `clinics/slots.py`.
- Follow the existing BookingStore and FakeSms test patterns in `tests/test_reminders.py`.

## Behaviour
- Pass clinic records to `send_reminders` as a required `clinics` argument and match each appointment to its clinic. Use +964 for Asia/Baghdad and +880 for Asia/Dhaka. Remove formatting spaces and dashes, strip local leading zeroes before adding the country code, and normalize valid international + or 00 prefixes to + while keeping their country codes. If a local number has no supported clinic timezone, skip it and log the reason without appointment identifiers.
- Send reminders only for booked appointments starting between now and 24 hours ahead, inclusive, that have not already received a reminder.
- Mark and count reminders only after a successful SMS request (`SmsClient.send` returns without raising an exception, not confirmed delivery). Log a generic SMS failure warning without appointment identifiers, leave failed reminders unsent for retry, and continue processing other appointments.

## Limits
- Work on Task B1 only. Do not change booking, slot generation, donor reporting, or the database schema.
- Do not add dependencies or send real SMS messages during tests. Phone-number length validation and provider failures that do not raise an exception are outside B1.
- Preserve existing Iraqi and international number behaviour. Do not log patient names, phone numbers, appointment identifiers, or raw provider exceptions.

## Acceptance criteria
- Local Bangladeshi and Iraqi numbers receive the correct country codes; existing international numbers using + or 00 are preserved in international format.
- Booked appointments inside the specified window receive one reminder. Cancelled, past, out-of-window and already-reminded appointments are skipped.
- Local numbers with unknown or unsupported clinic timezones are skipped and the reason is logged without appointment identifiers, rather than assigned a guessed country code.
- On SMS failure, the count does not increase and reminder_sent remains false. Other eligible appointments are still processed; warnings disclose no patient or appointment identifiers.
- A successful retry is counted once, and later runs do not send duplicates.
- The returned count matches successful SMS requests, not attempted sends or confirmed patient deliveries.
- All existing tests pass without sending real SMS messages.

## Checks
- Add tests for Bangladeshi numbers, cancelled appointments, SMS failure and retry, unknown clinic timezone, and reminder window boundaries using FakeSms.
- Run `python -m pytest tests/test_reminders.py -v`.
- Run `python -m pytest -v`.
- Run `ruff check .` and `bandit -r clinics -q`.
