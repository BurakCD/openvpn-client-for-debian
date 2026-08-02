"""
Logging Configuration
Sets up logging for the OpenVpn Connect
"""

import logging
import os
from app_paths import log_dir as get_log_dir

def setup_logger(name: str = 'OpenVpnOpenVPNClient', 
                 log_dir: str = None,
                 log_level: int = logging.INFO) -> logging.Logger:
    """
    Set up logging configuration
    
    Args:
        name: Logger name
        log_dir: Directory for log files (defaults to ../logs)
        log_level: Logging level
        
    Returns:
        Configured logger instance
    """
    
    # Create logger
    logger = logging.getLogger(name)
    
    # Prevent duplicate handlers
    if logger.handlers:
        return logger
        
    logger.setLevel(log_level)
    
    # Determine log directory
    if log_dir is None:
        log_dir = str(get_log_dir())
    
    # Create log directory if it doesn't exist
    os.makedirs(log_dir, exist_ok=True)
    
    # Create formatters
    console_formatter = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        datefmt='%H:%M:%S'
    )
    
    file_formatter = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(funcName)s:%(lineno)d - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    
    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(console_formatter)
    logger.addHandler(console_handler)
    
    # File handler for all logs
    log_file = os.path.join(log_dir, 'openvpn_connect.log')
    file_handler = logging.FileHandler(log_file)
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(file_formatter)
    logger.addHandler(file_handler)
    
    # Error file handler
    error_log_file = os.path.join(log_dir, 'openvpn_connect_errors.log')
    error_handler = logging.FileHandler(error_log_file)
    error_handler.setLevel(logging.ERROR)
    error_handler.setFormatter(file_formatter)
    logger.addHandler(error_handler)
    
    # Log rotation (keep files manageable)
    try:
        from logging.handlers import RotatingFileHandler
        
        # Replace file handlers with rotating handlers
        logger.removeHandler(file_handler)
        logger.removeHandler(error_handler)
        
        # Main log with rotation (5MB max, 3 backups)
        rotating_handler = RotatingFileHandler(
            log_file, maxBytes=5*1024*1024, backupCount=3
        )
        rotating_handler.setLevel(logging.DEBUG)
        rotating_handler.setFormatter(file_formatter)
        logger.addHandler(rotating_handler)
        
        # Error log with rotation
        error_rotating_handler = RotatingFileHandler(
            error_log_file, maxBytes=5*1024*1024, backupCount=3
        )
        error_rotating_handler.setLevel(logging.ERROR)
        error_rotating_handler.setFormatter(file_formatter)
        logger.addHandler(error_rotating_handler)
        
        # Restrict log file permissions so other system users cannot read them
        try:
            os.chmod(log_file, 0o600)
            os.chmod(error_log_file, 0o600)
        except OSError:
            pass  # Best-effort: may fail on some filesystems
        
    except ImportError:
        # If RotatingFileHandler not available, keep simple file handlers
        pass
    
    logger.info(f"Logging initialized - Log directory: {log_dir}")
    return logger
