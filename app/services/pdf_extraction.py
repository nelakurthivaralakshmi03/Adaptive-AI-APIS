
import os
import pymupdf
import pytesseract

from PIL import Image


TESSERACT_PATH = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

if os.path.exists(TESSERACT_PATH):
    pytesseract.pytesseract.tesseract_cmd = TESSERACT_PATH


def extract_pdf_pages(pdf_path: str) -> dict:
    if not os.path.exists(pdf_path):
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    document = pymupdf.open(pdf_path)

    extracted_pages = []
    pages_with_text = 0
    ocr_pages = 0
    empty_pages = 0

    try:
        total_pages = len(document)

        for page_index, page in enumerate(document):
            page_number = page_index + 1

            text = page.get_text("text").strip()
            method = "text"

            # OCR fallback for scanned/image-only pages.
            if len(text) < 30:
                try:
                    pix = page.get_pixmap(
                        matrix=pymupdf.Matrix(2, 2),
                        alpha=False
                    )

                    image = Image.frombytes(
                        "RGB",
                        [pix.width, pix.height],
                        pix.samples
                    )

                    ocr_text = pytesseract.image_to_string(
                        image
                    ).strip()

                    if len(ocr_text) > len(text):
                        text = ocr_text
                        method = "ocr"

                except Exception as error:
                    print(
                        f"OCR failed on page {page_number}: {error}"
                    )

            if text:
                pages_with_text += 1

                if method == "ocr":
                    ocr_pages += 1
            else:
                empty_pages += 1

            extracted_pages.append({
                "page_number": page_number,
                "text": text,
                "has_text": bool(text),
                "extraction_method": method
            })

    finally:
        document.close()

    return {
        "file_name": os.path.basename(pdf_path),
        "total_pages": total_pages,
        "pages_with_text": pages_with_text,
        "ocr_pages": ocr_pages,
        "empty_pages": empty_pages,
        "extracted_pages": extracted_pages
    }
