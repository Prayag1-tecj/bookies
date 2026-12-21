from codecs import BOM_UTF16_BE, BOM_UTF16_LE
from typing import BinaryIO

from app.features.ingestion.extractors.registry import register


@register("TXT")
def extract(file: BinaryIO) -> str:
    data = file.read()
    if data.startswith((BOM_UTF16_LE, BOM_UTF16_BE)):  # Notepad's "Unicode" format
        return data.decode("utf-16", errors="ignore")
    return data.decode("utf-8-sig", errors="ignore")
