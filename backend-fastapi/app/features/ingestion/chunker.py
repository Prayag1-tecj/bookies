import re

CHUNK_SIZE = 500  # words, as in Django. Phase 7 makes chunks smaller and splits at headings.

PAGE_MARKER = re.compile(r"<!-- page \d+ -->")


def split_into_words(markdown: str) -> list[str]:
    return PAGE_MARKER.sub(" ", markdown).split()


def split_into_chunks(words: list[str]) -> list[str]:
    return [" ".join(words[i : i + CHUNK_SIZE]) for i in range(0, len(words), CHUNK_SIZE)]
