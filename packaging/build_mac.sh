#!/usr/bin/env bash
set -euo pipefail  # Exit immediately on error, unset var, or failed pipe

# ─── Resolve repository root ──────────────────────────────────────────────────
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${REPO_ROOT}"

# ─── Version & Target Arch ────────────────────────────────────────────────────
# Read version from VERSION file (single source of truth).
VERSION="$(tr -d '[:space:]' < VERSION)"
APP_NAME="ThermaliZed"

RAW_ARCH="${ARCH:-$(uname -m)}"
case "${RAW_ARCH}" in
    x86_64|amd64|x64)
        ARCH_LABEL="x64"
        ;;
    arm64|aarch64)
        ARCH_LABEL="arm64"
        ;;
    *)
        ARCH_LABEL="${RAW_ARCH}"
        ;;
esac

DMG_NAME="${APP_NAME}_Mac_${ARCH_LABEL}_v${VERSION}.dmg"
DMG_PATH="dist/${DMG_NAME}"

# Select Python interpreter: explicit $PYTHON > local .venv > python3
if [ -n "${PYTHON:-}" ]; then
    PYTHON_BIN="${PYTHON}"
elif [ -x ".venv/bin/python" ]; then
    PYTHON_BIN=".venv/bin/python"
else
    PYTHON_BIN="python3"
fi

echo "=================================================="
echo "  Building ${APP_NAME} (${ARCH_LABEL}) — version ${VERSION}"
echo "  Python: ${PYTHON_BIN}"
echo "=================================================="

# ─── Clean previous build artifacts ───────────────────────────────────────────
echo ""
echo "[1/4] Cleaning previous builds..."
STAGING="/tmp/${APP_NAME}_dmg_staging_${ARCH_LABEL}"
rm -rf build/ dist/ "${STAGING}"

# ─── PyInstaller build ─────────────────────────────────────────────────────────
echo ""
echo "[2/4] Building .app bundle with PyInstaller..."
"${PYTHON_BIN}" -m PyInstaller ThermaliZed.spec --clean --noconfirm

# Verify the .app was created
if [ ! -d "dist/${APP_NAME}.app" ]; then
    echo "Error: dist/${APP_NAME}.app not found. Build failed?"
    exit 1
fi

# ─── Create .dmg ───────────────────────────────────────────────────────────────
echo ""
echo "[3/4] Creating .dmg installer..."
mkdir -p "${STAGING}"

# Copy .app into staging and create a symlink to /Applications (drag-to-install UX)
cp -R "dist/${APP_NAME}.app" "${STAGING}/"
ln -s /Applications "${STAGING}/Applications"

# Build the DMG from the staging folder
hdiutil create \
    -volname "${APP_NAME} ${VERSION}" \
    -srcfolder "${STAGING}" \
    -ov \
    -format UDZO \
    "${DMG_PATH}"

# Clean up staging directory
rm -rf "${STAGING}"

# ─── Done ──────────────────────────────────────────────────────────────────────
echo ""
echo "[4/4] Done!"
echo "Installer created: ${DMG_PATH}"
echo "    Size: $(du -sh "${DMG_PATH}" | cut -f1)"
