"""Testes de app/core/pdf_ops.py — juntar itens, página em branco, separar."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core import pdf_ops
from app.core.pdf_ops import BLANK_PAGE
from tests.conftest import make_pdf


def _s(*paths):
    """Converte caminhos em str para a lista de itens de merge_items."""
    return [str(p) for p in paths]


class TestMerge:
    def test_junta_dois_pdfs(self, tmp_path, pdf3, pdf2):
        out = pdf_ops.merge_items(_s(pdf3, pdf2), tmp_path / "out.pdf")
        assert pdf_ops.count_pages(out) == 5

    def test_capa_imagem_vira_pagina(self, tmp_path, pdf2, logo_png):
        # Capa (imagem) é só mais um item na sequência: 1 + 2 = 3.
        out = pdf_ops.merge_items(_s(logo_png, pdf2), tmp_path / "out.pdf")
        assert pdf_ops.count_pages(out) == 3

    def test_varias_capas_para_varios_pdfs(self, tmp_path, pdf2, pdf3, logo_png):
        # capa, pdf2, capa, pdf3 = 1 + 2 + 1 + 3 = 7
        out = pdf_ops.merge_items(
            _s(logo_png, pdf2, logo_png, pdf3), tmp_path / "out.pdf"
        )
        assert pdf_ops.count_pages(out) == 7

    def test_pagina_em_branco_separa(self, tmp_path, pdf2, pdf3):
        # pdf3, [branco], pdf2 = 3 + 1 + 2 = 6
        out = pdf_ops.merge_items(
            [str(pdf3), BLANK_PAGE, str(pdf2)], tmp_path / "out.pdf"
        )
        assert pdf_ops.count_pages(out) == 6

    def test_ordem_preservada(self, tmp_path, pdf2, pdf3, logo_png):
        # capa, branco, pdf3, branco, pdf2 = 1+1+3+1+2 = 8
        out = pdf_ops.merge_items(
            [str(logo_png), BLANK_PAGE, str(pdf3), BLANK_PAGE, str(pdf2)],
            tmp_path / "out.pdf",
        )
        assert pdf_ops.count_pages(out) == 8

    def test_lista_vazia_erro_amigavel(self, tmp_path):
        with pytest.raises(pdf_ops.PdfError, match="ao menos um"):
            pdf_ops.merge_items([], tmp_path / "out.pdf")

    def test_so_paginas_em_branco_erro(self, tmp_path):
        # Só separadores, sem nenhum arquivo real: deve reclamar.
        with pytest.raises(pdf_ops.PdfError, match="ao menos um"):
            pdf_ops.merge_items([BLANK_PAGE, BLANK_PAGE], tmp_path / "out.pdf")

    def test_arquivo_inexistente(self, tmp_path):
        with pytest.raises(pdf_ops.PdfError, match="não encontrado"):
            pdf_ops.merge_items(_s(tmp_path / "nao_existe.pdf"), tmp_path / "out.pdf")

    def test_pdf_corrompido(self, tmp_path, corrupt_pdf):
        with pytest.raises(pdf_ops.PdfError, match="inválido ou corrompido"):
            pdf_ops.merge_items(_s(corrupt_pdf), tmp_path / "out.pdf")

    def test_pdf_com_senha(self, tmp_path, encrypted_pdf):
        with pytest.raises(pdf_ops.PdfError, match="senha"):
            pdf_ops.merge_items(_s(encrypted_pdf), tmp_path / "out.pdf")

    def test_pdf_aes_bloqueado_para_edicao_funciona(self, tmp_path, aes_locked_pdf):
        out = pdf_ops.merge_items(_s(aes_locked_pdf), tmp_path / "out.pdf")
        assert pdf_ops.count_pages(out) == 1

    def test_formato_nao_suportado(self, tmp_path, pdf2):
        estranho = tmp_path / "dados.xyz"
        estranho.write_bytes(b"dados")
        with pytest.raises(pdf_ops.PdfError, match="não suportado"):
            pdf_ops.merge_items(_s(pdf2, estranho), tmp_path / "out.pdf")

    def test_cria_pasta_de_saida(self, tmp_path, pdf2):
        out = tmp_path / "nova" / "pasta" / "out.pdf"
        result = pdf_ops.merge_items(_s(pdf2), out)
        assert result.exists()


class TestSelecaoDePaginas:
    def test_escolhe_e_gira_paginas(self, tmp_path):
        pdf5 = make_pdf(tmp_path / "cinco.pdf", 5, "P")
        sel = pdf_ops.PageSelection(str(pdf5), [(0, 0), (2, 90), (4, 180)])
        out = pdf_ops.merge_items([sel], tmp_path / "out.pdf")
        assert pdf_ops.count_pages(out) == 3  # só 3 páginas escolhidas

    def test_remove_paginas(self, tmp_path):
        pdf3 = make_pdf(tmp_path / "tres.pdf", 3, "P")
        sel = pdf_ops.PageSelection(str(pdf3), [(1, 0)])  # só a página do meio
        out = pdf_ops.merge_items([sel], tmp_path / "out.pdf")
        assert pdf_ops.count_pages(out) == 1

    def test_selecao_junto_com_pdf_inteiro(self, tmp_path):
        a = make_pdf(tmp_path / "a.pdf", 4, "A")
        b = make_pdf(tmp_path / "b.pdf", 2, "B")
        sel = pdf_ops.PageSelection(str(a), [(0, 0), (1, 0)])  # 2 de a
        out = pdf_ops.merge_items([sel, str(b)], tmp_path / "out.pdf")
        assert pdf_ops.count_pages(out) == 4  # 2 + 2


class TestSenhaECompressao:
    def test_protege_com_senha(self, tmp_path, pdf3):
        out = pdf_ops.merge_items(
            [str(pdf3)], tmp_path / "out.pdf", password="segredo123"
        )
        from pypdf import PdfReader
        reader = PdfReader(str(out))
        assert reader.is_encrypted
        # abre com a senha certa
        assert reader.decrypt("segredo123")
        assert len(reader.pages) == 3

    def test_senha_errada_nao_abre(self, tmp_path, pdf2):
        out = pdf_ops.merge_items(
            [str(pdf2)], tmp_path / "out.pdf", password="certa"
        )
        from pypdf import PasswordType, PdfReader
        reader = PdfReader(str(out))
        assert reader.decrypt("errada") == PasswordType.NOT_DECRYPTED

    def test_compressao_preserva_paginas(self, tmp_path, pdf3, logo_png):
        # Comprimir não pode perder páginas nem quebrar o arquivo.
        out = pdf_ops.merge_items(
            [str(logo_png), str(pdf3)], tmp_path / "out.pdf", compress=True
        )
        assert pdf_ops.count_pages(out) == 4  # 1 imagem + 3

    def test_marca_dagua_preserva_paginas(self, tmp_path, pdf3):
        out = pdf_ops.merge_items(
            [str(pdf3)], tmp_path / "out.pdf", watermark="CONFIDENCIAL"
        )
        assert pdf_ops.count_pages(out) == 3  # marca d'água não muda a contagem


class TestCancelamento:
    def test_merge_cancelado_nao_gera_arquivo(self, tmp_path, pdf3, pdf2):
        out = tmp_path / "out.pdf"
        with pytest.raises(pdf_ops.OperationCancelled):
            pdf_ops.merge_items(
                [str(pdf3), str(pdf2)], out, cancel=lambda: True
            )
        assert not out.exists()  # nada foi salvo

    def test_split_cancelado_apaga_parciais(self, tmp_path):
        pdf = make_pdf(tmp_path / "doc.pdf", 5, "P")
        out_dir = tmp_path / "saida"
        # Cancela após o 2º arquivo criado.
        estado = {"n": 0}

        def cancel():
            estado["n"] += 1
            return estado["n"] > 2

        with pytest.raises(pdf_ops.OperationCancelled):
            pdf_ops.split_individual(pdf, out_dir, "doc", cancel=cancel)
        # Os parciais criados foram apagados.
        assert list(out_dir.glob("*.pdf")) == []

    def test_cancel_falso_roda_normal(self, tmp_path, pdf2):
        out = pdf_ops.merge_items([str(pdf2)], tmp_path / "o.pdf", cancel=lambda: False)
        assert pdf_ops.count_pages(out) == 2


class TestParseRanges:
    def test_intervalos_validos(self):
        assert pdf_ops.parse_ranges("1-3, 5, 8-10", 10) == [(1, 3), (5, 5), (8, 10)]

    def test_fora_do_limite(self):
        with pytest.raises(pdf_ops.PdfError, match="fora do documento"):
            pdf_ops.parse_ranges("1-99", 6)

    def test_invertido_rejeitado(self):
        with pytest.raises(pdf_ops.PdfError, match="fora do documento"):
            pdf_ops.parse_ranges("5-2", 10)

    def test_zero_rejeitado(self):
        with pytest.raises(pdf_ops.PdfError):
            pdf_ops.parse_ranges("0-3", 10)

    def test_texto_invalido(self):
        with pytest.raises(pdf_ops.PdfError, match="inválid"):
            pdf_ops.parse_ranges("a-b", 10)

    def test_vazio(self):
        with pytest.raises(pdf_ops.PdfError, match="Informe"):
            pdf_ops.parse_ranges("", 10)

    def test_so_virgulas(self):
        with pytest.raises(pdf_ops.PdfError, match="Nenhum intervalo"):
            pdf_ops.parse_ranges(",,,", 10)


class TestSplit:
    def test_individual_uma_pagina_por_arquivo(self, tmp_path, pdf3):
        parts = pdf_ops.split_individual(pdf3, tmp_path / "saida", "doc")
        assert len(parts) == 3
        assert all(pdf_ops.count_pages(p) == 1 for p in parts)
        assert parts[0].name == "doc_pagina_001.pdf"

    def test_por_intervalos(self, tmp_path, pdf3):
        parts = pdf_ops.split_by_ranges(
            pdf3, tmp_path / "saida", "doc", [(1, 2), (3, 3)]
        )
        assert [pdf_ops.count_pages(p) for p in parts] == [2, 1]
        assert parts[0].name == "doc_parte_01_pg1-2.pdf"

    def test_split_pdf_com_senha(self, tmp_path, encrypted_pdf):
        with pytest.raises(pdf_ops.PdfError, match="senha"):
            pdf_ops.split_individual(encrypted_pdf, tmp_path, "x")

    def test_split_nao_sobrescreve(self, tmp_path, pdf2):
        # Separar duas vezes: a segunda leva sufixo " (2)" em vez de destruir.
        primeira = pdf_ops.split_individual(pdf2, tmp_path / "s", "doc")
        segunda = pdf_ops.split_individual(pdf2, tmp_path / "s", "doc")
        assert primeira[0].name == "doc_pagina_001.pdf"
        assert segunda[0].name == "doc_pagina_001 (2).pdf"
        assert all(p.exists() for p in primeira + segunda)

    def test_split_ranges_nao_sobrescreve(self, tmp_path, pdf3):
        a = pdf_ops.split_by_ranges(pdf3, tmp_path / "s", "doc", [(1, 2)])
        b = pdf_ops.split_by_ranges(pdf3, tmp_path / "s", "doc", [(1, 2)])
        assert a[0] != b[0] and a[0].exists() and b[0].exists()

    def test_split_erro_de_escrita_amigavel(self, tmp_path, pdf2):
        # Pasta de saída "embaixo" de um ARQUIVO: mkdir falha -> PdfError claro.
        bloqueio = tmp_path / "arquivo.txt"
        bloqueio.write_text("x")
        with pytest.raises(pdf_ops.PdfError, match="Não foi possível salvar"):
            pdf_ops.split_individual(pdf2, bloqueio / "sub", "doc")

    def test_count_pages_corrompido(self, corrupt_pdf):
        with pytest.raises(pdf_ops.PdfError):
            pdf_ops.count_pages(corrupt_pdf)


class TestRoundTrip:
    def test_juntar_e_separar_de_volta(self, tmp_path, pdf3, pdf2):
        """Fluxo completo: junta 3+2, separa em 3 e 2 de novo."""
        merged = pdf_ops.merge_items(_s(pdf3, pdf2), tmp_path / "m.pdf")
        parts = pdf_ops.split_by_ranges(
            merged, tmp_path / "s", "volta", [(1, 3), (4, 5)]
        )
        assert [pdf_ops.count_pages(p) for p in parts] == [3, 2]

    def test_pdf_grande_100_paginas(self, tmp_path):
        grande = make_pdf(tmp_path / "grande.pdf", 100, "G")
        merged = pdf_ops.merge_items(_s(grande, grande), tmp_path / "m.pdf")
        assert pdf_ops.count_pages(merged) == 200
