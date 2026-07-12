"""Geração de nomes de arquivo de saída com padrão configurável e data.

O usuário pode definir um padrão como:
    "{nome}_{data}"        -> Relatorio_2026-07-10.pdf
    "Empresa_{nome}_{data}_{hora}"
Campos disponíveis: {nome}, {data}, {hora}, {ano}, {mes}, {dia}
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

# Padrão de nome usado por toda a aplicação quando o usuário não altera nada.
DEFAULT_PATTERN = "{nome}_{data}"
DEFAULT_DATE_FMT = "%Y-%m-%d"

# Caracteres inválidos em nomes de arquivo no Windows (inclui os de controle).
_INVALID = r'<>:"/\\|?*'
_INVALID_RE = re.compile(f"[{re.escape(_INVALID)}\x00-\x1f]")

# Nomes que o Windows reserva para dispositivos: "con.pdf" falha ao gravar.
_RESERVED = {"con", "prn", "aux", "nul"} | {
    f"{base}{n}" for base in ("com", "lpt") for n in range(1, 10)
}


def sanitize(name: str) -> str:
    """Torna o texto seguro como nome de arquivo no Windows."""
    cleaned = _INVALID_RE.sub("_", name).strip().rstrip(".")
    if not cleaned:
        return "documento"
    # 'con.pdf' → o Windows trata 'con' como dispositivo, mesmo com extensão.
    stem = cleaned.split(".")[0].lower()
    if stem in _RESERVED:
        cleaned = f"_{cleaned}"
    return cleaned


def build_filename(
    base: str,
    pattern: str = DEFAULT_PATTERN,
    date_fmt: str = DEFAULT_DATE_FMT,
    when: datetime | None = None,
) -> str:
    """Monta o nome final do PDF a partir de um padrão.

    `base` é o "nome" que o usuário digitou (ex.: 'Contrato Cliente X').
    Sempre retorna terminando em '.pdf'.
    """
    now = when or datetime.now()
    fields = {
        "nome": base.strip() or "documento",
        "data": now.strftime(date_fmt),
        "hora": now.strftime("%H%M%S"),
        "ano": now.strftime("%Y"),
        "mes": now.strftime("%m"),
        "dia": now.strftime("%d"),
    }

    try:
        rendered = pattern.format(**fields)
    except (KeyError, IndexError, ValueError):
        # Padrão inválido informado pelo usuário: cai no padrão seguro.
        rendered = DEFAULT_PATTERN.format(**fields)

    rendered = sanitize(rendered)
    if not rendered.lower().endswith(".pdf"):
        rendered += ".pdf"
    return rendered


def unique_path(directory: Path, filename: str) -> Path:
    """Evita sobrescrever: se já existir, adiciona ' (2)', ' (3)'..."""
    directory = Path(directory)
    candidate = directory / filename
    if not candidate.exists():
        return candidate

    stem = candidate.stem
    suffix = candidate.suffix
    i = 2
    while True:
        candidate = directory / f"{stem} ({i}){suffix}"
        if not candidate.exists():
            return candidate
        i += 1
