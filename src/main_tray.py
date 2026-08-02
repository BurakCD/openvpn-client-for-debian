#!/usr/bin/env python3
"""
OpenVpn Connect - System Tray Version
A system tray application for connecting to OpenVPN servers
"""

import os
import sys
import threading
import signal
import json
import fcntl
import subprocess
from pathlib import Path

# GUI imports
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('AppIndicator3', '0.1')
from gi.repository import Gtk, GLib, AppIndicator3, Pango

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

# Add src to path for local imports
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from config_parser import OpenVPNConfigParser
from profile_manager import ProfileManager
from logger import setup_logger
from traffic_graph import TrafficGraphWidget
from app_paths import user_config_dir, lock_file_path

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

class OpenVpnVPNTray:
    """System tray application for OpenVpn Connect"""
    
    def __init__(self):
        # Initialize components
        self.logger = setup_logger()
        self.config_parser = OpenVPNConfigParser()
        self.profile_manager = ProfileManager()
        
        # Initialize VPN manager
        self.vpn_manager = None
        self._initialize_vpn_manager()
        
        # State variables
        self.config_file = None
        self.username = None
        self.password = None
        self.is_connected = False
        self.is_connecting = False
        self.is_disconnecting = False
        self.connecting_timer_id = None
        self.dots_count = 0
        self.settings_window = None
        self.connect_time = None  # datetime when VPN connected; None if disconnected
        
        # Load saved configuration
        self.load_saved_config()
        
        # Create app indicator
        self.indicator = AppIndicator3.Indicator.new(
            "openvpn-connect",
            self.get_icon_path("disconnected"),
            AppIndicator3.IndicatorCategory.APPLICATION_STATUS
        )
        self.indicator.set_status(AppIndicator3.IndicatorStatus.ACTIVE)
        
        # Create menu
        self.create_menu()
        
        # Start status monitoring
        GLib.timeout_add_seconds(5, self.update_status)
        
        self.logger.info("OpenVpn Connect started in system tray")
        
    def _initialize_vpn_manager(self):
        """Initialize VPN manager - try OpenVPN 3 first, fallback to OpenVPN 2.x"""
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
                self.show_error_dialog("No OpenVPN implementation found. Please install OpenVPN 3 or OpenVPN 2.x")
                sys.exit(1)
                
    def get_icon_path(self, status):
        """Get the appropriate icon path based on connection status"""
        # Use status-specific SVG icons
        icon_dir = Path(__file__).parent.parent / "icons"
        if icon_dir.exists():
            # Map status to specific icon files
            icon_map = {
                "connected": "vpn-connected.svg",
                "disconnected": "vpn-disconnected.svg",
                "connecting": "vpn-disconnected.svg"  # Use disconnected icon for connecting state
            }
            
            icon_filename = icon_map.get(status, "vpn-disconnected.svg")
            icon_file = icon_dir / icon_filename
            
            if icon_file.exists():
                return str(icon_file)
        
        # Fall back to system icons if custom icons not found
        system_icon_map = {
            "connected": "network-vpn",
            "disconnected": "network-offline",
            "connecting": "network-transmit-receive"
        }
        return system_icon_map.get(status, "network-offline")
        
    def create_menu(self):
        """Create the system tray menu"""
        menu = Gtk.Menu()
        
        # Connection status
        self.status_item = Gtk.MenuItem(label="Status: Disconnected")
        self.status_item.set_sensitive(False)
        menu.append(self.status_item)
        
        menu.append(Gtk.SeparatorMenuItem())
        
        # Connect/Disconnect
        self.connect_item = Gtk.MenuItem(label="Connect")
        self.connect_item.connect("activate", self.on_connect)
        menu.append(self.connect_item)
        
        self.disconnect_item = Gtk.MenuItem(label="Disconnect")
        self.disconnect_item.connect("activate", self.on_disconnect)
        self.disconnect_item.set_sensitive(False)
        menu.append(self.disconnect_item)
        
        menu.append(Gtk.SeparatorMenuItem())
        
        # Settings
        settings_item = Gtk.MenuItem(label="Settings...")
        settings_item.connect("activate", self.on_settings)
        menu.append(settings_item)
        
        # Connection info
        info_item = Gtk.MenuItem(label="Connection Info...")
        info_item.connect("activate", self.on_connection_info)
        menu.append(info_item)
        
        menu.append(Gtk.SeparatorMenuItem())
        
        # About
        about_item = Gtk.MenuItem(label="About")
        about_item.connect("activate", self.on_about)
        menu.append(about_item)
        
        # Quit
        quit_item = Gtk.MenuItem(label="Quit")
        quit_item.connect("activate", self.on_quit)
        menu.append(quit_item)
        
        menu.show_all()
        self.indicator.set_menu(menu)
        
    def load_saved_config(self):
        """Load saved configuration from file"""
        config_file = user_config_dir() / "config.json"
        if config_file.exists():
            try:
                with open(config_file, 'r') as f:
                    config = json.load(f)
                    self.config_file = config.get('config_file')
                    self.username = config.get('username')
                    # Note: We don't save passwords for security
                    self.logger.info("Loaded saved configuration")
            except Exception as e:
                self.logger.error(f"Error loading config: {e}")
                
    def save_config(self):
        """Save configuration to file"""
        config_dir = user_config_dir()
        config_dir.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(config_dir, 0o700)
        except OSError:
            pass
        
        config_file = config_dir / "config.json"
        config = {
            'config_file': self.config_file,
            'username': self.username
        }
        
        try:
            with open(config_file, 'w') as f:
                json.dump(config, f, indent=2)
            try:
                os.chmod(config_file, 0o600)
            except OSError:
                pass
            self.logger.info("Saved configuration")
        except Exception as e:
            self.logger.error(f"Error saving config: {e}")
            
    def _format_duration(self) -> str:
        """Return elapsed VPN connection time as a human-readable string like '2h 34m'."""
        if self.connect_time is None:
            return ""
        from datetime import datetime
        elapsed = datetime.now() - self.connect_time
        total_seconds = int(elapsed.total_seconds())
        hours, remainder = divmod(total_seconds, 3600)
        minutes, _ = divmod(remainder, 60)
        if hours > 0:
            return f"{hours}h {minutes:02d}m"
        return f"{minutes}m"

    def update_status(self):
        """Update connection status periodically"""
        # Do not overwrite status while a connection or disconnection is in progress
        if self.is_connecting or self.is_disconnecting:
            return True
            
        try:
            was_connected = self.is_connected
            self.is_connected = self.vpn_manager.is_connected()
            
            if self.is_connected:
                duration = self._format_duration()
                label = f"Status: Connected ({duration})" if duration else "Status: Connected"
                self.status_item.set_label(label)
                self.indicator.set_icon(self.get_icon_path("connected"))
                self.connect_item.set_sensitive(False)
                self.disconnect_item.set_sensitive(True)
                
                if not was_connected:
                    self.connect_time = __import__('datetime').datetime.now()
                    self.show_notification("VPN Connected", "Successfully connected to VPN")
            else:
                self.status_item.set_label("Status: Disconnected")
                self.indicator.set_icon(self.get_icon_path("disconnected"))
                self.connect_item.set_sensitive(True)
                self.disconnect_item.set_sensitive(False)
                
                if was_connected:
                    self.connect_time = None
                    self.show_notification("VPN Disconnected", "VPN connection lost")
                    self.password = None  # Clear password on auto-disconnect/drop
                    
        except Exception as e:
            self.logger.error(f"Error updating status: {e}")
            
        return True  # Continue periodic updates
        
    def on_connect(self, widget):
        """Handle connect menu item"""
        if not self.config_file or not self.username:
            self.show_error_dialog("Please configure connection settings first")
            self.on_settings(widget)
            return
            
        # Always ask for password anew on every connection attempt
        self.password = None

        # Detect static-challenge (TOTP) in the config file
        show_totp = False
        challenge_text = "TOTP / OTP Code:"
        totp_echo = False
        try:
            self.config_parser.parse_config(self.config_file)
            if self.config_parser.has_static_challenge():
                show_totp = True
                challenge_text = self.config_parser.get_static_challenge_text() or "TOTP / OTP Code:"
                totp_echo = self.config_parser.get_static_challenge_echo()
        except Exception as e:
            self.logger.warning(f"Could not parse config for static-challenge: {e}")
            
        # Get password (and optionally TOTP) from dialog
        if not self.password:
            dialog = PasswordDialog(show_totp=show_totp, challenge_text=challenge_text, totp_echo=totp_echo)
            response = dialog.run()
            password = dialog.get_password()
            totp = dialog.get_totp()
            dialog.destroy()
            
            if response != Gtk.ResponseType.OK or not password:
                return
                
            self.password = password
            
        # Start connection process and animation
        self.is_connecting = True
        self.dots_count = 0
        self.connect_item.set_sensitive(False)
        self.disconnect_item.set_sensitive(False)
        
        if self.connecting_timer_id is None:
            self.connecting_timer_id = GLib.timeout_add(500, self._animate_connecting)
        
        self.indicator.set_icon(self.get_icon_path("connecting"))
        
        # Connect in background thread
        thread = threading.Thread(target=self._connect_thread, args=(totp,))
        thread.daemon = True
        thread.start()
        
    def _animate_connecting(self):
        """Animate status label and tray label with blinking dots"""
        self.dots_count = (self.dots_count + 1) % 4
        dots = "." * self.dots_count
        
        if self.is_connecting:
            self.status_item.set_label(f"Status: Connecting{dots}")
            self.indicator.set_label(f" {dots} ", "")
        elif self.is_disconnecting:
            self.status_item.set_label(f"Status: Disconnecting{dots}")
            self.indicator.set_label(f" {dots} ", "")
            
        return True # Keep timer running
        
    def _stop_animation(self):
        """Stop connecting/disconnecting animation"""
        self.is_connecting = False
        self.is_disconnecting = False
        if self.connecting_timer_id is not None:
            GLib.source_remove(self.connecting_timer_id)
            self.connecting_timer_id = None
        self.indicator.set_label("", "") # Clear tray text
        
    def _connect_thread(self, totp: str = ""):
        """Background thread for VPN connection"""
        try:
            success = self.vpn_manager.connect(self.config_file, self.username, self.password, totp)
            
            GLib.idle_add(self._connect_callback, success)
        except Exception as e:
            self.logger.error(f"Connection error: {e}")
            GLib.idle_add(self._connect_callback, False)
            
    def _connect_callback(self, success):
        """Callback after connection attempt"""
        self._stop_animation()
        if success:
            self.logger.info("Successfully connected to VPN")
            from datetime import datetime
            self.connect_time = datetime.now()
            self.show_notification("VPN Connected", "Successfully connected to VPN")
        else:
            self.logger.error("Failed to connect to VPN")
            self.show_error_dialog("Failed to connect to VPN. Check your settings and credentials.")
            self.password = None  # Clear password on failure
            self.connect_time = None
            
        self.update_status()
        return False
        
    def on_disconnect(self, widget):
        """Handle disconnect menu item"""
        self.is_disconnecting = True
        self.dots_count = 0
        self.connect_item.set_sensitive(False)
        self.disconnect_item.set_sensitive(False)
        
        if self.connecting_timer_id is None:
            self.connecting_timer_id = GLib.timeout_add(500, self._animate_connecting)
        
        # Disconnect in background thread
        thread = threading.Thread(target=self._disconnect_thread)
        thread.daemon = True
        thread.start()
        
    def _disconnect_thread(self):
        """Background thread for VPN disconnection"""
        try:
            success = self.vpn_manager.disconnect()
            GLib.idle_add(self._disconnect_callback, success)
        except Exception as e:
            self.logger.error(f"Disconnection error: {e}")
            GLib.idle_add(self._disconnect_callback, False)
            
    def _disconnect_callback(self, success):
        """Callback after disconnection attempt"""
        self._stop_animation()
        if success:
            self.logger.info("Successfully disconnected from VPN")
            self.connect_time = None
            self.show_notification("VPN Disconnected", "Disconnected from VPN")
            self.password = None  # Clear password after disconnect
        else:
            self.logger.error("Failed to disconnect from VPN")
            
        self.update_status()
        return False
        
    def on_settings(self, widget):
        """Show settings dialog"""
        dialog = SettingsDialog(self.config_file, self.username)
        response = dialog.run()
        
        if response == Gtk.ResponseType.OK:
            self.config_file = dialog.get_config_file()
            self.username = dialog.get_username()
            self.password = None  # Clear password when settings change
            self.save_config()
            
        dialog.destroy()
        
    def on_connection_info(self, widget):
        """Show connection information"""
        try:
            info = self.vpn_manager.get_connection_info()
            # Use scrollable dialog for long content
            self.show_scrollable_info_dialog("Network & Connection Information", info)
        except Exception as e:
            self.logger.error(f"Error getting connection info: {e}")
            self.show_error_dialog("Failed to get connection information")
            
    def on_about(self, widget):
        """Show about dialog"""
        about_text = """OpenVpn Connect
Version 1.0.11

A system tray application for connecting to
OpenVPN servers.

Supports both OpenVPN 3 and OpenVPN 2.x"""
        
        self.show_info_dialog("About", about_text)
        
    def on_quit(self, widget):
        """Handle quit menu item"""
        if self.is_connected:
            dialog = Gtk.MessageDialog(
                transient_for=None,
                flags=0,
                message_type=Gtk.MessageType.QUESTION,
                buttons=Gtk.ButtonsType.YES_NO,
                text="VPN is still connected"
            )
            dialog.format_secondary_text("Do you want to disconnect and quit?")
            response = dialog.run()
            dialog.destroy()
            
            if response == Gtk.ResponseType.YES:
                self.vpn_manager.disconnect()
            else:
                return
                
        Gtk.main_quit()
        
    def show_notification(self, title, message):
        """Show desktop notification"""
        try:
            import subprocess
            subprocess.run([
                'notify-send',
                '--app-name=OpenVpn Connect',
                '--icon=network-vpn',
                title,
                message
            ], check=False)
        except Exception as e:
            self.logger.error(f"Error showing notification: {e}")
            
    def show_error_dialog(self, message):
        """Show error dialog"""
        dialog = Gtk.MessageDialog(
            transient_for=None,
            flags=0,
            message_type=Gtk.MessageType.ERROR,
            buttons=Gtk.ButtonsType.OK,
            text="Error"
        )
        dialog.format_secondary_text(message)
        dialog.run()
        dialog.destroy()
        
    def show_info_dialog(self, title, message):
        """Show information dialog"""
        dialog = Gtk.MessageDialog(
            transient_for=None,
            flags=0,
            message_type=Gtk.MessageType.INFO,
            buttons=Gtk.ButtonsType.OK,
            text=title
        )
        dialog.format_secondary_text(message)
        dialog.run()
        dialog.destroy()
    
    def show_scrollable_info_dialog(self, title, info_lines):
        """Show scrollable information dialog for long content"""
        dialog = Gtk.Dialog(
            title=title,
            transient_for=None,
            flags=0
        )
        dialog.add_buttons(
            Gtk.STOCK_CLOSE, Gtk.ResponseType.CLOSE
        )
        
        # Set dialog size - make it larger
        dialog.set_default_size(900, 700)
        
        # Set application icon for dialog
        try:
            icon_path = Path(__file__).parent.parent / "icons" / "openvpn-connect.svg"
            if icon_path.exists():
                dialog.set_icon_from_file(str(icon_path))
        except:
            pass
        
        # Create scrolled window
        scrolled_window = Gtk.ScrolledWindow()
        scrolled_window.set_policy(
            Gtk.PolicyType.AUTOMATIC,
            Gtk.PolicyType.AUTOMATIC
        )
        scrolled_window.set_hexpand(True)
        scrolled_window.set_vexpand(True)
        
        # Create text view
        text_view = Gtk.TextView()
        text_view.set_editable(False)
        text_view.set_cursor_visible(False)
        text_view.set_wrap_mode(Gtk.WrapMode.NONE)  # No wrapping for better formatting
        text_view.set_left_margin(10)
        text_view.set_right_margin(10)
        text_view.set_top_margin(10)
        text_view.set_bottom_margin(10)
        
        # Set monospace font for better formatting
        text_view.modify_font(Pango.FontDescription("monospace 11"))
        
        # Add text to buffer
        buffer = text_view.get_buffer()
        text = "\n".join(info_lines)
        buffer.set_text(text)
        
        # Add text view to scrolled window
        scrolled_window.add(text_view)
        
        
        # Add scrolled window to dialog - use pack_start to make it fill
        content_area = dialog.get_content_area()
        
        # Add simplified info label
        # info_label = Gtk.Label(label="Connection Details")
        # info_label.set_halign(Gtk.Align.START)
        # info_label.set_margin_start(10)
        # info_label.set_margin_top(10)
        # content_area.pack_start(info_label, False, False, 0)
        
        # Add Traffic Graph
        self.traffic_graph = TrafficGraphWidget(self.vpn_manager)
        self.traffic_graph.set_vexpand(False)
        self.traffic_graph.set_margin_top(10)
        self.traffic_graph.set_margin_bottom(10)
        self.traffic_graph.set_margin_start(10)
        self.traffic_graph.set_margin_end(10)
        content_area.pack_start(self.traffic_graph, False, False, 0)
        
        # Add separator
        separator = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        content_area.pack_start(separator, False, False, 5)
        
        # Add text view
        content_area.pack_start(scrolled_window, True, True, 0)
        
        # Start graph updates
        self.traffic_graph.start_updates()
        
        # Update info text periodically too
        self.info_update_timer = GLib.timeout_add_seconds(2, self._update_info_text, text_view)
        
        # Stop updates when dialog closes
        def on_dialog_close(dialog, response):
            if hasattr(self, 'traffic_graph'):
                self.traffic_graph.stop_updates()
            if hasattr(self, 'info_update_timer'):
                GLib.source_remove(self.info_update_timer)
                
        dialog.connect("response", on_dialog_close)
        
        # Show all widgets
        dialog.show_all()
        
        # Run dialog
        dialog.run()
        dialog.destroy()

    def _update_info_text(self, text_view):
        """Update connection info text periodically"""
        try:
            # Only update if dialog is still visible
            if not text_view.get_visible():
                return False
                
            info = self.vpn_manager.get_connection_info()
            buffer = text_view.get_buffer()
            text = "\n".join(info)
            buffer.set_text(text)
            return True
        except:
            return False


