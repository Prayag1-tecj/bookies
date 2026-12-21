"""An EPUB is a zip of web pages plus an index. EbookLib could read it, but it is AGPL."""
import warnings
from posixpath import dirname, join, normpath
from typing import BinaryIO
from urllib.parse import unquote

from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning
from lxml import etree
from markdownify import ATX, MarkdownConverter

from app.features.ingestion.extractors.registry import open_zip, register

# The HTML parser is on purpose: real books often have pages that are not valid XML.
warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

WEB_PAGES = ("application/xhtml+xml", "text/html")

to_markdown = MarkdownConverter(
    heading_style=ATX,
    bullets="-",
    strip=["a", "img"],  # keeps a link's text
    escape_asterisks=False,
    escape_underscores=False,
)


@register("EPUB")
def extract(file: BinaryIO) -> str:
    with open_zip(file) as archive:
        names = set(archive.namelist())
        pages = [archive.read(path) for path in reading_order(archive) if path in names]
    return "\n\n".join(filter(None, map(page_to_markdown, pages)))


def parse_xml(data: bytes) -> etree._Element:
    return etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True))


def reading_order(archive) -> list[str]:
    """Paths of the book's pages, first to last, without the table of contents."""
    container = parse_xml(archive.read("META-INF/container.xml"))
    index_path = container.find(".//{*}rootfile").get("full-path")
    index = parse_xml(archive.read(index_path))

    items = {item.get("id"): item for item in index.iterfind(".//{*}manifest/{*}item")}
    spine = (items.get(ref.get("idref")) for ref in index.iterfind(".//{*}spine/{*}itemref"))
    return [
        normpath(join(dirname(index_path), unquote(item.get("href"))))
        for item in spine
        if item is not None
        and item.get("media-type") in WEB_PAGES
        and "nav" not in item.get("properties", "").split()
    ]


def page_to_markdown(data: bytes) -> str:
    soup = BeautifulSoup(data, "lxml")
    for tag in soup(["script", "style"]):
        tag.decompose()
    return to_markdown.convert_soup(soup.body).strip() if soup.body else ""
