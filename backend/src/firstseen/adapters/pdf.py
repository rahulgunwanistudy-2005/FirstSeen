"""PDF reading: the text layer when there is one, a rendered page image when there is not."""

from __future__ import annotations

import io
from dataclasses import dataclass

MIN_TEXT_CHARS = 25
RENDER_SCALE = 2.0
MAX_PAGES = 20


@dataclass(frozen=True, slots=True)
class PdfPage:
    number: int
    text: str
    image_png: bytes | None

    @property
    def scanned(self) -> bool:
        return self.image_png is not None


class PdfError(ValueError):
    pass


def read_pdf(data: bytes) -> list[PdfPage]:
    import pdfplumber
    import pypdfium2

    pages: list[PdfPage] = []
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            texts = [(p.extract_text() or "") for p in pdf.pages[:MAX_PAGES]]
    except Exception as exc:  # pdfplumber raises many parser-specific types
        raise PdfError(f"unreadable PDF: {type(exc).__name__}") from exc

    doc = pypdfium2.PdfDocument(data)
    try:
        for index, text in enumerate(texts):
            if len(text.strip()) >= MIN_TEXT_CHARS:
                pages.append(PdfPage(number=index + 1, text=text, image_png=None))
                continue
            bitmap = doc[index].render(scale=RENDER_SCALE).to_pil()
            buffer = io.BytesIO()
            bitmap.save(buffer, format="PNG")
            pages.append(PdfPage(number=index + 1, text="", image_png=buffer.getvalue()))
    finally:
        doc.close()
    return pages
