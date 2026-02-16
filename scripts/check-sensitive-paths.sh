#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(git rev-parse --show-toplevel)"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${REPO_ROOT}"

PATTERN='(/Users/|/home/|C:\\|Desktop/CodexProjects|file://|vscode://)'
TMP_REPORT="${TMPDIR:-/tmp}/vte-sensitive-paths.$$"
> "${TMP_REPORT}"

if [[ "${PROJECT_ROOT}" == "${REPO_ROOT}" ]]; then
  FILE_STREAM_CMD=(git ls-files)
  PROJECT_PREFIX=""
else
  PROJECT_PREFIX="${PROJECT_ROOT#${REPO_ROOT}/}/"
  FILE_STREAM_CMD=(git ls-files "${PROJECT_PREFIX}")
fi

while IFS= read -r tracked_file; do
  file="${tracked_file}"
  display_file="${tracked_file}"
  if [[ -n "${PROJECT_PREFIX}" ]]; then
    display_file="${tracked_file#${PROJECT_PREFIX}}"
  fi

  case "${display_file}" in
    data/jobs/*|scripts/check-sensitive-paths.sh)
      continue
      ;;
  esac

  if [[ ! -f "${file}" ]]; then
    continue
  fi

  if grep -nI -E "${PATTERN}" "${file}" >/dev/null; then
    grep -nI -E "${PATTERN}" "${file}" | sed "s|^|${display_file}:|" >> "${TMP_REPORT}"
  fi
done < <("${FILE_STREAM_CMD[@]}")

if [[ -s "${TMP_REPORT}" ]]; then
  echo "Sensitive path patterns detected:"
  cat "${TMP_REPORT}"
  rm -f "${TMP_REPORT}"
  exit 1
fi

rm -f "${TMP_REPORT}"
echo "Sensitive path scan passed."
