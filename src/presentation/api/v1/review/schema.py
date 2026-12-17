from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ReviewCreateRequest(BaseModel):
    track_mbid: UUID
    score: Annotated[float, Field(ge=0.0, le=5.0, multiple_of=0.5)]
    body: Annotated[str | None, Field(max_length=5000)] = None


class ReviewUpdateRequest(BaseModel):
    new_score_value: Annotated[
        float | None,
        Field(ge=0.0, le=5.0, multiple_of=0.5),
    ] = None
    new_body: Annotated[str | None, Field(max_length=5000)] = None

    @field_validator("new_score_value", mode="before")
    @classmethod
    def reject_explicit_null_score(cls, value: Any) -> Any:
        if value is None:
            raise ValueError("new_score_value cannot be null.")
        return value

    @model_validator(mode="after")
    def require_at_least_one_field(self):
        if not {"new_score_value", "new_body"}.intersection(self.model_fields_set):
            raise ValueError("Informe ao menos um campo para atualizar a avaliação.")
        return self


class ReviewResponse(BaseModel):
    id: UUID
    user_id: UUID
    track_id: UUID
    score: float
    body: str | None
    created_at: datetime | None
    updated_at: datetime | None

    model_config = ConfigDict(from_attributes=True)

    @field_validator("score", mode="before")
    @classmethod
    def extract_score_value(cls, v: Any) -> float:
        if hasattr(v, "value"):
            return float(v.value)
        return float(v)


class CommunityReviewAuthorResponse(BaseModel):
    id: UUID
    username: str


class CommunityReviewTrackResponse(BaseModel):
    id: UUID
    mbid: str
    title: str
    album_title: str | None = None
    album_mbid: str | None = None
    artist_name: str | None = None
    artist_mbid: str | None = None


class CommunityReviewResponse(BaseModel):
    id: UUID
    score: float
    body: str | None = None
    created_at: datetime
    author: CommunityReviewAuthorResponse | None = None
    track: CommunityReviewTrackResponse


class ReviewFiltersParams(BaseModel):
    limit: int = Field(default=20, ge=1, le=100, description="Quantidade de itens")

    offset: int = Field(default=0, ge=0, description="Pular X itens")
