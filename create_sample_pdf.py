
import fitz

# Create a new PDF document
document = fitz.open()

# Create first page
page = document.new_page()

# Sample insurance policy details
policy_text = """
SMARTCLAIM AI - SAMPLE INSURANCE POLICY

Policy Number: POL-2026-1001
Policy Holder: Rahul Sharma
Insurance Type: Health Insurance

Policy Period:
01 January 2026 to 31 December 2026

COVERAGE:

The policy covers eligible hospitalization expenses
up to Rs. 5,00,000.

WAITING PERIOD:

Pre-existing diseases are subject to a waiting period
of 36 months.

EXCLUSIONS:

1. Cosmetic procedures are not covered.
2. Non-medical expenses are excluded.

CLAIM DOCUMENTS:

1. Hospital bills
2. Discharge summary
3. Medical prescriptions
4. Valid policy details

IMPORTANT:

All claims are subject to policy terms and conditions.
Final claim decisions require authorized human review.
"""

# Insert text into the PDF page
page.insert_textbox(
    fitz.Rect(50, 50, 550, 750),
    policy_text,
    fontsize=12
)

# Save PDF inside data folder
document.save("data/sample_policy.pdf")

# Close PDF
document.close()

print("Sample insurance policy PDF created successfully!")
