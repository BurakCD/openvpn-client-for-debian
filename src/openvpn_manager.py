"""
OpenVPN Connection Manager
Manages OpenVPN connections including start, stop, and monitoring
"""

import subprocess
import threading
import time
import os
import signal
import tempfile
import shutil
from typing import Optional, List, Dict
from pathlib import Path
import re

from config_parser import OpenVPNConfigParser
from logger import setup_logger

class OpenVPNManager:
    """Manages OpenVPN connections"""
    
    def __init__(self):
        self.logger = setup_logger()
        self.process = None
        self.config_parser = OpenVPNConfigParser()
        self.temp_dir = None
        self.connection_info = {}
        self.status_thread = None
        self.stop_monitoring = False
        
        # Check if OpenVPN is available
        self.openvpn_path = self._find_openvpn()
        
    def _find_openvpn(self) -> str:
        """Find OpenVPN executable"""
        possible_paths = [
            '/usr/sbin/openvpn',
            '/usr/bin/openvpn',
            '/sbin/openvpn',
            '/bin/openvpn'
        ]
        
        # Try which command first
        try:
            result = subprocess.run(['which', 'openvpn'], 
                                   capture_output=True, text=True, timeout=5)
            if result.returncode == 0:
                return result.stdout.strip()
        except subprocess.TimeoutExpired:
            pass
        except Exception:
            pass
            
        # Try common paths
        for path in possible_paths:
            if os.path.exists(path) and os.access(path, os.X_OK):
                return path
                
        raise RuntimeError("OpenVPN executable not found. Please install OpenVPN.")
        
    def connect(self, config_file: str, username: str, password: str, totp: str = "") -> bool:
        """
        Connect to VPN using the provided configuration and credentials
        
        Args:
            config_file: Path to OpenVPN configuration file
            username: Username for authentication
            password: Password for authentication
            totp: TOTP/OTP code (used when config has static-challenge).  When
                  provided, credentials are packed as SCRV1:<b64pass>:<b64otp>
                  which is the format expected by servers using the
                  static-challenge directive.
            
        Returns:
            True if connection initiated successfully, False otherwise
        """
        try:
            # Disconnect any existing connection
            if self.is_connected():
                self.disconnect()
                
            self.logger.info(f"Connecting to VPN using config: {config_file}")
            
            # Parse configuration
            self.config_parser.parse_config(config_file)
            
            # Create temporary directory for this connection
            self.temp_dir = tempfile.mkdtemp(prefix="openvpn_connect_")
            self.logger.info(f"Using temporary directory: {self.temp_dir}")
            
            # Determine the effective password to send.
            # If a TOTP code was provided (static-challenge), pack credentials
            # in SCRV1 format: SCRV1:<base64-password>:<base64-otp>
            if totp:
                import base64
                b64pass = base64.b64encode(password.encode()).decode()
                b64totp = base64.b64encode(totp.encode()).decode()
                auth_password = f"SCRV1:{b64pass}:{b64totp}"
                self.logger.info("Using SCRV1 format for static-challenge authentication")
            else:
                auth_password = password

            # Create temporary configuration with embedded auth
            temp_config = self.config_parser.create_temp_config(
                self.temp_dir, username, auth_password
            )
            
            # Build OpenVPN command
            cmd = self._build_openvpn_command(temp_config)
            
            self.logger.info(f"Starting OpenVPN with command: {' '.join(cmd[:3])}...")
            
            # Start OpenVPN process
            self.process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                universal_newlines=True,
                preexec_fn=os.setsid  # Create new process group
            )
            
            # Start monitoring thread
            self.stop_monitoring = False
            self.status_thread = threading.Thread(target=self._monitor_connection)
            self.status_thread.daemon = True
            self.status_thread.start()
            
            # Wait a bit to see if connection starts successfully
            time.sleep(2)
            
            if self.process.poll() is None:
                self.logger.info("OpenVPN process started successfully")
                return True
            else:
                error_msg = "OpenVPN process failed to start"
                if self.process.stdout:
                    try:
                        output = self.process.stdout.read()
                        if output:
                            error_msg += f": {output}"
                    except (IOError, OSError) as read_err:
                        self.logger.warning(f"Could not read process output: {read_err}")
                self.logger.error(error_msg)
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
            
            if self.process and self.process.poll() is None:
                # Try graceful shutdown first
                try:
                    # Send SIGTERM to the process group
                    os.killpg(os.getpgid(self.process.pid), signal.SIGTERM)
                    
                    # Wait up to 5 seconds for graceful shutdown
                    for _ in range(50):
                        if self.process.poll() is not None:
                            break
                        time.sleep(0.1)
                    
                    # If still running, force kill
                    if self.process.poll() is None:
                        self.logger.warning("Force killing OpenVPN process")
                        os.killpg(os.getpgid(self.process.pid), signal.SIGKILL)
                        
                except ProcessLookupError:
                    # Process already terminated
                    pass
                except Exception as e:
                    self.logger.error(f"Error terminating OpenVPN process: {str(e)}")
                    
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
        if not self.process:
            return False
            
        # Check if process is still running
        if self.process.poll() is not None:
            return False
            
        return True  # Assume connected if process is running
        
    def get_connection_info(self) -> List[str]:
        """
        Get current connection information
        
        Returns:
            List of information strings about the current connection
        """
        info_lines = []
        
        if not self.is_connected():
            return ["Not connected"]
            
        # Get server info from config
        try:
            server_info = self.config_parser.get_server_info()
            if server_info:
                host = server_info.get('host', 'Unknown')
                port = server_info.get('port', 'Unknown')
                protocol = server_info.get('protocol', 'Unknown')
                info_lines.append(f"Server: {host}:{port} ({protocol})")
        except Exception as e:
            self.logger.warning(f"Could not retrieve server info: {e}")
            
        # Get network interface info
        try:
            result = subprocess.run(['ip', 'addr', 'show'], 
                                   capture_output=True, text=True, timeout=5)
            if result.returncode == 0:
                lines = result.stdout.split('\n')
                for line in lines:
                    if 'tun' in line or 'tap' in line:
                        # Extract interface name and IP
                        if ':' in line and ('tun' in line or 'tap' in line):
                            interface = line.split(':')[1].strip().split()[0]
                            info_lines.append(f"Interface: {interface}")
                        elif 'inet ' in line:
                            # Extract IP address
                            ip_match = re.search(r'inet (\d+\.\d+\.\d+\.\d+)', line)
                            if ip_match:
                                ip = ip_match.group(1)
                                info_lines.append(f"VPN IP: {ip}")
        except (subprocess.TimeoutExpired, OSError) as e:
            self.logger.warning(f"Could not retrieve network interface info: {e}")
            
        # Get default route info
        try:
            result = subprocess.run(['ip', 'route', 'show', 'default'], 
                                   capture_output=True, text=True, timeout=5)
            if result.returncode == 0 and result.stdout.strip():
                info_lines.append(f"Default route: {result.stdout.strip()}")
        except (subprocess.TimeoutExpired, OSError) as e:
            self.logger.warning(f"Could not retrieve default route: {e}")
            
        if not info_lines:
            info_lines = ["Connected (limited info available)"]
            
        return info_lines
        
    def get_status_log(self) -> List[str]:
        """
        Get recent status/log messages
        
        Returns:
            List of recent log messages
        """
        # This would typically read from OpenVPN management interface
        # For now, return basic status
        if self.is_connected():
            return ["Status: Connected", "Process: Running"]
        else:
            return ["Status: Disconnected"]
            
    def _build_openvpn_command(self, config_file: str) -> List[str]:
        """Build OpenVPN command line arguments"""
        cmd = [
            self.openvpn_path,
            '--config', config_file,
            '--nobind',         # Don't bind to specific port
            '--verb', '3',      # Verbose level
            '--auth-nocache',   # Don't cache auth info
            # script-security 1: allow only built-in scripts (not user-defined external scripts)
            # Level 2 would permit arbitrary shell script execution from .ovpn files
            '--script-security', '1',
        ]
        
        # Add management interface for better control
        management_socket = os.path.join(self.temp_dir, 'management.sock')
        cmd.extend(['--management', management_socket, 'unix'])
        
        return cmd
        
    def _monitor_connection(self):
        """Monitor the OpenVPN process in a separate thread"""
        if not self.process:
            return
            
        try:
            # Read output from the process
            while not self.stop_monitoring and self.process.poll() is None:
                try:
                    line = self.process.stdout.readline()
                    if line:
                        line = line.strip()
                        self.logger.info(f"OpenVPN: {line}")
                        
                        # Parse important status messages
                        if "Initialization Sequence Completed" in line:
                            self.logger.info("VPN connection established successfully")
                        elif "AUTH_FAILED" in line:
                            self.logger.error("Authentication failed")
                        elif "TLS Error" in line:
                            self.logger.error("TLS/SSL error occurred")
                        elif "RESOLVE:" in line:
                            self.logger.info("Resolving server address...")
                        elif "UDPv4 link local" in line or "TCPv4 link local" in line:
                            self.logger.info("Network link established")
                            
                except Exception as e:
                    self.logger.error(f"Error reading OpenVPN output: {str(e)}")
                    break
                    
                time.sleep(0.1)
                
        except Exception as e:
            self.logger.error(f"Error in connection monitor: {str(e)}")
            
        # Process has ended
        if not self.stop_monitoring:
            self.logger.warning("OpenVPN process terminated unexpectedly")
            
    def _cleanup(self):
        """Clean up temporary files and resources"""
        try:
            # Stop monitoring thread
            self.stop_monitoring = True
            if self.status_thread and self.status_thread.is_alive():
                self.status_thread.join(timeout=2)
                
            # Reset process reference
            self.process = None
            
            # Clean up temporary directory
            if self.temp_dir and os.path.exists(self.temp_dir):
                shutil.rmtree(self.temp_dir, ignore_errors=True)
                self.temp_dir = None
                
            # Clear connection info
            self.connection_info = {}
            
        except Exception as e:
            self.logger.error(f"Error during cleanup: {str(e)}")
            
    def __del__(self):
        """Cleanup when object is destroyed"""
        if self.is_connected():
            self.disconnect()
