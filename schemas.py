from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, field_validator

class BlogBase(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    content: str = Field(min_length=1)


class BlogCreate(BlogBase):
    @field_validator("title", "content", mode="before")
    @classmethod
    def remove_null_characters(cls, value):
        # Postgres text can't hold them. Runs before the length checks.
        return value.replace("\x00", "") if isinstance(value, str) else value

class BlogResponse(BlogBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    date_posted: datetime