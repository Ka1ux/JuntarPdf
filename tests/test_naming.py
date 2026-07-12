"""Testes de app/core/naming.py — nomes de saída, data, sanitização, colisão."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from app.core import naming

FIXED = datetime(2026, 7, 10, 14, 30, 45)


class TestBuildFilename:
    def test_padrao_nome_data(self):
        assert (
            naming.build_filename("Contrato", "{nome}_{data}", "%Y-%m-%d", FIXED)
            == "Contrato_2026-07-10.pdf"
        )

    def test_todos_os_campos(self):
        result = naming.build_filename(
            "Doc", "{nome}_{ano}{mes}{dia}_{hora}", "%Y-%m-%d", FIXED
        )
        assert result == "Doc_20260710_143045.pdf"

    def test_formato_data_brasileiro(self):
        assert (
            naming.build_filename("Nota", "{nome}_{data}", "%d-%m-%Y", FIXED)
            == "Nota_10-07-2026.pdf"
        )

    def test_padrao_invalido_cai_no_default(self):
        # Chave inexistente no padrão não pode explodir — usa o padrão seguro.
        result = naming.build_filename("Doc", "{inexistente}", "%Y-%m-%d", FIXED)
        assert result == "Doc_2026-07-10.pdf"

    def test_padrao_vazio_de_chaves_malformadas(self):
        result = naming.build_filename("Doc", "{nome", "%Y-%m-%d", FIXED)
        # '{nome' sem fechar é ValueError no format — fallback seguro.
        assert result == "Doc_2026-07-10.pdf"

    def test_nome_vazio_vira_documento(self):
        result = naming.build_filename("", "{nome}_{data}", "%Y-%m-%d", FIXED)
        assert result == "documento_2026-07-10.pdf"

    def test_sempre_termina_em_pdf(self):
        assert naming.build_filename("X", "{nome}", "%Y-%m-%d", FIXED).endswith(".pdf")

    def test_nao_duplica_extensao(self):
        result = naming.build_filename("Doc.pdf", "{nome}", "%Y-%m-%d", FIXED)
        assert result == "Doc.pdf"


class TestSanitize:
    def test_remove_caracteres_invalidos_windows(self):
        assert naming.sanitize('a<b>c:d"e/f\\g|h?i*j') == "a_b_c_d_e_f_g_h_i_j"

    def test_remove_ponto_final(self):
        # Windows não permite nome terminando em ponto.
        assert naming.sanitize("doc.") == "doc"

    def test_vazio_vira_documento(self):
        assert naming.sanitize("   ") == "documento"

    def test_acentos_preservados(self):
        assert naming.sanitize("Relatório Ação") == "Relatório Ação"

    def test_nomes_reservados_windows(self):
        # 'con.pdf' é tratado pelo Windows como dispositivo — gravação falha.
        assert naming.sanitize("con") == "_con"
        assert naming.sanitize("CON") == "_CON"
        assert naming.sanitize("nul.pdf") == "_nul.pdf"
        assert naming.sanitize("com1") == "_com1"
        assert naming.sanitize("console") == "console"  # só o nome exato

    def test_caracteres_de_controle_removidos(self):
        assert naming.sanitize("doc\x00\x1fx") == "doc__x"


class TestUniquePath:
    def test_sem_colisao_retorna_direto(self, tmp_path: Path):
        assert naming.unique_path(tmp_path, "a.pdf") == tmp_path / "a.pdf"

    def test_colisao_adiciona_sufixo(self, tmp_path: Path):
        (tmp_path / "a.pdf").write_bytes(b"x")
        assert naming.unique_path(tmp_path, "a.pdf") == tmp_path / "a (2).pdf"

    def test_colisao_dupla(self, tmp_path: Path):
        (tmp_path / "a.pdf").write_bytes(b"x")
        (tmp_path / "a (2).pdf").write_bytes(b"x")
        assert naming.unique_path(tmp_path, "a.pdf") == tmp_path / "a (3).pdf"