class SettingsDialog(Gtk.Dialog):
    """Settings dialog for VPN configuration"""
    
    def __init__(self, config_file=None, username=None):
        super().__init__(title="VPN Settings", flags=0)
        self.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
            Gtk.STOCK_OK, Gtk.ResponseType.OK
        )
        
        self.set_default_size(500, 200)
        
        # Create form
        box = self.get_content_area()
        grid = Gtk.Grid()
        grid.set_row_spacing(10)
        grid.set_column_spacing(10)
        grid.set_margin_start(10)
        grid.set_margin_end(10)
        grid.set_margin_top(10)
        grid.set_margin_bottom(10)
        
        # Config file
        label = Gtk.Label(label="OpenVPN Config File:")
        label.set_halign(Gtk.Align.END)
        grid.attach(label, 0, 0, 1, 1)
        
        self.config_entry = Gtk.Entry()
        self.config_entry.set_text(config_file or "")
        self.config_entry.set_hexpand(True)
        grid.attach(self.config_entry, 1, 0, 1, 1)
        
        browse_button = Gtk.Button(label="Browse...")
        browse_button.connect("clicked", self.on_browse)
        grid.attach(browse_button, 2, 0, 1, 1)
        
        # Username
        label = Gtk.Label(label="Username:")
        label.set_halign(Gtk.Align.END)
        grid.attach(label, 0, 1, 1, 1)
        
        self.username_entry = Gtk.Entry()
        self.username_entry.set_text(username or "")
        grid.attach(self.username_entry, 1, 1, 2, 1)
        
        # Note about password
        label = Gtk.Label(label="Note: Password will be requested when connecting")
        label.set_halign(Gtk.Align.START)
        label.get_style_context().add_class("dim-label")
        grid.attach(label, 1, 2, 2, 1)
        
        box.add(grid)
        self.show_all()
        
    def on_browse(self, widget):
        """Browse for config file"""
        dialog = Gtk.FileChooserDialog(
            title="Select OpenVPN Configuration",
            parent=self,
            action=Gtk.FileChooserAction.OPEN
        )
        dialog.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
            Gtk.STOCK_OPEN, Gtk.ResponseType.OK
        )
        
        filter_ovpn = Gtk.FileFilter()
        filter_ovpn.set_name("OpenVPN Config")
        filter_ovpn.add_pattern("*.ovpn")
        dialog.add_filter(filter_ovpn)
        
        response = dialog.run()
        if response == Gtk.ResponseType.OK:
            self.config_entry.set_text(dialog.get_filename())
            
        dialog.destroy()
        
    def get_config_file(self):
        """Get the selected config file"""
        return self.config_entry.get_text()
        
    def get_username(self):
        """Get the entered username"""
        return self.username_entry.get_text()


