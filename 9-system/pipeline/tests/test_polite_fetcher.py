"""Polite fetching: requests to one host are sequential and spaced, with the wait
and the clock injected so the tests never sleep."""

from __future__ import annotations

from jobpipe.adapters import Response
from jobpipe.fulltext import PoliteFetcher


class FakeTime:
    def __init__(self) -> None:
        self.now = 100.0
        self.slept: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def _fetcher(time: FakeTime, statuses: dict[str, int] | None = None):
    log: list[tuple[float, str]] = []

    def get(url: str) -> Response:
        log.append((time.now, url))
        time.now += 0.5  # each request takes half a second
        return Response((statuses or {}).get(url, 200), "<html></html>")

    fetcher = PoliteFetcher(get, delay=3.0, jitter=2.0, sleep=time.sleep, clock=time.clock,
                            jitter_draw=lambda: 0.5)
    return fetcher, log


def test_requests_to_one_host_are_spaced_by_the_delay_and_jitter():
    time = FakeTime()
    fetcher, log = _fetcher(time)

    for page in ("a", "b", "c"):
        fetcher.fetch(f"https://jobs.example/{page}")

    starts = [start for start, _ in log]
    # Each request starts 3 s + 0.5 * 2 s jitter after the previous one ended.
    assert [round(later - earlier, 6) for earlier, later in zip(starts, starts[1:])] == [4.5, 4.5]
    assert time.slept == [4.0, 4.0]


def test_another_host_is_not_kept_waiting_by_the_first():
    time = FakeTime()
    fetcher, log = _fetcher(time)

    fetcher.fetch("https://jobs.example/a")
    fetcher.fetch("https://careers.example/b")

    assert time.slept == []
    assert [url for _, url in log] == ["https://jobs.example/a", "https://careers.example/b"]


def test_no_wait_when_the_gap_has_already_passed():
    time = FakeTime()
    fetcher, _ = _fetcher(time)

    fetcher.fetch("https://jobs.example/a")
    time.now += 10
    fetcher.fetch("https://jobs.example/b")

    assert time.slept == []


def test_the_first_429_or_403_stops_every_later_request_to_that_host():
    time = FakeTime()
    fetcher, log = _fetcher(time, {"https://jobs.example/a": 429,
                                   "https://other.example/a": 403})

    first = fetcher.fetch("https://jobs.example/a")
    later = fetcher.fetch("https://jobs.example/b")
    fetcher.fetch("https://other.example/a")
    fetcher.fetch("https://other.example/b")
    elsewhere = fetcher.fetch("https://careers.example/c")

    assert first.blocked and first.response is not None and first.response.status == 429
    assert later.blocked and later.response is None
    assert [url for _, url in log] == [
        "https://jobs.example/a", "https://other.example/a", "https://careers.example/c"]
    assert fetcher.blocked == {"jobs.example": 429, "other.example": 403}
    assert not elsewhere.blocked
