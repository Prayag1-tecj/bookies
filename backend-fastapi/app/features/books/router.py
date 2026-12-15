from io import BytesIO
from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile
from pydantic import BeforeValidator

from app.core.deps import CurrentUser, DbSession
from app.core.errors import ApiError
from app.core.validation import NoNulls, text
from app.features.books import service, worker
from app.features.books.models import Book
from app.features.books.schemas import BookResponse, DeleteResponse, UploadResponse

router = APIRouter(prefix="/api/books", tags=["books"])


# A text value in the "file" field counts as no file, as in Django.
IgnoreText = BeforeValidator(lambda value: None if isinstance(value, str) else value)


def not_found() -> ApiError:
    return ApiError(404, {"detail": "No Book matches the given query."})


# Answers as soon as the book is saved as PROCESSING. The frontend then polls the book.
@router.post("/upload/", status_code=201)
def upload(
    user: CurrentUser,
    db: DbSession,
    file: Annotated[UploadFile | None, File(), IgnoreText] = None,
    title: Annotated[str, Form(), text(max_length=255), NoNulls] = "",
) -> UploadResponse:
    try:
        book = service.create_book(
            db,
            user,
            has_file=file is not None,
            filename=(file.filename or "") if file else "",
            size=(file.size or 0) if file else 0,
            title=title,
        )
    except service.UploadRefused as error:
        raise ApiError(400, {"error": str(error)}) from None
    response = UploadResponse(
        id=book.id,
        title=book.title,
        file="",  # Django sent the stored file's URL; here only the text is kept
        file_type=book.file_type,
        file_size_mb=book.file_size_mb,
        status=book.status,
    )
    # The uploaded file is closed when the request ends, so the worker gets a copy (5 MB at most).
    worker.submit(service.process_book, book.id, book.file_type, BytesIO(file.file.read()))
    return response


@router.get("/", response_model=list[BookResponse])
def list_books(user: CurrentUser, db: DbSession) -> list[Book]:
    return service.list_books(db, user.id)


# ":int" makes a non-numeric id a 404, as in Django.
@router.get("/{book_id:int}/", response_model=BookResponse)
def detail(book_id: int, user: CurrentUser, db: DbSession) -> Book:
    book = service.get_book(db, user.id, book_id)
    if book is None:
        raise not_found()
    return book


@router.delete("/{book_id:int}/delete/")
def delete(book_id: int, user: CurrentUser, db: DbSession) -> DeleteResponse:
    if not service.delete_book(db, user.id, book_id):
        raise not_found()
    return DeleteResponse()
