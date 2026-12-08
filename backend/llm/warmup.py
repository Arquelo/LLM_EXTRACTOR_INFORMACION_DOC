"""Arranque en frío de la RAM y del modelo en Railway.

Railway sube `memory.max` cuando el contenedor se acerca al techo, no cuando
un proceso pide 1 GB de un golpe. Este módulo llena el techo de a poco,
espera a que la plataforma lo aumente y solo entonces carga `llama3.2`.

Ollama suelta el modelo solo si nadie lo usa durante `OLLAMA_KEEP_ALIVE`.
La siguiente petición, con el modelo ya residente, no vuelve a calentar.
"""

from __future__ import annotations

import ctypes
import logging
import os
import time
from typing import Any

import httpx

from settings.config import OLLAMA_BASE_URL, OLLAMA_KEEP_ALIVE, OLLAMA_MODEL

logger = logging.getLogger(__name__)

_MB = 1024 * 1024
_PASO = 256 * _MB
_MARGEN = 192 * _MB
_HUECO_MINIMO = 64 * _MB
_CANDADO = os.getenv("OLLAMA_WARMUP_LOCK", "/tmp/extractor-warmup.lock")


def warmup_activo() -> bool:
    return os.getenv("OLLAMA_WARMUP", "").strip() == "1"


def objetivo_bytes() -> int:
    return int(os.getenv("OLLAMA_WARMUP_MB", "8192")) * _MB


def espera_escala_seg() -> float:
    return float(os.getenv("OLLAMA_WARMUP_ESPERA", "20"))


def tope_seg() -> float:
    return float(os.getenv("OLLAMA_WARMUP_MAX_SEG", "480"))


def _leer_tope(ruta: str) -> int | None:
    try:
        texto = open(ruta, encoding="utf-8").read().strip()
    except OSError:
        return None
    if not texto or texto == "max":
        return None
    try:
        return int(texto)
    except ValueError:
        return None


def limites_memoria() -> tuple[int, int] | None:
    """(uso actual, techo) del cgroup v2. None si no hay tope que empujar.

    Si existe `memory.high`, ese es el límite que Railway va subiendo.
    `memory.max` es el tope duro del plan.
    """
    try:
        actual = int(open("/sys/fs/cgroup/memory.current", encoding="utf-8").read())
    except (OSError, ValueError):
        return None
    techos = [
        n
        for n in (
            _leer_tope("/sys/fs/cgroup/memory.high"),
            _leer_tope("/sys/fs/cgroup/memory.max"),
        )
        if n is not None
    ]
    if not techos:
        return None
    return actual, min(techos)


def bytes_a_reservar(
    actual: int,
    limite: int,
    objetivo: int,
    *,
    margen: int = _MARGEN,
    paso: int = _PASO,
) -> int | None:
    """Cuántos bytes reservar ahora.

    None: el techo ya cubre el objetivo.
    0: estamos pegados al techo; hay que esperar a que Railway lo suba.
    """
    if limite >= objetivo:
        return None
    hueco = limite - actual - margen
    if hueco < _HUECO_MINIMO:
        return 0
    return min(hueco, paso)


def _coincide(nombre: str, pedido: str) -> bool:
    nombre = (nombre or "").strip()
    pedido = (pedido or "").strip()
    if not nombre or not pedido:
        return False
    if nombre == pedido:
        return True
    return nombre.split(":", 1)[0] == pedido.split(":", 1)[0]


def modelo_en_memoria(
    *,
    base_url: str | None = None,
    model: str | None = None,
    client: httpx.Client | None = None,
) -> bool:
    """True si Ollama ya tiene el modelo cargado en RAM."""
    url = f"{(base_url or OLLAMA_BASE_URL).rstrip('/')}/api/ps"
    modelo = model or OLLAMA_MODEL
    try:
        if client is not None:
            respuesta = client.get(url, timeout=5)
        else:
            respuesta = httpx.get(url, timeout=5)
        respuesta.raise_for_status()
        data = respuesta.json()
    except (httpx.HTTPError, ValueError, TypeError):
        return False
    modelos = data.get("models") if isinstance(data, dict) else None
    if not isinstance(modelos, list):
        return False
    for item in modelos:
        if isinstance(item, dict) and _coincide(str(item.get("name", "")), modelo):
            return True
        if isinstance(item, dict) and _coincide(str(item.get("model", "")), modelo):
            return True
    return False


