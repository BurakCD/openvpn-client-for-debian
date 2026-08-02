#!/usr/bin/env python3
"""
OpenVpn Connect
A GUI application for connecting to OpenVPN servers
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import os
import sys
import threading
from typing import Optional
from pathlib import Path

# Add src to path for local imports
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from config_parser import OpenVPNConfigParser
from profile_manager import ProfileManager
from logger import setup_logger

# Try to use OpenVPN 3 if available, otherwise fall back to OpenVPN 2.x
try:
    from openvpn3_manager import OpenVPN3Manager
    USE_OPENVPN3 = True
except ImportError:
    USE_OPENVPN3 = False
    
try:
    if not USE_OPENVPN3:
        from openvpn_manager import OpenVPNManager
except ImportError:
    pass
class OpenVpnOpenVPNApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("OpenVpn Connect")
        self.root.geometry("600x500")
        self.root.resizable(True, True)
        
        # Initialize components
        self.logger = setup_logger()
        self.config_parser = OpenVPNConfigParser()
        
        # Initialize VPN manager - try OpenVPN 3 first, fallback to OpenVPN 2.x
        self.vpn_manager = None
        try:
            # Try OpenVPN 3 first
            from openvpn3_manager import OpenVPN3Manager
            self.vpn_manager = OpenVPN3Manager()
            self.logger.info("Using OpenVPN 3 for VPN connections")
        except Exception as e:
            self.logger.info(f"OpenVPN 3 not available: {e}")
            try:
                # Fallback to OpenVPN 2.x
                from openvpn_manager import OpenVPNManager
                self.vpn_manager = OpenVPNManager()
                self.logger.info("Using OpenVPN 2.x for VPN connections")
            except Exception as e2:
                self.logger.error(f"No OpenVPN implementation available: {e2}")
                messagebox.showerror("Error", "No OpenVPN implementation found. Please install OpenVPN 3 or OpenVPN 2.x")
                sys.exit(1)
        
        # State variables
        self.ovpn_file_path = tk.StringVar()
        self.username = tk.StringVar()
        self.password = tk.StringVar()
        self.password_visible = False  # Track password visibility state
        self.connection_status = tk.StringVar(value="Disconnected")
        self.status_details = tk.StringVar(value="Ready to connect")
        
        # UI Elements
        self.connect_button = None
        self.disconnect_button = None
        self.status_text = None
        self.password_entry = None  # Store password entry widget for toggling
        
        self.setup_ui()
        self.update_status_periodically()
        
    def setup_ui(self):
        """Set up the user interface"""
        # Main frame
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # Configure grid weights
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame.columnconfigure(1, weight=1)
        
        # Title
        title_label = ttk.Label(main_frame, text="OpenVpn Connect", 
                               font=('Arial', 16, 'bold'))
        title_label.grid(row=0, column=0, columnspan=3, pady=(0, 20))
        
        # OpenVPN File Selection
        ttk.Label(main_frame, text="OpenVPN Config File:").grid(row=1, column=0, sticky=tk.W, pady=5)
        
        file_frame = ttk.Frame(main_frame)
        file_frame.grid(row=1, column=1, columnspan=2, sticky=(tk.W, tk.E), pady=5)
        file_frame.columnconfigure(0, weight=1)
        
        self.file_entry = ttk.Entry(file_frame, textvariable=self.ovpn_file_path, state="readonly")
        self.file_entry.grid(row=0, column=0, sticky=(tk.W, tk.E), padx=(0, 5))
        
        browse_button = ttk.Button(file_frame, text="Browse...", command=self.browse_ovpn_file)
        browse_button.grid(row=0, column=1)
        
        # Username
        ttk.Label(main_frame, text="Username:").grid(row=2, column=0, sticky=tk.W, pady=5)
        self.username_entry = ttk.Entry(main_frame, textvariable=self.username)
        self.username_entry.grid(row=2, column=1, columnspan=2, sticky=(tk.W, tk.E), pady=5)
        
        # Password
        ttk.Label(main_frame, text="Password:").grid(row=3, column=0, sticky=tk.W, pady=5)
        
        # Create a frame for password entry and toggle button
        password_frame = ttk.Frame(main_frame)
        password_frame.grid(row=3, column=1, columnspan=2, sticky=(tk.W, tk.E), pady=5)
        password_frame.columnconfigure(0, weight=1)
        
        self.password_entry = ttk.Entry(password_frame, textvariable=self.password, show="*")
        self.password_entry.grid(row=0, column=0, sticky=(tk.W, tk.E), padx=(0, 5))
        
        # Password visibility toggle button
        self.toggle_password_button = ttk.Button(password_frame, text="👁", width=3, 
                                                 command=self.toggle_password_visibility)
        self.toggle_password_button.grid(row=0, column=1)
        
        # Connection buttons
        button_frame = ttk.Frame(main_frame)
        button_frame.grid(row=4, column=0, columnspan=3, pady=20)
        
        self.connect_button = ttk.Button(button_frame, text="Connect", 
                                       command=self.connect_vpn, style="Accent.TButton")
        self.connect_button.pack(side=tk.LEFT, padx=5)
        
        self.disconnect_button = ttk.Button(button_frame, text="Disconnect", 
                                          command=self.disconnect_vpn, state="disabled")
        self.disconnect_button.pack(side=tk.LEFT, padx=5)
        
        # Status section
        status_frame = ttk.LabelFrame(main_frame, text="Connection Status", padding="10")
        status_frame.grid(row=5, column=0, columnspan=3, sticky=(tk.W, tk.E, tk.N, tk.S), pady=(10, 0))
        status_frame.columnconfigure(0, weight=1)
        status_frame.rowconfigure(1, weight=1)
        
        # Status indicator
        status_indicator_frame = ttk.Frame(status_frame)
        status_indicator_frame.grid(row=0, column=0, sticky=(tk.W, tk.E))
        
        ttk.Label(status_indicator_frame, text="Status:").pack(side=tk.LEFT)
        self.status_label = ttk.Label(status_indicator_frame, textvariable=self.connection_status,
                                     font=('Arial', 10, 'bold'))
        self.status_label.pack(side=tk.LEFT, padx=(5, 0))
        
        # Status details (scrollable text area)
        self.status_text = tk.Text(status_frame, height=10, width=60, wrap=tk.WORD)
        scrollbar = ttk.Scrollbar(status_frame, orient=tk.VERTICAL, command=self.status_text.yview)
        self.status_text.configure(yscrollcommand=scrollbar.set)
        
        self.status_text.grid(row=1, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        scrollbar.grid(row=1, column=1, sticky=(tk.N, tk.S))
        
        # Configure main frame row weights
        main_frame.rowconfigure(5, weight=1)
        
        # Add initial status message
        self.add_status_message("Application started. Please select an OpenVPN configuration file.")
        
    def browse_ovpn_file(self):
        """Open file dialog to select OpenVPN configuration file"""
        file_path = filedialog.askopenfilename(
            title="Select OpenVPN Configuration File",
            filetypes=[("OpenVPN Config", "*.ovpn"), ("All Files", "*.*")]
        )
        
        if file_path:
            self.ovpn_file_path.set(file_path)
            self.add_status_message(f"Selected config file: {file_path}")
            
            # Validate the config file
            try:
                self.config_parser.parse_config(file_path)
                self.add_status_message("✓ Configuration file validated successfully")
                
                if not self.config_parser.requires_username_password():
                    self.add_status_message("ℹ Auto-login configuration detected (no credentials required)")
                    self.username_entry.configure(state="disabled")
                    self.password_entry.configure(state="disabled")
                    self.toggle_password_button.configure(state="disabled")
                else:
                    self.username_entry.configure(state="normal")
                    self.password_entry.configure(state="normal")
                    self.toggle_password_button.configure(state="normal")
            except Exception as e:
                self.add_status_message(f"⚠ Warning: Error parsing config file: {str(e)}")
                self.username_entry.configure(state="normal")
                self.password_entry.configure(state="normal")
                self.toggle_password_button.configure(state="normal")
                
    def connect_vpn(self):
        """Connect to VPN"""
        # Validate inputs
        if not self.ovpn_file_path.get():
            messagebox.showerror("Error", "Please select an OpenVPN configuration file")
            return
            
        try:
            self.config_parser.parse_config(self.ovpn_file_path.get())
            requires_auth = self.config_parser.requires_username_password()
        except Exception as e:
            self.logger.error(f"Error parsing config before connect: {e}")
            requires_auth = True
            
        if requires_auth:
            if not self.username.get():
                messagebox.showerror("Error", "Please enter your username")
                return
                
            if not self.password.get():
                messagebox.showerror("Error", "Please enter your password")
                return
        
        # Disable connect button and enable disconnect button
        self.connect_button.configure(state="disabled")
        self.disconnect_button.configure(state="normal")
        
        self.connection_status.set("Connecting...")
        self.status_label.configure(foreground="orange")
        
        # Start connection in a separate thread
        connection_thread = threading.Thread(
            target=self._connect_thread,
            args=(self.ovpn_file_path.get(), self.username.get(), self.password.get())
        )
        connection_thread.daemon = True
        connection_thread.start()
        
    def _connect_thread(self, config_file: str, username: str, password: str):
        """Connection thread to avoid blocking UI"""
        try:
            self.add_status_message(f"Connecting using config: {config_file}")
            # NOTE: Username/password are intentionally not logged for security
            self.logger.debug("Initiating VPN connection (credentials not logged)")
            
            success = self.vpn_manager.connect(config_file, username, password)
            
            if success:
                self.root.after(0, self._connection_successful)
            else:
                self.root.after(0, self._connection_failed)
                
        except Exception as e:
            self.logger.error(f"Connection error: {str(e)}")
            self.root.after(0, lambda: self._connection_failed(str(e)))
            
    def _connection_successful(self):
        """Handle successful connection"""
        self.connection_status.set("Connected")
        self.status_label.configure(foreground="green")
        self.add_status_message("✓ Successfully connected to VPN")
        
        # Get connection info if available
        info = self.vpn_manager.get_connection_info()
        if info:
            for line in info:
                self.add_status_message(line)
                
    def _connection_failed(self, error_msg: str = None):
        """Handle failed connection"""
        self.connection_status.set("Failed")
        self.status_label.configure(foreground="red")
        
        if error_msg:
            self.add_status_message(f"✗ Connection failed: {error_msg}")
        else:
            self.add_status_message("✗ Connection failed")
            
        # Re-enable connect button
        self.connect_button.configure(state="normal")
        self.disconnect_button.configure(state="disabled")
        
        # Clear password on auto failure
        self.password.set("")
        
    def disconnect_vpn(self):
        """Disconnect from VPN"""
        self.connection_status.set("Disconnecting...")
        self.status_label.configure(foreground="orange")
        self.add_status_message("Disconnecting from VPN...")
        
        try:
            success = self.vpn_manager.disconnect()
            
            if success:
                self.connection_status.set("Disconnected")
                self.status_label.configure(foreground="black")
                self.add_status_message("✓ Disconnected from VPN")
            else:
                self.add_status_message("⚠ Disconnect may have failed")
                
        except Exception as e:
            self.add_status_message(f"✗ Error during disconnect: {str(e)}")
            
        # Reset button states
        self.connect_button.configure(state="normal")
        self.disconnect_button.configure(state="disabled")
        
        # Clear password on disconnect
        self.password.set("")
        
    def add_status_message(self, message: str):
        """Add a message to the status text area"""
        if self.status_text:
            self.status_text.insert(tk.END, f"{message}\n")
            self.status_text.see(tk.END)
            self.logger.info(message)
            
    def update_status_periodically(self):
        """Update connection status periodically"""
        try:
            if self.vpn_manager.is_connected():
                if self.connection_status.get() != "Connected":
                    self.connection_status.set("Connected")
                    self.status_label.configure(foreground="green")
            else:
                if self.connection_status.get() == "Connected":
                    self.connection_status.set("Disconnected")
                    self.status_label.configure(foreground="black")
                    self.add_status_message("Connection lost")
                    
                    # Reset button states
                    self.connect_button.configure(state="normal")
                    self.disconnect_button.configure(state="disabled")
                    
                    # Clear password on auto-disconnect
                    self.password.set("")
                    
        except Exception as e:
            self.logger.error(f"Error updating status: {str(e)}")
            
        # Schedule next update
        self.root.after(5000, self.update_status_periodically)  # Check every 5 seconds
        
    def toggle_password_visibility(self):
        """Toggle password visibility between hidden and visible"""
        if self.password_visible:
            # Hide password
            self.password_entry.configure(show="*")
            self.toggle_password_button.configure(text="👁")
            self.password_visible = False
        else:
            # Show password
            self.password_entry.configure(show="")
            self.toggle_password_button.configure(text="🙈")
            self.password_visible = True
    
    def on_closing(self):
        """Handle application closing"""
        if self.vpn_manager.is_connected():
            if messagebox.askokcancel("Quit", "VPN is still connected. Disconnect and quit?"):
                self.vpn_manager.disconnect()
                self.root.destroy()
        else:
            self.root.destroy()

def main():
    """Main entry point"""
    root = tk.Tk()
    
    # Set up styling
    style = ttk.Style()
    style.theme_use('clam')  # Use a modern theme
    
    app = OpenVpnOpenVPNApp(root)
    
    # Handle window closing
    root.protocol("WM_DELETE_WINDOW", app.on_closing)
    
    # Center window on screen
    root.eval('tk::PlaceWindow . center')
    
    root.mainloop()

if __name__ == "__main__":
    main()
