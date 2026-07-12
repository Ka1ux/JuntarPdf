"""Testes do painel de pré-visualização (PdfPreview)."""

from __future__ import annotations

import pytest

pytest.importorskip("pytestqt")

from PySide6.QtCore import Qt  # noqa: E402

from app.core import pdf_ops  # noqa: E402
from app.ui.main_window import (  # noqa: E402
    ROLE_LOADING,
    ROLE_PAGES,
    FileListWidget,
    PageEditorDialog,
    PdfPreview,
    render_thumbnail,
)
from tests.conftest import make_pdf


@pytest.fixture
def preview(qtbot):
    w = PdfPreview()
    qtbot.addWidget(w)
    w.resize(500, 600)
    return w


def test_placeholder_inicial(preview):
    # Sem arquivo: mostra o placeholder (índice 0 do stack).
    assert preview._stack.currentIndex() == 0


def test_mostra_paginas_do_pdf(qtbot, preview, tmp_path):
    pdf = make_pdf(tmp_path / "doc.pdf", 3, "P")
    preview.show_path(str(pdf))
    assert preview._stack.currentIndex() == 1
    assert len(preview._labels) == 3  # uma página cada


def test_limita_paginas_grandes(qtbot, preview, tmp_path):
    pdf = make_pdf(tmp_path / "grande.pdf", PdfPreview.MAX_PAGES + 5, "G")
    preview.show_path(str(pdf))
    # Renderiza no máximo MAX_PAGES + o rótulo "e mais N páginas".
    assert len(preview._labels) == PdfPreview.MAX_PAGES


def test_mostra_imagem(qtbot, preview, tmp_path, logo_png):
    preview.show_path(str(logo_png))
    assert preview._stack.currentIndex() == 1
    assert len(preview._labels) == 1


def test_arquivo_inexistente_mostra_placeholder(qtbot, preview, tmp_path):
    preview.show_path(str(tmp_path / "nao_existe.pdf"))
    assert preview._stack.currentIndex() == 0


def test_clear_volta_ao_placeholder(qtbot, preview, tmp_path):
    pdf = make_pdf(tmp_path / "doc.pdf", 2, "P")
    preview.show_path(str(pdf))
    preview.clear()
    assert preview._stack.currentIndex() == 0
    assert preview._current is None


class TestThumbnailGrid:
    def test_render_thumbnail_pdf(self, qtbot, tmp_path):
        pdf = make_pdf(tmp_path / "doc.pdf", 3, "P")
        thumb, pages = render_thumbnail(str(pdf))
        assert thumb is not None and not thumb.isNull()
        assert pages == 3  # devolve também a contagem de páginas

    def test_render_thumbnail_imagem(self, qtbot, logo_png):
        thumb, pages = render_thumbnail(str(logo_png))
        assert thumb is not None and not thumb.isNull()
        assert pages == 0  # imagem não tem páginas

    def test_render_thumbnail_arquivo_ruim(self, qtbot, corrupt_pdf):
        # Nunca deve levantar exceção; retorna (None, 0) quando não dá.
        thumb, pages = render_thumbnail(str(corrupt_pdf))
        assert thumb is None

    def test_grade_adiciona_telinhas(self, qtbot, tmp_path):
        grid = FileListWidget()
        qtbot.addWidget(grid)
        pdf = make_pdf(tmp_path / "doc.pdf", 1, "P")
        grid.add_file(str(pdf))
        assert grid.count() == 1
        assert grid.item(0).data(Qt.UserRole) == str(pdf)

    def test_miniatura_carrega_em_segundo_plano(self, qtbot, tmp_path):
        grid = FileListWidget()
        qtbot.addWidget(grid)
        grid.add_file(str(make_pdf(tmp_path / "doc.pdf", 3, "P")))
        # Logo após adicionar, a telinha existe mas ainda está "carregando".
        assert grid.item(0).data(ROLE_LOADING) is True
        assert grid.item(0).data(ROLE_PAGES) == 0
        # O timer renderiza em segundo plano; depois some o "carregando".
        qtbot.waitUntil(lambda: grid.item(0).data(ROLE_LOADING) is False, timeout=5000)
        assert grid.item(0).data(ROLE_PAGES) == 3

    def test_muitos_arquivos_nao_travam(self, qtbot, tmp_path):
        grid = FileListWidget()
        qtbot.addWidget(grid)
        for i in range(12):
            grid.add_file(str(make_pdf(tmp_path / f"{i}.pdf", 1, "P")))
        assert grid.count() == 12  # todas aparecem na hora
        qtbot.waitUntil(
            lambda: all(
                grid.item(i).data(ROLE_LOADING) is False for i in range(grid.count())
            ),
            timeout=8000,
        )


