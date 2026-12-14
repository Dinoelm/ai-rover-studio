#!/usr/bin/env bash
# ==============================================================================
# install.sh — Turnkey setup for AI-Rover Studio (Ubuntu)
#
# Usage:
#   ./install.sh                   — auto-detect GPU (CPU-only PyTorch if no NVIDIA GPU)
#   ./install.sh --cpu             — force lightweight CPU-only PyTorch (~200 MB, no CUDA)
#   ./install.sh --cuda            — force CUDA PyTorch (~3.5 GB, NVIDIA GPUs only)
#   ./install.sh --bundle-usb      — download lightweight CPU-only wheels into ./wheels/
#                                    for 100% offline USB install on a non-CUDA PC
#   ./install.sh --bundle-usb --cuda — same, but bundling CUDA wheels
# ==============================================================================
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="${PROJECT_DIR}/.venv"
MODELS_DIR="${PROJECT_DIR}/models"
WHEELS_DIR="${PROJECT_DIR}/wheels"
MODEL_FILE="${MODELS_DIR}/yolo11n.pt"
MODEL_URL="https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n.pt"
MOBILENET_FILE="${MODELS_DIR}/mobilenet_v3_small.pth"
MOBILENET_URL="https://download.pytorch.org/models/mobilenet_v3_small-047dcff4.pth"
TORCH_CPU_INDEX="https://download.pytorch.org/whl/cpu"

BUNDLE_USB=false
TORCH_MODE="auto"  # auto | cpu | cuda

for arg in "$@"; do
  case "${arg}" in
    --bundle-usb) BUNDLE_USB=true ;;
    --cpu)        TORCH_MODE="cpu" ;;
    --cuda)       TORCH_MODE="cuda" ;;
    *)
      echo "Unknown option: ${arg}"
      echo "Valid options: --cpu, --cuda, --bundle-usb"
      exit 1
      ;;
  esac
done

# Detect whether this machine has an NVIDIA GPU (unless overridden)
if [[ "${TORCH_MODE}" == "auto" ]]; then
  if [[ "${BUNDLE_USB}" == "true" ]]; then
    # USB bundles default to lightweight CPU-only wheels for portability to non-CUDA PCs
    TORCH_MODE="cpu"
  elif command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi -L >/dev/null 2>&1; then
    TORCH_MODE="cuda"
  else
    TORCH_MODE="cpu"
  fi
fi

echo "============================================================"
echo "  AI-Rover LEGO WeDo 2.0 — Environment Setup (Ubuntu)"
echo "  Project directory: ${PROJECT_DIR}"
echo "  PyTorch target:    ${TORCH_MODE^^}"
echo "============================================================"

# 1. Check system packages (python3, venv, bluez, OpenCV runtime libs)
echo ""
echo "[1/5] Checking Ubuntu system dependencies..."

# Prefer Python 3.12 / 3.11 / 3.13 (stable prebuilt wheels for PyTorch/Ultralytics/OpenCV),
# otherwise fall back to default python3
PYTHON_BIN=""
for candidate in python3.12 python3.11 python3.13 python3; do
  if command -v "${candidate}" >/dev/null 2>&1; then
    PYTHON_BIN="$(command -v "${candidate}")"
    break
  fi
done

if [[ -z "${PYTHON_BIN}" ]]; then
  echo "ERROR: python3 not found. Install it with: sudo apt update && sudo apt install -y python3 python3-venv python3-pip"
  exit 1
fi

