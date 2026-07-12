"""Operações de PDF: juntar, separar, girar/remover páginas, senha, compressão.

Todas as funções são puras (sem interface gráfica) para poderem ser testadas
e reutilizadas. Levantam exceções descritivas em caso de erro.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence

from pypdf import PasswordType, PdfReader, PdfWriter
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from app.core import naming

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp"}


class PdfError(Exception):
    """Erro de negócio previsível, com mensagem amigável para a interface."""


class OperationCancelled(Exception):
    """Levantada quando o usuário cancela uma operação em andamento."""


def _check_cancel(cancel, cleanup: list | None = None) -> None:
    """Se `cancel()` for verdadeiro, apaga arquivos parciais e aborta."""
    if cancel and cancel():
        for p in cleanup or []:
            try:
                Path(p).unlink()
            except OSError:
                pass
        raise OperationCancelled()


@dataclass
class PageSelection:
    """Um PDF com páginas escolhidas e giradas (edição por página).

    `pages` é uma lista de (índice_0based, rotação_graus). A ordem da lista é a
    ordem final; páginas removidas simplesmente não aparecem nela.
    """

    path: str
    pages: list[tuple[int, int]] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# Geração de páginas a partir de imagem (capa / folha com logo)
# --------------------------------------------------------------------------- #
def _image_page_bytes(image_path: Path, page_size=A4, margin: float = 48) -> bytes:
    """Cria um PDF de 1 página (A4) com a imagem centralizada e proporcional."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=page_size)
    page_w, page_h = page_size
    try:
        img = ImageReader(str(image_path))
        img_w, img_h = img.getSize()
    except Exception as exc:  # pragma: no cover - depende do arquivo real
        raise PdfError(f"Não foi possível ler a imagem '{image_path.name}': {exc}")

    max_w = page_w - 2 * margin
    max_h = page_h - 2 * margin
    scale = min(max_w / img_w, max_h / img_h)
    draw_w = img_w * scale
    draw_h = img_h * scale
    x = (page_w - draw_w) / 2
    y = (page_h - draw_h) / 2

    c.drawImage(img, x, y, width=draw_w, height=draw_h,
                preserveAspectRatio=True, mask="auto")
    c.showPage()
    c.save()
    buf.seek(0)
    return buf.read()


def _ensure_decrypted(reader: PdfReader, name: str) -> None:
    """Tenta senha vazia; se o PDF exigir senha real, erro amigável.

    Atenção: decrypt("") NÃO levanta exceção quando falha — retorna
    PasswordType.NOT_DECRYPTED. Sem esta checagem, a falha só apareceria
    depois, ao ler as páginas, como erro técnico incompreensível.
    """
    if not reader.is_encrypted:
        return
    try:
        result = reader.decrypt("")
    except Exception:
        result = PasswordType.NOT_DECRYPTED
    if result == PasswordType.NOT_DECRYPTED:
        raise PdfError(
            f"O arquivo '{name}' está protegido por senha. "
            "Remova a senha antes de usar."
        )


def _append_pages_from_pdf(writer: PdfWriter, pdf_path: Path) -> None:
    try:
        reader = PdfReader(str(pdf_path))
    except Exception as exc:
        raise PdfError(f"Arquivo PDF inválido ou corrompido: '{pdf_path.name}' ({exc})")
    _ensure_decrypted(reader, pdf_path.name)
    for page in reader.pages:
        writer.add_page(page)


def _append_image_as_page(writer: PdfWriter, image_path: Path) -> None:
    data = _image_page_bytes(image_path)
    reader = PdfReader(io.BytesIO(data))
    for page in reader.pages:
        writer.add_page(page)


def _append_any(writer: PdfWriter, path: Path) -> None:
    """Adiciona um PDF ou uma imagem (como página) ao writer."""
    path = Path(path)
    if not path.exists():
        raise PdfError(f"Arquivo não encontrado: {path}")
    ext = path.suffix.lower()
    if ext == ".pdf":
        _append_pages_from_pdf(writer, path)
    elif ext in IMAGE_EXT:
        _append_image_as_page(writer, path)
    else:
        raise PdfError(f"Formato não suportado: '{path.name}'")


# --------------------------------------------------------------------------- #
# Operação principal: juntar
# --------------------------------------------------------------------------- #
# Marcador de "página em branco" numa sequência de itens a juntar.
BLANK_PAGE = "__BLANK_PAGE__"

# A4 em pontos (unidade do PDF).
_A4_W_PT = 595.276
_A4_H_PT = 841.890


def merge_items(
    items: Sequence,
    output: Path,
    password: str | None = None,
    compress: bool = False,
    watermark: str | None = None,
    cancel=None,
) -> Path:
    """Junta uma sequência ordenada de itens num único PDF.

    Cada item é:
    - um caminho de PDF (str)  → todas as suas páginas;
    - um caminho de imagem (str, capa) → 1 página com a imagem;
    - o marcador BLANK_PAGE → 1 página em branco (separador);
    - um PageSelection → páginas escolhidas/giradas de um PDF.

    Opcionais: `password` protege o arquivo final; `compress` reduz o tamanho;
    `watermark` carimba um texto em diagonal em todas as páginas; `cancel` é um
    callable que, quando retorna True, aborta a operação.
    """
    real = [it for it in items if it != BLANK_PAGE]
    if not real:
        raise PdfError("Adicione ao menos um arquivo para juntar.")

    writer = PdfWriter()
    for it in items:
        _check_cancel(cancel)
        if it == BLANK_PAGE:
            writer.add_blank_page(width=_A4_W_PT, height=_A4_H_PT)
        elif isinstance(it, PageSelection):
            _append_selection(writer, it)
        else:
            _append_any(writer, Path(it))

    _check_cancel(cancel)
    if watermark:
        _apply_watermark(writer, watermark)
    if compress:
        _compress_writer(writer)
    if password:
        writer.encrypt(user_password=password, algorithm="AES-256")

    _check_cancel(cancel)
    return _write_pdf(writer, Path(output))


