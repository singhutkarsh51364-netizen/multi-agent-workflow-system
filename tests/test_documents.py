import io

import pytest
from fpdf import FPDF
from pypdf import PdfReader, PdfWriter

from agentflow import documents, memory
from agentflow.documents import UnreadableFile


def make_pdf(*pages, password=None, owner_password=None) -> bytes:
    pdf = FPDF()
    pdf.set_font("Helvetica", size=12)
    for text in pages:
        pdf.add_page()
        if text:
            pdf.multi_cell(0, 8, text)
    data = bytes(pdf.output())
    if password is None and owner_password is None:
        return data
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(data)))
    writer.encrypt(password or "", owner_password, algorithm="AES-256")
    locked = io.BytesIO()
    writer.write(locked)
    return locked.getvalue()


def test_pdf_matches_name_their_page():
    data = make_pdf("Travel starts early", "Hotel budget is 4,000 rupees a night")
    assert str(documents.add_file("trip.PDF", data)) == "Added trip.PDF (2 pages)."
    match = memory.search_documents("hotel budget")[0]
    assert match.source == "trip.PDF, page 2"
    assert "4,000 rupees" in match.text


def test_pages_without_text_are_reported():
    added = documents.add_file("trip.pdf", make_pdf("Hotel budget", ""))
    assert str(added).endswith("1 had no text, so the agents can't search them.")


def test_text_files_have_no_page():
    documents.add_file("notes.md", "\ufeffHotel budget".encode())
    match = memory.search_documents("hotel budget")[0]
    assert (match.source, match.text) == ("notes.md", "Hotel budget")


def test_pdf_that_only_limits_printing_can_be_read():
    documents.add_file("trip.pdf", make_pdf("Hotel budget", owner_password="secret"))
    assert memory.search_documents("hotel budget")


@pytest.mark.parametrize(
    ("name", "data", "reason"),
    [
        ("scan.pdf", make_pdf(""), "scan"),
        ("locked.pdf", make_pdf("Hotel budget", password="secret"), "password"),
        ("broken.pdf", b"not a pdf", "damaged"),
        ("cut.pdf", make_pdf("Hotel budget")[:300], "damaged"),
        ("none.pdf", b"", "damaged"),
        ("empty.txt", b" \n", "no text"),
        ("photo.png", b"x", "Use a .txt, .md or .pdf file"),
    ],
)
def test_unreadable_files_say_why_and_keep_the_old_version(name, data, reason):
    memory.add_document(name, ["Hotel budget, old version"])
    with pytest.raises(UnreadableFile, match=reason):
        documents.add_file(name, data)
    assert memory.search_documents("hotel budget")[0].text == "Hotel budget, old version"


def test_long_documents_are_stored_whole(monkeypatch):
    monkeypatch.setattr(memory, "BATCH_SIZE", 2)
    memory.add_document("book.pdf", [f"Chapter number{n}" for n in range(5)], numbered=True)
    assert memory.search_documents("number4")[0].source == "book.pdf, page 5"
