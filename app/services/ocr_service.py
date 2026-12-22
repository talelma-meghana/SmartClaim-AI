"""OCR fallback using PyMuPDF's Tesseract bridge."""

import logging
import os

import pymupdf

logger = logging.getLogger(__name__)


def extract_with_ocr(pdf_bytes, language="eng"):
    """Return page text for image PDFs; requires Tesseract installed locally."""
    document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    results = []
    try:
        for number, page in enumerate(document, 1):
            try:
                text_page = page.get_textpage_ocr(language=language, dpi=200,
                                                  full=True, tessdata=os.getenv("TESSDATA_PREFIX"))
                text = page.get_text(textpage=text_page).strip()
            except Exception as exc:
                logger.exception("OCR failed on PDF page %d", number)
                raise RuntimeError("OCR needs Tesseract OCR installed and configured (TESSDATA_PREFIX).") from exc
            results.append({"page": number, "text": text})
    finally:
        document.close()
    return results
