"""Testes de interface (pytest-qt) — threading e proteção de fechamento.

Cobrem exatamente a área do bug crítico encontrado em revisão: callbacks de
worker executando na thread errada e fechamento durante operação.
"""

from __future__ import annotations

import threading
import time

import pytest

pytest.importorskip("pytestqt")

from app.core import pdf_ops  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402


@pytest.fixture
def window(qtbot):
    w = MainWindow()
    qtbot.addWidget(w)
    return w


class TestCancelamento:
    def test_cancela_operacao_em_andamento(self, qtbot, window):
        """Botão Cancelar aborta o worker e leva ao estado 'cancelado'."""
        def slow(cancel=None):
            for _ in range(200):
                if cancel and cancel():
                    raise pdf_ops.OperationCancelled()
                time.sleep(0.01)
            return "terminou"

        window._run(slow, cancellable=True, on_success=lambda r: None)
        assert not window.cancel_btn.isHidden()   # botão aparece durante a op.
        window._request_cancel()                  # simula clique no Cancelar
        qtbot.waitUntil(lambda: window._thread is None, timeout=5000)
        assert window.cancel_btn.isHidden()
        assert window.centralWidget().isEnabled()


class TestWorkerThreading:
    def test_callback_de_sucesso_roda_na_main_thread(self, qtbot, window):
        """REGRESSÃO: lambda conectado a sinal rodava na worker thread."""
        main_tid = threading.get_ident()
        seen = {}

        def on_success(result):
            seen["tid"] = threading.get_ident()
            seen["result"] = result

        window._run(lambda: 42, on_success=on_success)
        qtbot.waitUntil(lambda: "tid" in seen, timeout=5000)

        assert seen["result"] == 42
        assert seen["tid"] == main_tid, "callback deve rodar na main thread"

    def test_erro_roda_na_main_thread_e_reabilita_janela(self, qtbot, window, monkeypatch):
        main_tid = threading.get_ident()
        seen = {}
        monkeypatch.setattr(
            window, "_error", lambda msg: seen.update(tid=threading.get_ident(), msg=msg)
        )

        def explode():
            raise RuntimeError("boom")

        window._run(explode, success_msg=lambda r: "nunca")
        qtbot.waitUntil(lambda: "tid" in seen, timeout=5000)

        assert seen["tid"] == main_tid
        assert "boom" in seen["msg"]
        assert window.isEnabled(), "janela deve ser reabilitada após falha"

    def test_thread_e_limpa_apos_conclusao(self, qtbot, window):
        window._run(lambda: "ok", on_success=lambda r: None)
        qtbot.waitUntil(lambda: window._thread is None, timeout=5000)
        assert window._worker is None

    def test_segunda_operacao_bloqueada_enquanto_roda(self, qtbot, window, monkeypatch):
        erros = []
        monkeypatch.setattr(window, "_error", erros.append)

        window._run(lambda: time.sleep(0.3) or "ok", on_success=lambda r: None)
        window._run(lambda: "outra", on_success=lambda r: None)  # deve ser recusada

        assert erros and "Aguarde" in erros[0]
        qtbot.waitUntil(lambda: window._thread is None, timeout=5000)


class TestCloseGuard:
    def test_fechar_durante_operacao_e_bloqueado(self, qtbot, window, monkeypatch):
        """REGRESSÃO: fechar com QThread vivo abortava o processo."""
        # Sem diálogo real no teste headless:
        monkeypatch.setattr(
            "app.ui.main_window.QMessageBox.warning", lambda *a, **k: None
        )
        window._run(lambda: time.sleep(0.3) or "ok", on_success=lambda r: None)

        assert window.close() is False, "close() deve ser recusado durante operação"

        qtbot.waitUntil(lambda: window._thread is None, timeout=5000)
        assert window.close() is True, "close() deve funcionar após terminar"
