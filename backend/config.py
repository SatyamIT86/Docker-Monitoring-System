"""
Configuration Management for Docker Container Alert System

Uses pydantic-settings for type-safe configuration with environment variable support.
All sensitive values should be provided via environment variables.
"""

import os
import sys
from typing import Optional
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings with environment variable support."""
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore"
    )
    
    # Application Settings
    APP_NAME: str = "Docker Container Alert System"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False
    LOG_LEVEL: str = "INFO"
    
    # API Settings
    API_HOST: str = "0.0.0.0"
    API_PORT: int = 8080
    API_KEY: Optional[str] = Field(default=None, description="API key for endpoint protection")
    
    # Docker Settings
    DOCKER_HOST: Optional[str] = Field(
        default=None,
        description="Docker host URL. Defaults to local socket."
    )
    
    # Firebase Settings
    FIREBASE_CREDENTIALS_PATH: str = Field(
        default="../credentials/firebase-service-account.json",
        description="Path to Firebase service account JSON file"
    )
    
    # Monitoring Thresholds
    CPU_THRESHOLD: float = Field(
        default=85.0,
        ge=0,
        le=100,
        description="CPU usage percentage threshold for alerts"
    )
    MEMORY_THRESHOLD: float = Field(
        default=80.0,
        ge=0,
        le=100,
        description="Memory usage percentage threshold for alerts"
    )
    
    # Polling & Cooldown Settings
    POLL_INTERVAL: int = Field(
        default=5,
        ge=1,
        le=300,
        description="Resource polling interval in seconds"
    )
    ALERT_COOLDOWN: int = Field(
        default=60,
        ge=0,
        le=3600,
        description="Alert cooldown period in seconds to prevent spam"
    )
    
    # Token Storage (in-memory for now, can be extended to database)
    MAX_TOKENS: int = Field(
        default=1000,
        description="Maximum number of FCM tokens to store"
    )
    
    @field_validator("DOCKER_HOST", mode="before")
    @classmethod
    def set_docker_host(cls, v: Optional[str]) -> Optional[str]:
        """Set appropriate Docker host based on OS if not provided."""
        if v:
            return v
        # Auto-detect based on OS
        if sys.platform == "win32":
            return "npipe:////./pipe/docker_engine"
        return "unix:///var/run/docker.sock"
    
    @field_validator("LOG_LEVEL", mode="before")
    @classmethod
    def validate_log_level(cls, v: str) -> str:
        """Validate log level."""
        valid_levels = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
        upper_v = v.upper()
        if upper_v not in valid_levels:
            return "INFO"
        return upper_v
    
    def get_docker_host(self) -> str:
        """Get the Docker host URL."""
        return self.DOCKER_HOST or (
            "npipe:////./pipe/docker_engine" 
            if sys.platform == "win32" 
            else "unix:///var/run/docker.sock"
        )
    
    def is_firebase_configured(self) -> bool:
        """Check if Firebase credentials are configured."""
        return os.path.exists(self.FIREBASE_CREDENTIALS_PATH)


# Global settings instance
settings = Settings()
