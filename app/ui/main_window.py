"""Janela principal do JuntaPDF (PySide6).

Threading (desenho intencional — ver testes em tests/test_ui.py):

    _do_merge/_do_split ──> _run(fn, ...)
        │ cria Worker + QThread
        │ conecta worker.finished/failed a MÉTODOS BOUND da janela
        │   (bound method de QObject = entrega ENFILEIRADA na main thread;
        │    um lambda aqui rodaria na WORKER thread — bug clássico do Qt)
        ▼
    Worker.run (worker thread) ── finished(result) ──> _on_worker_finished (main)
                               └─ failed(msg)      ──> _on_worker_failed  (main)
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (
    Qt,
    QObject,
    QRect,
    QRectF,
    QSettings,
    QSize,
    QStandardPaths,
    QThread,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QImage,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QShortcut,
    QTransform,
)
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QStatusBar,
    QStyle,
    QStyledItemDelegate,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app import __app_name__, __version__
from app.core import naming, pdf_ops

log = logging.getLogger(__name__)

# Extensões de imagem vêm do core (fonte única) para os filtros ficarem
# sempre consistentes com o que merge_pdfs de fato aceita.
_IMG_GLOBS = " ".join(f"*{ext}" for ext in sorted(pdf_ops.IMAGE_EXT))
IMAGE_FILTER = f"Imagens ({_IMG_GLOBS})"
PDF_FILTER = "Documentos PDF (*.pdf)"
INPUT_FILTER = f"PDF e imagens (*.pdf {_IMG_GLOBS})"

STYLE = """
QMainWindow, QWidget#root { background: #eef1f6; }

/* Cabeçalho com identidade da marca */
QFrame#header { background: #12467a; }
QLabel#brand { color: #ffffff; font-size: 20px; font-weight: 700; }
QLabel#brandDot { color: #6fb1ea; font-size: 20px; font-weight: 700; }
QLabel#tagline { color: #b9d3ec; font-size: 12px; }

