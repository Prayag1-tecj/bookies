"""Builds small real files, one per format, so no binary files are stored in the repo."""
from io import BytesIO
from zipfile import ZipFile

from docx import Document

CONTAINER = """<?xml version="1.0"?>
<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0"><rootfiles>
<rootfile full-path="OEBPS/book.opf" media-type="application/oebps-package+xml"/>
</rootfiles></container>"""

# The spine order (one, two) differs from the manifest order.
BOOK_INDEX = """<?xml version="1.0"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0">
<manifest>
<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
<item id="two" href="two.xhtml" media-type="application/xhtml+xml"/>
<item id="one" href="chapter%20one.xhtml" media-type="application/xhtml+xml"/>
</manifest>
<spine><itemref idref="nav"/><itemref idref="one"/><itemref idref="two"/></spine>
</package>"""


def web_page(body: str) -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml">'
        f"<head><title>Hidden</title><style>p {{}}</style></head><body>{body}</body></html>"
    )


def epub() -> bytes:
    file = BytesIO()
    with ZipFile(file, "w") as archive:
        archive.writestr("META-INF/container.xml", CONTAINER)
        archive.writestr("OEBPS/book.opf", BOOK_INDEX)
        archive.writestr("OEBPS/nav.xhtml", web_page("<p>Table of contents</p>"))
        archive.writestr("OEBPS/two.xhtml", web_page("<h1>Two</h1><ul><li>an item</li></ul>"))
        archive.writestr(
            "OEBPS/chapter one.xhtml",
            web_page('<h1>One</h1><p>Read <a href="x">this</a> snake_case café.</p>'),
        )
    return file.getvalue()


def docx() -> bytes:
    document = Document()
    document.add_heading("My Book", level=0)  # Word's "Title" style
    document.add_heading("Chapter", level=2)
    document.add_paragraph("Plain text.")
    document.add_paragraph("a point", style="List Bullet")
    document.add_paragraph("a step", style="List Number")
    table = document.add_table(rows=2, cols=2)
    for cell, text in zip(table._cells, ["Name", "Age", "A|B", "7"], strict=True):
        cell.text = text
    document.add_paragraph("After the table.")
    file = BytesIO()
    document.save(file)
    return file.getvalue()


def pdf(pages: list[list[str]], bookmarks: list[tuple[str, int]] = ()) -> bytes:
    """pages: the lines of text on each page. bookmarks: (title, page index)."""
    objects = {}
    page_ids = [10 + 2 * i for i in range(len(pages))]
    mark_ids = [1000 + i for i in range(len(bookmarks))]
    objects[1] = "<< /Type /Catalog /Pages 2 0 R /Outlines 4 0 R >>"
    kids = " ".join(f"{i} 0 R" for i in page_ids)
    objects[2] = f"<< /Type /Pages /Count {len(pages)} /Kids [{kids}] >>"
    objects[3] = "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    ends = f"/First {mark_ids[0]} 0 R /Last {mark_ids[-1]} 0 R" if mark_ids else ""
    objects[4] = f"<< /Type /Outlines {ends} /Count {len(mark_ids)} >>"
    for page_id, lines in zip(page_ids, pages, strict=True):
        drawing = "BT /F1 12 Tf 14 TL 50 700 Td " + " ".join(f"({x}) Tj T*" for x in lines) + " ET"
        objects[page_id] = (
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {page_id + 1} 0 R >>"
        )
        objects[page_id + 1] = f"<< /Length {len(drawing)} >>\nstream\n{drawing}\nendstream"
    for i, (mark_id, (title, page)) in enumerate(zip(mark_ids, bookmarks, strict=True)):
        following = f"/Next {mark_ids[i + 1]} 0 R" if i + 1 < len(mark_ids) else ""
        objects[mark_id] = (
            f"<< /Title ({title}) /Parent 4 0 R /Dest [{page_ids[page]} 0 R /Fit] {following} >>"
        )

    output = b"%PDF-1.4\n"
    offsets = {}
    for number, body in objects.items():
        offsets[number] = len(output)
        output += f"{number} 0 obj\n{body}\nendobj\n".encode("latin-1")
    table_start = len(output)
    output += b"xref\n"
    for number, offset in offsets.items():
        output += f"{number} 1\n{offset:010} 00000 n \n".encode()
    output += f"trailer << /Root 1 0 R /Size 2000 >>\nstartxref\n{table_start}\n%%EOF".encode()
    return output