def _reservar(bloques: list[Any], cantidad: int) -> None:
    bloques.append(ctypes.create_string_buffer(cantidad))


def calentar_memoria() -> list[Any]:
    """Empuja el techo de RAM por pasos. Devuelve los bloques, todavía retenidos."""
    bloques: list[Any] = []
    objetivo = objetivo_bytes()
    inicio = time.time()
    while time.time() - inicio < tope_seg():
        info = limites_memoria()
        if info is None:
            print("warmup: sin tope de memoria que escalar", flush=True)
            break
        actual, limite = info
        paso = bytes_a_reservar(actual, limite, objetivo)
        if paso is None:
            print(
                f"warmup: techo {limite // _MB} MB cubre el objetivo {objetivo // _MB} MB",
                flush=True,
            )
            break
        if paso == 0:
            print(
                f"warmup: uso {actual // _MB} MB, techo {limite // _MB} MB; "
                f"esperando {espera_escala_seg():.0f}s a que Railway suba el límite",
                flush=True,
            )
            time.sleep(espera_escala_seg())
            continue
        print(
            f"warmup: reservando {paso // _MB} MB "
            f"(uso {actual // _MB} MB, techo {limite // _MB} MB)",
            flush=True,
        )
        try:
            _reservar(bloques, paso)
        except MemoryError:
            print("warmup: el sistema rechazó el bloque; esperando escala", flush=True)
            time.sleep(espera_escala_seg())
            continue
        time.sleep(3)
    return bloques


def precargar_modelo(*, base_url: str | None = None, model: str | None = None) -> None:
    """Genera un token para dejar el modelo residente. Reinicia el temporizador de descarga."""
    from llm.ollama_client import hilos_para_ollama

    url = f"{(base_url or OLLAMA_BASE_URL).rstrip('/')}/api/generate"
    modelo = model or OLLAMA_MODEL
    opciones: dict[str, Any] = {"num_predict": 1, "temperature": 0}
    hilos = hilos_para_ollama()
    if hilos > 0:
        opciones["num_thread"] = hilos
    payload = {
        "model": modelo,
        "prompt": "ok",
        "stream": False,
        "keep_alive": OLLAMA_KEEP_ALIVE,
        "options": opciones,
    }
    print(f"warmup: precargando {modelo} (keep_alive={OLLAMA_KEEP_ALIVE})", flush=True)
    respuesta = httpx.post(url, json=payload, timeout=httpx.Timeout(180.0, connect=10.0))
    if respuesta.is_error:
        raise RuntimeError(
            f"No se pudo precargar {modelo}: {respuesta.status_code} {respuesta.text[:400]}"
        )


def asegurar_modelo_en_memoria() -> None:
    """Calienta la RAM y carga el modelo si todavía no está residente.

    No hace nada fuera del contenedor (`OLLAMA_WARMUP` distinto de 1).
    Varios procesos comparten un candado para no reservar la RAM dos veces.
    """
    if not warmup_activo():
        return

    lock = open(_CANDADO, "a+", encoding="utf-8")
    try:
        try:
            import fcntl

            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        except ImportError:
            pass
        if modelo_en_memoria():
            print("warmup: el modelo ya está en memoria", flush=True)
            return
        bloques = calentar_memoria()
        try:
            precargar_modelo()
        finally:
            del bloques
        print("warmup: modelo cargado; la RAM de apoyo ya se soltó", flush=True)
    finally:
        try:
            import fcntl

            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
        except ImportError:
            pass
        lock.close()
