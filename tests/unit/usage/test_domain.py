from datetime import UTC, datetime

from fastlang.modules.usage.domain import local_day, seconds_until_reset


def test_the_day_changes_at_midnight_in_vietnam():
    assert local_day(datetime(2026, 12, 20, 16, 59, 59, tzinfo=UTC)) == "20261220"
    assert local_day(datetime(2026, 12, 20, 17, 0, 0, tzinfo=UTC)) == "20261221"


def test_seconds_until_reset():
    assert seconds_until_reset(datetime(2026, 12, 20, 16, 59, 0, tzinfo=UTC)) == 61
