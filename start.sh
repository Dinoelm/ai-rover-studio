#!/usr/bin/env bash
# ==============================================================================
# start.sh — One-click launcher for AI-Rover Studio
#
# Default mode (recommended for students):
#   ./start.sh                 — launches the AI brain + opens built-in AI-Rover Studio
#                                (Visual Scratch block editor with live camera
#                                 right in your browser — no TurboWarp install needed!)
#
# Extra modes:
#   ./start.sh --hud           — also open the standalone OpenCV HUD window
#   ./start.sh --demo          — autonomous demo mode + OpenCV HUD (no browser editor)
#   ./start.sh --turbowarp     — open TurboWarp Desktop instead of the built-in Studio
#   ./start.sh --no-wedo       — simulation mode without LEGO WeDo 2.0 SmartHub
#   ./start.sh --no-browser    — run bridge without auto-opening a browser tab
#   ./start.sh --camera 0      — use the PC's built-in webcam
# ==============================================================================
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="${PROJECT_DIR}/.venv"

if [[ ! -f "${PROJECT_DIR}/config.yaml" && -f "${PROJECT_DIR}/config.example.yaml" ]]; then
  cp "${PROJECT_DIR}/config.example.yaml" "${PROJECT_DIR}/config.yaml"
fi

# First-run auto-setup: if .venv is missing (e.g. fresh clone/extract), run install.sh automatically
if [[ ! -d "${VENV_DIR}" ]]; then
  echo "[start.sh] First run detected (.venv not found) — running ./install.sh automatically..."
  bash "${PROJECT_DIR}/install.sh"
fi

OPEN_BROWSER=true
OPEN_HUD=false
LAUNCH_TW=false
PY_ARGS=()

for arg in "$@"; do
  case "${arg}" in
    --hud)
      OPEN_HUD=true
      ;;
    --no-browser)
      OPEN_BROWSER=false
      ;;
    --no-turbowarp)
      LAUNCH_TW=false
      ;;
    --turbowarp)
      LAUNCH_TW=true
      OPEN_BROWSER=false
      OPEN_HUD=true
      ;;
    --demo)
      OPEN_BROWSER=false
      OPEN_HUD=true
      PY_ARGS+=("--demo")
      ;;
    *)
      PY_ARGS+=("${arg}")
      ;;
  esac
done

if [[ "${OPEN_BROWSER}" == "true" ]]; then
  PY_ARGS+=("--open-browser")
fi
if [[ "${OPEN_HUD}" == "false" ]]; then
  PY_ARGS+=("--no-hud")
fi

export VIRTUAL_ENV="${VENV_DIR}"
export PATH="${VENV_DIR}/bin:${PATH}"
if [[ -f "${VENV_DIR}/bin/activate" ]]; then
  # shellcheck disable=SC1091
  source "${VENV_DIR}/bin/activate" >/dev/null 2>&1 || true
  export VIRTUAL_ENV="${VENV_DIR}"
  export PATH="${VENV_DIR}/bin:${PATH}"
fi

# Optional: launch TurboWarp Desktop if explicitly requested with --turbowarp
if [[ "${LAUNCH_TW}" == "true" ]]; then
  if [[ -x "${PROJECT_DIR}/turbowarp/TurboWarp.AppImage" ]]; then
    echo "[start.sh] Launching portable TurboWarp.AppImage..."
    nohup "${PROJECT_DIR}/turbowarp/TurboWarp.AppImage" >/dev/null 2>&1 &
  elif command -v turbowarp-desktop >/dev/null 2>&1; then
    echo "[start.sh] Launching TurboWarp Desktop..."
    nohup turbowarp-desktop >/dev/null 2>&1 &
  elif command -v flatpak >/dev/null 2>&1 && flatpak info org.turbowarp.TurboWarp >/dev/null 2>&1; then
    echo "[start.sh] Launching TurboWarp Desktop (Flatpak)..."
    nohup flatpak run org.turbowarp.TurboWarp >/dev/null 2>&1 &
  else
    echo "[start.sh] TurboWarp Desktop not found (use built-in AI-Rover Studio with ./start.sh instead)."
  fi
fi

echo "[start.sh] Starting AI-Rover brain & Studio..."
cd "${PROJECT_DIR}"
exec "${VENV_DIR}/bin/python" -m src.main "${PY_ARGS[@]}"
