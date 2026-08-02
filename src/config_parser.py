"""
OpenVPN Configuration Parser
Parses and validates OpenVPN configuration files (.ovpn)
"""

import re
import os
from typing import Dict, List, Optional, Tuple
from pathlib import Path

class OpenVPNConfigParser:
    """Parser for OpenVPN configuration files"""
    
    def __init__(self):
        self.config_data = {}
        self.embedded_files = {}
        
    def parse_config(self, config_file_path: str) -> Dict:
        """
        Parse an OpenVPN configuration file
        
        Args:
            config_file_path: Path to the .ovpn file
            
        Returns:
            Dictionary containing parsed configuration
            
        Raises:
            FileNotFoundError: If config file doesn't exist
            ValueError: If config file is invalid
        """
        if not os.path.exists(config_file_path):
            raise FileNotFoundError(f"Configuration file not found: {config_file_path}")
            
        self.config_data = {}
        self.embedded_files = {}
        
        try:
            with open(config_file_path, 'r', encoding='utf-8') as f:
                content = f.read()
        except UnicodeDecodeError:
            # Try with latin-1 encoding if utf-8 fails
            with open(config_file_path, 'r', encoding='latin-1') as f:
                content = f.read()
                
        self._parse_content(content)
        self._validate_config()
        
        return self.config_data
        
    def _parse_content(self, content: str):
        """Parse the configuration file content"""
        lines = content.split('\n')
        i = 0
        
        while i < len(lines):
            line = lines[i].strip()
            
            # Skip empty lines and comments
            if not line or line.startswith('#') or line.startswith(';'):
                i += 1
                continue
                
            # Check for embedded file blocks
            if line.startswith('<') and line.endswith('>'):
                tag = line[1:-1]
                i, embedded_content = self._parse_embedded_block(lines, i + 1, tag)
                self.embedded_files[tag] = embedded_content
                continue
                
            # Parse configuration directive
            self._parse_directive(line)
            i += 1
            
    def _parse_embedded_block(self, lines: List[str], start_index: int, tag: str) -> Tuple[int, str]:
        """Parse embedded file blocks like <ca>, <cert>, <key>"""
        content_lines = []
        i = start_index
        end_tag = f"</{tag}>"
        
        while i < len(lines):
            line = lines[i].strip()
            if line == end_tag:
                break
            content_lines.append(lines[i])  # Keep original formatting
            i += 1
            
        if i >= len(lines):
            raise ValueError(f"Unclosed embedded block: {tag}")
            
        return i + 1, '\n'.join(content_lines)
        
    def _parse_directive(self, line: str):
        """Parse a single configuration directive"""
        # Split on whitespace, handling quoted strings
        parts = self._split_config_line(line)
        if not parts:
            return
            
        directive = parts[0].lower()
        args = parts[1:] if len(parts) > 1 else []
        
        # Store directive and its arguments
        if directive in self.config_data:
            # Some directives can appear multiple times
            if not isinstance(self.config_data[directive], list):
                self.config_data[directive] = [self.config_data[directive]]
            self.config_data[directive].extend(args)
        else:
            self.config_data[directive] = args[0] if len(args) == 1 else args
            
    def _split_config_line(self, line: str) -> List[str]:
        """Split configuration line respecting quoted strings"""
        parts = []
        current_part = ""
        in_quotes = False
        escape_next = False
        
        for char in line:
            if escape_next:
                current_part += char
                escape_next = False
            elif char == '\\':
                escape_next = True
            elif char == '"' and not escape_next:
                in_quotes = not in_quotes
                # Include quotes in the part for verify-x509-name and similar directives
                current_part += char
            elif char.isspace() and not in_quotes:
                if current_part:
                    parts.append(current_part)
                    current_part = ""
            else:
                current_part += char
                
        if current_part:
            parts.append(current_part)
            
        return parts
        
    def _validate_config(self):
        """Validate the parsed configuration"""
        required_for_client = ['remote', 'client']
        
        # Check if this is a client configuration
        if 'client' in self.config_data:
            # Validate required client directives
            if 'remote' not in self.config_data:
                raise ValueError("Client configuration missing 'remote' directive")
                
        # Check for authentication requirements
        auth_methods = []
        
        if 'ca' in self.embedded_files or 'ca' in self.config_data:
            auth_methods.append('certificate')
            
        if 'auth-user-pass' in self.config_data:
            auth_methods.append('username-password')
            
        if not auth_methods:
            # Check if certificates are specified as separate files
            cert_files = ['ca', 'cert', 'key']
            if any(directive in self.config_data for directive in cert_files):
                auth_methods.append('certificate')
                
        if not auth_methods:
            raise ValueError("No authentication method found in configuration")
            
        self.config_data['_auth_methods'] = auth_methods
        
    def get_server_info(self) -> Dict:
        """Get server connection information"""
        info = {}
        
        if 'remote' in self.config_data:
            remote = self.config_data['remote']
            if isinstance(remote, list) and len(remote) >= 2:
                info['host'] = remote[0]
                info['port'] = int(remote[1]) if remote[1].isdigit() else 1194
                if len(remote) >= 3:
                    info['protocol'] = remote[2].upper()
            elif isinstance(remote, str):
                parts = remote.split()
                info['host'] = parts[0]
                info['port'] = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 1194
                
        if 'proto' in self.config_data:
            info['protocol'] = self.config_data['proto'].upper()
        elif 'protocol' not in info:
            info['protocol'] = 'UDP'  # Default
            
        return info
        
    def requires_username_password(self) -> bool:
        """Check if configuration requires username/password authentication"""
        if 'auth-user-pass' not in self.config_data:
            return False
            
        value = self.config_data['auth-user-pass']
        # If it has a value (e.g. 'pass.txt'), it points to a file and doesn't need manual input
        if value:
            return False
            
        return True

    def has_static_challenge(self) -> bool:
        """Check if configuration has a static-challenge directive (TOTP/OTP)"""
        return 'static-challenge' in self.config_data

    def get_static_challenge_text(self) -> str:
        """
        Get the challenge prompt text from the static-challenge directive.

        The directive format is: static-challenge "<prompt>" <echo>
        Returns the prompt string (without surrounding quotes).
        """
        value = self.config_data.get('static-challenge', '')
        if isinstance(value, list):
            # Parsed as list: ["<prompt>", "<echo>"]
            text = value[0] if value else ''
        else:
            # Parsed as single string containing prompt and echo
            text = value.split()[0] if value else ''
        # Strip surrounding quotes that the parser preserves
        return text.strip('"').strip("'")

    def get_static_challenge_echo(self) -> bool:
        """
        Get the echo flag from the static-challenge directive.

        Returns True if the OTP input should be visible (echo=1), False if hidden (echo=0).
        """
        value = self.config_data.get('static-challenge', '')
        if isinstance(value, list) and len(value) >= 2:
            return value[-1].strip() == '1'
        elif isinstance(value, str):
            parts = value.split()
            if len(parts) >= 2:
                return parts[-1].strip() == '1'
        return False
        
    def has_embedded_certificates(self) -> bool:
        """Check if configuration has embedded certificates"""
        cert_tags = ['ca', 'cert', 'key', 'tls-auth', 'tls-crypt']
        return any(tag in self.embedded_files for tag in cert_tags)
        
    def extract_certificates(self, output_dir: str) -> Dict[str, str]:
        """
        Extract embedded certificates to files
        
        Args:
            output_dir: Directory to save certificate files
            
        Returns:
            Dictionary mapping certificate type to file path
        """
        if not os.path.exists(output_dir):
            os.makedirs(output_dir)
            
        extracted_files = {}
        
        for tag, content in self.embedded_files.items():
            if tag in ['ca', 'cert', 'key', 'tls-auth', 'tls-crypt']:
                # Determine file extension
                if tag == 'ca':
                    filename = 'ca.crt'
                elif tag == 'cert':
                    filename = 'client.crt'
                elif tag == 'key':
                    filename = 'client.key'
                elif tag == 'tls-auth':
                    filename = 'tls-auth.key'
                elif tag == 'tls-crypt':
                    filename = 'tls-crypt.key'
                else:
                    filename = f'{tag}.pem'
                    
                file_path = os.path.join(output_dir, filename)
                
                with open(file_path, 'w') as f:
                    f.write(content)
                    
                # Set appropriate permissions for private keys
                if 'key' in tag:
                    os.chmod(file_path, 0o600)
                else:
                    os.chmod(file_path, 0o644)
                    
                extracted_files[tag] = file_path
                
        return extracted_files
        
    def create_temp_config(self, temp_dir: str, username: str = None, password: str = None) -> str:
        """
        Create a temporary configuration file for OpenVPN
        
        Args:
            temp_dir: Directory for temporary files
            username: Username for auth-user-pass
            password: Password for auth-user-pass
            
        Returns:
            Path to the temporary configuration file
        """
        if not os.path.exists(temp_dir):
            os.makedirs(temp_dir)
            
        temp_config_path = os.path.join(temp_dir, 'client.ovpn')
        
        # Extract certificates if embedded
        if self.has_embedded_certificates():
            cert_files = self.extract_certificates(temp_dir)
            
        # NOTE: auth.txt is intentionally NOT created here.
        # Credentials must be passed via stdin or management socket —
        # never written to disk in plaintext.
        auth_file_path = None
            
        # Generate new configuration file
        with open(temp_config_path, 'w') as f:
            for directive, value in self.config_data.items():
                if directive.startswith('_'):  # Skip internal directives
                    continue
                    
                if directive == 'auth-user-pass' and auth_file_path:
                    f.write(f'auth-user-pass {auth_file_path}\n')
                elif directive == 'verify-x509-name':
                    # Fix OpenVPN 2.6 compatibility: add 'subject' match type if missing
                    if isinstance(value, str):
                        # Check if it already has a match type (name, name-prefix, or subject)
                        if not any(keyword in value.lower() for keyword in ['name', 'name-prefix', 'subject']):
                            # Old format detected, add 'subject' match type for OpenVPN 2.6+
                            # Value already contains quotes from parsing, don't add extra
                            f.write(f'{directive} {value} subject\n')
                        else:
                            f.write(f'{directive} {value}\n')
                    elif isinstance(value, list):
                        # Handle if it's a list (shouldn't normally happen for verify-x509-name)
                        if len(value) == 1:
                            # Single argument, add 'subject' match type
                            f.write(f'{directive} {value[0]} subject\n')
                        else:
                            # Already has match type or multiple values
                            f.write(f'{directive} {" ".join(value)}\n')
                    else:
                        f.write(f'{directive}\n')
                elif directive == 'proto':
                    # Fix OpenVPN 2.6 compatibility: convert 'tcp' to 'tcp-client' for client configs
                    if value == 'tcp' and 'client' in self.config_data:
                        f.write(f'{directive} tcp-client\n')
                    elif value == 'udp' and 'client' in self.config_data:
                        f.write(f'{directive} udp\n')  # udp is fine as-is
                    else:
                        f.write(f'{directive} {value}\n')
                elif isinstance(value, list):
                    for item in value:
                        f.write(f'{directive} {item}\n')
                elif value:
                    f.write(f'{directive} {value}\n')
                else:
                    f.write(f'{directive}\n')
                    
            # Add certificate file references if extracted
            if self.has_embedded_certificates():
                extracted = self.extract_certificates(temp_dir)
                for tag, file_path in extracted.items():
                    if tag == 'ca':
                        f.write(f'ca {file_path}\n')
                    elif tag == 'cert':
                        f.write(f'cert {file_path}\n')
                    elif tag == 'key':
                        f.write(f'key {file_path}\n')
                    elif tag == 'tls-auth':
                        f.write(f'tls-auth {file_path}\n')
                    elif tag == 'tls-crypt':
                        f.write(f'tls-crypt {file_path}\n')
                        
        return temp_config_path
        
    def get_config_summary(self) -> str:
        """Get a human-readable summary of the configuration"""
        summary_lines = []
        
        server_info = self.get_server_info()
        if server_info:
            host = server_info.get('host', 'Unknown')
            port = server_info.get('port', 'Unknown')
            protocol = server_info.get('protocol', 'Unknown')
            summary_lines.append(f"Server: {host}:{port} ({protocol})")
            
        if self.requires_username_password():
            summary_lines.append("Authentication: Username/Password required")
            
        if self.has_embedded_certificates():
            summary_lines.append("Certificates: Embedded in config file")
            
        auth_methods = self.config_data.get('_auth_methods', [])
        if auth_methods:
            summary_lines.append(f"Auth methods: {', '.join(auth_methods)}")
            
        return '\n'.join(summary_lines)
