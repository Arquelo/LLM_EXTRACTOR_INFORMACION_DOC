#!/bin/sh
# Arranque del contenedor en Railway.
# La API escucha de inmediato en $PORT. Si RUN_OLLAMA=1, Ollama y el
# modelo se preparan en segundo plano (el primer extract espera a que
# termine la descarga).
set -eu

cd "$(dirname "$0")/.."

if [ "${RUN_OLLAMA:-0}" != "1" ]; then
  exec python server.py
fi

export OLLAMA_HOST="${OLLAMA_HOST:-127.0.0.1:11434}"
export OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://127.0.0.1:11434}"
export OLLAMA_MODELS="${OLLAMA_MODELS:-/data/ollama}"
export OLLAMA_NUM_PARALLEL="${OLLAMA_NUM_PARALLEL:-1}"
export OLLAMA_MAX_LOADED_MODELS="${OLLAMA_MAX_LOADED_MODELS:-1}"
export OLLAMA_KEEP_ALIVE="${OLLAMA_KEEP_ALIVE:-10m}"
export OLLAMA_CONTEXT_LENGTH="${OLLAMA_CONTEXT_LENGTH:-4096}"
export OLLAMA_NO_CLOUD="${OLLAMA_NO_CLOUD:-1}"
mkdir -p "$OLLAMA_MODELS"

# llama.cpp toma los núcleos del host, no la cuota del contenedor.
# Sin este tope, en Railway el modelo baja a ~1 token/s.
if [ -z "${OLLAMA_NUM_THREAD:-}" ] && [ -r /sys/fs/cgroup/cpu.max ]; then
  quota=$(awk '{print $1}' /sys/fs/cgroup/cpu.max)
  period=$(awk '{print $2}' /sys/fs/cgroup/cpu.max)
  if [ "$quota" != "max" ] && [ -n "${period}" ] && [ "$period" -gt 0 ]; then
    threads=$(( (quota + period - 1) / period ))
    if [ "$threads" -lt 1 ]; then
      threads=1
    fi
    export OLLAMA_NUM_THREAD="$threads"
    echo "Ollama: hilos limitados a ${threads}"
  fi
fi

echo "Arrancando Ollama en ${OLLAMA_HOST} (modelos en ${OLLAMA_MODELS})"
ollama serve &
ollama_pid=$!

(
  i=0
  while [ "$i" -lt 90 ]; do
    if curl -sf "http://127.0.0.1:11434/api/tags" >/dev/null; then
      echo "Descargando modelo ${OLLAMA_MODEL:-llama3.2}"
      if ollama pull "${OLLAMA_MODEL:-llama3.2}"; then
        echo "Modelo ${OLLAMA_MODEL:-llama3.2} listo"
      else
        echo "No se pudo descargar el modelo" >&2
      fi
      exit 0
    fi
    i=$((i + 1))
    sleep 1
  done
  echo "Ollama no respondió; /health seguirá en error" >&2
) &

python server.py &
api_pid=$!

terminar() {
  kill "$api_pid" "$ollama_pid" 2>/dev/null || true
  wait 2>/dev/null || true
  exit 0
}
trap terminar TERM INT

status=0
wait "$api_pid" || status=$?
kill "$ollama_pid" 2>/dev/null || true
exit "$status"
