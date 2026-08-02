"""
OpenVPN 3 Connection Manager
Manages OpenVPN 3 connections using the openvpn3 CLI
"""

import subprocess
import threading
import time
import os
import tempfile
import shutil
import json
import hashlib
from typing import Optional, List, Dict
from pathlib import Path
import re

from config_parser import OpenVPNConfigParser
from logger import setup_logger

class OpenVPN3Manager:
    """Manages OpenVPN 3 connections"""
    
    def __init__(self):
        self.logger = setup_logger()
        self.config_parser = OpenVPNConfigParser()
        self.temp_dir = None
        self.session_path = None
        self.config_name = None
        self.config_path = None  # Store the config path for reuse
        self.status_thread = None
        self.stop_monitoring = False
        
        # Check if OpenVPN 3 is available
        self.openvpn3_path = self._find_openvpn3()
        
    def _find_openvpn3(self) -> str:
        """Find OpenVPN 3 executable"""
        # Try which command first
        try:
            result = subprocess.run(['which', 'openvpn3'], 
                                   capture_output=True, text=True, timeout=5)
            if result.returncode == 0:
                return result.stdout.strip()
        except subprocess.TimeoutExpired:
            pass
        except Exception:
            pass
            
        # Try common paths
        possible_paths = [
            '/usr/bin/openvpn3',
            '/usr/local/bin/openvpn3'
        ]
        
        for path in possible_paths:
            if os.path.exists(path) and os.access(path, os.X_OK):
                return path
                
        raise RuntimeError("OpenVPN 3 executable not found. Please install OpenVPN 3.")
        
    def connect(self, config_file: str, username: str, password: str, totp: str = "") -> bool:
        """
        Connect to VPN using the provided configuration and credentials
        
        Args:
            config_file: Path to OpenVPN configuration file
            username: Username for authentication
            password: Password for authentication
            totp: TOTP/OTP code (used when config has static-challenge).  When
                  provided, credentials are packed as SCRV1:<b64pass>:<b64otp>
                  which is the format expected by the OpenVPN Access Server and
                  other servers that use the static-challenge directive.
            
        Returns:
            True if connection initiated successfully, False otherwise
        """
        try:
            # Force cleanup of any lingering sessions first
            self._cleanup_all_sessions()
            
            # Disconnect any existing connection
            if self.is_connected():
                self.disconnect()
                
            self.logger.info(f"Connecting to VPN using config: {config_file}")
            
            # Parse configuration to validate it
            self.config_parser.parse_config(config_file)
            
            # Create temporary directory for this connection
            self.temp_dir = tempfile.mkdtemp(prefix="openvpn_connect3_")
            self.logger.info(f"Using temporary directory: {self.temp_dir}")
            
            # Create temporary configuration without the compatibility fixes
            # since OpenVPN 3 handles these differently
            temp_config = self._create_openvpn3_config(config_file, self.temp_dir)
            
            # Generate a unique config name to prevent credential caching
            config_hash = self._get_config_hash(config_file)
            self.config_name = f"ovpn_config_{config_hash}_{int(time.time())}"
            self.config_path = config_file
            
            # Check if config already exists
            existing_configs = self._get_existing_configs()
            config_exists = self.config_name in existing_configs
            
            if config_exists:
                self.logger.info(f"Reusing existing configuration: {self.config_name}")
            else:
                # Import the configuration into OpenVPN 3
                import_cmd = [
                    self.openvpn3_path, 'config-import',
                    '--config', temp_config,
                    '--name', self.config_name,
                    '--persistent'
                ]
                
                self.logger.info(f"Importing new configuration: {self.config_name}")
                result = subprocess.run(import_cmd, capture_output=True, text=True)
                
                if result.returncode != 0:
                    self.logger.error(f"Failed to import config: {result.stderr}")
                    self._cleanup()
                    return False
                
            # Start the VPN session with proper DNS and route handling
            session_cmd = [
                self.openvpn3_path, 'session-start',
                '--config', self.config_name,
                '--dco', 'false'  # Disable DCO to ensure all routes work
            ]
            
            self.logger.info("Starting OpenVPN 3 session...")
            
            # NOTE: Credentials are passed via stdin only — no temp file written to disk
            # Start session with authentication
            process = subprocess.Popen(
                session_cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True
            )
            
            # Determine the effective password to send.
            # If a TOTP code was provided (static-challenge), pack credentials
            # in SCRV1 format: SCRV1:<base64-password>:<base64-otp>
            # This is the same encoding used by OpenVPN GUI and Tunnelblick.
            if totp:
                import base64
                b64pass = base64.b64encode(password.encode()).decode()
                b64totp = base64.b64encode(totp.encode()).decode()
                auth_password = f"SCRV1:{b64pass}:{b64totp}"
                self.logger.info("Using SCRV1 format for static-challenge authentication")
            else:
                auth_password = password

            # Send username and password
            stdout, stderr = process.communicate(input=f"{username}\n{auth_password}\n", timeout=30)
            
            if process.returncode != 0:
                self.logger.error(f"Failed to start session: {stderr}")
                self._cleanup()
                return False
                
            # Extract session path from output
            session_path_match = re.search(r'Session path: ([\w/]+)', stdout)
            if session_path_match:
                self.session_path = session_path_match.group(1)
                self.logger.info(f"Session started: {self.session_path}")
            else:
                self.logger.warning("Could not extract session path")
                
            # Start monitoring thread
            self.stop_monitoring = False
            self.status_thread = threading.Thread(target=self._monitor_connection)
            self.status_thread.daemon = True
            self.status_thread.start()
            
            # Wait a bit to verify connection
            time.sleep(3)
            
            if self.is_connected():
                self.logger.info("Successfully connected to VPN")
                return True
            else:
                self.logger.error("Connection verification failed")
                self._cleanup()
                return False
                
        except Exception as e:
            self.logger.error(f"Error connecting to VPN: {str(e)}")
            self._cleanup()
            return False
            
    def disconnect(self) -> bool:
        """
        Disconnect from VPN
        
        Returns:
            True if disconnection successful, False otherwise
        """
        try:
            self.logger.info("Disconnecting from VPN")
            
            # Stop monitoring
            self.stop_monitoring = True
            
            # Disconnect the session
            if self.session_path:
                disconnect_cmd = [
                    self.openvpn3_path, 'session-manage',
                    '--session-path', self.session_path,
                    '--disconnect'
                ]
                
                result = subprocess.run(disconnect_cmd, capture_output=True, text=True)
                
                if result.returncode != 0:
                    self.logger.warning(f"Disconnect command failed: {result.stderr}")
                    
                self.session_path = None
            elif self.config_name:
                # Try to disconnect by config name
                sessions = self._get_sessions()
                for session in sessions:
                    if self.config_name in session.get('config', ''):
                        disconnect_cmd = [
                            self.openvpn3_path, 'session-manage',
                            '--session-path', session['path'],
                            '--disconnect'
                        ]
                        subprocess.run(disconnect_cmd, capture_output=True, text=True)
                        
            # Remove the imported configuration so it does not persist
            # This prevents unwanted password-free reconnections and cleans up
            if self.config_name:
                remove_cmd = [
                    self.openvpn3_path, 'config-remove',
                    '--config', self.config_name
                ]
                subprocess.run(remove_cmd, capture_output=True, text=True)
                
            # Clean up
            self._cleanup()
            
            self.logger.info("Disconnected from VPN")
            return True
            
        except Exception as e:
            self.logger.error(f"Error disconnecting from VPN: {str(e)}")
            return False
            
    def is_connected(self) -> bool:
        """
        Check if VPN is currently connected
        
        Returns:
            True if connected, False otherwise
        """
        try:
            # Check active sessions
            sessions = self._get_sessions()
            
            if self.session_path:
                for session in sessions:
                    if session.get('path') == self.session_path:
                        status = session.get('status', '')
                        return 'connected' in status.lower()
            elif self.config_name:
                for session in sessions:
                    if self.config_name in session.get('config', ''):
                        status = session.get('status', '')
            # We don't check for 'tun' interface generally anymore because 
            # other VPN apps like Windscribe might create one.
            return False
                
        except Exception as e:
            self.logger.error(f"Error checking connection status: {str(e)}")
            
        return False
        
    def get_traffic_stats(self) -> Dict[str, int]:
        """
        Get current traffic statistics
        
        Returns:
            Dictionary with bytes_in, bytes_out, and timestamp
        """
        stats = {'bytes_in': 0, 'bytes_out': 0, 'timestamp': time.time()}
        
        if not self.session_path:
            return stats
        
        try:
            stats_cmd = [
                self.openvpn3_path, 'session-stats',
                '--session-path', self.session_path
            ]
            
            result = subprocess.run(stats_cmd, capture_output=True, text=True, timeout=5)
            
            if result.returncode == 0:
                # Parse output for bytes
                for line in result.stdout.split('\n'):
                    if 'BYTES_IN' in line or 'Bytes in' in line:
                        match = re.search(r'(\d+)', line)
                        if match:
                            stats['bytes_in'] = int(match.group(1))
                    elif 'BYTES_OUT' in line or 'Bytes out' in line:
                        match = re.search(r'(\d+)', line)
                        if match:
                            stats['bytes_out'] = int(match.group(1))
        except Exception as e:
            self.logger.error(f"Error getting traffic stats: {e}")
        
        return stats
        
    def get_connection_info(self) -> List[str]:
        """
        Get VPN connection information (simplified)
        
        Returns:
            List of VPN-specific information strings
        """
        info_lines = []
        
        if not self.is_connected():
            info_lines.append("=== VPN STATUS ===")
            info_lines.append("Status: ✗ Not Connected")
            info_lines.append("")
            info_lines.append("Connect to VPN to see connection details.")
            return info_lines
        
        # VPN is connected - show details
        info_lines.append("=== VPN CONNECTION ===")
        info_lines.append("Status: ✓ Connected")
        
        try:
            # Get server info from config
            server_info = self.config_parser.get_server_info()
            if server_info:
                host = server_info.get('host', 'Unknown')
                port = server_info.get('port', 'Unknown')
                protocol = server_info.get('protocol', 'Unknown')
                info_lines.append(f"Server: {host}:{port}")
                info_lines.append(f"Protocol: {protocol}")
            
            # Get VPN interface and IP
            result = subprocess.run(['ip', 'addr', 'show'], 
                                   capture_output=True, text=True, timeout=5)
            if result.returncode == 0:
                for line in result.stdout.split('\n'):
                    # Find VPN interface
                    if re.match(r'^\d+:', line) and any(vpn in line for vpn in ['tun', 'tap', 'ovpn-dco']):
                        match = re.search(r'^\d+: ([^:]+):', line)
                        if match:
                            vpn_iface = match.group(1)
                            info_lines.append(f"Interface: {vpn_iface}")
                    # Find VPN IP
                    elif 'inet ' in line and 'scope global' in line:
                        ip_match = re.search(r'inet (\d+\.\d+\.\d+\.\d+/\d+)', line)
                        if ip_match:
                            info_lines.append(f"VPN IP: {ip_match.group(1)}")
                            break
                
            # Get traffic statistics
            info_lines.append("")
            info_lines.append("=== TRAFFIC STATISTICS ===")
            if self.session_path:
                stats = self.get_traffic_stats()
                if stats:
                    bytes_in = stats.get('bytes_in', 0)
                    bytes_out = stats.get('bytes_out', 0)
                    
                    # Format bytes
                    def format_bytes(b):
                        if b >= 1024*1024*1024:
                            return f"{b/(1024*1024*1024):.2f} GB"
                        elif b >= 1024*1024:
                            return f"{b/(1024*1024):.2f} MB"
                        elif b >= 1024:
                            return f"{b/1024:.2f} KB"
                        else:
                            return f"{b} B"
                    
                    info_lines.append(f"Downloaded: {format_bytes(bytes_in)}")
                    info_lines.append(f"Uploaded: {format_bytes(bytes_out)}")
                    info_lines.append(f"Total: {format_bytes(bytes_in + bytes_out)}")
            
            # Show pushed routes
            info_lines.append("")
            info_lines.append("=== PUSHED ROUTES ===")
            result = subprocess.run(['ip', 'route', 'show'], 
                                   capture_output=True, text=True, timeout=5)
            if result.returncode == 0:
                vpn_networks = []
                for line in result.stdout.split('\n'):
                    if any(vpn in line for vpn in ['tun', 'tap', 'ovpn-dco']):
                        parts = line.split()
                        if parts and '/' in parts[0]:
                            vpn_networks.append(parts[0])
                
                if vpn_networks:
                    for network in sorted(vpn_networks):
                        info_lines.append(f"  → {network}")
                else:
                    info_lines.append("  No specific routes (using default route)")
                
        except Exception as e:
            self.logger.error(f"Error getting connection info: {e}")
            info_lines.append(f"Error getting network info: {str(e)}")
            
        return info_lines
        
    def get_status_log(self) -> List[str]:
        """
        Get recent status/log messages
        
        Returns:
            List of recent log messages
        """
        if self.is_connected():
            return ["Status: Connected", "Using OpenVPN 3"]
        else:
            return ["Status: Disconnected"]
            
    def _get_sessions(self) -> List[Dict]:
        """Get list of active OpenVPN 3 sessions"""
        sessions = []
        
        try:
            list_cmd = [self.openvpn3_path, 'sessions-list']
            result = subprocess.run(list_cmd, capture_output=True, text=True)
            
            if result.returncode == 0:
                # Parse the output
                lines = result.stdout.split('\n')
                current_session = {}
                
                for line in lines:
                    line = line.strip()
                    if line.startswith('Path:'):
                        if current_session:
                            sessions.append(current_session)
                        current_session = {'path': line.split(':', 1)[1].strip()}
                    elif ':' in line and current_session:
                        key, value = line.split(':', 1)
                        current_session[key.strip().lower()] = value.strip()
                        
                if current_session:
                    sessions.append(current_session)
                    
        except Exception as e:
            self.logger.error(f"Error getting sessions: {str(e)}")
            
        return sessions
        
    def _get_config_hash(self, config_file: str) -> str:
        """
        Generate a stable hash for the config file
        This is used to create a persistent config name
        """
        try:
            with open(config_file, 'rb') as f:
                file_hash = hashlib.sha256(f.read()).hexdigest()[:8]
            return file_hash
        except Exception as e:
            self.logger.error(f"Error hashing config file: {e}")
            # Fallback to filename-based hash
            return hashlib.sha256(config_file.encode()).hexdigest()[:8]
    
    def _get_existing_configs(self) -> List[str]:
        """
        Get list of existing OpenVPN 3 configuration names
        """
        configs = []
        try:
            list_cmd = [self.openvpn3_path, 'configs-list']
            result = subprocess.run(list_cmd, capture_output=True, text=True)
            
            if result.returncode == 0:
                # Parse config names from output
                for line in result.stdout.split('\n'):
                    if 'ovpn_config_' in line:
                        # Extract config name
                        match = re.search(r'(ovpn_config_[a-f0-9]{8})', line)
                        if match:
                            configs.append(match.group(1))
        except Exception as e:
            self.logger.error(f"Error getting existing configs: {e}")
        
        return configs
    
    def _create_openvpn3_config(self, original_config: str, temp_dir: str) -> str:
        """
        Create a config file suitable for OpenVPN 3
        OpenVPN 3 handles directives differently, so we use the original config
        """
        temp_config_path = os.path.join(temp_dir, 'client.ovpn')
        
        # For OpenVPN 3, we can use the original config mostly as-is
        # OpenVPN 3 is more lenient with the syntax
        shutil.copy2(original_config, temp_config_path)
        
        return temp_config_path
        
    def _monitor_connection(self):
        """Monitor the OpenVPN 3 connection in a separate thread"""
        while not self.stop_monitoring:
            try:
                if self.session_path:
                    # Check session status
                    status_cmd = [
                        self.openvpn3_path, 'session-stats',
                        '--session-path', self.session_path
                    ]
                    
                    result = subprocess.run(status_cmd, capture_output=True, text=True, timeout=5)
                    
                    if result.returncode != 0:
                        self.logger.warning("Session may have disconnected")
                        break
                        
                time.sleep(5)
                
            except Exception as e:
                self.logger.error(f"Error in connection monitor: {str(e)}")
                break
                
        if not self.stop_monitoring:
            self.logger.warning("OpenVPN 3 session ended unexpectedly")
            self._cleanup_all_sessions()
            
    def _cleanup_all_sessions(self):
        """Forcefully disconnect all existing OpenVPN 3 sessions and remove configs"""
        try:
            self.logger.info("Cleaning up all existing OpenVPN 3 sessions...")
            sessions_cmd = [self.openvpn3_path, 'sessions-list']
            result = subprocess.run(sessions_cmd, capture_output=True, text=True)
            if result.returncode == 0:
                for line in result.stdout.split('\n'):
                    line = line.strip()
                    if line.startswith('Path:'):
                        path = line.split(':', 1)[1].strip()
                        subprocess.run([self.openvpn3_path, 'session-manage', '--session-path', path, '--disconnect'], capture_output=True)
            
            self.logger.info("Cleaning up all existing OpenVPN 3 configs...")
            configs_cmd = [self.openvpn3_path, 'configs-list']
            result = subprocess.run(configs_cmd, capture_output=True, text=True)
            if result.returncode == 0:
                current_path = None
                for line in result.stdout.split('\n'):
                    line = line.strip()
                    if line.startswith('/net/openvpn/v3/configuration/'):
                        current_path = line
                    elif ('ovpn_config_' in line or 'sophos_config_' in line) and current_path:
                        subprocess.run([self.openvpn3_path, 'config-remove', '--path', current_path], capture_output=True)
                        current_path = None
            
            self.logger.info("Session and config cleanup complete.")
        except Exception as e:
            self.logger.error(f"Error cleaning up sessions: {e}")
            
    def _cleanup(self):
        """Clean up temporary files and resources"""
        try:
            # Stop monitoring thread
            self.stop_monitoring = True
            if self.status_thread and self.status_thread.is_alive():
                self.status_thread.join(timeout=2)
                
            # Clean up temporary directory
            if self.temp_dir and os.path.exists(self.temp_dir):
                shutil.rmtree(self.temp_dir, ignore_errors=True)
                self.temp_dir = None
                
            # Reset session info
            self.session_path = None
            
        except Exception as e:
            self.logger.error(f"Error during cleanup: {str(e)}")
            
    def __del__(self):
        """Cleanup when object is destroyed"""
        if self.is_connected():
            self.disconnect()