/* Abas */
QTabWidget::pane { border: 1px solid #dbe1ea; border-radius: 10px; background: #ffffff; top: -1px; }
QTabBar::tab {
    padding: 10px 22px; margin-right: 4px; background: transparent;
    border: none; border-bottom: 2px solid transparent; color: #5a6675; font-size: 13px;
}
QTabBar::tab:hover { color: #12467a; }
QTabBar::tab:selected { color: #12467a; font-weight: 700; border-bottom: 2px solid #1769b0; }

/* Cartões (group boxes) */
QGroupBox {
    font-weight: 700; color: #35414f; border: 1px solid #e3e8ef;
    border-radius: 10px; margin-top: 14px; padding: 16px 14px 14px 14px;
    background: #ffffff;
}
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 6px; }

/* Botões — hierarquia: primary (azul), cta (verde), secondary (contorno), danger (contorno vermelho) */
QPushButton {
    background: #1769b0; color: #ffffff; border: none; border-radius: 8px;
    padding: 9px 16px; font-weight: 600; font-size: 13px;
}
QPushButton:hover { background: #135a99; }
QPushButton:pressed { background: #0f4a80; }
QPushButton:disabled { background: #c3ccd8; color: #eef1f6; }

QPushButton#cta {
    background: #1f9d57; padding: 13px 16px; font-size: 15px; border-radius: 10px;
}
QPushButton#cta:hover { background: #198049; }
QPushButton#cta:pressed { background: #14663a; }
QPushButton#cta:disabled { background: #c3ccd8; }

QPushButton#secondary {
    background: #ffffff; color: #35414f; border: 1px solid #cfd7e2;
}
QPushButton#secondary:hover { background: #f3f6fa; border-color: #1769b0; color: #12467a; }

QPushButton#danger {
    background: #ffffff; color: #c0392b; border: 1px solid #e6b8b2;
}
QPushButton#danger:hover { background: #fbeeec; border-color: #c0392b; }

/* Grade de miniaturas — os cartões são pintados pelo _CardDelegate */
QListWidget {
    border: 1px solid #dbe1ea; border-radius: 10px; background: #f2f4f8; padding: 6px;
}
QListWidget::item { border: none; background: transparent; }

/* Campos */
QLineEdit, QComboBox, QSpinBox {
    border: 1px solid #cfd7e2; border-radius: 8px; padding: 8px 10px;
    background: #ffffff; selection-background-color: #1769b0;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus { border: 1px solid #1769b0; }
QLineEdit:read-only { background: #f5f7fa; color: #55616f; }
QLineEdit:disabled { background: #f0f2f6; color: #a9b2be; }

/* Rádios e checkboxes */
QRadioButton, QCheckBox { color: #35414f; spacing: 8px; padding: 3px 0; }
QRadioButton::indicator, QCheckBox::indicator { width: 18px; height: 18px; }

/* Progresso */
QProgressBar { border: none; border-radius: 6px; background: #dfe5ee; text-align: center; height: 8px; }
QProgressBar::chunk { background: #1769b0; border-radius: 6px; }
"""


# --------------------------------------------------------------------------- #
# Trabalho pesado em thread separada para não travar a interface
# --------------------------------------------------------------------------- #
class Worker(QObject):
    finished = Signal(object)   # resultado (Path ou list[Path])
    failed = Signal(str)        # mensagem de erro
    cancelled = Signal()        # usuário cancelou

    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self._fn = fn
        self._args = args
        self._kwargs = kwargs

    def run(self):
        try:
            result = self._fn(*self._args, **self._kwargs)
            self.finished.emit(result)
        except pdf_ops.OperationCancelled:
            log.info("Operação cancelada pelo usuário")
            self.cancelled.emit()
        except pdf_ops.PdfError as exc:
            log.warning("Operação falhou: %s", exc)
            self.failed.emit(str(exc))
        except Exception as exc:  # rede de segurança
            log.exception("Erro inesperado no worker")
            self.failed.emit(f"Erro inesperado: {exc}")


class _CardDelegate(QStyledItemDelegate):
    """Pinta cada arquivo como um cartão: miniatura + nome (elipsado).

    Feito à mão para garantir que o nome sempre apareça sob a miniatura —
    o modo ícone padrão corta o nome quando a miniatura é alta.
    """

    CARD = QSize(150, 202)
    THUMB = QSize(120, 150)
    NAME_H = 34

    def sizeHint(self, option, index):  # noqa: N802
        return self.CARD

    @staticmethod
    def card_rect(option_rect: QRect) -> QRect:
        return option_rect.adjusted(4, 4, -4, -4)

    @staticmethod
    def close_rect(card: QRect) -> QRect:
        """Área clicável do botão × (canto superior direito da telinha)."""
        s = 20
        return QRect(card.right() - s - 5, card.top() + 5, s, s)

    def paint(self, painter: QPainter, option, index) -> None:  # noqa: N802
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.card_rect(option.rect)
        selected = bool(option.state & QStyle.State_Selected)
        hover = bool(option.state & QStyle.State_MouseOver)

        # --- Cartão ---
        painter.setBrush(QColor("#eef5fc" if selected else "#ffffff"))
        if selected:
            painter.setPen(QColor("#1769b0"))
        elif hover:
            painter.setPen(QColor("#9dc0e2"))
        else:
            painter.setPen(QColor("#e6ebf2"))
        painter.drawRoundedRect(rect, 10, 10)

        # --- Conteúdo específico (branco ou miniatura) ---
        self._paint_content(painter, option, index, rect, selected)

        # --- Número de ordem (canto sup. esq.) e botão × (canto sup. dir.) ---
        num = str(index.row() + 1)
        fm = painter.fontMetrics()
        nw = max(fm.horizontalAdvance(num) + 12, 20)
        num_rect = QRect(rect.left() + 5, rect.top() + 5, nw, 20)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(18, 70, 122, 235))
        painter.drawRoundedRect(num_rect, 9, 9)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(num_rect, Qt.AlignCenter, num)

        close = self.close_rect(rect)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(192, 57, 43, 235) if hover else QColor(150, 160, 172, 210))
        painter.drawEllipse(close)
        pen = QPen(QColor("#ffffff"))
        pen.setWidth(2)
        painter.setPen(pen)
        m = 6
        painter.drawLine(close.left() + m, close.top() + m, close.right() - m, close.bottom() - m)
        painter.drawLine(close.left() + m, close.bottom() - m, close.right() - m, close.top() + m)
        painter.restore()

    def _paint_name(self, painter, index, rect, selected) -> None:
        name = index.data(Qt.DisplayRole) or ""
        painter.setPen(QColor("#12467a" if selected else "#48566a"))
        fm = painter.fontMetrics()
        elided = fm.elidedText(name, Qt.ElideMiddle, rect.width() - 14)
        name_rect = QRect(
            rect.x() + 7, rect.bottom() - self.NAME_H, rect.width() - 14, self.NAME_H
        )
        painter.drawText(name_rect, Qt.AlignHCenter | Qt.AlignVCenter, elided)

    def _paint_content(self, painter, option, index, rect, selected) -> None:
        # --- Miniatura ainda carregando: folha cinza com "carregando…" ---
        if index.data(ROLE_LOADING):
            tw, th = 104, 148
            x = rect.x() + (rect.width() - tw) // 2
            y = rect.y() + 12
            thumb = QRect(x, y, tw, th)
            painter.setBrush(QColor("#eef1f6"))
            painter.setPen(QColor("#dce3ec"))
            painter.drawRoundedRect(thumb, 5, 5)
            painter.setPen(QColor("#9aa6b4"))
            painter.drawText(thumb, Qt.AlignCenter, "carregando…")
            self._paint_name(painter, index, rect, selected)
            return

        # --- Página em branco (separador): folha tracejada, sem miniatura ---
        if index.data(ROLE_PATH) == pdf_ops.BLANK_PAGE:
            tw, th = 104, 148
            x = rect.x() + (rect.width() - tw) // 2
            y = rect.y() + 12
            thumb = QRect(x, y, tw, th)
            painter.setBrush(QColor("#fbfcfe"))
            pen = QPen(QColor("#b6c2d1"))
            pen.setStyle(Qt.DashLine)
            painter.setPen(pen)
            painter.drawRoundedRect(thumb, 5, 5)
            painter.setPen(QColor("#9aa6b4"))
            painter.drawText(thumb, Qt.AlignCenter, "em branco")
            name = index.data(Qt.DisplayRole) or ""
            painter.setPen(QColor("#12467a" if selected else "#48566a"))
            name_rect = QRect(
                rect.x() + 7, rect.bottom() - self.NAME_H, rect.width() - 14, self.NAME_H
            )
            painter.drawText(name_rect, Qt.AlignHCenter | Qt.AlignVCenter, name)
            return

        # --- Miniatura, com sombra sutil e cantos arredondados ---
        icon = index.data(Qt.DecorationRole)
        pix = icon.pixmap(self.THUMB) if icon is not None else None
        if pix is not None and not pix.isNull():
            x = rect.x() + (rect.width() - pix.width()) // 2
            y = rect.y() + 12
            thumb = QRect(x, y, pix.width(), pix.height())

            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(20, 40, 70, 32))  # sombra difusa
            painter.drawRoundedRect(thumb.translated(0, 3).adjusted(-1, 0, 1, 1), 6, 6)

            path = QPainterPath()
            path.addRoundedRect(QRectF(thumb), 5, 5)
            painter.setClipPath(path)
            painter.drawPixmap(x, y, pix)
            painter.setClipping(False)

            painter.setPen(QColor("#d3dbe6"))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(thumb, 5, 5)

            # Selo com o nº de páginas (só para PDFs).
            pages = index.data(ROLE_PAGES) or 0
            if pages:
                label = f"{pages} pág" if pages > 1 else "1 pág"
                fm = painter.fontMetrics()
                bw = fm.horizontalAdvance(label) + 14
                bh = 18
                bx = thumb.right() - bw - 5
                by = thumb.bottom() - bh - 5
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(18, 70, 122, 225))
                painter.drawRoundedRect(QRect(bx, by, bw, bh), 9, 9)
                painter.setPen(QColor("#ffffff"))
                painter.drawText(QRect(bx, by, bw, bh), Qt.AlignCenter, label)

        # --- Nome do arquivo, encurtado com elipse no meio ---
        name = index.data(Qt.DisplayRole) or ""
        painter.setPen(QColor("#12467a" if selected else "#48566a"))
        fm = painter.fontMetrics()
        elided = fm.elidedText(name, Qt.ElideMiddle, rect.width() - 14)
        name_rect = QRect(
            rect.x() + 7, rect.bottom() - self.NAME_H, rect.width() - 14, self.NAME_H
        )
        painter.drawText(name_rect, Qt.AlignHCenter | Qt.AlignVCenter, elided)


class FileListWidget(QListWidget):
    """Grade de miniaturas: cada arquivo é uma 'telinha' com a cara dele.

    Modo ícone (várias telinhas lado a lado, quebrando linha), reordenável
    arrastando, e aceita soltar arquivos do Explorer.
    """

    ACCEPTED_EXT = {".pdf"} | pdf_ops.IMAGE_EXT
    THUMB = QSize(120, 150)

    def __init__(self) -> None:
        super().__init__()
        self.setViewMode(QListWidget.IconMode)
        self.setIconSize(self.THUMB)
        self.setItemDelegate(_CardDelegate(self))  # cartão pintado à mão
        self.setGridSize(QSize(160, 210))
        self.setResizeMode(QListWidget.Adjust)   # reflui ao redimensionar
        self.setMovement(QListWidget.Static)      # reordena via drag interno
        self.setFlow(QListWidget.LeftToRight)
        self.setWrapping(True)
        self.setSpacing(8)
        self.setUniformItemSizes(True)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setDropIndicatorShown(True)
        self.setDefaultDropAction(Qt.MoveAction)

        # Miniaturas geram em segundo plano: a telinha aparece na hora com
        # "carregando…" e um timer renderiza uma por vez, sem travar a UI.
        self._thumb_timer = QTimer(self)
        self._thumb_timer.setInterval(0)  # roda quando a fila de eventos respira
        self._thumb_timer.timeout.connect(self._render_next_thumb)

    def add_file(self, path: str) -> None:
        item = QListWidgetItem(Path(path).name)
        item.setData(ROLE_PATH, str(path))
        item.setData(ROLE_PAGES, 0)
        item.setData(ROLE_LOADING, True)   # miniatura vem depois
        item.setToolTip(str(path))
        item.setTextAlignment(Qt.AlignHCenter | Qt.AlignTop)
        item.setIcon(self.style().standardIcon(QStyle.SP_FileIcon))
        self._insert_after_current(item)
        if not self._thumb_timer.isActive():
            self._thumb_timer.start()

    def _render_next_thumb(self) -> None:
        """Renderiza a próxima miniatura pendente (uma por tick do timer)."""
        for i in range(self.count()):
            item = self.item(i)
            if item.data(ROLE_LOADING):
                thumb, pages = render_thumbnail(str(item.data(ROLE_PATH)))
                item.setData(ROLE_PAGES, pages)
                item.setData(ROLE_LOADING, False)
                if thumb is not None:
                    item.setIcon(thumb)
                self.viewport().update()
                return  # uma por vez — deixa a interface respirar
        self._thumb_timer.stop()

    def add_blank_page(self) -> None:
        """Insere uma telinha de 'página em branco' (separador)."""
        item = QListWidgetItem("Página em branco")
        item.setData(ROLE_PATH, pdf_ops.BLANK_PAGE)
        item.setData(ROLE_PAGES, 0)
        item.setToolTip("Página em branco — separa um documento do outro")
        item.setTextAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self._insert_after_current(item)

    def _insert_after_current(self, item: QListWidgetItem) -> None:
        """Adiciona logo após a telinha selecionada (ou no fim, se nenhuma)."""
        row = self.currentRow()
        if row < 0:
            self.addItem(item)
        else:
            self.insertItem(row + 1, item)
        self.setCurrentItem(item)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        # Clique no × da telinha remove aquele item direto.
        pos = event.position().toPoint()
        idx = self.indexAt(pos)
        if idx.isValid():
            card = _CardDelegate.card_rect(self.visualRect(idx))
            if _CardDelegate.close_rect(card).contains(pos):
                self.takeItem(idx.row())
                return
        super().mousePressEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        # Delete remove as telinhas selecionadas.
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            for item in self.selectedItems():
                self.takeItem(self.row(item))
            return
        super().keyPressEvent(event)

    def items_for_merge(self) -> list:
        """Sequência para pdf_ops.merge_items: caminhos, BLANK e PageSelection."""
        result = []
        for i in range(self.count()):
            it = self.item(i)
            path = it.data(ROLE_PATH)
            spec = it.data(ROLE_PAGESPEC)
            if path == pdf_ops.BLANK_PAGE:
                result.append(pdf_ops.BLANK_PAGE)
            elif spec:
                result.append(
                    pdf_ops.PageSelection(path, [tuple(x) for x in spec])
                )
            else:
                result.append(path)
        return result

    def reverse_order(self) -> None:
        n = self.count()
        items = [self.takeItem(0) for _ in range(n)]
        for it in reversed(items):
            self.addItem(it)

    def apply_page_spec(self, item: QListWidgetItem, spec: list) -> None:
        """Guarda a edição de páginas e atualiza a miniatura/contagem."""
        item.setData(ROLE_PAGESPEC, spec)
        item.setData(ROLE_PAGES, len(spec))
        item.setData(ROLE_LOADING, False)
        if spec:
            idx, rot = spec[0]
            thumb = render_page_thumbnail(item.data(ROLE_PATH), idx, rot)
            if thumb is not None:
                item.setIcon(thumb)
        self.viewport().update()

    # Dois gestos: soltar arquivos do Explorer (URLs) e reordenar as telinhas
    # arrastando com o mouse (movimento interno). Cada um segue seu caminho.
    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls() or event.source() is self:
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls() or event.source() is self:
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            added = False
            for url in event.mimeData().urls():
                p = Path(url.toLocalFile())
                if p.is_file() and p.suffix.lower() in self.ACCEPTED_EXT:
                    self.add_file(str(p))
                    added = True
            if added:
                event.acceptProposedAction()
            return
        if event.source() is self:
            self._reorder_drop(event)
            return
        super().dropEvent(event)

    def _reorder_drop(self, event) -> None:
        """Reordena as telinhas selecionadas para a posição do mouse.

        Faço a reinserção manual porque o modo ícone do Qt largaria o item
        numa posição livre (x,y) em vez de recolocar na sequência.
        """
        drop_row = self._drop_row(event.position().toPoint())
        rows = sorted(i.row() for i in self.selectedIndexes())
        if self.move_rows(rows, drop_row):
            event.acceptProposedAction()

    def move_rows(self, rows: list[int], drop_row: int) -> bool:
        """Move as linhas `rows` para `drop_row`, preservando a ordem. Testável."""
        if not rows:
            return False
        taken = [self.takeItem(r) for r in reversed(rows)]
        taken.reverse()
        drop_row -= sum(1 for r in rows if r < drop_row)
        drop_row = max(0, min(drop_row, self.count()))
        for offset, item in enumerate(taken):
            self.insertItem(drop_row + offset, item)
        self.clearSelection()
        for offset in range(len(taken)):
            self.item(drop_row + offset).setSelected(True)
        self.setCurrentRow(drop_row)
        return True

    def order(self) -> list[str]:
        """Ordem atual dos caminhos (para verificação em teste)."""
        return [self.item(i).data(ROLE_PATH) for i in range(self.count())]

    def _drop_row(self, pos) -> int:
        """Índice de inserção a partir do ponto onde o mouse soltou."""
        idx = self.indexAt(pos)
        if not idx.isValid():
            return self.count()
        rect = self.visualRect(idx)
        row = idx.row()
        # Soltou na metade direita da telinha → insere depois dela.
        if pos.x() > rect.center().x():
            row += 1
        return row

    def paintEvent(self, event) -> None:  # noqa: N802
        """Estado vazio: caixa em branco não convida à ação (Rams, princípio 1).

        Desenha uma dica centralizada quando não há arquivos, em vez de deixar
        um retângulo branco vazio que o usuário não sabe o que fazer com ele.
        """
        super().paintEvent(event)
        if self.count() > 0:
            return
        rect = self.viewport().rect()
        painter = QPainter(self.viewport())

        # Ícone grande e esmaecido acima do texto — deixa o vazio acolhedor.
        icon = self.style().standardIcon(QStyle.SP_FileDialogNewFolder)
        pix = icon.pixmap(52, 52)
        painter.setOpacity(0.35)
        painter.drawPixmap(
            rect.center().x() - 26, rect.center().y() - 70, pix
        )
        painter.setOpacity(1.0)

        painter.setPen(QColor("#8a94a1"))
        font = painter.font()
        font.setPointSize(font.pointSize() + 1)
        painter.setFont(font)
        text_rect = rect.adjusted(0, 20, 0, 0)
        painter.drawText(
            text_rect,
            Qt.AlignCenter,
            "Nenhum arquivo ainda.\n\n"
            "Arraste PDFs ou imagens aqui,\n"
            'ou clique em "Adicionar arquivos".',
        )
        painter.end()


def render_thumbnail(
    path: str, width: int = 132, height: int = 168
) -> tuple[QPixmap | None, int]:
    """Miniatura de um arquivo: 1ª página do PDF, ou a própria imagem.

    Retorna (pixmap, nº de páginas). pixmap é None se não der para renderizar
    (aí a lista usa um ícone genérico); nº de páginas é 0 para imagens.
    """
    p = Path(path)
    ext = p.suffix.lower()
    pm: QPixmap | None = None
    pages = 0
    try:
        if ext == ".pdf":
            doc = QPdfDocument()
            doc.load(str(path))
            if doc.status() == QPdfDocument.Status.Ready and doc.pageCount() > 0:
                pages = doc.pageCount()
                size = doc.pagePointSize(0)
                ratio = (size.height() / size.width()) if size.width() else 1.414
                img = doc.render(0, QSize(width, int(width * ratio)))
                pm = QPixmap.fromImage(img)
            doc.close()
        elif ext in pdf_ops.IMAGE_EXT:
            img = QImage(str(path))
            if not img.isNull():
                pm = QPixmap.fromImage(img)
    except Exception:  # miniatura é opcional; nunca deve derrubar o app
        pm = None
    if pm is None or pm.isNull():
        return None, pages
    scaled = pm.scaled(width, height, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return scaled, pages


# Papéis de dado extra guardados em cada item da grade.
ROLE_PATH = Qt.UserRole            # caminho do arquivo, OU pdf_ops.BLANK_PAGE
ROLE_PAGES = Qt.UserRole + 1       # nº de páginas (0 = imagem / em branco)
ROLE_PAGESPEC = Qt.UserRole + 2    # None (PDF inteiro) OU list[(idx, rotação)]
ROLE_LOADING = Qt.UserRole + 3     # True enquanto a miniatura não foi gerada


def render_pdf_page(
    doc: QPdfDocument, index: int, rotation: int, width: int
) -> QPixmap:
    """Renderiza uma página do PDF já aberto, aplicando a rotação do usuário."""
    size = doc.pagePointSize(index)
    ratio = (size.height() / size.width()) if size.width() else 1.414
    img = doc.render(index, QSize(width, int(width * ratio)))
    pix = QPixmap.fromImage(img)
    if rotation % 360:
        pix = pix.transformed(QTransform().rotate(rotation), Qt.SmoothTransformation)
    return pix


def render_page_thumbnail(
    path: str, page_index: int, rotation: int, width: int = 120, height: int = 150
) -> QPixmap | None:
    """Miniatura de uma página específica de um PDF, com a rotação aplicada."""
    try:
        doc = QPdfDocument()
        doc.load(str(path))
        if doc.status() != QPdfDocument.Status.Ready or page_index >= doc.pageCount():
            doc.close()
            return None
        pix = render_pdf_page(doc, page_index, rotation, width)
        doc.close()
    except Exception:
        return None
    return pix.scaled(width, height, Qt.KeepAspectRatio, Qt.SmoothTransformation)


class _PageLabel(QLabel):
    """Rótulo de uma página: reescala o pixmap à própria largura, sozinho.

    Assim o preview preenche o painel em qualquer timing de layout e ao
    arrastar o divisor — sem depender de medir a largura no momento certo.
    """

    def __init__(self, image: QImage) -> None:
        super().__init__()
        self._src = image
        self.setAlignment(Qt.AlignCenter)
        self.setStyleSheet("background:#ffffff; border:1px solid #d9e0ea;")
        self.setMinimumWidth(1)
        self._apply()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._apply()

    def _apply(self) -> None:
        if self._src is None or self._src.isNull():
            return
        w = min(max(self.width() - 2, 60), self._src.width())
        pix = QPixmap.fromImage(self._src).scaledToWidth(w, Qt.SmoothTransformation)
        # Altura fixa ao conteúdo quebra o laço largura↔altura do layout.
        self.setFixedHeight(pix.height())
        self.setPixmap(pix)


class PdfPreview(QWidget):
    """Painel de pré-visualização: renderiza as páginas do PDF (ou a imagem).

    Renderiza cada página com QPdfDocument.render() — síncrono e confiável —
    numa coluna rolável de miniaturas. Guarda as imagens originais para
    reescalar ao arrastar o divisor, sem re-renderizar o PDF.
    """

    MAX_PAGES = 25  # limite de páginas renderizadas no preview (evita travar)
    RENDER_W = 720  # resolução base de render; o QLabel reescala à largura

    def __init__(self) -> None:
        super().__init__()
        self._current = None
        self._doc = QPdfDocument(self)
        self._images: list[QImage] = []   # páginas/imagem originais
        self._labels: list[QLabel] = []

        self._pages_host = QWidget()
        self._pages_lay = QVBoxLayout(self._pages_host)
        self._pages_lay.setContentsMargins(14, 14, 14, 14)
        self._pages_lay.setSpacing(12)
        self._pages_lay.setAlignment(Qt.AlignTop)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setWidget(self._pages_host)
        self._scroll.setFrameShape(QScrollArea.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet("QScrollArea{background:#f2f4f8;border-radius:10px;}")

        self._placeholder = QLabel(
            "Selecione um arquivo na lista\npara visualizar aqui."
        )
        self._placeholder.setAlignment(Qt.AlignCenter)
        self._placeholder.setStyleSheet(
            "color:#8a94a1; font-size:13px; background:#f2f4f8; border-radius:10px;"
        )
        self._placeholder.setWordWrap(True)

        self._stack = QStackedWidget()
        self._stack.addWidget(self._placeholder)  # 0
        self._stack.addWidget(self._scroll)        # 1

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._stack)

    # -- API pública ----------------------------------------------------- #
    def clear(self) -> None:
        self._current = None
        self._images = []
        self._clear_labels()
        self._doc.close()
        self._placeholder.setText(
            "Selecione um arquivo na lista\npara visualizar aqui."
        )
        self._stack.setCurrentIndex(0)

    def show_path(self, path: str | None) -> None:
        if not path:
            self.clear()
            return
        if path == self._current:
            return
        self._current = path
        p = Path(path)
        if not p.exists():
            self._fail(f"Arquivo não encontrado:\n{p.name}")
            return
        ext = p.suffix.lower()
        if ext == ".pdf":
            self._render_pdf(p)
        elif ext in pdf_ops.IMAGE_EXT:
            self._render_image(p)
        else:
            self._fail(f"Sem pré-visualização para\n{p.name}")

    # -- Interno --------------------------------------------------------- #
    def _fail(self, message: str) -> None:
        self._placeholder.setText(message)
        self._stack.setCurrentIndex(0)

    def _clear_labels(self) -> None:
        while self._pages_lay.count():
            item = self._pages_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._labels = []

    def _render_pdf(self, p: Path) -> None:
        self._doc.close()
        self._doc.load(str(p))
        if self._doc.status() != QPdfDocument.Status.Ready:
            self._fail(
                f"Não foi possível pré-visualizar\n{p.name}\n"
                "(pode estar protegido por senha)."
            )
            return
        total = self._doc.pageCount()
        self._images = []
        for i in range(min(total, self.MAX_PAGES)):
            size = self._doc.pagePointSize(i)
            ratio = (size.height() / size.width()) if size.width() else 1.414
            img = self._doc.render(i, QSize(self.RENDER_W, int(self.RENDER_W * ratio)))
            self._images.append(img)
        extra = total - len(self._images)
        self._populate(extra_note=(
            f"… e mais {extra} página(s) neste PDF" if extra > 0 else None
        ))

    def _render_image(self, p: Path) -> None:
        img = QImage(str(p))
        if img.isNull():
            self._fail(f"Não foi possível abrir a imagem\n{p.name}")
            return
        self._images = [img]
        self._populate()

    def _populate(self, extra_note: str | None = None) -> None:
        self._clear_labels()
        for img in self._images:
            lbl = _PageLabel(img)
            self._pages_lay.addWidget(lbl)
            self._labels.append(lbl)
        if extra_note:
            note = QLabel(extra_note)
            note.setAlignment(Qt.AlignCenter)
            note.setStyleSheet("color:#8a94a1; background:transparent;")
            self._pages_lay.addWidget(note)
        self._stack.setCurrentIndex(1)
        self._scroll.verticalScrollBar().setValue(0)


class PageEditorDialog(QDialog):
    """Editor de páginas de um PDF: girar e remover páginas antes de juntar."""

    THUMB_W = 92

    def __init__(self, path: str, spec, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Editar páginas — {Path(path).name}")
        self.resize(540, 720)
        self._path = path
        self._doc = QPdfDocument(self)
        self._doc.load(str(path))
        ready = self._doc.status() == QPdfDocument.Status.Ready
        total = self._doc.pageCount() if ready else 0
        # [[índice_original, rotação], ...] — ordem é de cima para baixo.
        if spec:
            self._pages = [[int(i), int(r)] for i, r in spec]
        else:
            self._pages = [[i, 0] for i in range(total)]

        lay = QVBoxLayout(self)
        hint = QLabel(
            "Gire ↺ ↻ ou remova páginas. A ordem final é de cima para baixo."
        )
        hint.setStyleSheet("color:#5a6675;")
        lay.addWidget(hint)

        self._rows_host = QWidget()
        self._rows_lay = QVBoxLayout(self._rows_host)
        self._rows_lay.setAlignment(Qt.AlignTop)
        self._rows_lay.setSpacing(8)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self._rows_host)
        scroll.setFrameShape(QScrollArea.NoFrame)
        lay.addWidget(scroll, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Aplicar")
        buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

        self._rebuild()

    def result_spec(self) -> list:
        return [(idx, rot) for idx, rot in self._pages]

    def _rebuild(self) -> None:
        while self._rows_lay.count():
            item = self._rows_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for pos, (idx, rot) in enumerate(self._pages):
            self._rows_lay.addWidget(self._make_row(pos, idx, rot))

    def _make_row(self, pos: int, idx: int, rot: int) -> QWidget:
        row = QFrame()
        row.setStyleSheet(
            "QFrame{background:#ffffff;border:1px solid #e3e8ef;border-radius:8px;}"
        )
        h = QHBoxLayout(row)
        num = QLabel(str(pos + 1))
        num.setFixedWidth(26)
        num.setStyleSheet("font-weight:700; color:#12467a; border:none;")

        thumb = QLabel()
        thumb.setAlignment(Qt.AlignCenter)
        thumb.setStyleSheet("border:1px solid #d9e0ea;")
        pix = render_pdf_page(self._doc, idx, rot, self.THUMB_W)
        thumb.setPixmap(pix.scaledToWidth(self.THUMB_W, Qt.SmoothTransformation))

        left = QPushButton(" Girar")
        left.setObjectName("secondary")
        left.setIcon(self.style().standardIcon(QStyle.SP_ArrowLeft))
        left.setToolTip("Girar à esquerda (90°)")
        left.clicked.connect(lambda _, p=pos: self._rotate(p, -90))
        right = QPushButton("Girar ")
        right.setObjectName("secondary")
        right.setIcon(self.style().standardIcon(QStyle.SP_ArrowRight))
        right.setToolTip("Girar à direita (90°)")
        right.clicked.connect(lambda _, p=pos: self._rotate(p, 90))
        rm = QPushButton(" Remover")
        rm.setObjectName("danger")
        rm.setIcon(self.style().standardIcon(QStyle.SP_TrashIcon))
        rm.setEnabled(len(self._pages) > 1)  # não remove a última página
        rm.clicked.connect(lambda _, p=pos: self._remove(p))

        h.addWidget(num)
        h.addWidget(thumb)
        h.addStretch()
        h.addWidget(left)
        h.addWidget(right)
        h.addWidget(rm)
        return row

    def _rotate(self, pos: int, delta: int) -> None:
        self._pages[pos][1] = (self._pages[pos][1] + delta) % 360
        self._rebuild()

    def _remove(self, pos: int) -> None:
        if len(self._pages) <= 1:
            return
        del self._pages[pos]
        self._rebuild()


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"{__app_name__} — Junção e edição de PDF")
        self.resize(1180, 820)
        self.setMinimumSize(860, 680)
        self.setStyleSheet(STYLE)

        # Configurações persistidas entre execuções (registro do Windows).
        # QStandardPaths resolve a pasta Documentos REAL (respeita OneDrive
        # Known Folder Move; Path.home()/"Documents" apontaria para pasta órfã).
        docs = QStandardPaths.writableLocation(
            QStandardPaths.DocumentsLocation
        ) or str(Path.home())
        self.settings = QSettings("JuntaPDF", "JuntaPDF")
        self.output_dir: Path = Path(self.settings.value("output_dir", docs))
        self.name_pattern: str = self.settings.value(
            "name_pattern", naming.DEFAULT_PATTERN
        )
        self.date_fmt: str = self.settings.value("date_fmt", naming.DEFAULT_DATE_FMT)
        self._last_dir: str = self.settings.value("last_dir", docs)

        self._thread: QThread | None = None
        self._worker: Worker | None = None
        self._success_msg = None   # callable(result) -> str, para diálogo
        self._on_success = None    # callable(result), sem diálogo

        root = QWidget()
        root.setObjectName("root")
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        root_layout.addWidget(self._build_header())

        tabs = QTabWidget()
        tabs.addTab(self._build_merge_tab(), "Juntar PDFs")
        tabs.addTab(self._build_split_tab(), "Separar PDF")
        tabs.addTab(self._build_settings_tab(), "Configurações")
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(16, 12, 16, 12)
        body_layout.addWidget(tabs)
        root_layout.addWidget(body, stretch=1)

        self.setCentralWidget(root)
        self._restore_session_extras()

        self.progress = QProgressBar()
        self.progress.setVisible(False)
        self.cancel_btn = QPushButton(" Cancelar")
        self.cancel_btn.setObjectName("danger")
        self.cancel_btn.setIcon(self._icon(QStyle.SP_DialogCancelButton))
        self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(self._request_cancel)
        status = QStatusBar()
        status.addPermanentWidget(self.progress)
        status.addPermanentWidget(self.cancel_btn)
        status.showMessage(f"{__app_name__} v{__version__} — pronto")
        self.setStatusBar(status)
        self._cancel_event = threading.Event()

        # Atalho: Ctrl+O adiciona PDFs (Delete remove — tratado na grade).
        self._add_shortcut = QShortcut(QKeySequence.Open, self)
        self._add_shortcut.activated.connect(self._add_files)

    # ------------------------------------------------------------------ #
    # Cabeçalho com identidade da marca
    # ------------------------------------------------------------------ #
    def _build_header(self) -> QWidget:
        header = QFrame()
        header.setObjectName("header")
        header.setFixedHeight(64)
        lay = QHBoxLayout(header)
        lay.setContentsMargins(20, 0, 20, 0)

        brand_box = QVBoxLayout()
        brand_box.setSpacing(0)
        title = QHBoxLayout()
        title.setSpacing(0)
        name = QLabel("JuntaPDF")
        name.setObjectName("brand")
        dot = QLabel(".")
        dot.setObjectName("brandDot")
        title.addWidget(name)
        title.addWidget(dot)
        title.addStretch()
        tagline = QLabel("Junte, separe e organize PDFs — offline")
        tagline.setObjectName("tagline")
        brand_box.addLayout(title)
        brand_box.addWidget(tagline)

        lay.addLayout(brand_box)
        lay.addStretch()
        return header

    def _icon(self, sp: QStyle.StandardPixmap):
        return self.style().standardIcon(sp)

    # ------------------------------------------------------------------ #
    # Aba 1: Juntar
    # ------------------------------------------------------------------ #
    def _build_merge_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        header_row = QHBoxLayout()
        info = QLabel(
            "Monte o documento arrastando as telinhas na ordem que quiser. "
            "Adicione PDFs, capas (imagens) e páginas em branco para separar. "
            "Duplo-clique para ver grande."
        )
        info.setWordWrap(True)
        info.setStyleSheet("color:#5a6675;")
        self.count_label = QLabel("0 arquivos")
        self.count_label.setStyleSheet("color:#12467a; font-weight:700;")
        self.count_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        header_row.addWidget(info, 1)
        header_row.addWidget(self.count_label)
        layout.addLayout(header_row)

        self.file_list = FileListWidget()
        self.file_list.model().rowsInserted.connect(self._update_file_count)
        self.file_list.model().rowsRemoved.connect(self._update_file_count)
        # Duplo-clique numa telinha abre o PDF grande, com todas as páginas.
        self.file_list.itemDoubleClicked.connect(self._open_preview_dialog)
        # Altura mínima garante cartões inteiros (com o nome) e rolagem se encher.
        self.file_list.setMinimumHeight(250)
        layout.addWidget(self.file_list, stretch=1)

        # Botões de gerenciamento da lista. Um CTA principal por tela:
        # "Adicionar arquivos" (azul) é a ação de entrada; os demais são
        # secundários (contorno) para não competir. "Limpar" fica à direita,
        # separado, com estilo de contorno vermelho.
        btn_row = QHBoxLayout()
        add_btn = QPushButton(" Adicionar PDF")
        add_btn.setIcon(self._icon(QStyle.SP_DirOpenIcon))
        add_btn.clicked.connect(self._add_files)
        cover_btn = QPushButton(" Adicionar capa"); cover_btn.setObjectName("secondary")
        cover_btn.setIcon(self._icon(QStyle.SP_FileDialogNewFolder))
        cover_btn.setToolTip("Adiciona uma imagem como página (capa). Pode adicionar várias.")
        cover_btn.clicked.connect(self._add_cover)
        blank_btn = QPushButton(" Página em branco"); blank_btn.setObjectName("secondary")
        blank_btn.setIcon(self._icon(QStyle.SP_FileIcon))
        blank_btn.setToolTip("Insere uma página em branco para separar documentos.")
        blank_btn.clicked.connect(self.file_list.add_blank_page)
        up_btn = QPushButton(); up_btn.setObjectName("secondary")
        up_btn.setIcon(self._icon(QStyle.SP_ArrowUp)); up_btn.setToolTip("Subir")
        up_btn.setFixedWidth(46)
        up_btn.clicked.connect(lambda: self._move_item(-1))
        down_btn = QPushButton(); down_btn.setObjectName("secondary")
        down_btn.setIcon(self._icon(QStyle.SP_ArrowDown)); down_btn.setToolTip("Descer")
        down_btn.setFixedWidth(46)
        down_btn.clicked.connect(lambda: self._move_item(1))
        rev_btn = QPushButton(" Inverter ordem"); rev_btn.setObjectName("secondary")
        rev_btn.setIcon(self._icon(QStyle.SP_BrowserReload))
        rev_btn.setToolTip("Inverte a ordem de todas as telinhas")
        rev_btn.clicked.connect(self.file_list.reverse_order)
        rm_btn = QPushButton(" Remover"); rm_btn.setObjectName("secondary")
        rm_btn.setIcon(self._icon(QStyle.SP_DialogDiscardButton))
        rm_btn.clicked.connect(self._remove_selected)
        clear_btn = QPushButton(" Limpar tudo"); clear_btn.setObjectName("danger")
        clear_btn.setIcon(self._icon(QStyle.SP_TrashIcon))
        clear_btn.clicked.connect(self.file_list.clear)
        for b in (add_btn, cover_btn, blank_btn, up_btn, down_btn, rev_btn, rm_btn):
            btn_row.addWidget(b)
        btn_row.addStretch()
        btn_row.addWidget(clear_btn)
        layout.addLayout(btn_row)

        # Nome de saída + opções de segurança/tamanho
        out_group = QGroupBox("Arquivo final")
        out_form = QFormLayout(out_group)
        self.merge_name = QLineEdit()
        self.merge_name.setPlaceholderText("Ex.: Contrato Cliente X")
        out_form.addRow("Nome base:", self.merge_name)
        self.merge_preview = QLabel("—")
        self.merge_preview.setStyleSheet("color:#12467a; font-weight:600;")
        out_form.addRow("Salvará como:", self.merge_preview)
        self.merge_name.textChanged.connect(self._update_merge_preview)

        pwd_row = QHBoxLayout()
        self.pwd_check = QCheckBox("Proteger com senha")
        self.pwd_input = QLineEdit()
        self.pwd_input.setEchoMode(QLineEdit.Password)
        self.pwd_input.setPlaceholderText("Senha para abrir o PDF")
        self.pwd_input.setEnabled(False)
        self.pwd_check.toggled.connect(self.pwd_input.setEnabled)
        pwd_row.addWidget(self.pwd_input, 1)
        out_form.addRow(self.pwd_check, pwd_row)

        wm_row = QHBoxLayout()
        self.wm_check = QCheckBox("Marca d'água")
        self.wm_input = QLineEdit()
        self.wm_input.setPlaceholderText("Ex.: CONFIDENCIAL")
        self.wm_input.setEnabled(False)
        self.wm_check.toggled.connect(self.wm_input.setEnabled)
        wm_row.addWidget(self.wm_input, 1)
        out_form.addRow(self.wm_check, wm_row)

        self.compress_check = QCheckBox("Reduzir tamanho (comprimir)")
        out_form.addRow("", self.compress_check)
        layout.addWidget(out_group)

        merge_btn = QPushButton(" Juntar e salvar")
        merge_btn.setObjectName("cta")
        merge_btn.setIcon(self._icon(QStyle.SP_DialogSaveButton))
        merge_btn.setIconSize(QSize(18, 18))
        merge_btn.clicked.connect(self._do_merge)
        layout.addWidget(merge_btn)

        self._update_merge_preview()
        return page

    def _update_file_count(self, *args) -> None:
        n = self.file_list.count()
        self.count_label.setText("1 arquivo" if n == 1 else f"{n} arquivos")

    def _open_preview_dialog(self, item) -> None:
        """Duplo-clique: PDF abre o editor de páginas; imagem abre o preview."""
        if item is None:
            return
        path = item.data(ROLE_PATH)
        if path == pdf_ops.BLANK_PAGE:
            return
        if Path(path).suffix.lower() == ".pdf":
            dlg = PageEditorDialog(path, item.data(ROLE_PAGESPEC), self)
            if dlg.exec() == QDialog.Accepted:
                self.file_list.apply_page_spec(item, dlg.result_spec())
            return
        # Imagem: pré-visualização simples.
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Pré-visualização — {Path(path).name}")
        dlg.resize(680, 800)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(8, 8, 8, 8)
        preview = PdfPreview()
        preview.show_path(path)
        lay.addWidget(preview)
        dlg.exec()

    # ------------------------------------------------------------------ #
    # Aba 2: Separar
    # ------------------------------------------------------------------ #
    def _build_split_tab(self) -> QWidget:
        page = QWidget()
        page_lay = QVBoxLayout(page)
        page_lay.setContentsMargins(0, 0, 0, 0)

        controls = QWidget()
        layout = QVBoxLayout(controls)
        layout.setContentsMargins(0, 0, 0, 0)

        pick_group = QGroupBox("Documento de origem")
        pick_form = QFormLayout(pick_group)
        src_row = QHBoxLayout()
        self.split_src = QLineEdit(); self.split_src.setReadOnly(True)
        self.split_src.setPlaceholderText("Selecione um PDF")
        src_btn = QPushButton(" Escolher PDF"); src_btn.setObjectName("secondary")
        src_btn.setIcon(self._icon(QStyle.SP_DirOpenIcon))
        src_btn.clicked.connect(self._pick_split_source)
        src_row.addWidget(self.split_src, 1); src_row.addWidget(src_btn)
        pick_form.addRow("Arquivo:", src_row)
        self.split_pages_label = QLabel("—")
        pick_form.addRow("Total de páginas:", self.split_pages_label)
        layout.addWidget(pick_group)

        mode_group = QGroupBox("Como separar")
        mode_layout = QVBoxLayout(mode_group)
        self.rb_individual = QRadioButton("Uma página por arquivo (dividir tudo)")
        self.rb_individual.setChecked(True)
        self.rb_ranges = QRadioButton("Por intervalos de páginas")
        mode_layout.addWidget(self.rb_individual)
        mode_layout.addWidget(self.rb_ranges)

        range_row = QHBoxLayout()
        range_row.addWidget(QLabel("Intervalos:"))
        self.range_input = QLineEdit()
        self.range_input.setPlaceholderText("Ex.: 1-3, 5, 8-10")
        self.range_input.setEnabled(False)
        self.rb_ranges.toggled.connect(self.range_input.setEnabled)
        range_row.addWidget(self.range_input, 1)
        mode_layout.addLayout(range_row)
        layout.addWidget(mode_group)

        out_group = QGroupBox("Saída")
        out_form = QFormLayout(out_group)
        self.split_name = QLineEdit()
        self.split_name.setPlaceholderText("Nome base dos arquivos gerados")
        out_form.addRow("Nome base:", self.split_name)
        layout.addWidget(out_group)

        split_btn = QPushButton(" Separar e salvar")
        split_btn.setObjectName("cta")
        split_btn.setIcon(self._icon(QStyle.SP_DialogSaveButton))
        split_btn.setIconSize(QSize(18, 18))
        split_btn.clicked.connect(self._do_split)
        layout.addWidget(split_btn)
        layout.addStretch()

        # Divisor: controles (esquerda) | pré-visualização do PDF (direita).
        right = QWidget()
        right_lay = QVBoxLayout(right)
        right_lay.setContentsMargins(0, 0, 0, 0)
        prev_label = QLabel("Pré-visualização")
        prev_label.setStyleSheet("color:#5a6675; font-weight:600;")
        self.split_preview_panel = PdfPreview()
        right_lay.addWidget(prev_label)
        right_lay.addWidget(self.split_preview_panel, stretch=1)

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(controls)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 4)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(8)
        page_lay.addWidget(splitter)

        self._split_source: Path | None = None
        self._split_total = 0
        return page

    # ------------------------------------------------------------------ #
    # Aba 3: Configurações
    # ------------------------------------------------------------------ #
    def _build_settings_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)

        out_group = QGroupBox("Pasta de saída")
        out_row = QHBoxLayout(out_group)
        self.dir_input = QLineEdit(str(self.output_dir)); self.dir_input.setReadOnly(True)
        dir_btn = QPushButton("Alterar"); dir_btn.setObjectName("secondary")
        dir_btn.clicked.connect(self._pick_output_dir)
        out_row.addWidget(self.dir_input, 1); out_row.addWidget(dir_btn)
        layout.addWidget(out_group)

        name_group = QGroupBox("Padrão de nome do arquivo")
        form = QFormLayout(name_group)
        self.pattern_input = QLineEdit(self.name_pattern)
        self.pattern_input.textChanged.connect(self._on_pattern_changed)
        form.addRow("Padrão:", self.pattern_input)

        self.date_combo = QComboBox()
        now = datetime.now()
        for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y", "%Y%m%d"):
            self.date_combo.addItem(f"{fmt} ({now.strftime(fmt)})")
        self.date_combo.currentIndexChanged.connect(self._on_date_changed)
        form.addRow("Formato da data:", self.date_combo)

        hint = QLabel(
            "Campos disponíveis: {nome}, {data}, {hora}, {ano}, {mes}, {dia}\n"
            "Exemplo: Empresa_{nome}_{data}"
        )
        hint.setStyleSheet("color:#5a6675;")
        form.addRow(hint)

        self.pattern_preview = QLabel()
        self.pattern_preview.setStyleSheet("color:#12467a; font-weight:600;")
        form.addRow("Exemplo:", self.pattern_preview)
        layout.addWidget(name_group)

        about = QLabel(
            f"<b>{__app_name__}</b> v{__version__} — aplicativo empresarial de "
            "junção e edição de PDF. Funciona totalmente offline."
        )
        about.setWordWrap(True)
        about.setStyleSheet("color:#5a6675; margin-top:12px;")
        layout.addWidget(about)
        layout.addStretch()

        self._refresh_pattern_preview()
        return page

    # ------------------------------------------------------------------ #
    # Ações — lista de arquivos (aba juntar)
    # ------------------------------------------------------------------ #
    def _add_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self, "Adicionar PDFs", self._last_dir, INPUT_FILTER
        )
        for f in files:
            self.file_list.add_file(f)
        if files:
            self._remember_dir(files[-1])

    def _add_cover(self) -> None:
        """Adiciona uma imagem como página (capa). Vira uma telinha na grade."""
        files, _ = QFileDialog.getOpenFileNames(
            self, "Adicionar capa (imagem)", self._last_dir, IMAGE_FILTER
        )
        for f in files:
            self.file_list.add_file(f)
        if files:
            self._remember_dir(files[-1])

    def _remember_dir(self, picked_file: str) -> None:
        """Diálogos passam a abrir na última pasta usada."""
        self._last_dir = str(Path(picked_file).parent)
        self._save_settings()

    def _move_item(self, delta: int) -> None:
        row = self.file_list.currentRow()
        if row < 0:
            return
        new_row = row + delta
        if 0 <= new_row < self.file_list.count():
            item = self.file_list.takeItem(row)
            self.file_list.insertItem(new_row, item)
            self.file_list.setCurrentRow(new_row)

    def _remove_selected(self) -> None:
        for item in self.file_list.selectedItems():
            self.file_list.takeItem(self.file_list.row(item))

    def _update_merge_preview(self) -> None:
        base = self.merge_name.text() or "documento"
        self.merge_preview.setText(
            naming.build_filename(base, self.name_pattern, self.date_fmt)
        )

    # ------------------------------------------------------------------ #
    # Ações — separar
    # ------------------------------------------------------------------ #
    def _pick_split_source(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, "Escolher PDF", self._last_dir, PDF_FILTER)
        if not f:
            return
        self._remember_dir(f)
        path = Path(f)
        self.split_preview_panel.show_path(f)  # já mostra o PDF escolhido

        # Contagem no worker: PDF grande (ou arquivo OneDrive "sob demanda"
        # que precisa baixar) congelaria a interface se contado aqui.
        def apply(total: int) -> None:
            self._split_source = path
            self._split_total = total
            self.split_src.setText(f)
            self.split_pages_label.setText(str(total))
            if not self.split_name.text():
                self.split_name.setText(path.stem)

        self._run(pdf_ops.count_pages, path, on_success=apply)

    # ------------------------------------------------------------------ #
    # Ações — configurações
    # ------------------------------------------------------------------ #
    def _pick_output_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Pasta de saída", str(self.output_dir))
        if d:
            self.output_dir = Path(d)
            self.dir_input.setText(d)
            self._save_settings()

    def _on_pattern_changed(self, text: str) -> None:
        self.name_pattern = text or naming.DEFAULT_PATTERN
        self._refresh_pattern_preview()
        self._update_merge_preview()
        self._save_settings()

    def _on_date_changed(self) -> None:
        self.date_fmt = self.date_combo.currentText().split(" ")[0]
        self._refresh_pattern_preview()
        self._update_merge_preview()
        self._save_settings()

    def _refresh_pattern_preview(self) -> None:
        self.pattern_preview.setText(
            naming.build_filename("Relatorio", self.name_pattern, self.date_fmt)
        )

    # ------------------------------------------------------------------ #
    # Execução das operações
    # ------------------------------------------------------------------ #
    def _do_merge(self) -> None:
        # Itens na ordem da grade: caminhos, PageSelection e marcadores.
        items = self.file_list.items_for_merge()
        reais = [it for it in items if it != pdf_ops.BLANK_PAGE]
        if not reais:
            self._error("Adicione ao menos um PDF ou imagem para juntar.")
            return

        password = None
        if self.pwd_check.isChecked():
            password = self.pwd_input.text()
            if not password:
                self._error("Marque uma senha ou desmarque 'Proteger com senha'.")
                return
        compress = self.compress_check.isChecked()
        watermark = None
        if self.wm_check.isChecked():
            watermark = self.wm_input.text().strip()
            if not watermark:
                self._error("Escreva o texto da marca d'água ou desmarque a opção.")
                return

        base = self.merge_name.text().strip() or "documento_juntado"
        filename = naming.build_filename(base, self.name_pattern, self.date_fmt)
        output = naming.unique_path(self.output_dir, filename)

        self._run(
            pdf_ops.merge_items, items, output,
            password=password, compress=compress, watermark=watermark,
            cancellable=True,
            success_msg=lambda r: f"PDF salvo em: {r}",
        )

    def _do_split(self) -> None:
        if not self._split_source:
            self._error("Selecione um PDF para separar.")
            return
        base = self.split_name.text().strip() or self._split_source.stem

        if self.rb_ranges.isChecked():
            try:
                ranges = pdf_ops.parse_ranges(self.range_input.text(), self._split_total)
            except pdf_ops.PdfError as exc:
                self._error(str(exc))
                return
            self._run(
                pdf_ops.split_by_ranges, self._split_source, self.output_dir, base, ranges,
                cancellable=True,
                success_msg=lambda r: f"{len(r)} arquivo(s) gerado(s) em {self.output_dir}",
            )
        else:
            self._run(
                pdf_ops.split_individual, self._split_source, self.output_dir, base,
                cancellable=True,
                success_msg=lambda r: f"{len(r)} página(s) salva(s) em {self.output_dir}",
            )

    def _run(
        self, fn, *args, success_msg=None, on_success=None, cancellable=False, **kwargs
    ) -> None:
        """Executa `fn` em thread, com barra de progresso indeterminada.

        Ao terminar (sempre na main thread — ver diagrama no topo do arquivo):
        - `success_msg(result)` -> mostra diálogo com a mensagem, ou
        - `on_success(result)`  -> callback silencioso (sem diálogo).

        Se `cancellable`, injeta `cancel=` (o botão Cancelar aborta a operação).
        """
        if self._thread is not None:
            self._error("Aguarde a operação atual terminar.")
            return

        self._success_msg = success_msg
        self._on_success = on_success
        if cancellable:
            self._cancel_event.clear()
            kwargs["cancel"] = self._cancel_event.is_set
            self.cancel_btn.setEnabled(True)
            self.cancel_btn.setText(" Cancelar")
            self.cancel_btn.setVisible(True)
        self.progress.setRange(0, 0)  # indeterminado
        self.progress.setVisible(True)
        # Desabilita só o conteúdo (não a barra de status) para o botão
        # Cancelar continuar clicável durante a operação.
        self.centralWidget().setEnabled(False)

        self._thread = QThread()
        self._worker = Worker(fn, *args, **kwargs)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        # BOUND METHODS, nunca lambdas: lambda conectado a sinal executa na
        # thread EMISSORA (worker) — QMessageBox e teardown explodiriam lá.
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.failed.connect(self._on_worker_failed)
        self._worker.cancelled.connect(self._on_worker_cancelled)
        self._thread.start()

    def _request_cancel(self) -> None:
        """Botão Cancelar: pede para o worker abortar na próxima checagem."""
        self._cancel_event.set()
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setText(" Cancelando…")
        self.statusBar().showMessage("Cancelando…", 4000)

    def _on_worker_finished(self, result) -> None:
        msg_fn = self._success_msg
        callback = self._on_success
        self._teardown_thread()
        if callback is not None:
            callback(result)
        if msg_fn is not None:
            message = msg_fn(result)
            self.statusBar().showMessage(message, 10000)
            QMessageBox.information(self, "Concluído", message)

    def _on_worker_failed(self, message: str) -> None:
        self._teardown_thread()
        self._error(message)

    def _on_worker_cancelled(self) -> None:
        self._teardown_thread()
        self.statusBar().showMessage("Operação cancelada.", 6000)

    def _teardown_thread(self) -> None:
        self.progress.setVisible(False)
        self.cancel_btn.setVisible(False)
        self.centralWidget().setEnabled(True)
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait()
            self._worker.deleteLater()
            self._thread.deleteLater()
        self._thread = None
        self._worker = None
        self._success_msg = None
        self._on_success = None

    def _error(self, message: str) -> None:
        QMessageBox.critical(self, "Erro", message)

    # ------------------------------------------------------------------ #
    # Persistência de configurações (QSettings)
    # ------------------------------------------------------------------ #
    def _restore_session_extras(self) -> None:
        """Restaura o formato de data salvo (após criar as abas)."""
        for i in range(self.date_combo.count()):
            if self.date_combo.itemText(i).split(" ")[0] == self.date_fmt:
                self.date_combo.setCurrentIndex(i)
                break

    def _save_settings(self) -> None:
        s = self.settings
        s.setValue("output_dir", str(self.output_dir))
        s.setValue("name_pattern", self.name_pattern)
        s.setValue("date_fmt", self.date_fmt)
        s.setValue("last_dir", self._last_dir)

    def closeEvent(self, event) -> None:  # noqa: N802 (nome definido pelo Qt)
        # Fechar com QThread vivo aborta o processo ("Destroyed while thread
        # is still running") — o X do Windows funciona mesmo com a janela
        # desabilitada, então o bloqueio precisa ser aqui.
        if self._thread is not None:
            QMessageBox.warning(
                self, "Operação em andamento",
                "Aguarde a operação atual terminar antes de fechar.",
            )
            event.ignore()
            return
        self._save_settings()
        super().closeEvent(event)
