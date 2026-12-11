import re

from fastapi import UploadFile
from pypdf import PdfReader


class PDFValidationError(ValueError):
    pass


def clean_pdf_text(text: str) -> str:
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\x00+", "", text)
    return text.strip()


async def extract_pdf_text(upload: UploadFile, max_size_mb: int) -> tuple[str, bytes]:
    filename = upload.filename or ""
    if not filename.lower().endswith(".pdf"):
        raise PDFValidationError("Only PDF files are accepted.")
    if upload.content_type not in ("application/pdf", "application/x-pdf"):
        raise PDFValidationError("The uploaded file is not a valid PDF.")

    data = await upload.read()
    if len(data) > max_size_mb * 1024 * 1024:
        raise PDFValidationError(f"The resume exceeds the {max_size_mb} MB size limit.")
    if len(data) < 5 or not data.startswith(b"%PDF-"):
        raise PDFValidationError("The file signature is not a valid PDF.")

    try:
        from io import BytesIO
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            raise PDFValidationError("Password-protected PDFs are not supported. Upload an unlocked PDF.")
        pages = [page.extract_text() or "" for page in reader.pages]
    except PDFValidationError:
        raise
    except Exception as exc:
        raise PDFValidationError("The PDF could not be parsed or may be corrupted.") from exc

    text = clean_pdf_text(" ".join(pages))
    if len(text) < 100:
        raise PDFValidationError("No meaningful text could be extracted. Upload a text-based PDF; scanned OCR resumes are not supported.")
    return text, data
