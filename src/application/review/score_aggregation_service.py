from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import NamedTuple


class TrackScoreData(NamedTuple):
    score_sum: Decimal
    review_count: int


class AlbumScoreData(NamedTuple):
    average: Decimal
    reviewed_tracks: int


@dataclass(frozen=True)
class AggregationResult:
    average: Decimal | None
    reviewed_count: int
    total_count: int
    coverage: Decimal
    is_visible: bool


class ScoreAggregationService:
    @staticmethod
    def calculate_album_average(
        tracks: list[TrackScoreData],
        total_tracks: int,
        min_coverage: Decimal = Decimal("0.5"),
        min_abs_tracks: int = 3,
    ) -> AggregationResult:
        reviewed_count = len(tracks)

        if total_tracks <= 0:
            return AggregationResult(
                None, reviewed_count, total_tracks, Decimal("0"), False
            )

        coverage = Decimal(reviewed_count) / Decimal(total_tracks)
        is_visible = (
            coverage >= min_coverage
            or reviewed_count >= min_abs_tracks
        )

        average = None
        if is_visible and tracks:
            total_score_sum = sum(
                (track.score_sum for track in tracks),
                Decimal("0"),
            )
            total_reviews = sum(
                track.review_count for track in tracks
            )

            if total_reviews > 0:
                average = (
                    total_score_sum / Decimal(total_reviews)
                ).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)

        return AggregationResult(
            average=average,
            reviewed_count=reviewed_count,
            total_count=total_tracks,
            coverage=coverage,
            is_visible=is_visible,
        )

    @staticmethod
    def calculate_artist_average(
        albums: list[AlbumScoreData],
        total_albums: int,
        min_coverage: Decimal = Decimal("0.5"),
        min_abs_albums: int = 2,
    ) -> AggregationResult:
        reviewed_count = len(albums)

        if total_albums <= 0:
            return AggregationResult(
                None, reviewed_count, total_albums, Decimal("0"), False
            )

        coverage = Decimal(reviewed_count) / Decimal(total_albums)
        is_visible = (
            coverage >= min_coverage
            or reviewed_count >= min_abs_albums
        )

        average = None
        if is_visible and albums:
            weighted_sum = sum(
                (album.average * album.reviewed_tracks for album in albums),
                Decimal("0"),
            )
            total_reviewed_tracks = sum(
                album.reviewed_tracks for album in albums
            )

            if total_reviewed_tracks > 0:
                average = (
                    weighted_sum / Decimal(total_reviewed_tracks)
                ).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)

        return AggregationResult(
            average=average,
            reviewed_count=reviewed_count,
            total_count=total_albums,
            coverage=coverage,
            is_visible=is_visible,
        )