"""Which function turns which file type into Markdown."""
from collections.abc import Callable
from typing import BinaryIO
from zipfile import ZipFile

# Reads an open file and returns Markdown: "#" headings, lists, tables, and page_marker()
# at the start of each page if the format has pages. Raises if the file cannot be read.
Extractor = Callable[[BinaryIO], str]

EXTRACTORS: dict[str, Extractor] = {}

MAX_UNZIPPED_MB = 100


def register(file_type: str) -> Callable[[Extractor], Extractor]:
    """Decorator: @register("PDF") handles files ending in .pdf."""

    def add(extractor: Extractor) -> Extractor:
        EXTRACTORS[file_type] = extractor
        return extractor

    return add


def page_marker(number: int) -> str:
    """Invisible in rendered Markdown. The chunker reads these."""
    return f"<!-- page {number} -->"


def open_zip(file: BinaryIO) -> ZipFile:
    """DOCX and EPUB files are zips. A 5 MB zip can unpack to gigabytes and fill the memory."""
    archive = ZipFile(file)
    if sum(entry.file_size for entry in archive.infolist()) > MAX_UNZIPPED_MB * 1024 * 1024:
        raise ValueError(f"Unpacks to more than {MAX_UNZIPPED_MB} MB")
    return archive
