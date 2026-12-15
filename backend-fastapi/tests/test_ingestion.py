"""File → Markdown → chunks → vectors. None of these tests needs a database."""
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
import pytest

from app.core.config import get_settings
from app.features.ingestion.chunker import CHUNK_SIZE, split_into_chunks, split_into_words
from app.features.ingestion.embedder import embed
from app.features.ingestion.extractors.pdf import add_headings
from app.features.ingestion.extractors.registry import EXTRACTORS
from app.features.ingestion.pipeline import UnreadableFile, extract_markdown
from tests import sample_files


def convert(data: bytes, file_type: str) -> str:
    return extract_markdown(BytesIO(data), file_type)


def test_supported_formats():
    assert set(EXTRACTORS) == {"PDF", "EPUB", "TXT", "DOCX"}


@pytest.mark.parametrize(
    "data",
    ["héllo".encode(), "héllo".encode("utf-8-sig"), "héllo".encode("utf-16"), b"h\xc3\xa9\xffllo"],
    ids=["utf-8", "utf-8 with BOM", "utf-16", "one broken byte"],
)
def test_txt_encodings(data):
    assert convert(data, "TXT") == "héllo"


def test_null_characters_are_removed():
    assert convert(b"a\x00b", "TXT") == "ab"


def test_docx_keeps_structure():
    assert convert(sample_files.docx(), "DOCX") == (
        "# My Book\n\n## Chapter\n\nPlain text.\n\n- a point\n\n"
        "| Name | Age |\n| --- | --- |\n| A\\|B | 7 |\n\nAfter the table."
    )


def test_epub_follows_reading_order_and_skips_contents_page():
    assert convert(sample_files.epub(), "EPUB") == (
        "# One\n\nRead this snake_case café.\n\n# Two\n\n- an item"
    )


def test_pdf_keeps_pages_and_chapters():
    data = sample_files.pdf(
        [["1", "The Start", "First line", "second line"], ["No title here"]],
        bookmarks=[("1 The Start", 0), ("Part Two", 1)],
    )
    assert convert(data, "PDF") == (
        "<!-- page 1 -->\n\n# 1 The Start\n\nFirst line\nsecond line\n\n"
        "<!-- page 2 -->\n\n# Part Two\n\nNo title here"
    )


def test_heading_replaces_only_a_title_on_its_own_line():
    text = "We discuss habits here.\nHabits\nMore."
    assert add_headings(text, [(2, "Habits")]) == (
        "We discuss habits here.\n\n## Habits\n\nMore."
    )


@pytest.mark.parametrize("file_type", ["PDF", "DOCX", "EPUB"])
def test_damaged_file(file_type):
    with pytest.raises(UnreadableFile):
        convert(b"not really", file_type)


@pytest.mark.parametrize("file_type", ["DOCX", "EPUB"])
def test_zip_bomb_is_refused(file_type):
    file = BytesIO()
    with ZipFile(file, "w", ZIP_DEFLATED) as archive:
        archive.writestr("big.xml", b" " * (101 * 1024 * 1024))
    assert len(file.getvalue()) < 1024 * 1024
    with pytest.raises(UnreadableFile) as caught:
        convert(file.getvalue(), file_type)
    assert "Unpacks to more than" in str(caught.value.__cause__)


def test_chunks_cover_every_word_and_skip_page_markers():
    numbers = [str(i) for i in range(CHUNK_SIZE + 1)]
    words = split_into_words("<!-- page 1 -->\n\n" + "\n".join(numbers))
    assert words == numbers
    assert split_into_chunks(words) == [" ".join(numbers[:-1]), numbers[-1]]
    assert split_into_chunks([]) == []


@pytest.mark.skipif(
    not get_settings().embedding_cache_dir.exists(), reason="embedding model not downloaded"
)
def test_similar_texts_get_similar_vectors():
    cat, kitten, tax = embed(["The cat sleeps.", "A kitten is napping.", "Tax law changed."])
    assert cat.shape == (384,)
    assert np.linalg.norm(cat) == pytest.approx(1, abs=1e-4)
    assert cat @ kitten > cat @ tax + 0.3
