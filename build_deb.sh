#!/usr/bin/env bash
set -euo pipefail

VERSION="${1:-1.0.0}"
VERSION="${VERSION#v}"
ARCH="$(dpkg --print-architecture)"

echo "Building Serial Port Notifier v${VERSION} (${ARCH})..."

# Create/reuse an isolated build venv to satisfy PEP 668 (externally-managed-environment)
VENV_DIR=".build_venv"
if [ ! -d "${VENV_DIR}" ]; then
    python3 -m venv "${VENV_DIR}" || {
        echo "Failed to create venv. Install it with: sudo apt install -y python3-venv"
        exit 1
    }
fi

"${VENV_DIR}/bin/python" -m pip install --upgrade pip
"${VENV_DIR}/bin/python" -m pip install -r requirements.txt pyinstaller

# Build Linux binary with PyInstaller
"${VENV_DIR}/bin/pyinstaller" --clean SerialPortNotifier.spec

# Stage .deb package layout
rm -rf deb_dir
mkdir -p deb_dir/DEBIAN
mkdir -p deb_dir/usr/bin
mkdir -p deb_dir/usr/share/serial-port-notifier/assets
mkdir -p deb_dir/usr/share/applications
mkdir -p dist_release

cat > deb_dir/DEBIAN/control <<EOF
Package: serial-port-notifier
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: ${ARCH}
Maintainer: Bhargav Vadaliya
Description: Real-time Serial Port monitor and notifier utility.
EOF

cat > deb_dir/usr/share/applications/serial-port-notifier.desktop <<EOF
[Desktop Entry]
Type=Application
Name=Serial Port Notifier
Comment=Real-time Serial Port monitor and notifier
Exec=/usr/bin/serial-port-notifier
Icon=/usr/share/serial-port-notifier/assets/logo.png
Terminal=false
Categories=Utility;Development;
EOF

cp dist/SerialPortNotifier deb_dir/usr/bin/serial-port-notifier
cp -r assets/* deb_dir/usr/share/serial-port-notifier/assets/

chmod 755 deb_dir/usr/bin/serial-port-notifier
chmod -R 755 deb_dir/DEBIAN

OUTPUT_DEB="dist_release/SerialPortNotifier-v${VERSION}-linux-${ARCH}.deb"
dpkg-deb --build deb_dir "${OUTPUT_DEB}"

echo "Built: ${OUTPUT_DEB}"
echo "Install with: sudo apt install ./${OUTPUT_DEB}"
