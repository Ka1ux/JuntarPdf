"""Ponto de entrada do JuntaPDF."""

from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtGui import QColor, QIcon, QPalette
from PySide6.QtWidgets import QApplication

from app import __app_name__, __version__


def _app_icon() -> QIcon:
    """Ícone do app: usa icone.ico ao lado do exe/projeto, se existir."""
    for base in (getattr(sys, "_MEIPASS", None), Path(__file__).resolve().parent.parent):
        if base:
            candidate = Path(base) / "icone.ico"
            if candidate.exists():
                return QIcon(str(candidate))
    return QIcon()

log = logging.getLogger(__name__)


def _light_palette() -> QPalette:
    """Paleta clara fixa, independente do tema do Windows.

    Sem isto, o app herda a paleta do sistema: em modo escuro o texto padrão
    vira branco (invisível sobre nossos fundos claros) e o destaque assume a
    cor de acento do usuário (ex.: roxo). Fixar a paleta garante a MESMA
    aparência em qualquer máquina — requisito para distribuição empresarial.
    """
    text = QColor("#2a3441")
    accent = QColor("#1769b0")  # azul da marca (mesmo do CSS)
    p = QPalette()
    p.setColor(QPalette.Window, QColor("#f4f6f9"))
    p.setColor(QPalette.WindowText, text)
    p.setColor(QPalette.Base, QColor("#ffffff"))
    p.setColor(QPalette.AlternateBase, QColor("#eef2f6"))
    p.setColor(QPalette.Text, text)
    p.setColor(QPalette.Button, QColor("#e9edf2"))
    p.setColor(QPalette.ButtonText, text)
    p.setColor(QPalette.ToolTipBase, QColor("#ffffff"))
    p.setColor(QPalette.ToolTipText, text)
    p.setColor(QPalette.PlaceholderText, QColor("#8a94a1"))
    p.setColor(QPalette.Highlight, accent)
    p.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    p.setColor(QPalette.Link, accent)
    # Estados desabilitados legíveis (cinza médio, não branco).
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        p.setColor(QPalette.Disabled, role, QColor("#9aa4b0"))
    return p


def _setup_logging() -> Path:
    """Log rotativo em %LOCALAPPDATA%/JuntaPDF/logs — o exe roda sem console,
    então este arquivo é a ÚNICA forma de diagnosticar falhas remotamente."""
    log_dir = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "JuntaPDF" / "logs"
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            log_dir / "juntapdf.log", maxBytes=512_000, backupCount=3, encoding="utf-8"
        )
    except OSError:
        handler = logging.NullHandler()  # sem permissão de escrita: segue sem log
    logging.basicConfig(
        level=logging.INFO,
        handlers=[handler],
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    def _excepthook(exc_type, exc_value, exc_tb):
        logging.critical("Erro não tratado", exc_info=(exc_type, exc_value, exc_tb))
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = _excepthook
    return log_dir


def main() -> int:
    _setup_logging()
    log.info("%s v%s iniciando (Python %s)", __app_name__, __version__, sys.version.split()[0])

    app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")
    app.setPalette(_light_palette())
    app.setWindowIcon(_app_icon())

    # Import tardio: com o logging já configurado, falha de import de UI
    # (ex.: DLL do Qt bloqueada por antivírus) fica registrada no log.
    from app.ui.main_window import MainWindow

    window = MainWindow()
    window.show()
    code = app.exec()
    log.info("Encerrado com código %s", code)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
