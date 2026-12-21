"""Markdown → overlapping pieces that never cross a heading, each with its heading and page."""
import re
from typing import NamedTuple

# In words. The embedding model reads 256 tokens, about 200 words, and ignores the rest.
# Cutting by exact tokens, or at 150 words, was not better (bug-fixes/006).
CHUNK_SIZE = 200
CHUNK_OVERLAP = 40  # so a sentence cut at the end of one chunk is whole in the next

PAGE_MARKER = re.compile(r"<!-- page (\d+) -->")
HEADING = re.compile(r"(#{1,6}) (.{1,200})")  # a longer line is text


def with_heading(heading: str | None, content: str) -> str:
    return f"{heading}\n{content}" if heading else content


class Piece(NamedTuple):
    content: str
    heading: str | None  # with its parents: "Part One > Chapter 3"
    page: int | None  # where the piece starts

    @property
    def text(self) -> str:
        """What the embedding model reads."""
        return with_heading(self.heading, self.content)


class Section(NamedTuple):
    heading: str | None
    words: list[tuple[str, int | None]]  # each word with its page


def split_into_words(markdown: str) -> list[str]:
    return PAGE_MARKER.sub(" ", markdown).split()


def split_into_chunks(markdown: str) -> list[Piece]:
    pieces = []
    for heading, words in split_into_sections(markdown):
        for start in range(0, max(len(words) - CHUNK_OVERLAP, 1), CHUNK_SIZE - CHUNK_OVERLAP):
            part = words[start : start + CHUNK_SIZE]
            pieces.append(Piece(" ".join(word for word, _ in part), heading, part[0][1]))
    return pieces


def split_into_sections(markdown: str) -> list[Section]:
    sections = []
    path: list[tuple[int, str]] = []  # the current heading and its parents: (level, title)
    words: list[tuple[str, int | None]] = []
    # Titles of headings without text of their own. A title that is not in the next section's
    # path would disappear, so it becomes the first words of that section.
    untold: list[tuple[str, int | None]] = []
    page = None
    in_code = False

    def add_section() -> None:
        sections.append(Section(" > ".join(title for _, title in path) or None, untold + words))

    for line in markdown.splitlines():
        if marker := PAGE_MARKER.fullmatch(line.strip()):
            page = int(marker[1])
            continue
        if line.lstrip().startswith("```"):
            in_code = not in_code
        heading = None if in_code else HEADING.fullmatch(line.rstrip())
        if heading is None:
            words.extend((word, page) for word in line.split())
            continue

        level, title = len(heading[1]), heading[2].strip()
        if words:
            add_section()
            words, untold = [], []
        elif path and level <= path[-1][0]:
            untold.extend((word, page) for word in path[-1][1].split())
        path = [parent for parent in path if parent[0] < level] + [(level, title)]

    if not words and path:  # the text ends with a heading
        words = [(word, page) for word in path[-1][1].split()]
    if words:
        add_section()
    return sections