PY_VER=$("${PYTHON_BIN}" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
echo "  Selected Python ${PY_VER} (${PYTHON_BIN})"

MISSING_APT=()
if ! "${PYTHON_BIN}" -m ensurepip --version >/dev/null 2>&1; then
  MISSING_APT+=("python${PY_VER}-venv")
fi
if ! command -v bluetoothctl >/dev/null 2>&1; then
  MISSING_APT+=("bluez")
fi
if ! dpkg -s libgl1 >/dev/null 2>&1 && ! dpkg -s libgl1-mesa-glx >/dev/null 2>&1; then
  MISSING_APT+=("libgl1")
fi
if ! dpkg -s libglib2.0-0 >/dev/null 2>&1 && ! dpkg -s libglib2.0-0t64 >/dev/null 2>&1; then
  MISSING_APT+=("libglib2.0-0")
fi

if [[ ${#MISSING_APT[@]} -gt 0 ]]; then
  echo "  Missing system packages: ${MISSING_APT[*]}"
  echo "  Run this command (requires sudo password):"
  echo "    sudo apt update && sudo apt install -y ${MISSING_APT[*]}"
  read -r -p "  Install automatically now? [Y/n]: " ANS
  ANS=${ANS:-Y}
  if [[ "${ANS}" =~ ^[Yy]$ ]]; then
    sudo apt update
    sudo apt install -y "${MISSING_APT[@]}"
  else
    echo "  Cannot continue without the required system packages. Exiting."
    exit 1
  fi
else
  echo "  All required system packages are already installed."
fi

# Check Bluetooth daemon status
if command -v systemctl >/dev/null 2>&1; then
  if ! systemctl is-active --quiet bluetooth; then
    echo "  WARNING: bluetooth service is not active. Start it with:"
    echo "    sudo systemctl enable --now bluetooth"
  else
    echo "  Bluetooth service is active."
  fi
fi

# 2. Create isolated Python virtual environment (.venv)
echo ""
echo "[2/5] Creating isolated Python environment (.venv)..."
if [[ ! -d "${VENV_DIR}" ]]; then
  "${PYTHON_BIN}" -m venv "${VENV_DIR}"
  echo "  Created: ${VENV_DIR} (Python ${PY_VER})"
else
  echo "  Using existing: ${VENV_DIR}"
fi

# shellcheck disable=SC1091
source "${VENV_DIR}/bin/activate"
python -m pip install --upgrade pip setuptools wheel

# Helper: online install respecting CPU vs CUDA target
install_online() {
  if [[ "${TORCH_MODE}" == "cpu" ]]; then
    echo "  Installing lightweight CPU-only PyTorch (no CUDA bloat)..."
    pip install --index-url "${TORCH_CPU_INDEX}" torch torchvision
  fi
  pip install -r "${PROJECT_DIR}/requirements.txt"
}

# 3. Install Python dependencies (offline wheels/ cache if available, else online)
echo ""
echo "[3/5] Installing Python dependencies..."
if [[ -d "${WHEELS_DIR}" ]] && [[ -n "$(ls -A "${WHEELS_DIR}" 2>/dev/null || true)" ]] && [[ "${BUNDLE_USB}" == "false" ]]; then
  echo "  Found local wheel cache (${WHEELS_DIR}) — attempting offline install..."
  if pip install --no-index --find-links="${WHEELS_DIR}" -r "${PROJECT_DIR}/requirements.txt"; then
    echo "  Packages installed offline from local wheel cache."
  else
    echo "  Offline install failed (possibly different Python version). Falling back to online install..."
    install_online
  fi
elif [[ "${BUNDLE_USB}" == "false" ]]; then
  install_online
fi

if [[ "${BUNDLE_USB}" == "true" ]]; then
  echo "  --bundle-usb enabled (${TORCH_MODE^^}): downloading wheels into ${WHEELS_DIR}..."
  rm -rf "${WHEELS_DIR}"
  mkdir -p "${WHEELS_DIR}"
  if [[ "${TORCH_MODE}" == "cpu" ]]; then
    # Download CPU-only torch & torchvision first, then pin them in a temp constraints file
    # so ultralytics does not pull 3+ GB of NVIDIA CUDA wheels from PyPI
    pip download --index-url "${TORCH_CPU_INDEX}" torch torchvision -d "${WHEELS_DIR}"
    CONSTRAINTS_FILE="$(mktemp)"
    python - "${WHEELS_DIR}" "${CONSTRAINTS_FILE}" <<'PYEOF'
import re, sys
from pathlib import Path
wdir, cfile = Path(sys.argv[1]), Path(sys.argv[2])
lines = []
for pkg in ("torch", "torchvision"):
    for whl in sorted(wdir.glob(f"{pkg}-*.whl")):
        m = re.match(rf"^{pkg}-([^-]+)-", whl.name)
        if m:
            lines.append(f"{pkg}=={m.group(1)}")
            break
cfile.write_text("\n".join(lines) + "\n", encoding="utf-8")
PYEOF
    pip download --extra-index-url "${TORCH_CPU_INDEX}" -c "${CONSTRAINTS_FILE}" -r "${PROJECT_DIR}/requirements.txt" -d "${WHEELS_DIR}"
    rm -f "${CONSTRAINTS_FILE}"
  else
    pip download -r "${PROJECT_DIR}/requirements.txt" -d "${WHEELS_DIR}"
  fi
  echo "  Done! All .whl files saved in ${WHEELS_DIR} ($(du -sh "${WHEELS_DIR}" | cut -f1))."
fi

# 4. Download pretrained yolo11n.pt inside the project folder
echo ""
echo "[4/5] Checking pretrained YOLO11n model..."
mkdir -p "${MODELS_DIR}"
if [[ -f "${MODEL_FILE}" ]]; then
  echo "  Model already present: ${MODEL_FILE} (skipping download)"
else
  echo "  Downloading yolo11n.pt to ${MODEL_FILE}..."
  if command -v curl >/dev/null 2>&1; then
    curl -fL --retry 3 -o "${MODEL_FILE}" "${MODEL_URL}"
  elif command -v wget >/dev/null 2>&1; then
    wget -O "${MODEL_FILE}" "${MODEL_URL}"
  else
    python -c "from ultralytics import YOLO; import shutil; m = YOLO('yolo11n.pt'); shutil.move('yolo11n.pt', '${MODEL_FILE}')"
  fi
  echo "  Model saved: ${MODEL_FILE}"
fi

if [[ -f "${MOBILENET_FILE}" ]]; then
  echo "  Teachable AI backbone already present: ${MOBILENET_FILE} (skipping download)"
else
  echo "  Downloading MobileNetV3-Small weights for offline Teach AI..."
  if command -v curl >/dev/null 2>&1; then
    curl -fL --retry 3 -o "${MOBILENET_FILE}" "${MOBILENET_URL}"
  elif command -v wget >/dev/null 2>&1; then
    wget -O "${MOBILENET_FILE}" "${MOBILENET_URL}"
  fi
  echo "  Teachable AI weights saved: ${MOBILENET_FILE}"
fi

# Generate printable QR code cards during setup
echo ""
echo "  Generating printable QR sign sheets in ${PROJECT_DIR}/qr_cards/..."
python "${PROJECT_DIR}/tools/generate_qr.py" || echo "  (Skipped — run later with: python tools/generate_qr.py)"

# 5. Check built-in AI-Rover Studio (offline visual block editor)
echo ""
echo "[5/5] Checking built-in AI-Rover Studio..."
if [[ ! -f "${PROJECT_DIR}/config.yaml" && -f "${PROJECT_DIR}/config.example.yaml" ]]; then
  cp "${PROJECT_DIR}/config.example.yaml" "${PROJECT_DIR}/config.yaml"
fi
if [[ -f "${PROJECT_DIR}/editor/index.html" ]] && [[ -f "${PROJECT_DIR}/editor/vendor/blockly.min.js" ]]; then
  echo "  AI-Rover Studio is ready (100% offline, opens automatically in your browser — no TurboWarp needed)."
else
  echo "  WARNING: editor/vendor/blockly.min.js is missing. Run install with internet or restore editor/vendor/."
fi

chmod +x "${PROJECT_DIR}/start.sh" "${PROJECT_DIR}/install.sh"

echo ""
echo "============================================================"
echo "  Setup complete!"
echo "  Next steps:"
echo "    1. Configure your webcam or phone IP in config.yaml (or in Studio -> Cameras)"
echo "    2. Launch AI-Rover Studio (blocks + camera): ./start.sh"
echo "    3. Quick autonomous hardware demo:           ./start.sh --demo"
echo "============================================================"
