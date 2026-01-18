"""
Alert Manager Service

Central alert processing unit that coordinates between Docker events,
resource monitoring, and FCM notifications.

Responsibilities:
- Receive events from Docker listener and Resource monitor
- Apply alert rules (severity classification)
- Implement cooldown/debounce logic to prevent spam
- Format notification payloads
- Dispatch to FCM service
"""

import asyncio
import logging
import uuid
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
from collections import deque

from models import (
    ContainerEvent, ResourceAlert, Alert, NotificationPayload,
    EventType, Severity, ResourceType
)
from fcm_service import FCMService
from config import settings

logger = logging.getLogger(__name__)


class AlertManager:
    """
    Central alert processing and dispatch unit.
    
    Features:
    - Event severity classification
    - Alert cooldown to prevent notification spam
    - Alert history tracking
    - Integration with FCM for push notifications
    """
    
    # Severity mapping for container events
    EVENT_SEVERITY = {
        EventType.START: Severity.INFO,
        EventType.STOP: Severity.WARNING,
        EventType.DIE: Severity.CRITICAL,
        EventType.RESTART: Severity.CRITICAL,
        EventType.KILL: Severity.WARNING,
        EventType.PAUSE: Severity.INFO,
        EventType.UNPAUSE: Severity.INFO,
    }
    
    # Events that should trigger alerts
    ALERTABLE_EVENTS = {
        EventType.STOP,
        EventType.DIE,
        EventType.RESTART,
        EventType.KILL,
        EventType.START,  # Include start events
    }
    
    def __init__(
        self,
        fcm_service: FCMService,
        cooldown_seconds: Optional[int] = None,
        max_history: int = 1000
    ):
        """
        Initialize the Alert Manager.
        
        Args:
            fcm_service: FCM service instance for notifications
            cooldown_seconds: Cooldown period between alerts for same container
            max_history: Maximum number of alerts to keep in history
        """
        self.fcm_service = fcm_service
        self.cooldown_seconds = cooldown_seconds or settings.ALERT_COOLDOWN
        self.max_history = max_history
        
        # Cooldown tracking: {container_id:alert_type -> last_alert_time}
        self._cooldowns: Dict[str, datetime] = {}
        
        # Alert history (circular buffer)
        self._alert_history: deque[Alert] = deque(maxlen=max_history)
        
        # Stats
        self._stats = {
            "total_events_received": 0,
            "total_alerts_sent": 0,
            "alerts_blocked_by_cooldown": 0
        }
    
    async def process_container_event(self, event: ContainerEvent) -> Optional[Alert]:
        """
        Process a container lifecycle event.
        
        Args:
            event: Container event to process
            
        Returns:
            Alert object if alert was sent, None otherwise
        """
        self._stats["total_events_received"] += 1
        
        logger.info(
            f"Processing container event: {event.container_name} - {event.event_type.value}"
        )
        
        # Check if this event type should trigger an alert
        if event.event_type not in self.ALERTABLE_EVENTS:
            logger.debug(f"Event type {event.event_type} is not alertable")
            return None
        
        # Get severity for this event
        severity = self._classify_severity(event.event_type)
        
        # Check cooldown (skip for critical events)
        cooldown_key = f"{event.container_id}:{event.event_type.value}"
        if severity != Severity.CRITICAL and not self._check_cooldown(cooldown_key):
            self._stats["alerts_blocked_by_cooldown"] += 1
            logger.debug(f"Alert blocked by cooldown: {cooldown_key}")
            return None
        
        # Create alert
        alert = self._create_container_alert(event, severity)
        
        # Send notification
        notification_payload = self.fcm_service.create_container_event_payload(
            event_type=event.event_type.value,
            container_name=event.container_name,
            container_id=event.container_id,
            severity=severity,
            additional_data={
                "image": event.image_name,
                "alert_id": alert.id
            }
        )
        
        result = await self.fcm_service.send_notification(notification_payload)
        
        # Update tracking
        if result.get("success", 0) > 0:
            self._stats["total_alerts_sent"] += 1
            self._update_cooldown(cooldown_key)
        
        # Store in history
        self._alert_history.append(alert)
        
        return alert
    
    async def process_resource_alert(self, resource_alert: ResourceAlert) -> Optional[Alert]:
        """
        Process a resource threshold breach.
        
        Args:
            resource_alert: Resource alert to process
            
        Returns:
            Alert object if alert was sent, None otherwise
        """
        self._stats["total_events_received"] += 1
        
        logger.info(
            f"Processing resource alert: {resource_alert.container_name} - "
            f"{resource_alert.resource_type.value}={resource_alert.current_value:.1f}%"
        )
        
        # Check cooldown
        cooldown_key = f"{resource_alert.container_id}:resource_{resource_alert.resource_type.value}"
        if not self._check_cooldown(cooldown_key):
            self._stats["alerts_blocked_by_cooldown"] += 1
            logger.debug(f"Resource alert blocked by cooldown: {cooldown_key}")
            return None
        
        # Create alert
        alert = self._create_resource_alert(resource_alert)
        
        # Send notification
        notification_payload = self.fcm_service.create_resource_alert_payload(
            resource_type=resource_alert.resource_type.value,
            container_name=resource_alert.container_name,
            container_id=resource_alert.container_id,
            current_value=resource_alert.current_value,
            threshold=resource_alert.threshold
        )
        
        result = await self.fcm_service.send_notification(notification_payload)
        
        # Update tracking
        if result.get("success", 0) > 0:
            self._stats["total_alerts_sent"] += 1
            self._update_cooldown(cooldown_key)
        
        # Store in history
        self._alert_history.append(alert)
        
        return alert
    
    def _classify_severity(self, event_type: EventType) -> Severity:
        """
        Classify event severity.
        
        Args:
            event_type: Type of container event
            
        Returns:
            Severity level
        """
        return self.EVENT_SEVERITY.get(event_type, Severity.INFO)
    
    def _check_cooldown(self, key: str) -> bool:
        """
        Check if enough time has passed since the last alert.
        
        Args:
            key: Cooldown key (container_id:alert_type)
            
        Returns:
            True if alert is allowed, False if in cooldown
        """
        if self.cooldown_seconds == 0:
            return True
        
        last_alert = self._cooldowns.get(key)
        if last_alert is None:
            return True
        
        elapsed = (datetime.utcnow() - last_alert).total_seconds()
        return elapsed >= self.cooldown_seconds
    
    def _update_cooldown(self, key: str) -> None:
        """
        Update the cooldown timestamp for a key.
        
        Args:
            key: Cooldown key to update
        """
        self._cooldowns[key] = datetime.utcnow()
        
        # Clean up old cooldown entries
        if len(self._cooldowns) > 1000:
            cutoff = datetime.utcnow() - timedelta(seconds=self.cooldown_seconds * 2)
            self._cooldowns = {
                k: v for k, v in self._cooldowns.items()
                if v > cutoff
            }
    
    def _create_container_alert(
        self,
        event: ContainerEvent,
        severity: Severity
    ) -> Alert:
        """
        Create an Alert object from a container event.
        
        Args:
            event: Container event
            severity: Alert severity
            
        Returns:
            Alert object
        """
        titles = {
            EventType.START: "Container Started",
            EventType.STOP: "Container Stopped",
            EventType.DIE: "Container Died",
            EventType.RESTART: "Container Restarted",
            EventType.KILL: "Container Killed",
            EventType.PAUSE: "Container Paused",
            EventType.UNPAUSE: "Container Unpaused",
        }
        
        return Alert(
            id=str(uuid.uuid4()),
            title=titles.get(event.event_type, f"Container {event.event_type.value}"),
            body=event.status,
            alert_type=f"container_{event.event_type.value}",
            container_id=event.container_id,
            container_name=event.container_name,
            severity=severity,
            timestamp=event.timestamp,
            data={
                "image": event.image_name,
                "event_type": event.event_type.value,
                "attributes": event.attributes
            }
        )
    
    def _create_resource_alert(self, resource_alert: ResourceAlert) -> Alert:
        """
        Create an Alert object from a resource alert.
        
        Args:
            resource_alert: Resource alert
            
        Returns:
            Alert object
        """
        resource_name = "CPU" if resource_alert.resource_type == ResourceType.CPU else "Memory"
        
        return Alert(
            id=str(uuid.uuid4()),
            title=f"High {resource_name} Usage",
            body=(
                f"Container '{resource_alert.container_name}' {resource_name} at "
                f"{resource_alert.current_value:.1f}% (threshold: {resource_alert.threshold}%)"
            ),
            alert_type=f"resource_{resource_alert.resource_type.value}",
            container_id=resource_alert.container_id,
            container_name=resource_alert.container_name,
            severity=Severity.WARNING,
            timestamp=resource_alert.timestamp,
            data={
                "resource_type": resource_alert.resource_type.value,
                "current_value": resource_alert.current_value,
                "threshold": resource_alert.threshold
            }
        )
    
    def get_recent_alerts(self, limit: int = 50) -> List[Alert]:
        """
        Get recent alerts.
        
        Args:
            limit: Maximum number of alerts to return
            
        Returns:
            List of recent alerts (newest first)
        """
        alerts = list(self._alert_history)
        alerts.reverse()  # Newest first
        return alerts[:limit]
    
    def get_alerts_by_container(
        self,
        container_id: str,
        limit: int = 50
    ) -> List[Alert]:
        """
        Get alerts for a specific container.
        
        Args:
            container_id: Container ID to filter by
            limit: Maximum number of alerts to return
            
        Returns:
            List of alerts for the container (newest first)
        """
        alerts = [
            a for a in self._alert_history
            if a.container_id == container_id
        ]
        alerts.reverse()
        return alerts[:limit]
    
    def acknowledge_alert(self, alert_id: str) -> bool:
        """
        Mark an alert as acknowledged.
        
        Args:
            alert_id: ID of the alert to acknowledge
            
        Returns:
            True if alert was found and acknowledged
        """
        for alert in self._alert_history:
            if alert.id == alert_id:
                alert.acknowledged = True
                return True
        return False
    
    def get_stats(self) -> Dict[str, Any]:
        """Get alert manager statistics."""
        return {
            **self._stats,
            "active_cooldowns": len(self._cooldowns),
            "alerts_in_history": len(self._alert_history)
        }
    
    def clear_history(self) -> int:
        """
        Clear alert history.
        
        Returns:
            Number of alerts cleared
        """
        count = len(self._alert_history)
        self._alert_history.clear()
        return count