class PasswordDialog(Gtk.Dialog):
    """Password dialog — optionally shows a TOTP/OTP field when the VPN config
    contains a static-challenge directive."""
    
    def __init__(self, show_totp: bool = False, challenge_text: str = "TOTP / OTP Code:",
                 totp_echo: bool = False):
        super().__init__(title="Enter Password", flags=0)
        self.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
            Gtk.STOCK_OK, Gtk.ResponseType.OK
        )
        
        height = 180 if show_totp else 120
        self.set_default_size(420, height)
        
        box = self.get_content_area()
        grid = Gtk.Grid()
        grid.set_row_spacing(10)
        grid.set_column_spacing(10)
        grid.set_margin_start(10)
        grid.set_margin_end(10)
        grid.set_margin_top(10)
        grid.set_margin_bottom(10)
        
        # ── Password row ──────────────────────────────────────────
        label = Gtk.Label(label="Password:")
        label.set_halign(Gtk.Align.END)
        grid.attach(label, 0, 0, 1, 1)
        
        hbox_pass = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        
        self.password_entry = Gtk.Entry()
        self.password_entry.set_visibility(False)
        self.password_entry.set_hexpand(True)
        self.password_entry.connect("activate", self._on_activate)
        hbox_pass.pack_start(self.password_entry, True, True, 0)
        
        self.toggle_pass_btn = Gtk.Button(label="👁")
        self.toggle_pass_btn.set_tooltip_text("Show/Hide Password")
        self.toggle_pass_btn.connect("clicked", self._on_toggle_password)
        hbox_pass.pack_start(self.toggle_pass_btn, False, False, 0)
        
        grid.attach(hbox_pass, 1, 0, 1, 1)
        
        # ── TOTP row (only when static-challenge is present) ──────
        self.totp_entry = None
        if show_totp:
            totp_label = Gtk.Label(label=challenge_text)
            totp_label.set_halign(Gtk.Align.END)
            totp_label.set_ellipsize(Pango.EllipsizeMode.END)
            grid.attach(totp_label, 0, 1, 1, 1)
            
            hbox_totp = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
            
            self.totp_entry = Gtk.Entry()
            # echo=0 → hidden (most TOTP); echo=1 → visible
            self.totp_entry.set_visibility(totp_echo)
            self.totp_entry.set_hexpand(True)
            self.totp_entry.set_placeholder_text("6-digit code")
            self.totp_entry.connect("activate", self._on_activate)
            hbox_totp.pack_start(self.totp_entry, True, True, 0)
            
            # Toggle button — icon reflects current visibility
            totp_eye = "🔢" if not totp_echo else "👁"
            self.toggle_totp_btn = Gtk.Button(label=totp_eye)
            self.toggle_totp_btn.set_tooltip_text("Show/Hide OTP")
            self.toggle_totp_btn.connect("clicked", self._on_toggle_totp)
            hbox_totp.pack_start(self.toggle_totp_btn, False, False, 0)
            
            grid.attach(hbox_totp, 1, 1, 1, 1)
        
        box.add(grid)
        self.show_all()
    
    def _on_toggle_password(self, widget):
        """Toggle password visibility"""
        visible = self.password_entry.get_visibility()
        self.password_entry.set_visibility(not visible)
        self.toggle_pass_btn.set_label("🙈" if not visible else "👁")
        self.toggle_pass_btn.set_tooltip_text("Hide Password" if not visible else "Show Password")
            
    def _on_toggle_totp(self, widget):
        """Toggle OTP field visibility"""
        if self.totp_entry is None:
            return
        visible = self.totp_entry.get_visibility()
        self.totp_entry.set_visibility(not visible)
        self.toggle_totp_btn.set_label("🙈" if not visible else "🔢")
        self.toggle_totp_btn.set_tooltip_text("Hide OTP" if not visible else "Show OTP")

    def _on_activate(self, widget):
        """Handle Enter key — submit dialog"""
        self.response(Gtk.ResponseType.OK)
        
    def get_password(self) -> str:
        """Get the entered password"""
        return self.password_entry.get_text()

    def get_totp(self) -> str:
        """Get the entered OTP code (empty string if not shown)"""
        if self.totp_entry is None:
            return ""
        return self.totp_entry.get_text()