def _apply_watermark(writer: PdfWriter, text: str) -> None:
    """Carimba `text` em diagonal, cinza translúcido, sobre cada página."""
    for page in writer.pages:
        w = float(page.mediabox.width)
        h = float(page.mediabox.height)
        stamp = _watermark_page(text, w, h)
        try:
            page.merge_page(stamp)
        except Exception:
            continue


def _watermark_page(text: str, w: float, h: float):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(w, h))
    c.saveState()
    c.translate(w / 2, h / 2)
    c.rotate(45)
    font_size = max(int(min(w, h) * 0.09), 22)
    c.setFont("Helvetica-Bold", font_size)
    c.setFillColorRGB(0.5, 0.5, 0.5)
    try:
        c.setFillAlpha(0.13)
    except Exception:
        pass
    c.drawCentredString(0, 0, text)
    c.restoreState()
    c.showPage()
    c.save()
    buf.seek(0)
    return PdfReader(buf).pages[0]


def _append_selection(writer: PdfWriter, sel: PageSelection) -> None:
    """Adiciona páginas escolhidas de um PDF, aplicando rotação a cada uma."""
    reader = _reader(Path(sel.path))
    total = len(reader.pages)
    for idx, rot in sel.pages:
        if 0 <= idx < total:
            page = reader.pages[idx]
            if rot % 360:
                page.rotate(rot)
            writer.add_page(page)


def _compress_writer(writer: PdfWriter) -> None:
    """Reduz o tamanho: comprime os fluxos e reencoda imagens embutidas.

    Best-effort — falha em uma imagem nunca derruba a operação inteira.
    """
    try:
        writer.compress_identical_objects()
    except Exception:
        pass
    for page in writer.pages:
        try:
            page.compress_content_streams()
        except Exception:
            pass
        try:
            for img in page.images:
                try:
                    img.replace(img.image, quality=55)
                except Exception:
                    continue
        except Exception:
            continue


def _write_pdf(writer: PdfWriter, output: Path) -> Path:
    """Grava o PDF com erro amigável para disco cheio/sem permissão."""
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        with open(output, "wb") as fh:
            writer.write(fh)
    except OSError as exc:
        raise PdfError(f"Não foi possível salvar em '{output}': {exc}")
    return output


# --------------------------------------------------------------------------- #
# Separar / dividir
# --------------------------------------------------------------------------- #
def count_pages(pdf_path: Path) -> int:
    return len(_reader(pdf_path).pages)


def parse_ranges(text: str, max_page: int) -> list[tuple[int, int]]:
    """Converte '1-3,5,8-10' em [(1,3),(5,5),(8,10)] (1-indexado, inclusivo)."""
    ranges: list[tuple[int, int]] = []
    text = (text or "").strip()
    if not text:
        raise PdfError("Informe os intervalos de páginas (ex.: 1-3, 5, 8-10).")

    for chunk in text.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if "-" in chunk:
            a, _, b = chunk.partition("-")
            try:
                start, end = int(a), int(b)
            except ValueError:
                raise PdfError(f"Intervalo inválido: '{chunk}'")
        else:
            try:
                start = end = int(chunk)
            except ValueError:
                raise PdfError(f"Página inválida: '{chunk}'")
        if start < 1 or end < 1 or start > end or end > max_page:
            raise PdfError(
                f"Intervalo fora do documento (1 a {max_page}): '{chunk}'"
            )
        ranges.append((start, end))

    if not ranges:
        raise PdfError("Nenhum intervalo válido informado.")
    return ranges


def split_individual(
    pdf_path: Path, output_dir: Path, base_name: str, cancel=None
) -> list[Path]:
    """Gera um PDF por página. Nunca sobrescreve arquivos existentes."""
    reader = _reader(pdf_path)
    output_dir = Path(output_dir)
    results: list[Path] = []
    for i in range(len(reader.pages)):
        _check_cancel(cancel, results)
        writer = PdfWriter()
        writer.add_page(reader.pages[i])
        out = naming.unique_path(output_dir, f"{base_name}_pagina_{i + 1:03d}.pdf")
        results.append(_write_pdf(writer, out))
    return results


def split_by_ranges(
    pdf_path: Path,
    output_dir: Path,
    base_name: str,
    ranges: Iterable[tuple[int, int]],
    cancel=None,
) -> list[Path]:
    """Gera um PDF por intervalo. Nunca sobrescreve arquivos existentes."""
    reader = _reader(pdf_path)
    output_dir = Path(output_dir)
    results: list[Path] = []
    for idx, (start, end) in enumerate(ranges, start=1):
        _check_cancel(cancel, results)
        writer = PdfWriter()
        for i in range(start - 1, end):
            writer.add_page(reader.pages[i])
        out = naming.unique_path(
            output_dir, f"{base_name}_parte_{idx:02d}_pg{start}-{end}.pdf"
        )
        results.append(_write_pdf(writer, out))
    return results


def _reader(pdf_path: Path) -> PdfReader:
    try:
        reader = PdfReader(str(pdf_path))
    except Exception as exc:
        raise PdfError(f"Não foi possível abrir '{Path(pdf_path).name}': {exc}")
    _ensure_decrypted(reader, Path(pdf_path).name)
    return reader
