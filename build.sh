#!/bin/bash

# OpenVpn Connect - Debian Package Builder with Version Management
# This script builds a .deb package and manages versioning

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Read current version
if [ -f VERSION ]; then
    CURRENT_VERSION=$(cat VERSION)
else
    echo "1.0.0" > VERSION
    CURRENT_VERSION="1.0.0"
fi

echo -e "${GREEN}Current version: $CURRENT_VERSION${NC}"

# Parse command line arguments
AUTO_ACTION=""
MANUAL_VERSION=""

while [[ $# -gt 0 ]]; do
    case $1 in
        --patch)
            AUTO_ACTION="patch"
            shift
            ;;
        --keep)
            AUTO_ACTION="keep"
            shift
            ;;
        --version)
            AUTO_ACTION="manual"
            MANUAL_VERSION="$2"
            shift 2
            ;;
        *)
            shift
            ;;
    esac
done

# If running in CI and no action specified, default to keeping current version
if [ -n "$CI" ] && [ -z "$AUTO_ACTION" ]; then
    AUTO_ACTION="keep"
fi

if [ -z "$AUTO_ACTION" ]; then
    # Ask if we should increment version (only in interactive mode)
    read -p "Increment version? (y/n/manual): " -n 1 -r
    echo
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        AUTO_ACTION="patch"
    elif [[ $REPLY =~ ^[Mm]$ ]]; then
        AUTO_ACTION="manual"
    else
        AUTO_ACTION="keep"
    fi
fi

if [ "$AUTO_ACTION" == "patch" ]; then
    # Auto increment patch version
    IFS='.' read -ra VERSION_PARTS <<< "$CURRENT_VERSION"
    MAJOR="${VERSION_PARTS[0]}"
    MINOR="${VERSION_PARTS[1]}"
    PATCH="${VERSION_PARTS[2]}"
    PATCH=$((PATCH + 1))
    NEW_VERSION="$MAJOR.$MINOR.$PATCH"
    echo "$NEW_VERSION" > VERSION
    echo -e "${GREEN}Version incremented to: $NEW_VERSION${NC}"
elif [ "$AUTO_ACTION" == "manual" ]; then
    # Manual version entry
    if [ -z "$MANUAL_VERSION" ]; then
        read -p "Enter new version (e.g., 1.2.0): " MANUAL_VERSION
    fi
    NEW_VERSION="$MANUAL_VERSION"
    echo "$NEW_VERSION" > VERSION
    echo -e "${GREEN}Version set to: $NEW_VERSION${NC}"
else
    NEW_VERSION=$CURRENT_VERSION
    echo -e "${YELLOW}Keeping version: $NEW_VERSION${NC}"
fi

# Create archive directory for old packages if it doesn't exist
ARCHIVE_DIR="packages/archive"
mkdir -p "$ARCHIVE_DIR"

# Move existing package to archive if it exists
if [ -f "openvpn-connect_${CURRENT_VERSION}_all.deb" ] && [ "$NEW_VERSION" != "$CURRENT_VERSION" ]; then
    echo -e "${YELLOW}Archiving old package: openvpn-connect_${CURRENT_VERSION}_all.deb${NC}"
    mv "openvpn-connect_${CURRENT_VERSION}_all.deb" "$ARCHIVE_DIR/"
fi

# Package details
PACKAGE_NAME="openvpn-connect"
PACKAGE_VERSION="$NEW_VERSION"
PACKAGE_DIR="${PACKAGE_NAME}_${PACKAGE_VERSION}"
DIST_DIR="dist"
mkdir -p "$DIST_DIR"

echo -e "${GREEN}Building OpenVpn Connect Debian package v${PACKAGE_VERSION}...${NC}"

# Clean up any existing package directory
rm -rf "$PACKAGE_DIR"

# Create package directory structure
mkdir -p "$PACKAGE_DIR/DEBIAN"
mkdir -p "$PACKAGE_DIR/usr/bin"
mkdir -p "$PACKAGE_DIR/usr/lib/openvpn-connect"
mkdir -p "$PACKAGE_DIR/etc/openvpn-connect"
mkdir -p "$PACKAGE_DIR/usr/share/openvpn-connect/icons"
mkdir -p "$PACKAGE_DIR/usr/share/applications"
mkdir -p "$PACKAGE_DIR/usr/share/icons/hicolor/scalable/apps"

# Update version in the About dialog
sed -i "s/Version [0-9]\+\.[0-9]\+\.[0-9]\+/Version $NEW_VERSION/" src/main_tray.py 2>/dev/null || true
sed -i "s/Version [0-9]\+\.[0-9]\+\.[0-9]\+/Version $NEW_VERSION/" src/main.py 2>/dev/null || true

