import random
import time
from datetime import UTC, datetime

from apscheduler.schedulers.blocking import BlockingScheduler
from configs import CRAWL_INTERVAL_HOURS, DELAY_RANGE, SCHEDULER_JOB_ID, TARGET_REVIEWS_COUNT
from scraper import PlayStoreScraper

from utils.db import Application, fetch_active_apps, insert_app_metrics, upsert_reviews
from utils.logging_setup import get_logger

logger = get_logger(__name__)


class Crawler:
    def __init__(self, scraper: PlayStoreScraper | None = None) -> None:
        self.scraper = scraper if scraper is not None else PlayStoreScraper()

    def run(self) -> None:
        apps = fetch_active_apps()
        if not apps:
            logger.warning("No active applications found; skipping cycle.")
            return

        started = time.monotonic()
        total_apps = len(apps)
        metrics_saved = 0
        reviews_saved = 0

        for idx, app in enumerate(apps, start=1):
            logger.info("Progress [%d/%d] %s", idx, total_apps, app.title)
            has_metrics, rev_count = self._process_app(app)
            if has_metrics:
                metrics_saved += 1
            reviews_saved += rev_count
            if idx < total_apps:
                time.sleep(random.uniform(*DELAY_RANGE))

        elapsed = round(time.monotonic() - started, 2)
        logger.info(
            "Cycle summary: apps=%d metrics=%d reviews=%d duration=%.2fs",
            total_apps,
            metrics_saved,
            reviews_saved,
            elapsed,
        )

    def _process_app(self, app: Application) -> tuple[bool, int]:
        package_name = app.package_name
        logger.info("Processing %s (%s)", app.title, package_name)
        metrics_ok = False
        reviews_count = 0

        try:
            metrics = self.scraper.get_app_metrics(package_name)
            if metrics:
                insert_app_metrics(app.id, metrics.to_record())
                metrics_ok = True
                logger.info("Persisted metrics for %s", package_name)
        except Exception:
            logger.exception("Failed to persist metrics for %s", package_name)

        try:
            app_reviews = self.scraper.get_latest_reviews(package_name, count=TARGET_REVIEWS_COUNT)
            if app_reviews:
                upsert_reviews(app.id, app_reviews)
                reviews_count = len(app_reviews)
                logger.info("Persisted %d reviews for %s", reviews_count, package_name)
        except Exception:
            logger.exception("Failed to persist reviews for %s", package_name)

        return metrics_ok, reviews_count


def execute_crawl_job(crawler: Crawler) -> None:
    try:
        logger.info("Starting crawl cycle")
        crawler.run()
        logger.info("Crawl cycle completed")
    except Exception:
        logger.exception("Crawl cycle failed")


def create_scheduler() -> BlockingScheduler:
    scheduler = BlockingScheduler(timezone="UTC")
    scheduler.add_job(
        execute_crawl_job,
        args=[Crawler()],
        trigger="interval",
        hours=CRAWL_INTERVAL_HOURS,
        id=SCHEDULER_JOB_ID,
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        next_run_time=datetime.now(UTC),
    )
    return scheduler