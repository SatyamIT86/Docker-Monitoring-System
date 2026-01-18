"""
Docker Container Alert System - Backend API

Production-ready FastAPI application for monitoring Docker containers
and sending real-time push notifications via Firebase Cloud Messaging.

Features:
- Docker container lifecycle event monitoring
- CPU & Memory resource monitoring with configurable thresholds
- Real-time push notifications via FCM
- RESTful API for client applications
- Secure API key authentication
"""

import asyncio
import logging
import sys
import time
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Optional

import docker
from docker.errors import DockerException
from fastapi import FastAPI, HTTPException, Depends, Header, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from config import settings
from models import (
    TokenRequest, TokenResponse, HealthResponse, 
    ContainerListResponse, AlertListResponse, Alert,
    ContainerEvent, ResourceAlert, ErrorResponse
)
from docker_listener import DockerEventListener
from resource_monitor import ResourceMonitor
from fcm_service import FCMService
from alert_manager import AlertManager

# Configure logging
logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)

# Startup time for uptime calculation
START_TIME = time.time()

# Global service instances
docker_client: Optional[docker.DockerClient] = None
docker_listener: Optional[DockerEventListener] = None
resource_monitor: Optional[ResourceMonitor] = None
fcm_service: Optional[FCMService] = None
alert_manager: Optional[AlertManager] = None