# Copy Python source files
cp src/*.py "$PACKAGE_DIR/usr/lib/openvpn-connect/"

# Copy icons (only SVG files now)
cp icons/*.svg "$PACKAGE_DIR/usr/share/openvpn-connect/icons/"
cp sample_config.ovpn "$PACKAGE_DIR/etc/openvpn-connect/"

# Create the main executable script
cat > "$PACKAGE_DIR/usr/bin/$PACKAGE_NAME" << 'SCRIPT'
#!/bin/bash
cd /usr/lib/openvpn-connect
python3 main_tray.py "$@"
SCRIPT

chmod +x "$PACKAGE_DIR/usr/bin/$PACKAGE_NAME"

# Copy desktop file with updated icon path
cat > "$PACKAGE_DIR/usr/share/applications/$PACKAGE_NAME.desktop" << DESKTOP
[Desktop Entry]
Name=OpenVpn Connect
Comment=Connect to OpenVpn OpenVPN servers
Exec=openvpn-connect
Icon=/usr/share/openvpn-connect/icons/openvpn-connect.svg
Terminal=false
Type=Application
Categories=Network;RemoteAccess;
StartupNotify=false
X-GNOME-Autostart-enabled=true
DESKTOP

# Copy icon to system icons directory
cp icons/openvpn-connect.svg "$PACKAGE_DIR/usr/share/icons/hicolor/scalable/apps/$PACKAGE_NAME.svg"

# Create control file with version
cat > "$PACKAGE_DIR/DEBIAN/control" << CONTROL
Package: $PACKAGE_NAME
Version: $PACKAGE_VERSION
Section: net
Priority: optional
Architecture: all
Depends: python3, python3-gi, python3-gi-cairo, gir1.2-gtk-3.0, gir1.2-appindicator3-0.1, python3-tk, python3-pip, python3-cryptography, openvpn | openvpn3
Maintainer: Your Name <your.email@example.com>
Description: OpenVpn Connect
 A GUI application for connecting to OpenVPN servers.
 Supports both OpenVPN 3 and OpenVPN 2.x with system tray integration.
 Version: $PACKAGE_VERSION
CONTROL

# Create postinst script
cat > "$PACKAGE_DIR/DEBIAN/postinst" << 'POSTINST'
#!/bin/bash
set -e

# Create configuration directory
mkdir -p /etc/openvpn-connect

# Create log directory
mkdir -p /var/log/openvpn-connect
chmod 755 /var/log/openvpn-connect

# Update icon cache
if which gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f /usr/share/icons/hicolor/ 2>/dev/null || true
fi

echo "OpenVpn Connect installed successfully!"
echo "You can start it from the application menu or run 'openvpn-connect' from terminal."
echo ""
echo "To enable autostart on login, copy the desktop file to autostart:"
echo "  cp /usr/share/applications/openvpn-connect.desktop ~/.config/autostart/"

exit 0
POSTINST

chmod 755 "$PACKAGE_DIR/DEBIAN/postinst"

# Create postrm script
cat > "$PACKAGE_DIR/DEBIAN/postrm" << 'POSTRM'
#!/bin/bash
set -e

# Update icon cache
if which gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f /usr/share/icons/hicolor/ 2>/dev/null || true
fi

exit 0
POSTRM

chmod 755 "$PACKAGE_DIR/DEBIAN/postrm"

# Build the package
dpkg-deb --build "$PACKAGE_DIR" "$DIST_DIR/${PACKAGE_NAME}_${PACKAGE_VERSION}_all.deb"

# Clean up build directory
rm -rf "$PACKAGE_DIR"

echo -e "${GREEN}Package built successfully: ${PACKAGE_NAME}_${PACKAGE_VERSION}_all.deb${NC}"

# Show package info
echo -e "\n${YELLOW}Package Information:${NC}"
dpkg-deb -I "$DIST_DIR/${PACKAGE_NAME}_${PACKAGE_VERSION}_all.deb"

# List all available packages
echo -e "\n${YELLOW}Available packages:${NC}"
echo -e "${GREEN}Current version:${NC}"
ls -lh "$DIST_DIR/${PACKAGE_NAME}_${PACKAGE_VERSION}_all.deb" 2>/dev/null || echo "  No current package"

if [ -d "$ARCHIVE_DIR" ] && [ "$(ls -A $ARCHIVE_DIR)" ]; then
    echo -e "${GREEN}Archived versions:${NC}"
    ls -lh "$ARCHIVE_DIR"/*.deb 2>/dev/null || echo "  No archived packages"
fi

echo -e "\n${GREEN}To install the package:${NC}"
echo "  sudo dpkg -i $DIST_DIR/${PACKAGE_NAME}_${PACKAGE_VERSION}_all.deb"
echo "  sudo apt-get install -f  # To fix any dependency issues"

echo -e "\n${GREEN}To remove the package:${NC}"
echo "  sudo dpkg -r $PACKAGE_NAME"
