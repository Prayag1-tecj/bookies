import re
from threading import Lock
from typing import BinaryIO

import pypdfium2

from app.features.ingestion.extractors.registry import page_marker, register

# PDFium crashes the whole process if two threads use it at once, and uploads run in threads.
pdfium_lock = Lock()


@register("PDF")
def extract(file: BinaryIO) -> str:
    with pdfium_lock, pypdfium2.PdfDocument(file.read()) as pdf:
        headings = read_outline(pdf)
        parts = []
        for index in range(len(pdf)):
            text = add_headings(page_text(pdf, index), headings.get(index, []))
            parts.append(f"{page_marker(index + 1)}\n\n{text}")
    return "\n\n".join(parts)


def page_text(pdf: pypdfium2.PdfDocument, index: int) -> str:
    page = pdf[index]
    textpage = page.get_textpage()
    text = textpage.get_text_bounded()
    textpage.close()
    page.close()
    # PDFium marks a hyphen at the end of a line with one of two special characters.
    text = text.replace("\r\n", "\n").replace("\x02", "-").replace("￾", "-")
    # Only bookmarks are headings. A line of code such as "# install" is not.
    return re.sub(r"^(?=#{1,6} )", r"\\", text, flags=re.M)


def read_outline(pdf: pypdfium2.PdfDocument) -> dict[int, list[tuple[int, str]]]:
    """The PDF's bookmarks, as {page index: [(heading level, title)]}."""
    headings: dict[int, list[tuple[int, str]]] = {}
    for bookmark in pdf.get_toc():
        target = bookmark.get_dest()
        page = target.get_index() if target else None
        title = " ".join(bookmark.get_title().split())
        if page is not None and title:
            headings.setdefault(page, []).append((min(bookmark.level + 1, 6), title))
    return headings


def add_headings(text: str, headings: list[tuple[int, str]]) -> str:
    """Turn each title into a heading where the page shows it, else put it at the page's top."""
    missing = []
    position = 0
    for level, title in headings:
        heading = f"{'#' * level} {title}"
        pattern = r"\s+".join(re.escape(word) for word in title.split())
        found = re.compile(rf"^[ \t]*{pattern}[ \t]*$", re.I | re.M).search(text, position)
        if found is None:
            missing.append(heading)
            continue
        before = f"{text[:found.start()].rstrip()}\n\n{heading}".lstrip()
        text = f"{before}\n\n{text[found.end():].lstrip()}"
        position = len(before)
    return "\n\n".join([*missing, text])
