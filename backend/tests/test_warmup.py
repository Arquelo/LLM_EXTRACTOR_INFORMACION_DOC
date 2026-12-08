"""Decisiones del arranque en frío, sin reservar RAM ni llamar a Ollama."""

from __future__ import annotations

import httpx
import pytest

from llm.warmup import bytes_a_reservar, modelo_en_memoria

_MB = 1024 * 1024


def test_no_reserva_si_el_techo_ya_alcanza() -> None:
    assert bytes_a_reservar(500 * _MB, 9000 * _MB, 8192 * _MB) is None


def test_espera_si_esta_pegado_al_techo() -> None:
    assert bytes_a_reservar(1900 * _MB, 2048 * _MB, 8192 * _MB) == 0


def test_reserva_un_paso_cuando_hay_hueco() -> None:
    assert bytes_a_reservar(400 * _MB, 4096 * _MB, 8192 * _MB) == 256 * _MB


def test_modelo_en_memoria_reconoce_etiqueta(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("llm.warmup.OLLAMA_MODEL", "llama3.2")
    cliente = httpx.Client()

    def _falso_get(url: str, timeout: float = 5):
        return httpx.Response(
            200,
            json={"models": [{"name": "llama3.2:latest"}]},
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(cliente, "get", _falso_get)
    assert modelo_en_memoria(client=cliente, model="llama3.2") is True


def test_modelo_en_memoria_vacio(monkeypatch: pytest.MonkeyPatch) -> None:
    cliente = httpx.Client()

    def _falso_get(url: str, timeout: float = 5):
        return httpx.Response(
            200,
            json={"models": []},
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(cliente, "get", _falso_get)
    assert modelo_en_memoria(client=cliente, model="llama3.2") is False
