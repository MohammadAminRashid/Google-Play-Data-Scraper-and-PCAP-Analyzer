from configs import REVIEWS_BATCH_SIZE
from google_play_scraper import Sort
from google_play_scraper.exceptions import NotFoundError
from scraper import PlayStoreScraper

from tests.builders import FakeToken, raw_review


def test_paginates_and_respects_count_limit(monkeypatch):
    monkeypatch.setattr("scraper.time.sleep", lambda _: None)
    pages = [
        ([raw_review("r1"), raw_review("r2"), raw_review("r3")], "tok-1"),
        ([raw_review("r4"), raw_review("r5"), raw_review("r6")], "tok-2"),
    ]
    calls = []

    def fake_fetch(package_name, **kwargs):
        calls.append(kwargs)
        if pages:
            return pages.pop(0)
        return [], None

    scraper = PlayStoreScraper(fetch_reviews_page=fake_fetch)
    rows = scraper.get_latest_reviews("com.sample.app", count=5)

    assert len(rows) == 5
    assert [row["review_id"] for row in rows] == ["r1", "r2", "r3", "r4", "r5"]
    assert calls[0]["sort"] == Sort.NEWEST
    assert set(rows[0].keys()) == {
        "review_id",
        "user_name",
        "score",
        "thumbs_up_count",
        "content",
        "review_at",
        "scraped_at",
    }


def test_caps_single_request_at_configured_batch_size(monkeypatch):
    monkeypatch.setattr("scraper.time.sleep", lambda _: None)
    sizes = []

    def fake_fetch(package_name, **kwargs):
        sizes.append(kwargs["count"])
        return [raw_review(f"r-{len(sizes)}")], None

    scraper = PlayStoreScraper(fetch_reviews_page=fake_fetch)
    scraper.get_latest_reviews("com.sample.app", count=1000)

    assert all(size == REVIEWS_BATCH_SIZE for size in sizes)


def test_deduplicates_reviews_and_drops_missing_ids(monkeypatch):
    monkeypatch.setattr("scraper.time.sleep", lambda _: None)

    def fake_fetch(package_name, **kwargs):
        return [
            raw_review("r1"),
            raw_review("r1"),
            {"userName": "NoId", "score": 4, "content": "skip"},
            raw_review("r2"),
        ], None

    scraper = PlayStoreScraper(fetch_reviews_page=fake_fetch)
    rows = scraper.get_latest_reviews("com.sample.app", count=10)

    assert [row["review_id"] for row in rows] == ["r1", "r2"]


def test_falls_back_across_locales_until_target_is_met(monkeypatch):
    monkeypatch.setattr("scraper.time.sleep", lambda _: None)
    visited = []

    def fake_fetch(package_name, **kwargs):
        loc = (kwargs["lang"], kwargs["country"])
        visited.append(loc)
        if loc == ("fa", "ir"):
            return [raw_review("fa-1"), raw_review("fa-2")], None
        if loc == ("en", "us"):
            return [raw_review("en-1"), raw_review("en-2")], None
        return [], None

    scraper = PlayStoreScraper(fetch_reviews_page=fake_fetch)
    rows = scraper.get_latest_reviews("com.sample.app", count=3)

    assert [row["review_id"] for row in rows] == ["fa-1", "fa-2", "en-1"]
    assert visited == [("fa", "ir"), ("en", "us")]


def test_returns_empty_for_zero_count_or_missing_app(monkeypatch):
    monkeypatch.setattr("scraper.time.sleep", lambda _: None)

    def missing_fetch(package_name, **kwargs):
        raise NotFoundError("not found")

    scraper = PlayStoreScraper(fetch_reviews_page=missing_fetch)

    assert scraper.get_latest_reviews("com.sample.app", count=0) == []
    assert scraper.get_latest_reviews("com.missing.app", count=10) == []


def test_retries_on_rate_limit_and_increases_adaptive_delay(monkeypatch):
    monkeypatch.setattr("scraper.time.sleep", lambda _: None)
    state = {"tries": 0}

    def flaky_fetch(package_name, **kwargs):
        state["tries"] += 1
        if state["tries"] == 1:
            raise RuntimeError("HTTP 429 Too Many Requests")
        return [raw_review("r1")], None

    scraper = PlayStoreScraper(fetch_reviews_page=flaky_fetch)
    start_delay = scraper.adaptive_delay

    rows = scraper.get_latest_reviews("com.sample.app", count=1)

    assert len(rows) == 1
    assert state["tries"] == 2
    assert scraper.adaptive_delay > start_delay


def test_stops_when_token_inner_value_is_empty(monkeypatch):
    monkeypatch.setattr("scraper.time.sleep", lambda _: None)
    state = {"calls": 0}

    def fake_fetch(package_name, **kwargs):
        state["calls"] += 1
        if kwargs["lang"] == "fa":
            return [raw_review("r1")], FakeToken(None)
        return [], FakeToken("")

    scraper = PlayStoreScraper(fetch_reviews_page=fake_fetch)
    rows = scraper.get_latest_reviews("com.sample.app", count=10)

    assert [row["review_id"] for row in rows] == ["r1"]
    assert state["calls"] == 5


def test_stops_when_same_token_repeats(monkeypatch):
    monkeypatch.setattr("scraper.time.sleep", lambda _: None)
    state = {"calls": 0}

    def looping_fetch(package_name, **kwargs):
        state["calls"] += 1
        return [raw_review(f"r-{state['calls']}")], FakeToken("stuck-token")

    scraper = PlayStoreScraper(fetch_reviews_page=looping_fetch)
    rows = scraper.get_latest_reviews("com.sample.app", count=50)

    assert state["calls"] == 10
    assert len(rows) == 10