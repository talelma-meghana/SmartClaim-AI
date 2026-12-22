
"""PDF validation and page-aware text extraction."""

import pymupdf as fitz
import os

MAX_UPLOAD_MB = max(1, int(os.getenv("MAX_UPLOAD_MB", "10")))
MAX_PDF_BYTES = MAX_UPLOAD_MB * 1024 * 1024
MAX_PDF_PAGES = 200


class PDFProcessingError(ValueError):
    """Raised for invalid or unsupported PDF input."""


def validate_pdf(pdf_bytes: bytes, *, max_bytes: int = MAX_PDF_BYTES) -> None:
    if not pdf_bytes:
        raise PDFProcessingError("Uploaded PDF is empty.")
    if len(pdf_bytes) > max_bytes:
        raise PDFProcessingError(f"PDF exceeds the {MAX_UPLOAD_MB} MB upload limit.")
    if not pdf_bytes.startswith(b"%PDF-"):
        raise PDFProcessingError("File is not a valid PDF.")


def extract_text_from_pdf(pdf_bytes):
    """
    Extract text from an uploaded PDF document.
    """

    validate_pdf(pdf_bytes)
    try:
        document = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        raise PDFProcessingError("Could not read the PDF. It may be damaged or encrypted.") from exc

    if len(document) > MAX_PDF_PAGES:
        document.close()
        raise PDFProcessingError(f"PDF exceeds the {MAX_PDF_PAGES}-page limit.")

    extracted_pages = []

    try:
        # Read every page of the PDF
        for page_number, page in enumerate(document, start=1):

            # Extract text from the current page
            text = page.get_text("text")

            extracted_pages.append({
                "page": page_number,
                "text": text.strip()
            })

    finally:
        document.close()

    return extracted_pages
