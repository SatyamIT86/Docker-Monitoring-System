"""
Firebase Cloud Messaging (FCM) Service

Handles push notification delivery to registered devices using Firebase Admin SDK.
Supports both notification and data payloads for Android and Web clients.
"""

import logging
from datetime import datetime
from typing import Dict, List, Optional, Set, Any
from pathlib import Path

from models import FCMToken, NotificationPayload, DeviceType, Severity
from config import settings

logger = logging.getLogger(__name__)

# Firebase Admin SDK imports (lazy-loaded)
_firebase_admin = None
_messaging = None


def _get_firebase():
    """Lazy load Firebase Admin SDK."""
    global _firebase_admin, _messaging
    if _firebase_admin is None:
        import firebase_admin
        from firebase_admin import messaging
        _firebase_admin = firebase_admin
        _messaging = messaging
    return _firebase_admin, _messaging


class FCMService:
    """
    Firebase Cloud Messaging service for push notifications.
    
    Uses Firebase Admin SDK for server-side messaging.
    Supports:
    - Notification payloads (visible alerts)
    - Data payloads (background processing)
    - Multiple device tokens
    - Token validation and cleanup
    """
    
    def __init__(self, credentials_path: Optional[str] = None):
        """
        Initialize FCM service.
        
        Args:
            credentials_path: Path to Firebase service account JSON file
        """
        self.credentials_path = credentials_path or settings.FIREBASE_CREDENTIALS_PATH
        self._initialized = False
        self._tokens: Dict[str, FCMToken] = {}  # token -> FCMToken
        self._invalid_tokens: Set[str] = set()  # Tokens that failed
        
    def initialize(self) -> bool:
        """
        Initialize Firebase Admin SDK.
        
        Returns:
            True if initialization successful, False otherwise
        """
        if self._initialized:
            return True
        
        try:
            firebase_admin, messaging = _get_firebase()
            from firebase_admin import credentials
            
            # Check if already initialized
            try:
                firebase_admin.get_app()
                self._initialized = True
                logger.info("Firebase Admin SDK already initialized")
                return True
            except ValueError:
                pass
            
            # Check credentials file exists
            cred_path = Path(self.credentials_path)
            if not cred_path.exists():
                logger.warning(
                    f"Firebase credentials not found at {self.credentials_path}. "
                    "FCM notifications will not work."
                )
                return False
            
            # Initialize Firebase
            cred = credentials.Certificate(str(cred_path))
            firebase_admin.initialize_app(cred)
            
            self._initialized = True
            logger.info("Firebase Admin SDK initialized successfully")
            return True
            
        except Exception as e:
            logger.error(f"Failed to initialize Firebase: {e}")
            return False
    
    def is_initialized(self) -> bool:
        """Check if Firebase is initialized."""
        return self._initialized
    
    def register_token(
        self,
        token: str,
        device_type: DeviceType = DeviceType.ANDROID,
        device_info: Optional[Dict[str, Any]] = None
    ) -> bool:
        """
        Register a new FCM device token.
        
        Args:
            token: FCM device token
            device_type: Type of device (android, web, ios)
            device_info: Optional device information
            
        Returns:
            True if registration successful
        """
        if not token or len(token) < 10:
            logger.warning("Invalid token provided for registration")
            return False
        
        # Remove from invalid tokens if present
        self._invalid_tokens.discard(token)
        
        # Create or update token
        now = datetime.utcnow()
        
        if token in self._tokens:
            # Update existing
            self._tokens[token].last_seen = now
            self._tokens[token].device_type = device_type
            if device_info:
                self._tokens[token].device_info = device_info
            logger.debug(f"Updated existing token: {token[:20]}...")
        else:
            # Check max tokens limit
            if len(self._tokens) >= settings.MAX_TOKENS:
                # Remove oldest token
                oldest_token = min(
                    self._tokens.items(),
                    key=lambda x: x[1].last_seen
                )[0]
                del self._tokens[oldest_token]
                logger.info(f"Removed oldest token due to limit: {oldest_token[:20]}...")
            
            # Register new token
            self._tokens[token] = FCMToken(
                token=token,
                device_type=device_type,
                registered_at=now,
                last_seen=now,
                device_info=device_info or {}
            )
            logger.info(f"Registered new FCM token: {token[:20]}... ({device_type.value})")
        
        return True
    
    def unregister_token(self, token: str) -> bool:
        """
        Remove an FCM token.
        
        Args:
            token: FCM device token to remove
            
        Returns:
            True if token was removed
        """
        if token in self._tokens:
            del self._tokens[token]
            logger.info(f"Unregistered token: {token[:20]}...")
            return True
        return False
    
    def get_registered_tokens(self) -> List[FCMToken]:
        """Get all registered tokens."""
        return list(self._tokens.values())
    
    def get_token_count(self) -> int:
        """Get number of registered tokens."""
        return len(self._tokens)
    
    async def send_notification(
        self,
        payload: NotificationPayload
    ) -> Dict[str, Any]:
        """
        Send push notification to all registered devices.
        
        Args:
            payload: Notification payload to send
            
        Returns:
            Dictionary with success/failure counts
        """
        if not self._initialized:
            if not self.initialize():
                return {"success": 0, "failure": 0, "error": "Firebase not initialized"}
        
        if not self._tokens:
            logger.warning("No registered tokens to send notification to")
            return {"success": 0, "failure": 0, "error": "No registered tokens"}
        
        _, messaging = _get_firebase()
        
        success_count = 0
        failure_count = 0
        failed_tokens = []
        
        # Send to each token
        for token in list(self._tokens.keys()):
            try:
                result = await self._send_to_single_token(token, payload)
                if result:
                    success_count += 1
                    # Update last seen
                    if token in self._tokens:
                        self._tokens[token].last_seen = datetime.utcnow()
                else:
                    failure_count += 1
                    failed_tokens.append(token)
                    
            except Exception as e:
                logger.error(f"Error sending to token {token[:20]}...: {e}")
                failure_count += 1
                failed_tokens.append(token)
        
        # Clean up invalid tokens
        for token in failed_tokens:
            self._invalid_tokens.add(token)
            if len(self._invalid_tokens) > 100:
                # Auto-remove tokens that consistently fail
                for invalid in list(self._invalid_tokens)[:50]:
                    self.unregister_token(invalid)
                    self._invalid_tokens.discard(invalid)
        
        logger.info(
            f"Notification sent: {success_count} success, {failure_count} failure"
        )
        
        return {
            "success": success_count,
            "failure": failure_count,
            "total": success_count + failure_count
        }
    
    async def _send_to_single_token(
        self,
        token: str,
        payload: NotificationPayload
    ) -> bool:
        """
        Send notification to a single token.
        
        Args:
            token: FCM device token
            payload: Notification payload
            
        Returns:
            True if sent successfully
        """
        _, messaging = _get_firebase()
        
        try:
            # Build the message
            message = messaging.Message(
                notification=messaging.Notification(
                    title=payload.title,
                    body=payload.body
                ),
                data={
                    "type": payload.type,
                    "container": payload.container or "",
                    "container_id": payload.container_id or "",
                    "severity": payload.severity.value,
                    "timestamp": payload.timestamp,
                    "click_action": "FLUTTER_NOTIFICATION_CLICK",
                    **{k: str(v) for k, v in payload.data.items()}
                },
                token=token,
                # Android-specific configuration
                android=messaging.AndroidConfig(
                    priority="high",
                    notification=messaging.AndroidNotification(
                        icon="ic_notification",
                        color=self._get_severity_color(payload.severity),
                        channel_id="docker_alerts"
                    )
                ),
                # Web push configuration
                webpush=messaging.WebpushConfig(
                    notification=messaging.WebpushNotification(
                        icon="/icons/icon-192x192.png",
                        badge="/icons/badge-72x72.png"
                    ),
                    fcm_options=messaging.WebpushFCMOptions(
                        link="/"
                    )
                )
            )
            
            # Send the message
            response = messaging.send(message)
            logger.debug(f"Successfully sent message: {response}")
            return True
            
        except messaging.UnregisteredError:
            logger.warning(f"Token unregistered: {token[:20]}...")
            self.unregister_token(token)
            return False
        except messaging.SenderIdMismatchError:
            logger.error(f"Sender ID mismatch for token: {token[:20]}...")
            self.unregister_token(token)
            return False
        except Exception as e:
            logger.error(f"Failed to send message: {e}")
            return False
    
    def _get_severity_color(self, severity: Severity) -> str:
        """Get notification color based on severity."""
        colors = {
            Severity.INFO: "#2196F3",      # Blue
            Severity.WARNING: "#FF9800",   # Orange
            Severity.CRITICAL: "#F44336"   # Red
        }
        return colors.get(severity, "#2196F3")
    
    async def send_test_notification(self) -> Dict[str, Any]:
        """
        Send a test notification to all registered devices.
        
        Returns:
            Result dictionary
        """
        payload = NotificationPayload(
            title="🔔 Test Notification",
            body="Docker Alert System is working correctly!",
            type="test",
            container=None,
            severity=Severity.INFO,
            data={"test": "true"}
        )
        
        return await self.send_notification(payload)
    
    def create_container_event_payload(
        self,
        event_type: str,
        container_name: str,
        container_id: str,
        severity: Severity,
        additional_data: Optional[Dict[str, Any]] = None
    ) -> NotificationPayload:
        """
        Create notification payload for container events.
        
        Args:
            event_type: Type of container event
            container_name: Name of the container
            container_id: ID of the container
            severity: Event severity
            additional_data: Additional data to include
            
        Returns:
            NotificationPayload object
        """
        titles = {
            "start": "🟢 Container Started",
            "stop": "🔴 Container Stopped",
            "die": "💀 Container Died",
            "restart": "🔄 Container Restarted",
            "kill": "⚠️ Container Killed",
            "pause": "⏸️ Container Paused",
            "unpause": "▶️ Container Unpaused"
        }
        
        bodies = {
            "start": f"Container '{container_name}' has started",
            "stop": f"Container '{container_name}' has stopped",
            "die": f"Container '{container_name}' died unexpectedly!",
            "restart": f"Container '{container_name}' was restarted",
            "kill": f"Container '{container_name}' was killed",
            "pause": f"Container '{container_name}' is paused",
            "unpause": f"Container '{container_name}' resumed"
        }
        
        return NotificationPayload(
            title=titles.get(event_type, f"Container Event: {event_type}"),
            body=bodies.get(event_type, f"Container '{container_name}': {event_type}"),
            type=f"container_{event_type}",
            container=container_name,
            container_id=container_id,
            severity=severity,
            data=additional_data or {}
        )
    
    def create_resource_alert_payload(
        self,
        resource_type: str,
        container_name: str,
        container_id: str,
        current_value: float,
        threshold: float
    ) -> NotificationPayload:
        """
        Create notification payload for resource alerts.
        
        Args:
            resource_type: Type of resource (cpu, memory)
            container_name: Name of the container
            container_id: ID of the container
            current_value: Current resource value
            threshold: Threshold that was breached
            
        Returns:
            NotificationPayload object
        """
        if resource_type == "cpu":
            title = "🔥 High CPU Usage Alert"
            body = f"Container '{container_name}' CPU at {current_value:.1f}% (threshold: {threshold}%)"
        else:
            title = "💾 High Memory Usage Alert"
            body = f"Container '{container_name}' Memory at {current_value:.1f}% (threshold: {threshold}%)"
        
        return NotificationPayload(
            title=title,
            body=body,
            type=f"resource_{resource_type}",
            container=container_name,
            container_id=container_id,
            severity=Severity.WARNING,
            data={
                "resource_type": resource_type,
                "current_value": str(current_value),
                "threshold": str(threshold)
            }
        )
