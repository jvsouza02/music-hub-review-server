from src.domain.track.entity import Track
from src.infrastructure.database.track.model import TrackModel


class TrackMapper:
    @staticmethod
    def to_entity(model: TrackModel) -> Track:
        return Track.model_validate(model)

    @staticmethod
    def to_model(entity: Track) -> TrackModel:
        return TrackModel(
            id=entity.id,
            mbid=entity.mbid,
            title=entity.title,
            duration_ms=entity.duration_ms,
            average_score=entity.average_score,
            review_count=entity.review_count,
            metadata_updated_at=entity.metadata_updated_at,
        )
