
from app.services.pdf_extraction import extract_pdf_pages

PDF_PATH = "uploads/CSM411/v1/CSM411_TEXTBOOK.pdf"

try:
    result = extract_pdf_pages(PDF_PATH)

    print("\nPDF EXTRACTION SUCCESSFUL")
    print("File:", result["file_name"])
    print("Total pages:", result["total_pages"])
    print("Pages with text:", result["pages_with_text"])
    print("Empty pages:", result["empty_pages"])

    print("\nFIRST PAGE CONTENT:")
    print(result["extracted_pages"][0]["text"][:2000])

except Exception as error:
    print("PDF EXTRACTION FAILED:", error)
