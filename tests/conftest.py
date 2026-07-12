"""Fixtures compartilhadas: PDFs e imagens de teste gerados na hora."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image
from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


def make_pdf(path: Path, n_pages: int, label: str = "PG") -> Path:
    c = canvas.Canvas(str(path), pagesize=A4)
    for i in range(n_pages):
        c.drawString(100, 750, f"{label} {i + 1}")
        c.showPage()
    c.save()
    return path


@pytest.fixture
def pdf3(tmp_path: Path) -> Path:
    """PDF com 3 páginas."""
    return make_pdf(tmp_path / "doc3.pdf", 3, "A")


@pytest.fixture
def pdf2(tmp_path: Path) -> Path:
    """PDF com 2 páginas."""
    return make_pdf(tmp_path / "doc2.pdf", 2, "B")


@pytest.fixture
def logo_png(tmp_path: Path) -> Path:
    """Imagem PNG simples para logo/capa."""
    p = tmp_path / "logo.png"
    Image.new("RGB", (400, 200), (20, 105, 176)).save(p)
    return p


def _encrypt_pdf(tmp_path: Path, name: str, **encrypt_kwargs) -> Path:
    src = make_pdf(tmp_path / f"plain-{name}", 1, "SECRETO")
    reader = PdfReader(str(src))
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.encrypt(**encrypt_kwargs)
    out = tmp_path / name
    with open(out, "wb") as fh:
        writer.write(fh)
    return out


@pytest.fixture
def encrypted_pdf(tmp_path: Path) -> Path:
    """PDF com senha real em AES-256 (não abre com senha vazia).

    AES de propósito: exige a lib `cryptography` — o RC4 (default antigo)
    é puro Python e mascararia a ausência dessa dependência.
    """
    return _encrypt_pdf(
        tmp_path, "protegido.pdf", user_password="senha-forte", algorithm="AES-256"
    )


@pytest.fixture
def aes_locked_pdf(tmp_path: Path) -> Path:
    """PDF corporativo típico: 'bloqueado para edição' (senha de dono),
    mas ABRE sem senha de usuário. Deve funcionar normalmente no app."""
    return _encrypt_pdf(
        tmp_path, "bloqueado.pdf",
        user_password="", owner_password="dono", algorithm="AES-256",
    )


@pytest.fixture
def corrupt_pdf(tmp_path: Path) -> Path:
    """Arquivo com extensão .pdf mas conteúdo inválido."""
    p = tmp_path / "corrompido.pdf"
    p.write_bytes(b"isto nao e um pdf de verdade")
    return p
