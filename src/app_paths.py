"""
Application path helpers for FHS/XDG-aligned directories.
"""

import os
from pathlib import Path

APP_NAME = "openvpn-connect"


def _xdg_path(env_var: str, default_subdir: str) -> Path:
    base = os.environ.get(env_var)
    if base:
        return Path(base) / APP_NAME
    return Path.home() / default_subdir / APP_NAME


def user_config_dir() -> Path:
    return _xdg_path("XDG_CONFIG_HOME", ".config")


def user_state_dir() -> Path:
    return _xdg_path("XDG_STATE_HOME", ".local/state")


def user_cache_dir() -> Path:
    return _xdg_path("XDG_CACHE_HOME", ".cache")


def log_dir() -> Path:
    return user_state_dir() / "logs"


def lock_file_path() -> Path:
    return user_state_dir() / "app.lock"
