#!/usr/bin/env python3
"""
OpenVpn Connect Launcher
Entry point for the application
"""

import sys
import os
import tkinter as tk
from tkinter import messagebox

# Add src directory to Python path
current_dir = os.path.dirname(os.path.abspath(__file__))
src_dir = os.path.join(current_dir, 'src')
sys.path.insert(0, src_dir)

def check_requirements():
    """Check if all required dependencies are available"""
    try:
        import cryptography
    except ImportError:
        messagebox.showerror(
            "Missing Dependencies",
            "Required dependency 'cryptography' is not installed.\n\n"
            "Please install it with:\npip install cryptography"
        )
        return False
        
    # Check if OpenVPN is available
    import subprocess
    try:
        result = subprocess.run(['which', 'openvpn'], 
                              capture_output=True, timeout=5)
        if result.returncode != 0:
            messagebox.showwarning(
                "OpenVPN Not Found",
                "OpenVPN is not installed or not in PATH.\n\n"
                "Please install OpenVPN:\nsudo apt install openvpn"
            )
            # Don't return False - let user know but still allow app to start
    except Exception:
        pass
        
    return True

def main():
    """Main entry point"""
    # Check requirements first
    if not check_requirements():
        return
        
    try:
        from src.main import main as app_main
        app_main()
    except ImportError as e:
        # If import fails, try running directly
        if "src.main" in str(e):
            try:
                from main import main as app_main
                app_main()
            except Exception as e:
                root = tk.Tk()
                root.withdraw()  # Hide root window
                messagebox.showerror(
                    "Import Error",
                    f"Failed to import application modules:\n{str(e)}\n\n"
                    f"Please make sure you're running from the correct directory."
                )
                return
        else:
            root = tk.Tk()
            root.withdraw()  # Hide root window
            messagebox.showerror(
                "Import Error", 
                f"Failed to import required modules:\n{str(e)}"
            )
            return
    except Exception as e:
        root = tk.Tk()
        root.withdraw()  # Hide root window
        messagebox.showerror(
            "Application Error",
            f"Failed to start application:\n{str(e)}"
        )
        return

if __name__ == "__main__":
    main()
