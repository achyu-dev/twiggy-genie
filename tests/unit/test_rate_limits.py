import pytest

from app.errors import AppError
from app.rate_limits import RateLimit


def test_tries_run_out_for_one_key_and_come_back_in_the_next_period() -> None:
    now = 600.0
    limit = RateLimit(tries=2, seconds=60, clock=lambda: now)
    limit.count("asha")
    limit.count("asha")

    now = 645.5
    with pytest.raises(AppError) as refusal:
        limit.count("asha")
    assert (refusal.value.code, refusal.value.status, refusal.value.retry_after) == ("TOO_MANY_REQUESTS", 429, 15)
    limit.count("ravi")

    now = 660
    limit.count("asha")
