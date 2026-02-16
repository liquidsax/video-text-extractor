#!/usr/bin/env bash
set -euo pipefail

if [[ -z "${WHISPER_DEVICE:-}" || "${WHISPER_DEVICE}" == "auto" ]]; then
  if [[ "${RUN_PROFILE:-cpu}" == "gpu" ]]; then
    export WHISPER_DEVICE="cuda"
  else
    export WHISPER_DEVICE="cpu"
  fi
fi

exec python -m worker.run
