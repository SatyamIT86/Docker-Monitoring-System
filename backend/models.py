"""
Data Models for Docker Container Alert System

Defines all data structures used throughout the application.
Uses Pydantic for validation and serialization.
"""

from datetime import datetime
from enum import Enum
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field


class EventType(str, Enum):
    """Docker container event types."""
    START = "start"
    STOP = "stop"
    DIE = "die"
    RESTART = "restart"
    KILL = "kill"
    PAUSE = "pause"
    UNPAUSE = "unpause"
    CREATE = "create"
    DESTROY = "destroy"
    HEALTH_STATUS = "health_status"


class Severity(str, Enum):
    """Alert severity levels."""
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class ResourceType(str, Enum):
    """Resource types for monitoring."""
    CPU = "cpu"
    MEMORY = "memory"


class DeviceType(str, Enum):
    """Client device types."""
    ANDROID = "android"
    WEB = "web"
    IOS = "ios"


class ContainerStatus(str, Enum):
    """Container status."""
    RUNNING = "running"
    STOPPED = "stopped"
    PAUSED = "paused"
    RESTARTING = "restarting"
    EXITED = "exited"
    DEAD = "dead"
    CREATED = "created"


# ==================== Container Models ====================

class ContainerInfo(BaseModel):
    """Container information model."""
    container_id: str = Field(..., description="Docker container ID")
    container_name: str = Field(..., description="Container name")
    image_name: str = Field(..., description="Docker image name")
    status: ContainerStatus = Field(..., description="Current container status")
    created_at: Optional[datetime] = Field(default=None, description="Container creation time")
    started_at: Optional[datetime] = Field(default=None, description="Container start time")
    ports: Dict[str, Any] = Field(default_factory=dict, description="Port mappings")
    labels: Dict[str, str] = Field(default_factory=dict, description="Container labels")
    
    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat() if v else None
        }


class ContainerStats(BaseModel):
    """Container resource statistics."""
    container_id: str
    container_name: str
    cpu_percentage: float = Field(..., ge=0, description="CPU usage percentage")
    memory_percentage: float = Field(..., ge=0, description="Memory usage percentage")
    memory_usage_mb: float = Field(..., ge=0, description="Memory usage in MB")
    memory_limit_mb: float = Field(..., ge=0, description="Memory limit in MB")
    network_rx_bytes: int = Field(default=0, ge=0, description="Network bytes received")
    network_tx_bytes: int = Field(default=0, ge=0, description="Network bytes transmitted")
    timestamp: datetime = Field(default_factory=datetime.utcnow)


# ==================== Event Models ====================

class ContainerEvent(BaseModel):
    """Docker container event model."""
    container_id: str = Field(..., description="Docker container ID")
    container_name: str = Field(..., description="Container name")
    image_name: str = Field(..., description="Docker image name")
    event_type: EventType = Field(..., description="Type of event")
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    status: str = Field(default="", description="Event status message")
    attributes: Dict[str, Any] = Field(default_factory=dict, description="Event attributes")
    
    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat() if v else None
        }


class ResourceAlert(BaseModel):
    """Resource threshold breach alert."""
    container_id: str = Field(..., description="Docker container ID")
    container_name: str = Field(..., description="Container name")
    resource_type: ResourceType = Field(..., description="Type of resource")
    current_value: float = Field(..., description="Current resource value")
    threshold: float = Field(..., description="Threshold that was breached")
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    
    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat() if v else None
        }


# ==================== Alert Models ====================

class Alert(BaseModel):
    """Unified alert model."""
    id: str = Field(..., description="Unique alert ID")
    title: str = Field(..., description="Alert title")
    body: str = Field(..., description="Alert body message")
    alert_type: str = Field(..., description="Type of alert")
    container_id: Optional[str] = Field(default=None, description="Related container ID")
    container_name: Optional[str] = Field(default=None, description="Related container name")
    severity: Severity = Field(default=Severity.INFO, description="Alert severity")
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    data: Dict[str, Any] = Field(default_factory=dict, description="Additional data")
    acknowledged: bool = Field(default=False, description="Whether alert was acknowledged")
    
    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat() if v else None
        }


# ==================== FCM Token Models ====================

class FCMToken(BaseModel):
    """FCM device token model."""
    token: str = Field(..., description="FCM device token")
    device_type: DeviceType = Field(..., description="Type of device")
    registered_at: datetime = Field(default_factory=datetime.utcnow)
    last_seen: datetime = Field(default_factory=datetime.utcnow)
    device_info: Dict[str, Any] = Field(default_factory=dict, description="Device information")


class TokenRequest(BaseModel):
    """Request model for token registration."""
    token: str = Field(..., min_length=10, description="FCM device token")
    device_type: DeviceType = Field(default=DeviceType.ANDROID, description="Type of device")
    device_info: Optional[Dict[str, Any]] = Field(default=None, description="Optional device info")


class TokenResponse(BaseModel):
    """Response model for token registration."""
    success: bool
    message: str
    token: Optional[str] = None


# ==================== Notification Models ====================

class NotificationPayload(BaseModel):
    """FCM notification payload model."""
    title: str = Field(..., description="Notification title")
    body: str = Field(..., description="Notification body")
    type: str = Field(..., description="Notification type")
    container: Optional[str] = Field(default=None, description="Related container name")
    container_id: Optional[str] = Field(default=None, description="Related container ID")
    severity: Severity = Field(default=Severity.INFO, description="Severity level")
    timestamp: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
    data: Dict[str, Any] = Field(default_factory=dict, description="Additional data")
    
    def to_fcm_message(self) -> Dict[str, Any]:
        """Convert to FCM message format."""
        return {
            "notification": {
                "title": self.title,
                "body": self.body
            },
            "data": {
                "type": self.type,
                "container": self.container or "",
                "container_id": self.container_id or "",
                "severity": self.severity.value,
                "timestamp": self.timestamp,
                **{k: str(v) for k, v in self.data.items()}
            }
        }


# ==================== API Response Models ====================

class HealthResponse(BaseModel):
    """Health check response."""
    status: str = "healthy"
    version: str
    docker_connected: bool
    firebase_configured: bool
    registered_tokens: int
    uptime_seconds: float


class ContainerListResponse(BaseModel):
    """Container list response."""
    containers: List[ContainerInfo]
    total: int
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class AlertListResponse(BaseModel):
    """Alert list response."""
    alerts: List[Alert]
    total: int
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class ErrorResponse(BaseModel):
    """Error response model."""
    error: str
    detail: Optional[str] = None
    status_code: int
