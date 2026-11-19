from typing import Any

from psycopg2.extras import execute_values

from utils.db.connection import get_db_cursor
from utils.db.models import Application
from utils.db.queries import (
    INSERT_APP_METRICS,
    INSERT_NETWORK_METRICS,
    SELECT_ACTIVE_APPLICATIONS,
    SELECT_NETWORK_METRICS_BY_PCAP_HASH,
    UPSERT_REVIEWS,
)
from utils.logging_setup import get_logger

logger = get_logger(__name__)

UPSERT_BATCH_SIZE = 200


def fetch_active_apps() -> list[Application]:
    with get_db_cursor() as cursor:
        cursor.execute(SELECT_ACTIVE_APPLICATIONS)
        return [Application(id=row[0], title=row[1], package_name=row[2]) for row in cursor.fetchall()]


def insert_app_metrics(app_id: int, metrics: dict[str, Any]) -> None:
    record = (
        app_id,
        metrics.get("min_installs"),
        metrics.get("real_installs"),
        metrics.get("score"),
        metrics.get("ratings"),
        metrics.get("reviews_count"),
        metrics.get("version"),
        metrics.get("ad_supported"),
        metrics.get("store_updated_at"),
        metrics.get("scraped_at"),
    )
    with get_db_cursor() as cursor:
        cursor.execute(INSERT_APP_METRICS, record)


def upsert_reviews(app_id: int, reviews: list[dict[str, Any]]) -> None:
    if not reviews:
        return

    unique_reviews: dict[str, dict[str, Any]] = {}
    for review in reviews:
        rev_id = review.get("review_id")
        if rev_id:
            unique_reviews[str(rev_id)] = review

    if not unique_reviews:
        return

    records = [
        (
            review["review_id"],
            app_id,
            review.get("user_name"),
            review.get("score"),
            review.get("thumbs_up_count", 0),
            review.get("content", ""),
            review.get("review_at"),
            review.get("scraped_at"),
        )
        for review in unique_reviews.values()
    ]
    batch_size = min(UPSERT_BATCH_SIZE, len(records))
    with get_db_cursor() as cursor:
        execute_values(cursor, UPSERT_REVIEWS, records, page_size=batch_size)


def find_network_metrics_by_hash(pcap_hash: str) -> int | None:
    with get_db_cursor() as cursor:
        cursor.execute(SELECT_NETWORK_METRICS_BY_PCAP_HASH, (pcap_hash,))
        row = cursor.fetchone()
        return row[0] if row else None


def insert_network_metrics(app_id: int, metrics: dict[str, Any]) -> None:
    record = (
        app_id,
        metrics["scenario"],
        metrics["pcap_filename"],
        metrics["pcap_hash"],
        metrics.get("handshake_rtt_avg"),
        metrics.get("retransmission_count", 0),
        metrics.get("zero_window_event_count", 0),
        metrics.get("tcp_reset_drops", 0),
        metrics.get("total_transferred_bytes", 0),
        metrics.get("total_payload_bytes", 0),
        metrics.get("overhead_ratio"),
        metrics.get("dominant_server_port"),
    )
    with get_db_cursor() as cursor:
        cursor.execute(INSERT_NETWORK_METRICS, record)