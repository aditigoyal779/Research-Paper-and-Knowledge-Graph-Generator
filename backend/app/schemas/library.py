from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.paper import PaperRead


class PaperStateUpdate(BaseModel):
    is_read: bool | None = None
    is_saved: bool | None = None
    feedback: Literal["positive", "negative"] | None = None


class PaperStateRead(BaseModel):
    paper_id: int
    is_read: bool
    is_saved: bool
    feedback: Literal["positive", "negative"] | None


class PaperNoteCreate(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class PaperNoteUpdate(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class PaperNoteRead(BaseModel):
    id: int
    paper_id: int
    text: str
    created_at: datetime
    updated_at: datetime


class PaperFolderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    color: str = Field(default="violet", min_length=1, max_length=24)
    parent_id: int | None = None


class PaperFolderUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    color: str | None = Field(default=None, min_length=1, max_length=24)
    parent_id: int | None = None


class PaperFolderRead(BaseModel):
    id: int
    name: str
    color: str
    parent_id: int | None
    paper_count: int
    paper_ids: list[int]
    created_at: datetime


class FollowedResearcherRead(BaseModel):
    id: int
    name: str
    paper_count: int
    followed: bool
    followed_at: datetime | None = None


class ResearcherEvidenceRead(BaseModel):
    author: str
    page: int
    text: str


class ResearchFeedItem(PaperRead):
    recommended_by: list[str]
    provenance: list[ResearcherEvidenceRead]
