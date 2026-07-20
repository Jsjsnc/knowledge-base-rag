import math
from dataclasses import dataclass

from app.ingestion.parsers import SourceSpan

DEFAULT_SEPARATORS = ("\n\n", "\n", "。", "！", "？", ". ", " ")


@dataclass(frozen=True, slots=True)
class TextChunk:
    index: int
    content: str
    start_char: int
    end_char: int
    page_start: int | None
    page_end: int | None
    heading_path: tuple[str, ...]

    @property
    def character_count(self) -> int:
        return len(self.content)

    @property
    def estimated_token_count(self) -> int:
        return max(1, math.ceil(len(self.content) / 4))


class BoundaryAwareChunker:
    """Split text near natural boundaries while retaining stable source offsets."""

    def __init__(self, chunk_size: int, overlap: int) -> None:
        if chunk_size < 100:
            raise ValueError("chunk_size must be at least 100 characters")
        if overlap < 0 or overlap >= chunk_size:
            raise ValueError("overlap must be non-negative and smaller than chunk_size")
        self.chunk_size = chunk_size
        self.overlap = overlap

    def split(self, text: str, source_spans: tuple[SourceSpan, ...]) -> list[TextChunk]:
        chunks: list[TextChunk] = []
        start = 0
        text_length = len(text)
        while start < text_length:
            end = min(start + self.chunk_size, text_length)
            if end < text_length:
                end = self._find_boundary(text, start, end)

            content_start = start
            while content_start < end and text[content_start].isspace():
                content_start += 1
            content_end = end
            while content_end > content_start and text[content_end - 1].isspace():
                content_end -= 1

            if content_start < content_end:
                page_start, page_end, heading_path = self._source_location(
                    source_spans,
                    content_start,
                    content_end,
                )
                chunks.append(
                    TextChunk(
                        index=len(chunks),
                        content=text[content_start:content_end],
                        start_char=content_start,
                        end_char=content_end,
                        page_start=page_start,
                        page_end=page_end,
                        heading_path=heading_path,
                    )
                )

            if end >= text_length:
                break
            next_start = max(end - self.overlap, start + 1)
            start = next_start
        return chunks

    def _find_boundary(self, text: str, start: int, target_end: int) -> int:
        minimum = start + max(1, self.chunk_size // 2)
        for separator in DEFAULT_SEPARATORS:
            position = text.rfind(separator, minimum, target_end)
            if position >= minimum:
                return position + len(separator)
        return target_end

    @staticmethod
    def _source_location(
        spans: tuple[SourceSpan, ...],
        start: int,
        end: int,
    ) -> tuple[int | None, int | None, tuple[str, ...]]:
        overlapping = [
            span for span in spans if span.start_char < end and span.end_char > start
        ]
        pages = [span.page_number for span in overlapping if span.page_number is not None]
        heading_path = overlapping[0].heading_path if overlapping else ()
        return (
            min(pages) if pages else None,
            max(pages) if pages else None,
            heading_path,
        )

