"""PDF reading: the text layer when there is one, a rendered page image when there is not."""

from __future__ import annotations

import hashlib
import io

from firstseen.application.ports import PageContent

MIN_TEXT_CHARS = 25
RENDER_SCALE = 2.0
MAX_PAGES = 20


class PdfError(ValueError):
    pass


def read_pdf(data: bytes) -> list[PageContent]:
    import pdfplumber
    import pypdfium2

    pages: list[PageContent] = []
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            texts = [(p.extract_text() or "") for p in pdf.pages[:MAX_PAGES]]
    except Exception as exc:  # pdfplumber raises many parser-specific types
        raise PdfError(f"unreadable PDF: {type(exc).__name__}") from exc

    source = hashlib.sha256(data).hexdigest()
    doc = pypdfium2.PdfDocument(data)
    try:
        for index, text in enumerate(texts):
            if len(text.strip()) >= MIN_TEXT_CHARS:
                pages.append(PageContent(number=index + 1, text=text, image_png=None))
                continue
            bitmap = doc[index].render(scale=RENDER_SCALE).to_pil()
            buffer = io.BytesIO()
            bitmap.save(buffer, format="PNG")
            pages.append(
                PageContent(
                    number=index + 1,
                    text="",
                    image_png=buffer.getvalue(),
                    source_id=f"{source}-p{index + 1}-x{RENDER_SCALE}",
                )
            )
    finally:
        doc.close()
    return pages
