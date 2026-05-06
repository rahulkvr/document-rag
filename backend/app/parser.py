from pathlib import Path
from typing import Any

import fitz

try:
    import pymupdf4llm
except Exception:  # pragma: no cover - optional enhancement path
    pymupdf4llm = None


def clean_text(value: str | None) -> str:
    """Normalize whitespace and repair common PDF text encoding artifacts."""

    return repair_mojibake(" ".join(remove_nul_bytes(value).split()))


def remove_nul_bytes(value: str | None) -> str:
    """Remove NUL bytes because PostgreSQL text columns cannot store them."""

    return (value or "").replace("\x00", "")


def repair_mojibake(value: str) -> str:
    """Repair UTF-8 text that was decoded as Latin-1 when possible."""

    if not any(marker in value for marker in ("\u00e2", "\u00c2", "\u00c3")):
        return value

    try:
        return value.encode("latin1").decode("utf-8")
    except UnicodeError:
        return value


def page_text_from_llm(path: Path) -> dict[int, str]:
    """Use PyMuPDF4LLM page extraction as an optional text-quality enhancement."""

    if pymupdf4llm is None:
        return {}

    try:
        chunks = pymupdf4llm.to_markdown(str(path), page_chunks=True, use_ocr=False)
    except Exception:
        return {}

    result: dict[int, str] = {}
    for index, chunk in enumerate(chunks):
        metadata = chunk.get("metadata", {}) if isinstance(chunk, dict) else {}
        page_number = metadata.get("page_number", index + 1)
        text = chunk.get("text", "") if isinstance(chunk, dict) else ""
        result[int(page_number)] = remove_nul_bytes(text)

    return result


def parse_pdf(file_path: str | Path) -> dict[str, Any]:
    """Extract page text, text blocks, page dimensions, and PDF metadata."""

    path = Path(file_path)
    llm_text_by_page = page_text_from_llm(path)
    pages: list[dict[str, Any]] = []
    blocks: list[dict[str, Any]] = []

    with fitz.open(path) as document:
        for page_index, page in enumerate(document):
            page_number = page_index + 1
            page_dict = page.get_text("dict")
            page_blocks: list[str] = []

            for block_index, block in enumerate(page_dict.get("blocks", [])):
                if block.get("type") != 0:
                    continue

                lines: list[str] = []
                for line in block.get("lines", []):
                    spans = [span.get("text", "") for span in line.get("spans", [])]
                    line_text = clean_text("".join(spans))
                    if line_text:
                        lines.append(line_text)

                text = clean_text(" ".join(lines))
                if not text:
                    continue

                bbox = [round(float(value), 2) for value in block.get("bbox", [0, 0, 0, 0])]
                page_blocks.append(text)
                blocks.append(
                    {
                        "page_number": page_number,
                        "block_index": block_index,
                        "block_type": "text",
                        "text": text,
                        "bbox": bbox,
                    }
                )

            pages.append(
                {
                    "page_number": page_number,
                    "width": round(float(page.rect.width), 2),
                    "height": round(float(page.rect.height), 2),
                    "text": llm_text_by_page.get(page_number) or "\n\n".join(page_blocks),
                }
            )

        return {
            "page_count": document.page_count,
            "metadata": document.metadata,
            "pages": pages,
            "blocks": blocks,
        }
