"""Make TXT, DOCX and EPUB copies of one PDF so every upload format can be benchmarked.

All copies hold the same text (extracted with pypdf, as Bookies does), so timing
differences come from the format, not the content. Output goes to
evaluation/fixtures/ (git-ignored: it contains the book's text).

Run with the backend venv (needs pypdf, python-docx, ebooklib):
    backend/venv/Scripts/python.exe evaluation/make_fixtures.py path/to/book.pdf
"""
import argparse
import html
import shutil
from pathlib import Path

from docx import Document
from ebooklib import epub
from pypdf import PdfReader


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("pdf")
    parser.add_argument("--out", default=str(Path(__file__).parent / "fixtures"))
    args = parser.parse_args()

    pdf = Path(args.pdf)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = pdf.stem

    text = "".join(page.extract_text() or "" for page in PdfReader(pdf).pages)
    paragraphs = [line for line in text.splitlines() if line.strip()]

    shutil.copyfile(pdf, out / f"{stem}.pdf")
    (out / f"{stem}.txt").write_text(text, encoding="utf-8")

    doc = Document()
    for paragraph in paragraphs:
        doc.add_paragraph(paragraph)
    doc.save(out / f"{stem}.docx")

    book = epub.EpubBook()
    book.set_identifier(f"bookies-fixture-{stem}")
    book.set_title(stem)
    book.set_language("en")
    chapter = epub.EpubHtml(title=stem, file_name="text.xhtml", lang="en")
    chapter.content = "<html><body>" + "".join(f"<p>{html.escape(p)}</p>" for p in paragraphs) + "</body></html>"
    book.add_item(chapter)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", chapter]
    epub.write_epub(str(out / f"{stem}.epub"), book)

    for path in sorted(out.glob(f"{stem}.*")):
        print(f"{path.name:45} {path.stat().st_size / 1048576:6.2f} MB")
    print(f"words: {len(text.split())}")


if __name__ == "__main__":
    main()