# ==================== Lifespan Management ====================

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler for startup and shutdown."""
    global docker_client, docker_listener, resource_monitor, fcm_service, alert_manager
    
    logger.info("=" * 60)
    logger.info(f"Starting {settings.APP_NAME} v{settings.APP_VERSION}")
    logger.info("=" * 60)
    
    # Initialize Docker client
    try:
        docker_host = settings.get_docker_host()
        docker_client = docker.DockerClient(base_url=docker_host)
        docker_client.ping()
        logger.info(f"✅ Connected to Docker at {docker_host}")
    except DockerException as e:
        logger.error(f"❌ Failed to connect to Docker: {e}")
        docker_client = None
    
    # Initialize FCM service
    fcm_service = FCMService(settings.FIREBASE_CREDENTIALS_PATH)
    if fcm_service.initialize():
        logger.info("✅ Firebase initialized successfully")
    else:
        logger.warning("⚠️ Firebase not configured - notifications disabled")
    
    # Initialize Alert Manager
    alert_manager = AlertManager(
        fcm_service=fcm_service,
        cooldown_seconds=settings.ALERT_COOLDOWN
    )
    logger.info(f"✅ Alert Manager initialized (cooldown: {settings.ALERT_COOLDOWN}s)")
    
    # Initialize and start Docker event listener
    if docker_client:
        docker_listener = DockerEventListener(
            callback=alert_manager.process_container_event,
            docker_client=docker_client
        )
        await docker_listener.start_listening()
        logger.info("✅ Docker event listener started")
        
        # Initialize and start Resource Monitor
        resource_monitor = ResourceMonitor(
            alert_callback=alert_manager.process_resource_alert,
            docker_client=docker_client,
            cpu_threshold=settings.CPU_THRESHOLD,
            memory_threshold=settings.MEMORY_THRESHOLD,
            poll_interval=settings.POLL_INTERVAL
        )
        await resource_monitor.start_monitoring()
        logger.info(
            f"✅ Resource monitor started "
            f"(CPU>{settings.CPU_THRESHOLD}%, Memory>{settings.MEMORY_THRESHOLD}%)"
        )
    else:
        logger.warning("⚠️ Docker not available - monitoring disabled")
    
    logger.info("=" * 60)
    logger.info(f"🚀 {settings.APP_NAME} is ready!")
    logger.info(f"   API: http://{settings.API_HOST}:{settings.API_PORT}")
    logger.info("=" * 60)
    
    yield  # Application is running
    
    # Shutdown
    logger.info("Shutting down...")
    
    if docker_listener:
        await docker_listener.stop_listening()
        logger.info("Docker event listener stopped")
    
    if resource_monitor:
        await resource_monitor.stop_monitoring()
        logger.info("Resource monitor stopped")
    
    if docker_client:
        docker_client.close()
        logger.info("Docker client closed")
    
    logger.info("Shutdown complete")


# ==================== FastAPI Application ====================

app = FastAPI(
    title=settings.APP_NAME,
    description=(
        "Real-time Docker container monitoring system with push notifications. "
        "Monitors container lifecycle events (start, stop, die, restart) and "
        "resource usage (CPU, Memory) with configurable thresholds."
    ),
    version=settings.APP_VERSION,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc"
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure appropriately for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ==================== Security ====================

async def verify_api_key(x_api_key: Optional[str] = Header(None, alias="X-API-Key")):
    """
    Verify API key for protected endpoints.
    
    In production, configure API_KEY environment variable.
    If not configured, authentication is skipped (development mode).
    """
    if not settings.API_KEY:
        # No API key configured - skip auth (development mode)
        return True
    
    if not x_api_key or x_api_key != settings.API_KEY:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key"
        )
    
    return True


# ==================== Exception Handlers ====================

@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    """Handle HTTP exceptions with consistent error response."""
    return JSONResponse(
        status_code=exc.status_code,
        content=ErrorResponse(
            error=exc.detail,
            status_code=exc.status_code
        ).model_dump()
    )


@app.exception_handler(Exception)
async def general_exception_handler(request: Request, exc: Exception):
    """Handle unexpected exceptions."""
    logger.error(f"Unexpected error: {exc}", exc_info=True)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=ErrorResponse(
            error="Internal server error",
            detail=str(exc) if settings.DEBUG else None,
            status_code=500
        ).model_dump()
    )


# ==================== API Endpoints ====================

@app.get("/", tags=["Root"])
async def root():
    """Root endpoint with API information."""
    return {
        "name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "docs": "/docs",
        "health": "/health"
    }


@app.get("/health", response_model=HealthResponse, tags=["Health"])
async def health_check():
    """
    Health check endpoint.
    
    Returns system health status including:
    - Docker connection status
    - Firebase configuration status
    - Number of registered FCM tokens
    - System uptime
    """
    docker_connected = False
    if docker_client:
        try:
            docker_client.ping()
            docker_connected = True
        except Exception:
            pass
    
    return HealthResponse(
        status="healthy" if docker_connected else "degraded",
        version=settings.APP_VERSION,
        docker_connected=docker_connected,
        firebase_configured=fcm_service.is_initialized() if fcm_service else False,
        registered_tokens=fcm_service.get_token_count() if fcm_service else 0,
        uptime_seconds=round(time.time() - START_TIME, 2)
    )


@app.post(
    "/register-token",
    response_model=TokenResponse,
    tags=["FCM Tokens"],
    dependencies=[Depends(verify_api_key)]
)
async def register_token(request: TokenRequest):
    """
    Register an FCM device token.
    
    The device token is used to send push notifications to the client.
    Tokens should be re-registered when refreshed by the client SDK.
    
    - **token**: FCM device token from Firebase Messaging SDK
    - **device_type**: Type of device (android, web, ios)
    - **device_info**: Optional device information
    """
    if not fcm_service:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="FCM service not available"
        )
    
    success = fcm_service.register_token(
        token=request.token,
        device_type=request.device_type,
        device_info=request.device_info
    )
    
    if success:
        return TokenResponse(
            success=True,
            message="Token registered successfully",
            token=request.token[:20] + "..."
        )
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to register token"
        )


@app.delete(
    "/unregister-token/{token}",
    response_model=TokenResponse,
    tags=["FCM Tokens"],
    dependencies=[Depends(verify_api_key)]
)
async def unregister_token(token: str):
    """
    Unregister an FCM device token.
    
    Use this when the user logs out or disables notifications.
    """
    if not fcm_service:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="FCM service not available"
        )
    
    success = fcm_service.unregister_token(token)
    
    return TokenResponse(
        success=success,
        message="Token unregistered" if success else "Token not found"
    )


@app.get(
    "/containers",
    response_model=ContainerListResponse,
    tags=["Containers"],
    dependencies=[Depends(verify_api_key)]
)
async def list_containers():
    """
    Get all Docker containers with their current status.
    
    Returns container metadata including:
    - Container ID and name
    - Image name
    - Current status (running, stopped, etc.)
    - Port mappings
    - Creation and start times
    """
    if not docker_listener:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Docker not connected"
        )
    
    containers = docker_listener.get_all_containers()
    
    return ContainerListResponse(
        containers=containers,
        total=len(containers),
        timestamp=datetime.utcnow()
    )


@app.get(
    "/containers/{container_id}/stats",
    tags=["Containers"],
    dependencies=[Depends(verify_api_key)]
)
async def get_container_stats(container_id: str):
    """
    Get current resource stats for a specific container.
    
    - **container_id**: Short or full container ID
    """
    if not resource_monitor:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Resource monitor not available"
        )
    
    stats = resource_monitor.get_container_stats(container_id)
    
    if not stats:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Stats not available for container {container_id}"
        )
    
    return stats.model_dump()


@app.get(
    "/alerts",
    response_model=AlertListResponse,
    tags=["Alerts"],
    dependencies=[Depends(verify_api_key)]
)
async def get_alerts(limit: int = 50, container_id: Optional[str] = None):
    """
    Get recent alerts.
    
    - **limit**: Maximum number of alerts to return (default: 50)
    - **container_id**: Optional filter by container ID
    """
    if not alert_manager:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Alert manager not available"
        )
    
    if container_id:
        alerts = alert_manager.get_alerts_by_container(container_id, limit)
    else:
        alerts = alert_manager.get_recent_alerts(limit)
    
    return AlertListResponse(
        alerts=alerts,
        total=len(alerts),
        timestamp=datetime.utcnow()
    )


@app.post(
    "/alerts/{alert_id}/acknowledge",
    tags=["Alerts"],
    dependencies=[Depends(verify_api_key)]
)
async def acknowledge_alert(alert_id: str):
    """
    Mark an alert as acknowledged.
    
    - **alert_id**: UUID of the alert to acknowledge
    """
    if not alert_manager:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Alert manager not available"
        )
    
    success = alert_manager.acknowledge_alert(alert_id)
    
    if success:
        return {"success": True, "message": "Alert acknowledged"}
    else:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Alert not found"
        )


@app.post(
    "/test-notification",
    tags=["Testing"],
    dependencies=[Depends(verify_api_key)]
)
async def send_test_notification():
    """
    Send a test notification to all registered devices.
    
    Use this to verify that FCM is configured correctly and
    notifications are being delivered.
    """
    if not fcm_service:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="FCM service not available"
        )
    
    if not fcm_service.is_initialized():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Firebase not initialized. Check credentials configuration."
        )
    
    result = await fcm_service.send_test_notification()
    
    return {
        "success": result.get("success", 0) > 0,
        "message": f"Sent to {result.get('success', 0)} devices, {result.get('failure', 0)} failed",
        "result": result
    }


@app.get(
    "/stats",
    tags=["Statistics"],
    dependencies=[Depends(verify_api_key)]
)
async def get_system_stats():
    """
    Get system statistics.
    
    Returns statistics about:
    - Alert processing
    - Registered tokens
    - Resource monitoring
    """
    stats = {
        "uptime_seconds": round(time.time() - START_TIME, 2),
        "docker_connected": docker_client is not None,
        "firebase_initialized": fcm_service.is_initialized() if fcm_service else False,
        "registered_tokens": fcm_service.get_token_count() if fcm_service else 0,
        "alert_stats": alert_manager.get_stats() if alert_manager else {},
        "monitored_containers": len(resource_monitor.get_current_stats()) if resource_monitor else 0,
        "thresholds": {
            "cpu_percent": settings.CPU_THRESHOLD,
            "memory_percent": settings.MEMORY_THRESHOLD
        },
        "poll_interval_seconds": settings.POLL_INTERVAL,
        "alert_cooldown_seconds": settings.ALERT_COOLDOWN
    }
    
    return stats


# ==================== Main Entry Point ====================

if __name__ == "__main__":
    import uvicorn
    
    uvicorn.run(
        "main:app",
        host=settings.API_HOST,
        port=settings.API_PORT,
        reload=settings.DEBUG,
        log_level=settings.LOG_LEVEL.lower()
    )
