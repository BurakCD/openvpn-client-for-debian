#!/bin/bash

# OpenVpn Connect Setup Script
# Installs dependencies and sets up the application

set -e  # Exit on any error

echo "===================================="
echo "OpenVpn Connect Setup"
echo "===================================="

# Check if running as root
if [ "$EUID" -eq 0 ]; then
    echo "Please don't run this script as root. It will ask for sudo when needed."
    exit 1
fi

# Detect OS
if [ -f /etc/os-release ]; then
    . /etc/os-release
    OS=$ID
    VER=$VERSION_ID
else
    echo "Cannot determine OS. Please install dependencies manually:"
    echo "- Python 3.6+"
    echo "- python3-tk"
    echo "- python3-venv"
    echo "- openvpn"
    exit 1
fi

echo "Detected OS: $OS $VER"

# Install system dependencies
echo ""
echo "Installing system dependencies..."

case $OS in
    ubuntu|debian)
        sudo apt update
        sudo apt install -y python3 python3-venv python3-tk python3-pip python3-cryptography openvpn
        ;;
    centos|rhel|fedora)
        if command -v dnf &> /dev/null; then
            sudo dnf install -y python3 python3-tkinter python3-pip python3-cryptography openvpn
        else
            sudo yum install -y python3 python3-tkinter python3-pip python3-cryptography openvpn
        fi
        ;;
    arch)
        sudo pacman -S --noconfirm python python-tk python-pip python-cryptography openvpn
        ;;
    *)
        echo "Unsupported OS: $OS"
        echo "Please install the following packages manually:"
        echo "- Python 3.6+"
        echo "- python3-tk (tkinter)"
        echo "- python3-venv"
        echo "- python3-pip"
        echo "- python3-cryptography"
        echo "- openvpn"
        exit 1
        ;;
esac

echo "✓ System dependencies installed"

# Set up Python virtual environment
echo ""
echo "Setting up Python virtual environment..."

if [ ! -d "venv" ]; then
    python3 -m venv venv
    echo "✓ Virtual environment created"
else
    echo "✓ Virtual environment already exists"
fi

# Activate virtual environment and install Python dependencies
echo ""
echo "Installing Python dependencies..."
source venv/bin/activate

# Upgrade pip
pip install --upgrade pip

# Install requirements
if [ -f "requirements.txt" ]; then
    pip install -r requirements.txt
    echo "✓ Python dependencies installed"
else
    # Fallback if requirements.txt doesn't exist
    pip install cryptography
    echo "✓ Python dependencies installed (fallback)"
fi

# Make run script executable
chmod +x run.py

echo ""
echo "===================================="
echo "Setup Complete!"
echo "===================================="
echo ""
echo "To run the application:"
echo "1. ./run.py"
echo ""
echo "Or:"
echo "1. source venv/bin/activate"
echo "2. python3 run.py"
echo ""
echo "For desktop integration, you can copy the .desktop file:"
echo "cp openvpn-connect.desktop ~/.local/share/applications/"
echo ""
echo "Make sure you have a valid OpenVPN configuration file (.ovpn)"
echo "from your OpenVpn firewall before connecting."
echo ""
echo "Happy VPN-ing! 🔐"
