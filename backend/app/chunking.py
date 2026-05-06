import re
from dataclasses import dataclass, field
from uuid import uuid4

from .config import get_settings


@dataclass
class BlockRecord:
    id: str
    page_number: int
    block_index: int
    block_type: str
    text: str
    bbox: list[float]


@dataclass
class ParagraphInput:
    id: str
    document_id: str
    page_start: int
    page_end: int
    text: str
    block_ids: list[str]
    bbox_rects: list[dict]


@dataclass
class ChunkInput:
    id: str
    document_id: str
    page_start: int
    page_end: int
    paragraph_ids: list[str]
    block_ids: list[str]
    chunk_text: str
    embedding_text: str
    section_path: str
    token_count: int
    bbox_rects: list[dict] = field(default_factory=list)


def build_paragraphs(document_id: str, blocks: list[BlockRecord]) -> list[ParagraphInput]:
    """Merge extracted text blocks into paragraph-level units, including page-spanning paragraphs."""

    paragraphs: list[ParagraphInput] = []

    for block in blocks:
        previous = paragraphs[-1] if paragraphs else None
        should_merge = (
            previous is not None
            and previous.page_end + 1 == block.page_number
            and continues_sentence(previous.text, block.text)
        )

        if should_merge:
            previous.text = f"{trim_dangling_hyphen(previous.text)} {block.text}".strip()
            previous.page_end = block.page_number
            previous.block_ids.append(block.id)
            previous.bbox_rects.append({"pageNumber": block.page_number, "bbox": block.bbox})
            continue

        paragraphs.append(
            ParagraphInput(
                id=str(uuid4()),
                document_id=document_id,
                page_start=block.page_number,
                page_end=block.page_number,
                text=block.text,
                block_ids=[block.id],
                bbox_rects=[{"pageNumber": block.page_number, "bbox": block.bbox}],
            )
        )

    return paragraphs


def build_chunks(document_id: str, paragraphs: list[ParagraphInput]) -> list[ChunkInput]:
    """Group paragraphs into page-aware chunks while enforcing the hard size cap."""

    settings = get_settings()
    chunks: list[ChunkInput] = []
    current: list[ParagraphInput] = []
    current_tokens = 0

    for paragraph in paragraphs:
        paragraph_tokens = count_tokens(paragraph.text)

        if paragraph_tokens > settings.chunk_hard_token_cap:
            flush_chunk(document_id, chunks, current)
            current = []
            current_tokens = 0
            chunks.extend(
                split_large_paragraph(
                    document_id,
                    paragraph,
                    settings.chunk_hard_token_cap,
                    settings.chunk_overlap_tokens,
                )
            )
            continue

        if current and (
            current_tokens + paragraph_tokens > settings.chunk_target_tokens or page_range_changed(current, paragraph)
        ):
            flush_chunk(document_id, chunks, current)
            current = []
            current_tokens = 0

        current.append(paragraph)
        current_tokens += paragraph_tokens

    flush_chunk(document_id, chunks, current)
    return chunks


def page_range_changed(current: list[ParagraphInput], paragraph: ParagraphInput) -> bool:
    """Return whether the next paragraph belongs to a different source page range."""

    first = current[0]
    return first.page_start != paragraph.page_start or first.page_end != paragraph.page_end


def flush_chunk(document_id: str, chunks: list[ChunkInput], paragraphs: list[ParagraphInput]) -> None:
    """Append the current paragraph group as one persisted chunk."""

    if not paragraphs:
        return

    chunk_text = "\n\n".join(paragraph.text for paragraph in paragraphs)
    chunks.append(
        ChunkInput(
            id=str(uuid4()),
            document_id=document_id,
            page_start=min(paragraph.page_start for paragraph in paragraphs),
            page_end=max(paragraph.page_end for paragraph in paragraphs),
            paragraph_ids=[paragraph.id for paragraph in paragraphs],
            block_ids=[block_id for paragraph in paragraphs for block_id in paragraph.block_ids],
            chunk_text=chunk_text,
            embedding_text=chunk_text,
            section_path="",
            token_count=sum(count_tokens(paragraph.text) for paragraph in paragraphs),
            bbox_rects=[rect for paragraph in paragraphs for rect in paragraph.bbox_rects],
        )
    )


def split_large_paragraph(
    document_id: str,
    paragraph: ParagraphInput,
    hard_token_cap: int,
    overlap_tokens: int,
) -> list[ChunkInput]:
    """Split an oversized paragraph into overlapping chunks without losing citation metadata."""

    words = [word for word in re.split(r"\s+", paragraph.text) if word]
    chunks: list[ChunkInput] = []
    stride = hard_token_cap - overlap_tokens

    for start in range(0, len(words), stride):
        chunk_words = words[start : start + hard_token_cap]
        chunk_text = " ".join(chunk_words)
        chunks.append(
            ChunkInput(
                id=str(uuid4()),
                document_id=document_id,
                page_start=paragraph.page_start,
                page_end=paragraph.page_end,
                paragraph_ids=[paragraph.id],
                block_ids=paragraph.block_ids,
                chunk_text=chunk_text,
                embedding_text=chunk_text,
                section_path="",
                token_count=len(chunk_words),
                bbox_rects=paragraph.bbox_rects,
            )
        )

    return chunks


def continues_sentence(previous_text: str, next_text: str) -> bool:
    """Detect whether adjacent page blocks likely form one sentence."""

    previous = previous_text.strip()
    next_value = next_text.strip()

    if not previous or not next_value:
        return False

    return re.search(r"""[.!?:;)"'\]]$""", previous) is None and re.match(r"^[a-z(]", next_value) is not None


def trim_dangling_hyphen(text: str) -> str:
    return text[:-1] if text.endswith("-") else text


def count_tokens(text: str) -> int:
    return len([word for word in re.split(r"\s+", text) if word])