def ensure_single_instance():
    """Ensure only one instance of the application is running"""
    lock_file = lock_file_path()
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(lock_file.parent, 0o700)
    except OSError:
        pass
    
    try:
        # Try to acquire exclusive lock
        lock_fd = open(lock_file, 'w')
        fcntl.lockf(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        
        # Write PID to lock file
        lock_fd.write(str(os.getpid()))
        lock_fd.flush()
        
        return lock_fd  # Keep file open to maintain lock
    except IOError:
        # Lock is already held by another instance
        # Check if that instance is still running
        try:
            with open(lock_file, 'r') as f:
                pid = int(f.read().strip())
                
            # Check if process is still running
            os.kill(pid, 0)  # This will raise an exception if process doesn't exist
            
            # Process is still running
            print("Another instance of OpenVpn Connect is already running.")
            
            # Show notification
            subprocess.run([
                'notify-send',
                '--app-name=OpenVpn Connect',
                '--icon=network-vpn',
                'OpenVpn Connect',
                'Application is already running in the system tray'
            ], check=False)
            
            sys.exit(1)
        except (ValueError, OSError, FileNotFoundError):
            # Previous instance crashed or was killed, acquire new lock
            lock_fd = open(lock_file, 'w')
            fcntl.lockf(lock_fd, fcntl.LOCK_EX)
            lock_fd.write(str(os.getpid()))
            lock_fd.flush()
            return lock_fd

def main():
    """Main entry point"""
    # Ensure single instance
    lock_fd = ensure_single_instance()
    
    # Handle signals
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    
    # Create tray application
    app = OpenVpnVPNTray()
    
    # Run GTK main loop
    Gtk.main()
    
    # Release lock on exit
    if lock_fd:
        lock_fd.close()


if __name__ == "__main__":
    main()
