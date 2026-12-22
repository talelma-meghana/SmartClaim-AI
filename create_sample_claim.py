"""Create a synthetic, non-customer claim document for demonstrations."""

from pathlib import Path

import pymupdf


def main():
    output = Path(__file__).resolve().parent / "data" / "sample_claim.pdf"
    output.parent.mkdir(parents=True, exist_ok=True)
    document = pymupdf.open()
    page = document.new_page()
    text = """SMARTCLAIM AI - SYNTHETIC CLAIM SUBMISSION

Claim Number: CLM-2026-0001
Policy Number: POL-2026-1001
Claimant: Rahul Sharma
Incident Type: Hospitalization
Incident Date: 15 October 2026
Requested Amount: Rs. 42,500

Description:
The claimant is submitting a sample hospitalization expense claim.
This synthetic document is for software demonstrations only.

This document is not a real insurance claim or customer record."""
    page.insert_textbox(pymupdf.Rect(55, 55, 540, 740), text, fontsize=12)
    document.save(output)
    document.close()
    print(f"Created {output}")


if __name__ == "__main__":
    main()
