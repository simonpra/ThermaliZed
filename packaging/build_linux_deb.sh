#!/usr/bin/env bash
set -euo pipefail

# ─── Resolve repository root ──────────────────────────────────────────────────
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${REPO_ROOT}"

# ─── Version & Package Metadata ───────────────────────────────────────────────
VERSION="$(tr -d '[:space:]' < VERSION)"
# Debian sorts '0.2.1~alpha' before '0.2.1' so stable releases upgrade cleanly.
# '~' belongs only in the control Version field: GitHub renames it to '.' in
# release asset names, which would no longer match SHA256SUMS.txt.
DEB_VERSION="${VERSION//-/\~}"
PKG_NAME="thermalized"
APP_NAME="ThermaliZed"
# PyInstaller cannot cross-compile: the package is for the system that builds it
# (amd64 on a PC, arm64 on a 64-bit Raspberry Pi OS).
ARCH="$(dpkg --print-architecture)"
DEB_NAME="${PKG_NAME}_${VERSION}_${ARCH}.deb"
DEB_PATH="dist/${DEB_NAME}"
STAGING="build/deb_staging"

# Select Python interpreter: explicit $PYTHON > local .venv > python3
if [ -n "${PYTHON:-}" ]; then
    PYTHON_BIN="${PYTHON}"
elif [ -x ".venv/bin/python" ]; then
    PYTHON_BIN=".venv/bin/python"
else
    PYTHON_BIN="python3"
fi

echo "=================================================="
echo "  Building ${APP_NAME} (Linux ${ARCH} .deb) — version ${VERSION} (deb: ${DEB_VERSION})"
echo "  Python: ${PYTHON_BIN}"
echo "=================================================="

# ─── Clean previous build artifacts ───────────────────────────────────────────
echo ""
echo "[1/4] Cleaning previous builds..."
rm -rf build/ dist/

# ─── PyInstaller build ─────────────────────────────────────────────────────────
echo ""
echo "[2/4] Building Linux bundle with PyInstaller..."
"${PYTHON_BIN}" -m PyInstaller ThermaliZed.spec --clean --noconfirm

if [ ! -x "dist/${APP_NAME}/${APP_NAME}" ]; then
    echo "Error: dist/${APP_NAME}/${APP_NAME} not found or not executable. Build failed?"
    exit 1
fi

# ─── Assemble Debian package staging tree ──────────────────────────────────────
echo ""
echo "[3/4] Staging Debian package structure..."
mkdir -p \
    "${STAGING}/DEBIAN" \
    "${STAGING}/opt/${PKG_NAME}" \
    "${STAGING}/usr/bin" \
    "${STAGING}/usr/share/applications" \
    "${STAGING}/usr/share/doc/${PKG_NAME}" \
    "${STAGING}/usr/share/icons/hicolor/128x128/apps"

cp -a "dist/${APP_NAME}/." "${STAGING}/opt/${PKG_NAME}/"
ln -s "/opt/${PKG_NAME}/${APP_NAME}" "${STAGING}/usr/bin/${PKG_NAME}"

cat > "${STAGING}/DEBIAN/control" <<EOF
Package: ${PKG_NAME}
Version: ${DEB_VERSION}
Section: science
Priority: optional
Architecture: ${ARCH}
Maintainer: Simon Pra <simonpra@users.noreply.github.com>
Depends: libgl1, libglib2.0-0, libx11-6, libxcb1
Description: Real-time visualization and processing of Topdon TC001 thermal camera data
 ThermaliZed reads raw 16-bit YUV frames from USB thermal cameras,
 normalizes and colormaps them, and provides plugin-driven overlays,
 snapshots, and lossless .trv video recording and playback.
EOF

cat > "${STAGING}/usr/share/applications/${PKG_NAME}.desktop" <<'EOF'
[Desktop Entry]
Name=ThermaliZed
Comment=Real-time thermal camera viewer for Topdon TC001
Exec=/opt/thermalized/ThermaliZed
Icon=thermalized
Terminal=false
Type=Application
Categories=Science;Utility;Graphics;
EOF

cp "thermalized.png" "${STAGING}/usr/share/icons/hicolor/128x128/apps/${PKG_NAME}.png"

cp "LICENSE" "${STAGING}/usr/share/doc/${PKG_NAME}/copyright"

# Enforce standard Debian permissions
find "${STAGING}" -type d -exec chmod 0755 {} +
chmod 0755 "${STAGING}/opt/${PKG_NAME}/${APP_NAME}"
chmod 0644 "${STAGING}/DEBIAN/control"
chmod 0644 "${STAGING}/usr/share/applications/${PKG_NAME}.desktop"
chmod 0644 "${STAGING}/usr/share/icons/hicolor/128x128/apps/${PKG_NAME}.png"
chmod 0644 "${STAGING}/usr/share/doc/${PKG_NAME}/copyright"

# ─── Build .deb ────────────────────────────────────────────────────────────────
echo ""
echo "[4/4] Building .deb package..."
dpkg-deb --build --root-owner-group "${STAGING}" "${DEB_PATH}"

echo ""
echo "Package created: ${DEB_PATH}"
echo "    Size: $(du -sh "${DEB_PATH}" | cut -f1)"
