import os
import pdfplumber
from PIL import Image
from docx import Document
from agent.telemetry import observe


class ExtractorAgent:
    """Extracts invoice text from PDF, DOCX, scanned image, and plain-text payloads."""

    @observe(name="Data Harvester Tool Execution")
    def data_harvester_tool(self, file_path: str) -> str:
        if not file_path or not os.path.exists(file_path):
            return ""

        lower = file_path.lower()
        if lower.endswith(".pdf"):
            with pdfplumber.open(file_path) as pdf:
                return "\n".join((page.extract_text() or "") for page in pdf.pages).strip()
        if lower.endswith(".docx"):
            doc = Document(file_path)
            return "\n".join(para.text for para in doc.paragraphs).strip()
        if lower.endswith((".png", ".jpg", ".jpeg")):
            import pytesseract
            return pytesseract.image_to_string(Image.open(file_path)).strip()

        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read().strip()
