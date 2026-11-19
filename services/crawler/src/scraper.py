import random
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from configs import (
    AIMD_DECREASE_STEP,
    AIMD_INCREASE_FACTOR,
    BASE_BACKOFF,
    COUNTRY_CODE,
    INITIAL_ADAPTIVE_DELAY,
    LANG_CODE,
    MAX_ADAPTIVE_DELAY,
    MAX_BACKOFF,
    MAX_RETRIES,
    MIN_ADAPTIVE_DELAY,
    MIN_JITTER_SECONDS,
    POLITE_JITTER_RANGE,
    PROXY_COUNTRY_CODE,
    PROXY_LANG_CODE,
    RATE_LIMIT_MARKERS,
    REVIEW_LOCALES,
    REVIEWS_BATCH_SIZE,
    TARGET_REVIEWS_COUNT,
)
from google_play_scraper import Sort, app, reviews
from google_play_scraper.exceptions import NotFoundError
from models import AppMetrics, Review

from utils.logging_setup import get_logger

logger = get_logger(__name__)


def _token_key(token: Any) -> str | None:
    if token is None:
        return None
    if hasattr(token, "token"):
        return str(token.token) if token.token else None
    return str(token) if token else None


class PlayStoreScraper:
    def __init__(
        self,
        fetch_app_details: Callable[..., Any] = app,
        fetch_reviews_page: Callable[..., Any] = reviews,
    ) -> None:
        self.fetch_app_details = fetch_app_details
        self.fetch_reviews_page = fetch_reviews_page

        self.max_retries = MAX_RETRIES
        self.base_backoff = BASE_BACKOFF
        self.max_backoff = MAX_BACKOFF

        self.adaptive_delay = INITIAL_ADAPTIVE_DELAY
        self.min_delay = MIN_ADAPTIVE_DELAY
        self.max_delay = MAX_ADAPTIVE_DELAY

    def _is_rate_limited(self, err: Exception) -> bool:
        msg = str(err).lower()
        for marker in RATE_LIMIT_MARKERS:
            if marker.lower() in msg:
                return True
        return False

    def _on_request_ok(self) -> None:
        next_delay = self.adaptive_delay - AIMD_DECREASE_STEP
        self.adaptive_delay = max(self.min_delay, round(next_delay, 4))

    def _on_rate_limit(self) -> None:
        next_delay = self.adaptive_delay * AIMD_INCREASE_FACTOR
        self.adaptive_delay = min(self.max_delay, round(next_delay, 4))

    def _polite_pause(self) -> None:
        jitter = random.uniform(*POLITE_JITTER_RANGE)
        time.sleep(self.adaptive_delay + jitter)

    def _backoff_sleep(self, attempt: int) -> None:
        wait = min(self.max_backoff, self.base_backoff * (2 ** attempt))
        jitter = random.uniform(0, MIN_JITTER_SECONDS)
        time.sleep(wait + jitter)

    def _fetch_for_locale(self, package_name: str, lang: str, country: str) -> dict[str, Any] | None:
        for attempt in range(self.max_retries):
            try:
                return self.fetch_app_details(package_name, lang=lang, country=country)
            except NotFoundError:
                return None
            except Exception as err:
                if self._is_rate_limited(err):
                    self._on_rate_limit()
                if attempt == self.max_retries - 1:
                    logger.error("Failed fetching details for %s (%s-%s): %s", package_name, lang, country, err)
                    return None
                self._backoff_sleep(attempt)
        return None

    def get_app_metrics(self, package_name: str) -> AppMetrics | None:
        locales = [
            (LANG_CODE, COUNTRY_CODE),
            (PROXY_LANG_CODE, PROXY_COUNTRY_CODE),
        ]
        for lang, country in locales:
            payload = self._fetch_for_locale(package_name, lang, country)
            if payload:
                now_str = datetime.now(UTC).isoformat()
                return AppMetrics.from_scraped_payload(payload, now_str)

        logger.warning("App details not found for %s", package_name)
        return None

    def _fetch_reviews_batch(
        self,
        package_name: str,
        lang: str,
        country: str,
        batch_size: int,
        token: Any,
    ) -> tuple[list[dict[str, Any]], Any]:
        for attempt in range(self.max_retries):
            try:
                batch, next_token = self.fetch_reviews_page(
                    package_name,
                    lang=lang,
                    country=country,
                    sort=Sort.NEWEST,
                    count=batch_size,
                    continuation_token=token,
                )
                self._on_request_ok()
                return batch or [], next_token
            except NotFoundError:
                return [], None
            except Exception as err:
                if self._is_rate_limited(err):
                    self._on_rate_limit()
                if attempt == self.max_retries - 1:
                    logger.error("Failed fetching reviews for %s (%s-%s): %s", package_name, lang, country, err)
                    return [], None
                self._backoff_sleep(attempt)
        return [], None

    def get_latest_reviews(self, package_name: str, count: int = TARGET_REVIEWS_COUNT) -> list[dict[str, Any]]:
        if count <= 0:
            return []

        collected: dict[str, dict[str, Any]] = {}
        now_str = datetime.now(UTC).isoformat()

        for lang, country in REVIEW_LOCALES:
            if len(collected) >= count:
                break

            token = None
            seen_tokens: set[str] = set()
            locale_added = 0

            while len(collected) < count:
                remaining = count - len(collected)
                batch_size = min(REVIEWS_BATCH_SIZE, remaining)
                raw_batch, next_token = self._fetch_reviews_batch(
                    package_name, lang, country, batch_size, token
                )
                if not raw_batch:
                    break

                page_added = 0
                for item in raw_batch:
                    review_obj = Review.from_scraped_payload(item, now_str)
                    if review_obj is None or review_obj.review_id in collected:
                        continue
                    collected[review_obj.review_id] = review_obj.to_record()
                    page_added += 1
                    locale_added += 1
                    if len(collected) >= count:
                        break

                next_key = _token_key(next_token)
                if not next_key or next_key in seen_tokens or page_added == 0:
                    break

                seen_tokens.add(next_key)
                token = next_token
                self._polite_pause()

            if locale_added > 0 and len(collected) < count:
                self._polite_pause()

        return list(collected.values())