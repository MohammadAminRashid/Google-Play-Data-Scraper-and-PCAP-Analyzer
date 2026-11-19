from datetime import UTC, datetime

from configs import FALLBACK_VERSION_LABEL
from models import AppMetrics, Review

from tests.builders import REVIEWED_AT, STORE_UPDATED_EPOCH_SECONDS, StubPlayStore, raw_review, stub_scraper

SCRAPED_AT = "2026-11-14T10:00:00+00:00"


def test_translates_a_full_app_payload_into_the_metrics_model():
    app_payload = {
        "minInstalls": 1000000,
        "realInstalls": 950000,
        "score": 4.567,
        "ratings": 50000,
        "reviews": 3000,
        "version": "3.2.1",
        "adSupported": True,
        "updated": STORE_UPDATED_EPOCH_SECONDS,
    }

    metrics = AppMetrics.from_scraped_payload(app_payload, SCRAPED_AT)

    assert metrics.min_installs == 1000000
    assert metrics.real_installs == 950000
    assert metrics.score == 4.57
    assert metrics.ratings == 50000
    assert metrics.reviews_count == 3000
    assert metrics.version == "3.2.1"
    assert metrics.ad_supported is True
    assert metrics.store_updated_at == datetime.fromtimestamp(STORE_UPDATED_EPOCH_SECONDS, tz=UTC).isoformat()
    assert metrics.scraped_at == SCRAPED_AT


def test_minimal_app_payload_falls_back_to_the_default_version_and_score():
    metrics = AppMetrics.from_scraped_payload({}, SCRAPED_AT)

    assert metrics.min_installs is None
    assert metrics.score == 0.0
    assert metrics.version == FALLBACK_VERSION_LABEL
    assert metrics.ad_supported is False
    assert metrics.store_updated_at is None


def test_translates_a_full_review_payload_into_the_review_model():
    review = Review.from_scraped_payload(raw_review("r1"), SCRAPED_AT)

    assert review.review_id == "r1"
    assert review.user_name == "Reviewer"
    assert review.score == 5
    assert review.thumbs_up_count == 1
    assert review.content == "content r1"
    assert review.review_at == REVIEWED_AT.isoformat()
    assert review.scraped_at == SCRAPED_AT


def test_review_without_an_id_is_dropped():
    assert Review.from_scraped_payload({"userName": "Reviewer"}, SCRAPED_AT) is None


def test_scraper_fetches_and_parses_app_metrics():
    payload = {
        "minInstalls": 500000,
        "realInstalls": 620000,
        "score": 4.321,
        "ratings": 12000,
        "reviews": 1500,
        "version": "2.0.0",
        "adSupported": False,
        "updated": STORE_UPDATED_EPOCH_SECONDS,
    }
    store_double = StubPlayStore(app_payload=payload)
    scraper = stub_scraper(store_double)

    metrics = scraper.get_app_metrics("com.netflix.mediaclient")

    assert metrics is not None
    assert metrics.min_installs == 500000
    assert metrics.real_installs == 620000
    assert metrics.score == 4.32
    assert metrics.version == "2.0.0"
    assert store_double.detail_calls == [{"lang": "en", "country": "us"}]


def test_scraper_uses_iran_locale_for_iranian_app():
    store_double = StubPlayStore(app_payload={"minInstalls": 1000, "score": 4.5})
    scraper = stub_scraper(store_double)

    metrics = scraper.get_app_metrics("com.shatelland.namava.mobile")

    assert metrics is not None
    assert store_double.detail_calls == [{"lang": "fa", "country": "ir"}]


def test_scraper_returns_none_when_app_is_not_found():
    store_double = StubPlayStore(not_found=True)
    scraper = stub_scraper(store_double)

    metrics = scraper.get_app_metrics("com.unknown.app")

    assert metrics is None
    assert store_double.detail_calls == [{"lang": "en", "country": "us"}]