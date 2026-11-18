import random
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from configs import (
    BASE_BACKOFF,
    COUNTRY_CODE,
    INITIAL_ADAPTIVE_DELAY,
    LANG_CODE,
    MAX_ADAPTIVE_DELAY,
    MAX_BACKOFF,
    MAX_RETRIES,
    MIN_ADAPTIVE_DELAY,
    MIN_JITTER_SECONDS,
    PROXY_COUNTRY_CODE,
    PROXY_LANG_CODE,
    TARGET_REVIEWS_COUNT
)

from google_play_scraper import Sort, app, reviews
from google_play_scraper.exceptions import NotFoundError
from models import AppMetrics, Review

from utils.logging_setup import get_logger

logger = get_logger(__name__)


class PlayStoreScraper:
    
    def __init__(self, fetch_app_details: Callable[..., Any] = app, fetch_reviews_page: Callable[..., Any] = reviews,) -> None:
        
        
        self.fetch_app_details = fetch_app_details
        self.fetch_reviews_page = fetch_reviews_page

        self.max_retries = MAX_RETRIES
        self.base_backoff = BASE_BACKOFF
        self.max_backoff = MAX_BACKOFF

        self.adaptive_delay = INITIAL_ADAPTIVE_DELAY
        self.min_delay = MIN_ADAPTIVE_DELAY
        self.max_delay = MAX_ADAPTIVE_DELAY

    def _fetch_for_locale(self, package_name: str, lang: str, country: str) -> dict[str, Any] | None:
        
        for attempt in range(self.max_retries):
            try:
                return self.fetch_app_details(package_name, lang=lang, country=country)
            except NotFoundError:
                return None
            except Exception as err:
                if attempt == self.max_retries - 1:
                    logger.error("Failed fetching details for %s (%s-%s): %s", package_name, lang, country, err)
                    return None
                wait = min(self.max_backoff, self.base_backoff * (2 ** attempt))
                jitter = random.uniform(0, MIN_JITTER_SECONDS)
                time.sleep(wait + jitter)
        return None


    def get_app_metrics(self, package_name: str) -> AppMetrics | None:
        
        locales = [(LANG_CODE, COUNTRY_CODE), (PROXY_LANG_CODE, PROXY_COUNTRY_CODE)]
        for lang, country in locales:
            payload = self._fetch_for_locale(package_name, lang, country)
            if payload:
                now_str = datetime.now(UTC).isoformat()
                return AppMetrics.from_scraped_payload(payload, now_str)

        logger.warning("App details not found for %s", package_name)
        return None


    def get_latest_reviews(self, package_name: str, count: int = TARGET_REVIEWS_COUNT) -> list[dict[str, Any]]:
        return []