class TestReorderPorArrasto:
    """A lógica que o arrastar-com-mouse usa para reordenar as telinhas."""

    def _grid(self, qtbot, tmp_path, n=4):
        grid = FileListWidget()
        qtbot.addWidget(grid)
        for i in range(n):
            grid.add_file(str(make_pdf(tmp_path / f"{i}.pdf", 1, "P")))
        return grid

    def test_move_primeiro_para_o_fim(self, qtbot, tmp_path):
        grid = self._grid(qtbot, tmp_path)
        antes = grid.order()
        grid.move_rows([0], 4)  # arrasta o 0 para o fim
        assert grid.order() == antes[1:] + [antes[0]]

    def test_move_ultimo_para_o_inicio(self, qtbot, tmp_path):
        grid = self._grid(qtbot, tmp_path)
        antes = grid.order()
        grid.move_rows([3], 0)  # arrasta o último para o começo
        assert grid.order() == [antes[3]] + antes[:3]

    def test_move_bloco_contiguo(self, qtbot, tmp_path):
        grid = self._grid(qtbot, tmp_path)
        antes = grid.order()
        grid.move_rows([0, 1], 4)  # arrasta os dois primeiros para o fim
        assert grid.order() == antes[2:] + antes[:2]

    def test_nao_perde_arquivos(self, qtbot, tmp_path):
        grid = self._grid(qtbot, tmp_path)
        grid.move_rows([2], 0)
        assert grid.count() == 4
        assert sorted(grid.order()) == sorted(
            grid.item(i).data(Qt.UserRole) for i in range(4)
        )


class TestPaginaEmBranco:
    def test_insere_apos_o_selecionado(self, qtbot, tmp_path):
        grid = FileListWidget()
        qtbot.addWidget(grid)
        a = str(make_pdf(tmp_path / "a.pdf", 2, "A"))
        b = str(make_pdf(tmp_path / "b.pdf", 1, "B"))
        grid.add_file(a)          # [a] (a selecionado)
        grid.add_blank_page()     # [a, branco]
        grid.add_file(b)          # [a, branco, b]
        assert grid.order() == [a, pdf_ops.BLANK_PAGE, b]

    def test_merge_da_grade_com_branco(self, qtbot, tmp_path):
        grid = FileListWidget()
        qtbot.addWidget(grid)
        grid.add_file(str(make_pdf(tmp_path / "a.pdf", 2, "A")))
        grid.add_blank_page()
        grid.add_file(str(make_pdf(tmp_path / "b.pdf", 3, "B")))
        out = pdf_ops.merge_items(grid.items_for_merge(), tmp_path / "out.pdf")
        assert pdf_ops.count_pages(out) == 6  # 2 + 1(branco) + 3


class TestEdicaoDePaginas:
    def test_inverter_ordem(self, qtbot, tmp_path):
        grid = FileListWidget()
        qtbot.addWidget(grid)
        for i in range(3):
            grid.add_file(str(make_pdf(tmp_path / f"{i}.pdf", 1, "P")))
        antes = grid.order()
        grid.reverse_order()
        assert grid.order() == list(reversed(antes))

    def test_editor_remove_e_gira(self, qtbot, tmp_path):
        pdf = str(make_pdf(tmp_path / "doc.pdf", 4, "P"))
        dlg = PageEditorDialog(pdf, None, None)
        qtbot.addWidget(dlg)
        dlg._rotate(0, 90)      # gira a 1ª
        dlg._remove(3)          # remove a última
        spec = dlg.result_spec()
        assert spec == [(0, 90), (1, 0), (2, 0)]

    def test_editor_nao_remove_a_ultima(self, qtbot, tmp_path):
        pdf = str(make_pdf(tmp_path / "doc.pdf", 1, "P"))
        dlg = PageEditorDialog(pdf, None, None)
        qtbot.addWidget(dlg)
        dlg._remove(0)          # não pode remover a única página
        assert dlg.result_spec() == [(0, 0)]

    def test_apply_page_spec_atualiza_contagem(self, qtbot, tmp_path):
        grid = FileListWidget()
        qtbot.addWidget(grid)
        grid.add_file(str(make_pdf(tmp_path / "doc.pdf", 5, "P")))
        item = grid.item(0)
        grid.apply_page_spec(item, [(0, 0), (2, 90)])
        assert item.data(ROLE_PAGES) == 2

    def test_merge_grade_com_edicao(self, qtbot, tmp_path):
        grid = FileListWidget()
        qtbot.addWidget(grid)
        grid.add_file(str(make_pdf(tmp_path / "doc.pdf", 5, "P")))
        grid.apply_page_spec(grid.item(0), [(0, 0), (1, 0)])  # só 2 páginas
        out = pdf_ops.merge_items(grid.items_for_merge(), tmp_path / "out.pdf")
        assert pdf_ops.count_pages(out) == 2
