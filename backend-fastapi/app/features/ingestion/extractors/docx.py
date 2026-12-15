from typing import BinaryIO

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.features.ingestion.extractors.registry import open_zip, register


@register("DOCX")
def extract(file: BinaryIO) -> str:
    open_zip(file)  # only checks the unpacked size
    file.seek(0)
    document = Document(file)
    # paragraph.style searches all the styles each time, which made a book take 10 s.
    styles = {style.style_id: style.name or "" for style in document.styles}
    blocks = (
        table_to_markdown(block)
        if isinstance(block, Table)
        else paragraph_to_markdown(block, styles.get(block._p.style, ""))
        for block in document.iter_inner_content()
    )
    return "\n\n".join(block for block in blocks if block)


def paragraph_to_markdown(paragraph: Paragraph, style: str) -> str:
    text = paragraph.text.strip()
    if not text:
        return ""
    if style == "Title":
        return f"# {text}"
    if style.startswith("Heading ") and style[-1].isdigit():
        return f"{'#' * min(int(style.split()[-1]), 6)} {text}"
    if style.startswith("List Number"):
        return f"1. {text}"  # Markdown renumbers the items itself
    properties = paragraph._p.pPr
    if style.startswith("List Bullet") or (properties is not None and properties.numPr is not None):
        return f"- {text}"
    return text


def table_to_markdown(table: Table) -> str:
    rows = [
        "| " + " | ".join(" ".join(cell.text.split()).replace("|", "\\|") for cell in row.cells) + " |"
        for row in table.rows
    ]
    if not rows:
        return ""
    rows.insert(1, "|" + " --- |" * len(table.columns))
    return "\n".join(rows)
