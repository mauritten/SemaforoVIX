#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

PY_CMD="python3"
if ! command -v "$PY_CMD" >/dev/null 2>&1; then
  echo "[ERROR] No se encontro python3 instalado."
  exit 1
fi

if ! "$PY_CMD" -c "import streamlit, plotly, pandas, requests, tzdata" >/dev/null 2>&1; then
  echo "Instalando dependencias desde requirements.txt..."
  "$PY_CMD" -m pip install -r requirements.txt
fi

"$PY_CMD" -m streamlit run app.py