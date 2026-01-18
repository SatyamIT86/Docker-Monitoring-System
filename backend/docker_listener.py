"""
Docker Event Listener Service

Listens to Docker Engine events in real-time and processes container lifecycle events.
Uses the Docker SDK's events() API for continuous event streaming.
"""

import asyncio
import logging
from datetime import datetime
from typing import Callable, Optional, Dict, Any
from concurrent.futures import ThreadPoolExecutor

import docker
from docker.errors import DockerException, NotFound

from models import ContainerEvent, EventType, ContainerInfo, ContainerStatus
from config import settings

logger = logging.getLogger(__name__)


class DockerEventListener:
    """
    Listens to Docker Engine events in real-time.
    
    Events captured:
    - container.start
    - container.stop
    - container.die
    - container.restart
    - container.kill
    - container.pause
    - container.unpause
    """
    
    # Events we care about
    MONITORED_EVENTS = {
        "start": EventType.START,
        "stop": EventType.STOP,
        "die": EventType.DIE,
        "restart": EventType.RESTART,
        "kill": EventType.KILL,
        "pause": EventType.PAUSE,
        "unpause": EventType.UNPAUSE,
    }
    
    def __init__(
        self,
        callback: Callable[[ContainerEvent], None],
        docker_client: Optional[docker.DockerClient] = None
    ):
        """
        Initialize the Docker event listener.
        
        Args:
            callback: Async function to call when an event is received
            docker_client: Optional Docker client instance
        """
        self.callback = callback
        self._client = docker_client
        self._running = False
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="docker-events")
        self._listen_task: Optional[asyncio.Task] = None
        
    @property
    def client(self) -> docker.DockerClient:
        """Get or create Docker client."""
        if self._client is None:
            try:
                self._client = docker.DockerClient(base_url=settings.get_docker_host())
                # Test connection
                self._client.ping()
                logger.info(f"Connected to Docker at {settings.get_docker_host()}")
            except DockerException as e:
                logger.error(f"Failed to connect to Docker: {e}")
                raise
        return self._client
    
    def is_connected(self) -> bool:
        """Check if Docker client is connected."""
        try:
            self.client.ping()
            return True
        except Exception:
            return False
    
    async def start_listening(self) -> None:
        """Start listening to Docker events in a background task."""
        if self._running:
            logger.warning("Event listener is already running")
            return
        
        self._running = True
        self._loop = asyncio.get_running_loop()  # Capture the running loop
        self._listen_task = asyncio.create_task(self._event_loop())
        logger.info("Docker event listener started")
    
    async def stop_listening(self) -> None:
        """Stop listening to Docker events."""
        self._running = False
        if self._listen_task:
            self._listen_task.cancel()
            try:
                await self._listen_task
            except asyncio.CancelledError:
                pass
        self._executor.shutdown(wait=False)
        logger.info("Docker event listener stopped")
    
    async def _event_loop(self) -> None:
        """Main event loop that listens for Docker events."""
        while self._running:
            try:
                # Run blocking Docker events() in thread pool
                await self._loop.run_in_executor(
                    self._executor,
                    self._blocking_event_listener
                )
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in event loop: {e}")
                if self._running:
                    await asyncio.sleep(5)  # Wait before reconnecting
    
    def _blocking_event_listener(self) -> None:
        """Blocking event listener that runs in a thread."""
        try:
            # Subscribe to container events only
            events = self.client.events(
                decode=True,
                filters={"type": "container"}
            )
            
            for event in events:
                if not self._running:
                    break
                
                action = event.get("Action", "")
                
                # Only process monitored events
                if action in self.MONITORED_EVENTS:
                    try:
                        container_event = self._parse_event(event)
                        if container_event:
                            # Schedule callback in the main event loop
                            self._loop.call_soon_threadsafe(
                                lambda e=container_event: asyncio.create_task(
                                    self._safe_callback(e)
                                )
                            )
                    except Exception as e:
                        logger.error(f"Error parsing event: {e}")
                        
        except Exception as e:
            if self._running:
                logger.error(f"Docker events stream error: {e}")
                raise
    
    async def _safe_callback(self, event: ContainerEvent) -> None:
        """Safely execute the callback."""
        try:
            if asyncio.iscoroutinefunction(self.callback):
                await self.callback(event)
            else:
                self.callback(event)
        except Exception as e:
            logger.error(f"Error in event callback: {e}")
    
    def _parse_event(self, event: Dict[str, Any]) -> Optional[ContainerEvent]:
        """
        Parse raw Docker event to structured ContainerEvent.
        
        Args:
            event: Raw Docker event dictionary
            
        Returns:
            Parsed ContainerEvent or None if parsing fails
        """
        try:
            action = event.get("Action", "")
            actor = event.get("Actor", {})
            attributes = actor.get("Attributes", {})
            container_id = actor.get("ID", "")
            
            # Get container name (remove leading /)
            container_name = attributes.get("name", "unknown")
            if container_name.startswith("/"):
                container_name = container_name[1:]
            
            # Get image name
            image_name = attributes.get("image", "unknown")
            
            # Parse timestamp
            timestamp_unix = event.get("time", 0)
            timestamp = datetime.fromtimestamp(timestamp_unix) if timestamp_unix else datetime.utcnow()
            
            # Map action to EventType
            event_type = self.MONITORED_EVENTS.get(action, EventType.START)
            
            # Create status message
            status = self._get_status_message(action, container_name)
            
            return ContainerEvent(
                container_id=container_id[:12] if container_id else "unknown",
                container_name=container_name,
                image_name=image_name,
                event_type=event_type,
                timestamp=timestamp,
                status=status,
                attributes=attributes
            )
            
        except Exception as e:
            logger.error(f"Failed to parse Docker event: {e}")
            return None
    
    def _get_status_message(self, action: str, container_name: str) -> str:
        """Generate a human-readable status message."""
        messages = {
            "start": f"Container {container_name} started",
            "stop": f"Container {container_name} stopped",
            "die": f"Container {container_name} died unexpectedly",
            "restart": f"Container {container_name} restarted",
            "kill": f"Container {container_name} was killed",
            "pause": f"Container {container_name} paused",
            "unpause": f"Container {container_name} unpaused",
        }
        return messages.get(action, f"Container {container_name}: {action}")
    
    def _get_container_metadata(self, container_id: str) -> Optional[Dict[str, Any]]:
        """
        Get full container metadata.
        
        Args:
            container_id: Docker container ID
            
        Returns:
            Container metadata dictionary or None
        """
        try:
            container = self.client.containers.get(container_id)
            return {
                "id": container.short_id,
                "name": container.name,
                "image": container.image.tags[0] if container.image.tags else "unknown",
                "status": container.status,
                "created": container.attrs.get("Created"),
                "ports": container.ports,
                "labels": container.labels
            }
        except NotFound:
            logger.warning(f"Container {container_id} not found")
            return None
        except Exception as e:
            logger.error(f"Error getting container metadata: {e}")
            return None
    
    def get_all_containers(self) -> list[ContainerInfo]:
        """
        Get all containers with their current status.
        
        Returns:
            List of ContainerInfo objects
        """
        containers = []
        try:
            for container in self.client.containers.list(all=True):
                try:
                    # Map Docker status to ContainerStatus
                    status_map = {
                        "running": ContainerStatus.RUNNING,
                        "exited": ContainerStatus.EXITED,
                        "paused": ContainerStatus.PAUSED,
                        "restarting": ContainerStatus.RESTARTING,
                        "dead": ContainerStatus.DEAD,
                        "created": ContainerStatus.CREATED,
                    }
                    
                    status = status_map.get(
                        container.status.lower(),
                        ContainerStatus.STOPPED
                    )
                    
                    # Parse timestamps
                    attrs = container.attrs
                    created_at = None
                    started_at = None
                    
                    if "Created" in attrs:
                        try:
                            created_at = datetime.fromisoformat(
                                attrs["Created"].replace("Z", "+00:00")
                            )
                        except:
                            pass
                    
                    state = attrs.get("State", {})
                    if "StartedAt" in state:
                        try:
                            started_str = state["StartedAt"]
                            if started_str and not started_str.startswith("0001"):
                                started_at = datetime.fromisoformat(
                                    started_str.replace("Z", "+00:00")
                                )
                        except:
                            pass
                    
                    containers.append(ContainerInfo(
                        container_id=container.short_id,
                        container_name=container.name,
                        image_name=container.image.tags[0] if container.image.tags else "unknown",
                        status=status,
                        created_at=created_at,
                        started_at=started_at,
                        ports=container.ports or {},
                        labels=container.labels or {}
                    ))
                except Exception as e:
                    logger.error(f"Error processing container {container.id}: {e}")
                    
        except Exception as e:
            logger.error(f"Error listing containers: {e}")
            
        return containers
