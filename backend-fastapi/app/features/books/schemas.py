from datetime import datetime

from pydantic import BaseModel, ConfigDict


class BookResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    file_type: str
    file_size_mb: float
    status: str
    stage: str | None
    error: str | None
    created_at: datetime


class UploadResponse(BaseModel):
    id: int
    title: str
    file: str
    file_type: str
    file_size_mb: float
    status: str


class DeleteResponse(BaseModel):
    message: str = "Book deleted successfully"
