from src.domain.album_track.entity import AlbumTrack
from src.infrastructure.database.album_track.model import AlbumTrackModel


class AlbumTrackMapper:
    @staticmethod
    def to_entity(model: AlbumTrackModel) -> AlbumTrack:
        return AlbumTrack.model_validate(model)

    @staticmethod
    def to_model(entity: AlbumTrack) -> AlbumTrackModel:
        return AlbumTrackModel(**entity.model_dump())
