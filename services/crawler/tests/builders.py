from datetime import UTC, datetime
from typing import Any

from google_play_scraper.exceptions import NotFoundError
from scraper import PlayStoreScraper

REVIEWED_AT = datetime(2026, 11, 14, 9, 0, 0, tzinfo=UTC)
STORE_UPDATED_EPOCH_SECONDS = 1731605400


class FakeToken:
    def __init__(self, token: Any) -> None:
        self.token = token


def raw_review(
    review_id: str,
    reviewed_at: datetime = REVIEWED_AT,
    user_name: str = "Reviewer",
    score: int = 5,
    thumbs_up: int = 1,
    content: str | None = None,
) -> dict[str, Any]:
    return {
        "reviewId": review_id,
        "userName": user_name,
        "score": score,
        "thumbsUpCount": thumbs_up,
        "content": content if content is not None else f"content {review_id}",
        "at": reviewed_at,
    }


class StubPlayStore:
    def __init__(
        self,
        app_payload: dict[str, Any] | None = None,
        not_found: bool = False,
        review_count: int = 0,
        raw_reviews: list[dict[str, Any]] | None = None,
        fail_reviews: bool = False,
    ) -> None:
        self.app_payload = app_payload
        self.not_found = not_found
        self.review_count = review_count
        self.raw_reviews = raw_reviews
        self.fail_reviews = fail_reviews
        self.detail_calls: list[dict[str, Any]] = []
        self.review_calls: list[dict[str, Any]] = []

    def fetch_app_details(self, package_name: str, **kwargs: Any) -> dict[str, Any] | None:
        self.detail_calls.append(kwargs)
        if self.not_found:
            raise NotFoundError("not found")
        return self.app_payload

    def fetch_reviews_page(self, package_name: str, **kwargs: Any) -> tuple[list[dict[str, Any]], None]:
        self.review_calls.append(kwargs)
        if self.fail_reviews:
            raise RuntimeError("reviews endpoint unavailable")
        if self.raw_reviews is not None:
            return self.raw_reviews, None
        return self.reviews_for_package(package_name), None

    def reviews_for_package(self, package_name: str) -> list[dict[str, Any]]:
        return [raw_review(f"{package_name}-{index + 1}") for index in range(self.review_count)]


def stub_scraper(play_store: StubPlayStore) -> PlayStoreScraper:
    return PlayStoreScraper(
        fetch_app_details=play_store.fetch_app_details,
        fetch_reviews_page=play_store.fetch_reviews_page,
    )