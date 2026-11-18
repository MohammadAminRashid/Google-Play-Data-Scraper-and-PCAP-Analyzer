from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Optional

from configs import FALLBACK_VERSION_LABEL


def to_iso_time(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, datetime):
        if val.tzinfo is None:
            return val.replace(tzinfo=UTC).isoformat()
        return val.isoformat()
    if isinstance(val, (int, float)):
        return datetime.fromtimestamp(val, tz=UTC).isoformat()
    if isinstance(val, str):
        return val
    return None


@dataclass(frozen=True)
class Review:
    review_id: str
    user_name: str | None
    score: int | None
    thumbs_up_count: int
    content: str
    review_at: str | None
    scraped_at: str

    @classmethod
    def from_scraped_payload(cls, payload: dict[str, Any], scraped_at: str | None = None) -> Optional["Review"]:
        
        rev_id = payload.get("reviewId")
        if not rev_id:
            return None

        thumbs = payload.get("thumbsUpCount")
        thumbs_val = int(thumbs) if thumbs is not None else 0
        text = payload.get("content") or ""
        now_str = scraped_at or datetime.now(UTC).isoformat()

        return cls(
            review_id=str(rev_id),
            user_name=payload.get("userName"),
            score=payload.get("score"),
            thumbs_up_count=thumbs_val,
            content=text,
            review_at=to_iso_time(payload.get("at")),
            scraped_at=now_str)

    def to_record(self) -> dict[str, Any]:
        
        return {
            "review_id": self.review_id,
            "user_name": self.user_name,
            "score": self.score,
            "thumbs_up_count": self.thumbs_up_count,
            "content": self.content,
            "review_at": self.review_at,
            "scraped_at": self.scraped_at,
        }


@dataclass(frozen=True)
class AppMetrics:
    min_installs: int | None
    real_installs: int | None
    score: float
    ratings: int | None
    reviews_count: int | None
    version: str
    ad_supported: bool
    store_updated_at: str | None
    scraped_at: str

    @classmethod
    def from_scraped_payload(cls, payload: dict[str, Any], scraped_at: str | None = None) -> "AppMetrics":
        
        raw_score = payload.get("score")
        score_val = round(float(raw_score), 2) if raw_score is not None else 0.0
        ver = payload.get("version") or FALLBACK_VERSION_LABEL
        has_ads = bool(payload.get("adSupported", False))
        now_str = scraped_at or datetime.now(UTC).isoformat()

        return cls(
            min_installs=payload.get("minInstalls"),
            real_installs=payload.get("realInstalls"),
            score=score_val,
            ratings=payload.get("ratings"),
            reviews_count=payload.get("reviews"),
            version=str(ver),
            ad_supported=has_ads,
            store_updated_at=to_iso_time(payload.get("updated")),
            scraped_at=now_str,
        )

    def to_record(self) -> dict[str, Any]:
        
        return {
            "min_installs": self.min_installs,
            "real_installs": self.real_installs,
            "score": self.score,
            "ratings": self.ratings,
            "reviews_count": self.reviews_count,
            "version": self.version,
            "ad_supported": self.ad_supported,
            "store_updated_at": self.store_updated_at,
            "scraped_at": self.scraped_at,
        }