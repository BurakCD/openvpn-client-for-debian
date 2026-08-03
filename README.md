# OpenVpn Connect

A user-friendly GUI application for connecting to OpenVPN servers. This application allows you to import OpenVPN configuration files (.ovpn), enter your credentials, and establish VPN connections with an intuitive system tray interface.

**Thic project is not an official Openvpn project**

## Features

- **Easy-to-use GUI**: System tray integration (GTK AppIndicator) for quick connection management.
- **Connection Duration Indicator**: Shows how long you've been connected directly in the system tray menu.
- **TOTP / MFA Support**: Detects `static-challenge` configurations in your `.ovpn` file and displays a secure OTP input field. Supports separate base64 credential wrapping via SCRV1 format.
- **OpenVPN Configuration Support**: Import and parse `.ovpn` configuration files.
- **Authentication**: Username/password authentication supporting both OpenVPN 3 (D-Bus) and OpenVPN 2.x.
- **Connection Monitoring**: Real-time status monitoring and notification alerts.
- **Profile Management**: Save and load connection profiles securely (optional AES-encrypted credential storage).
- **Logging**: Comprehensive, log-rotated, and permission-restricted logging.

## Installation

### Method 1: Using the Debian Package (.deb) (Recommended)
This application can be packaged and installed as a system-wide application:

1. **Download the latest `.deb` package** from the GitHub Releases page.
2. **Install the package**:
   ```bash
   sudo dpkg -i openvpn-connect_*.deb
   sudo apt-get install -f  # To resolve any missing dependencies
   ```
3. **Launch the application** from your application menu or run `openvpn-connect` in the terminal.

### Method 2: Running from Source
1. **Clone the repository**:
   ```bash
   git clone <repository-url>
   cd openvpn-client
   ```
2. **Run the setup script** to install dependencies and configure the virtual environment:
   ```bash
   ./setup.sh
   ```
3. **Launch the application**:
   ```bash
   ./run.py
   ```

## Development & Build Tool (`build.sh`)

The project contains a `build.sh` script to build `.deb` packages and manage versioning:

```bash
./build.sh [options]
```

### Options
* **Interactive Mode (default)**: Prompts you to increment the patch version, keep the current version, or enter one manually.
* **`--patch`**: Bumps the patch version (e.g., `1.0.0` -> `1.0.1`) and builds non-interactively.
* **`--keep`**: Retains the current version and builds non-interactively.
* **`--version <new_version>`**: Set a specific version and builds non-interactively.

## CI/CD and Automatic Releases

The project includes a GitHub Actions workflow (`.github/workflows/release.yml`) that automates version management and deployments:

1. **Trigger**: When changes are pushed to `master` or `main`.
2. **Version Bump**: The workflow runs `./build.sh --patch` to automatically increment the version.
3. **Repository Commit**: The workflow automatically commits the updated version files back to GitHub (with `[skip ci]` to prevent build loops) and tags the commit with `v<version>`.
4. **GitHub Releases**: An official GitHub release is created under the tag, and the generated `.deb` package is uploaded as a release asset automatically.

## Usage

### Profile Management
The application supports saving connection profiles for easy reuse:
- **Save Profile**: After entering configuration and credentials, you can save them as a named profile.
- **Encrypted Storage**: Credentials can be securely stored encrypted with a master password using the cryptography library.
- **Quick Connect**: Select saved profiles from the tray menu to quickly connect.

## File Structure

```
openvpn-client/
├── .github/workflows/
│   └── release.yml            # GitHub Actions CI/CD release workflow
├── src/
│   ├── main_tray.py           # System tray GUI application (GTK)
│   ├── app_paths.py           # XDG directory alignment helper
│   ├── config_parser.py       # OpenVPN configuration parser
│   ├── openvpn3_manager.py    # OpenVPN 3 connection manager (D-Bus)
│   ├── openvpn_manager.py     # OpenVPN 2.x connection manager
│   ├── profile_manager.py     # Secure profile save/load functionality
│   └── logger.py              # Log rotated logging system
├── icons/                     # SVG icons used by the system tray
├── dist/                      # Created packages (ignored by Git)
├── build.sh                   # Debian package compiler & version manager
├── VERSION                    # Single Source of Truth version file
├── requirements.txt           # Python dependencies
├── setup.sh                   # Local development setup script
├── run.py                     # Source runner script
└── README.md                  # This documentation file
```

## Troubleshooting

### Common Issues

1. **"OpenVPN not found"**:
   - Install OpenVPN: `sudo apt install openvpn` (or `openvpn3`)
   - Ensure the executable is in your PATH.

2. **"Permission denied" errors**:
   - Make sure you run with appropriate permissions. Some operations like creating D-Bus sessions or modifying tun interfaces require specific permissions or privilege access.

3. **Logging**:
   Logs are stored in the user state directories (aligned with XDG standards):
   - `~/.local/state/openvpn-connect/logs/openvpn_connect.log`

## Security Notes

- **Credential Storage**: Credentials are encrypted using Fernet symmetric encryption and PBKDF2 key derivation.
- **Root execution**: The application wrapper is designed to run in user space and utilizes standard OpenVPN 3 D-Bus interaction or temporary configs for standard OpenVPN 2.x to avoid plain text credential leakage.
- **Permission lockdowns**: Log and config files are created with restricted file permissions (`0600`) so that other users on the system cannot read them.

## License

This project is provided as-is for educational and personal use.
pplication bugs**: Check the logs and ensure all dependencies are installed correctly
