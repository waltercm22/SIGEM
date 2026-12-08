from hashlib import sha256
from io import BytesIO
import re
import unicodedata

from flask import send_file
from pypdf import PdfReader
from werkzeug.utils import secure_filename


MAX_PDF = 10 * 1024 * 1024


def iter_pdf_text(pages, limit):
    for index in range(min(len(pages), limit)):
        yield pages[index].extract_text() or ""


def read_upload(upload, *, extract=False):
    filename = secure_filename(upload.filename or "")
    if not filename.lower().endswith(".pdf") or len(filename) > 130:
        raise ValueError("Elige un archivo .pdf con un nombre válido de hasta 130 caracteres.")
    payload = upload.stream.read(MAX_PDF + 1)
    if len(payload) > MAX_PDF:
        raise ValueError("El PDF supera el límite de 10 MB.")
    if not payload.startswith(b"%PDF-"):
        raise ValueError("El contenido no corresponde a un PDF.")
    try:
        reader = PdfReader(BytesIO(payload), strict=True)
        if reader.is_encrypted or not 1 <= len(reader.pages) <= 100:
            raise ValueError()
        parts = [text[:12000] for text in iter_pdf_text(reader.pages, 100)] if extract else []
        return filename, payload, sha256(payload).hexdigest(), " ".join(parts)
    except Exception as exc:
        raise ValueError("El PDF debe ser legible, sin cifrar y contener de 1 a 100 páginas.") from exc


def normalize(value):
    text = unicodedata.normalize("NFKD", value.casefold())
    return " ".join(re.findall(r"\w+", "".join(c for c in text if not unicodedata.combining(c))))


def matches(text, requirements):
    normalized = f" {normalize(text)} "
    return [bool(normalize(value)) and f" {normalize(value)} " in normalized for value in requirements]


def download(payload, filename, *, inline=False):
    response = send_file(BytesIO(payload), mimetype="application/pdf", as_attachment=not inline,
                         download_name=filename, max_age=0)
    response.headers["X-Content-Type-Options"] = "nosniff"
    if inline:
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    return response

