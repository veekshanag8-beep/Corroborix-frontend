from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Span(StrictModel):
    start: int = Field(ge=0)
    end: int = Field(ge=0)
