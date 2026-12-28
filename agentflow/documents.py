"""Reads the files people add: text, Markdown and PDF."""

import io
from dataclasses import dataclass
from pathlib import PurePath

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from agentflow import memory
from agentflow.errors import UserError

FILE_TYPES = ["txt", "md", "pdf"]


class UnreadableFile(UserError):
    """The file can't be used. The message says why, in words for the person who added it."""


@dataclass
class Added:
    name: str
    pages: int  # 0 for files that have no pages
    empty_pages: int

    def __str__(self) -> str:
        if not self.pages:
            return f"Added {self.name}."
        text = f"Added {self.name} ({self.pages} page{'s' if self.pages > 1 else ''})."
        if self.empty_pages:
            text += f" {self.empty_pages} had no text, so the agents can't search them."
        return text


def add_file(name: str, data: bytes, workspace_id: str = "", user_id: str = "") -> Added:
    """Read a file and store its text for the agents to search."""
    file_type = PurePath(name).suffix.lower().lstrip(".")
    if file_type not in FILE_TYPES:
        raise UnreadableFile(f"{name} was not added. Use a .txt, .md or .pdf file.")

    is_pdf = file_type == "pdf"
    pages = _read_pdf(name, data) if is_pdf else [data.decode("utf-8-sig", errors="replace")]
    empty = sum(not page.strip() for page in pages)
    if empty == len(pages):
        reason = "It may be a scan, which is only a picture of text." if is_pdf else ""
        raise UnreadableFile(f"{name} was not added, because it has no text. {reason}".strip())

    memory.add_document(name, pages, workspace_id, added_by=user_id, numbered=is_pdf)
    return Added(name, pages=len(pages) if is_pdf else 0, empty_pages=empty)


def _read_pdf(name: str, data: bytes) -> list[str]:
    try:
        reader = PdfReader(io.BytesIO(data))
        # Some PDFs only limit printing or copying, and open with an empty password.
        if reader.is_encrypted and not reader.decrypt(""):
            raise UnreadableFile(f"{name} was not added, because it needs a password.")
        return [_clean(page.extract_text()) for page in reader.pages]
    except UnreadableFile:
        raise
    # Damaged files can also break pypdf in ways it doesn't wrap in its own error.
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError, IndexError) as error:
        raise UnreadableFile(f"{name} was not added, because the PDF is damaged.") from error


def _clean(text: str) -> str:
    """Drop characters that some PDF fonts produce and that databases refuse."""
    return text.replace("\x00", "").encode("utf-8", errors="ignore").decode("utf-8")
