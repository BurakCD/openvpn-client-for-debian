"""
Profile Manager
Handles saving and loading of connection profiles
"""

import json
import os
import base64
from typing import Dict, List, Optional
from pathlib import Path
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
import getpass
import hashlib
from app_paths import user_config_dir

class ProfileManager:
    """Manages connection profiles with optional credential encryption"""
    
    def __init__(self, config_dir: str = None):
        if config_dir is None:
            # XDG-compatible user config location
            self.config_dir = str(user_config_dir())
        else:
            self.config_dir = config_dir
            
        self.profiles_file = os.path.join(self.config_dir, "profiles.json")
        
        # Create config directory if it doesn't exist
        os.makedirs(self.config_dir, exist_ok=True)
        
        # Set secure permissions for config directory
        try:
            os.chmod(self.config_dir, 0o700)
        except OSError:
            pass  # Ignore permission errors on some systems
            
    def _get_encryption_key(self, password: str, salt: bytes) -> bytes:
        """Generate encryption key from password and a per-profile random salt.
        
        Args:
            password: Master password for key derivation
            salt: Random 32-byte salt stored with the profile (never hardcoded)
        """
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=100000,
        )
        
        key = base64.urlsafe_b64encode(kdf.derive(password.encode()))
        return key
        
    def save_profile(self, name: str, config_file: str, username: str = "", 
                    password: str = "", save_credentials: bool = False,
                    master_password: str = "") -> bool:
        """
        Save a connection profile
        
        Args:
            name: Profile name
            config_file: Path to OpenVPN config file
            username: Username for authentication
            password: Password for authentication
            save_credentials: Whether to save credentials
            master_password: Master password for encryption (if saving credentials)
            
        Returns:
            True if saved successfully, False otherwise
        """
        try:
            # Load existing profiles
            profiles = self.load_profiles()
            
            # Create new profile
            profile = {
                "name": name,
                "config_file": config_file,
                "username": username if not save_credentials else "",
                "save_credentials": save_credentials,
                "created": self._get_timestamp(),
                "last_used": self._get_timestamp()
            }
            
            # Encrypt credentials if requested
            if save_credentials and master_password and username and password:
                try:
                    import secrets
                    # Generate a unique random salt for this profile (never reuse a fixed salt)
                    salt = secrets.token_bytes(32)
                    key = self._get_encryption_key(master_password, salt)
                    fernet = Fernet(key)
                    
                    encrypted_username = fernet.encrypt(username.encode()).decode()
                    encrypted_password = fernet.encrypt(password.encode()).decode()
                    
                    profile["kdf_salt"] = base64.b64encode(salt).decode()
                    profile["encrypted_username"] = encrypted_username
                    profile["encrypted_password"] = encrypted_password
                    profile["has_encrypted_credentials"] = True
                    
                except Exception as e:
                    # If encryption fails, don't save credentials
                    profile["save_credentials"] = False
                    print(f"Warning: Could not encrypt credentials: {e}")
                    
            # Add or update profile
            profiles[name] = profile
            
            # Save to file
            with open(self.profiles_file, 'w') as f:
                json.dump(profiles, f, indent=2)
                
            # Set secure permissions
            try:
                os.chmod(self.profiles_file, 0o600)
            except OSError:
                pass
                
            return True
            
        except Exception as e:
            print(f"Error saving profile: {e}")
            return False
            
    def load_profiles(self) -> Dict:
        """Load all saved profiles"""
        try:
            if os.path.exists(self.profiles_file):
                with open(self.profiles_file, 'r') as f:
                    return json.load(f)
            return {}
        except Exception as e:
            print(f"Error loading profiles: {e}")
            return {}
            
    def get_profile(self, name: str) -> Optional[Dict]:
        """Get a specific profile by name"""
        profiles = self.load_profiles()
        return profiles.get(name)
        
    def get_profile_names(self) -> List[str]:
        """Get list of all profile names"""
        profiles = self.load_profiles()
        return sorted(profiles.keys())
        
    def delete_profile(self, name: str) -> bool:
        """Delete a profile"""
        try:
            profiles = self.load_profiles()
            if name in profiles:
                del profiles[name]
                with open(self.profiles_file, 'w') as f:
                    json.dump(profiles, f, indent=2)
                try:
                    os.chmod(self.profiles_file, 0o600)
                except OSError:
                    pass
                return True
            return False
        except Exception as e:
            print(f"Error deleting profile: {e}")
            return False
            
    def decrypt_credentials(self, profile: Dict, master_password: str) -> tuple:
        """
        Decrypt credentials from a profile
        
        Args:
            profile: Profile dictionary
            master_password: Master password for decryption
            
        Returns:
            Tuple of (username, password) or (None, None) if decryption fails
        """
        try:
            if not profile.get("has_encrypted_credentials"):
                return None, None
                
            encrypted_username = profile.get("encrypted_username")
            encrypted_password = profile.get("encrypted_password")
            kdf_salt_b64 = profile.get("kdf_salt")
            
            if not encrypted_username or not encrypted_password or not kdf_salt_b64:
                return None, None
                
            salt = base64.b64decode(kdf_salt_b64)
            key = self._get_encryption_key(master_password, salt)
            fernet = Fernet(key)
            
            username = fernet.decrypt(encrypted_username.encode()).decode()
            password = fernet.decrypt(encrypted_password.encode()).decode()
            
            return username, password
            
        except Exception as e:
            print(f"Error decrypting credentials: {e}")
            return None, None
            
    def update_last_used(self, name: str):
        """Update the last used timestamp for a profile"""
        try:
            profiles = self.load_profiles()
            if name in profiles:
                profiles[name]["last_used"] = self._get_timestamp()
                with open(self.profiles_file, 'w') as f:
                    json.dump(profiles, f, indent=2)
                try:
                    os.chmod(self.profiles_file, 0o600)
                except OSError:
                    pass
        except Exception as e:
            print(f"Error updating profile timestamp: {e}")
            
    def validate_master_password(self, profile: Dict, master_password: str) -> bool:
        """Validate master password by trying to decrypt credentials"""
        if not profile.get("has_encrypted_credentials"):
            return True  # No encryption, no need to validate
            
        username, password = self.decrypt_credentials(profile, master_password)
        return username is not None and password is not None
        
    def _get_timestamp(self) -> str:
        """Get current timestamp as string"""
        from datetime import datetime
        return datetime.now().isoformat()
        
    def export_profiles(self, export_path: str, include_credentials: bool = False) -> bool:
        """
        Export profiles to a file
        
        Args:
            export_path: Path to export file
            include_credentials: Whether to include encrypted credentials
            
        Returns:
            True if exported successfully, False otherwise
        """
        try:
            profiles = self.load_profiles()
            
            if not include_credentials:
                # Remove encrypted credentials from export
                clean_profiles = {}
                for name, profile in profiles.items():
                    clean_profile = profile.copy()
                    clean_profile.pop("encrypted_username", None)
                    clean_profile.pop("encrypted_password", None)
                    clean_profile.pop("has_encrypted_credentials", None)
                    clean_profile["save_credentials"] = False
                    clean_profiles[name] = clean_profile
                profiles = clean_profiles
                
            with open(export_path, 'w') as f:
                json.dump(profiles, f, indent=2)
            try:
                os.chmod(export_path, 0o600)
            except OSError:
                pass
                
            return True
            
        except Exception as e:
            print(f"Error exporting profiles: {e}")
            return False
            
    def import_profiles(self, import_path: str, merge: bool = True) -> bool:
        """
        Import profiles from a file
        
        Args:
            import_path: Path to import file
            merge: Whether to merge with existing profiles (True) or replace (False)
            
        Returns:
            True if imported successfully, False otherwise
        """
        # Only these fields are allowed — prevents key injection and path traversal
        ALLOWED_KEYS = {
            "name", "config_file", "username", "save_credentials",
            "created", "last_used", "has_encrypted_credentials",
            "encrypted_username", "encrypted_password", "kdf_salt"
        }
        
        try:
            with open(import_path, 'r') as f:
                imported_profiles = json.load(f)
            
            if not isinstance(imported_profiles, dict):
                print("Error: Invalid profiles file format")
                return False
            
            # Sanitize each imported profile — strip unknown fields
            sanitized = {}
            for name, profile in imported_profiles.items():
                if not isinstance(profile, dict):
                    continue
                sanitized[name] = {k: v for k, v in profile.items() if k in ALLOWED_KEYS}
            
            if merge:
                existing_profiles = self.load_profiles()
                existing_profiles.update(sanitized)
                profiles = existing_profiles
            else:
                profiles = sanitized
                
            with open(self.profiles_file, 'w') as f:
                json.dump(profiles, f, indent=2)
                
            # Set secure permissions
            try:
                os.chmod(self.profiles_file, 0o600)
            except OSError:
                pass
                
            return True
            
        except Exception as e:
            print(f"Error importing profiles: {e}")
            return False
