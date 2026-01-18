"""
Resource Monitoring Service

Monitors CPU and Memory usage of running Docker containers.
Triggers alerts when configurable thresholds are breached.
"""

import asyncio
import logging
from datetime import datetime
from typing import Callable, Optional, Dict, Any
from concurrent.futures import ThreadPoolExecutor

import docker
from docker.errors import DockerException, NotFound, APIError

from models import ResourceAlert, ResourceType, ContainerStats
from config import settings

logger = logging.getLogger(__name__)


class ResourceMonitor:
    """
    Monitors CPU and Memory usage of all running containers.
    
    CPU Calculation:
    - Uses Docker stats API
    - CPU % = (cpu_delta / system_delta) * num_cpus * 100
    
    Memory Calculation:
    - Memory % = (usage / limit) * 100
    
    Thresholds:
    - CPU > 85% → trigger alert (configurable)
    - Memory > 80% → trigger alert (configurable)
    """
    
    def __init__(
        self,
        alert_callback: Callable[[ResourceAlert], None],
        docker_client: Optional[docker.DockerClient] = None,
        cpu_threshold: Optional[float] = None,
        memory_threshold: Optional[float] = None,
        poll_interval: Optional[int] = None
    ):
        """
        Initialize the resource monitor.
        
        Args:
            alert_callback: Async function to call when threshold is breached
            docker_client: Optional Docker client instance
            cpu_threshold: CPU threshold percentage (default from config)
            memory_threshold: Memory threshold percentage (default from config)
            poll_interval: Polling interval in seconds (default from config)
        """
        self.alert_callback = alert_callback
        self._client = docker_client
        self.cpu_threshold = cpu_threshold or settings.CPU_THRESHOLD
        self.memory_threshold = memory_threshold or settings.MEMORY_THRESHOLD
        self.poll_interval = poll_interval or settings.POLL_INTERVAL
        
        self._running = False
        self._monitor_task: Optional[asyncio.Task] = None
        self._executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="resource-monitor")
        
        # Store previous stats for delta calculations
        self._previous_cpu_stats: Dict[str, Dict[str, Any]] = {}
        
        # Store current stats for API access
        self._current_stats: Dict[str, ContainerStats] = {}
        
    @property
    def client(self) -> docker.DockerClient:
        """Get or create Docker client."""
        if self._client is None:
            try:
                self._client = docker.DockerClient(base_url=settings.get_docker_host())
                self._client.ping()
            except DockerException as e:
                logger.error(f"Failed to connect to Docker: {e}")
                raise
        return self._client
    
    def set_client(self, client: docker.DockerClient) -> None:
        """Set the Docker client."""
        self._client = client
    
    async def start_monitoring(self) -> None:
        """Start monitoring container resources."""
        if self._running:
            logger.warning("Resource monitor is already running")
            return
        
        self._running = True
        self._monitor_task = asyncio.create_task(self._monitoring_loop())
        logger.info(
            f"Resource monitor started (CPU threshold: {self.cpu_threshold}%, "
            f"Memory threshold: {self.memory_threshold}%, "
            f"Poll interval: {self.poll_interval}s)"
        )
    
    async def stop_monitoring(self) -> None:
        """Stop monitoring container resources."""
        self._running = False
        if self._monitor_task:
            self._monitor_task.cancel()
            try:
                await self._monitor_task
            except asyncio.CancelledError:
                pass
        self._executor.shutdown(wait=False)
        logger.info("Resource monitor stopped")
    
    async def _monitoring_loop(self) -> None:
        """Main monitoring loop."""
        while self._running:
            try:
                await self._poll_all_containers()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in monitoring loop: {e}")
            
            # Wait for next poll
            if self._running:
                await asyncio.sleep(self.poll_interval)
    
    async def _poll_all_containers(self) -> None:
        """Poll stats for all running containers."""
        loop = asyncio.get_event_loop()
        
        try:
            # Get running containers in thread pool
            containers = await loop.run_in_executor(
                self._executor,
                self._get_running_containers
            )
            
            # Poll each container
            for container in containers:
                if not self._running:
                    break
                    
                try:
                    stats = await loop.run_in_executor(
                        self._executor,
                        lambda c=container: self._get_container_stats(c)
                    )
                    
                    if stats:
                        # Store current stats
                        self._current_stats[stats.container_id] = stats
                        
                        # Check thresholds
                        await self._check_thresholds(stats)
                        
                except Exception as e:
                    logger.error(f"Error polling container {container.name}: {e}")
                    
        except Exception as e:
            logger.error(f"Error getting running containers: {e}")
    
    def _get_running_containers(self) -> list:
        """Get list of running containers."""
        try:
            return self.client.containers.list(filters={"status": "running"})
        except Exception as e:
            logger.error(f"Error listing containers: {e}")
            return []
    
    def _get_container_stats(self, container) -> Optional[ContainerStats]:
        """
        Get stats for a single container.
        
        Args:
            container: Docker container object
            
        Returns:
            ContainerStats object or None
        """
        try:
            # Get stats (stream=False for single snapshot)
            stats = container.stats(stream=False)
            
            # Calculate CPU percentage
            cpu_pct = self._calculate_cpu_percentage(container.id, stats)
            
            # Calculate memory percentage
            mem_pct, mem_usage, mem_limit = self._calculate_memory_percentage(stats)
            
            # Get network stats
            network_rx, network_tx = self._get_network_stats(stats)
            
            return ContainerStats(
                container_id=container.short_id,
                container_name=container.name,
                cpu_percentage=round(cpu_pct, 2),
                memory_percentage=round(mem_pct, 2),
                memory_usage_mb=round(mem_usage / (1024 * 1024), 2),
                memory_limit_mb=round(mem_limit / (1024 * 1024), 2),
                network_rx_bytes=network_rx,
                network_tx_bytes=network_tx,
                timestamp=datetime.utcnow()
            )
            
        except (NotFound, APIError) as e:
            logger.debug(f"Container {container.name} stats unavailable: {e}")
            return None
        except Exception as e:
            logger.error(f"Error getting stats for {container.name}: {e}")
            return None
    
    def _calculate_cpu_percentage(
        self,
        container_id: str,
        stats: Dict[str, Any]
    ) -> float:
        """
        Calculate CPU percentage from Docker stats.
        
        Formula:
        cpu_delta = cpu_usage - previous_cpu_usage
        system_delta = system_cpu_usage - previous_system_cpu_usage
        cpu_percent = (cpu_delta / system_delta) * num_cpus * 100
        
        Args:
            container_id: Container ID for tracking previous stats
            stats: Docker stats dictionary
            
        Returns:
            CPU percentage (0-100+)
        """
        try:
            cpu_stats = stats.get("cpu_stats", {})
            precpu_stats = stats.get("precpu_stats", {})
            
            # Get current values
            cpu_usage = cpu_stats.get("cpu_usage", {}).get("total_usage", 0)
            system_cpu_usage = cpu_stats.get("system_cpu_usage", 0)
            
            # Get previous values
            prev_cpu_usage = precpu_stats.get("cpu_usage", {}).get("total_usage", 0)
            prev_system_cpu_usage = precpu_stats.get("system_cpu_usage", 0)
            
            # Calculate deltas
            cpu_delta = cpu_usage - prev_cpu_usage
            system_delta = system_cpu_usage - prev_system_cpu_usage
            
            if system_delta > 0 and cpu_delta >= 0:
                # Get number of CPUs
                online_cpus = cpu_stats.get("online_cpus")
                if online_cpus is None:
                    # Fallback: count CPUs from percpu_usage
                    percpu = cpu_stats.get("cpu_usage", {}).get("percpu_usage", [])
                    online_cpus = len(percpu) if percpu else 1
                
                cpu_percent = (cpu_delta / system_delta) * online_cpus * 100.0
                return min(cpu_percent, 100.0 * online_cpus)  # Cap at max
            
            return 0.0
            
        except Exception as e:
            logger.error(f"Error calculating CPU percentage: {e}")
            return 0.0
    
    def _calculate_memory_percentage(
        self,
        stats: Dict[str, Any]
    ) -> tuple[float, int, int]:
        """
        Calculate memory usage percentage.
        
        Formula:
        memory_percent = (usage / limit) * 100
        
        Args:
            stats: Docker stats dictionary
            
        Returns:
            Tuple of (percentage, usage_bytes, limit_bytes)
        """
        try:
            memory_stats = stats.get("memory_stats", {})
            
            # Get usage (subtract cache for more accurate reading)
            usage = memory_stats.get("usage", 0)
            
            # Try to get cache to subtract (for more accurate reading)
            cache = memory_stats.get("stats", {}).get("cache", 0)
            usage = usage - cache if cache > 0 else usage
            
            # Get limit
            limit = memory_stats.get("limit", 0)
            
            if limit > 0:
                percentage = (usage / limit) * 100.0
                return percentage, usage, limit
            
            return 0.0, 0, 0
            
        except Exception as e:
            logger.error(f"Error calculating memory percentage: {e}")
            return 0.0, 0, 0
    
    def _get_network_stats(self, stats: Dict[str, Any]) -> tuple[int, int]:
        """
        Get network I/O stats.
        
        Args:
            stats: Docker stats dictionary
            
        Returns:
            Tuple of (rx_bytes, tx_bytes)
        """
        try:
            networks = stats.get("networks", {})
            rx_bytes = 0
            tx_bytes = 0
            
            for interface, data in networks.items():
                rx_bytes += data.get("rx_bytes", 0)
                tx_bytes += data.get("tx_bytes", 0)
            
            return rx_bytes, tx_bytes
            
        except Exception as e:
            logger.error(f"Error getting network stats: {e}")
            return 0, 0
    
    async def _check_thresholds(self, stats: ContainerStats) -> None:
        """
        Check if resource thresholds are breached.
        
        Args:
            stats: Container stats to check
        """
        try:
            # Check CPU threshold
            if stats.cpu_percentage > self.cpu_threshold:
                alert = ResourceAlert(
                    container_id=stats.container_id,
                    container_name=stats.container_name,
                    resource_type=ResourceType.CPU,
                    current_value=stats.cpu_percentage,
                    threshold=self.cpu_threshold,
                    timestamp=datetime.utcnow()
                )
                await self._trigger_alert(alert)
            
            # Check memory threshold
            if stats.memory_percentage > self.memory_threshold:
                alert = ResourceAlert(
                    container_id=stats.container_id,
                    container_name=stats.container_name,
                    resource_type=ResourceType.MEMORY,
                    current_value=stats.memory_percentage,
                    threshold=self.memory_threshold,
                    timestamp=datetime.utcnow()
                )
                await self._trigger_alert(alert)
                
        except Exception as e:
            logger.error(f"Error checking thresholds: {e}")
    
    async def _trigger_alert(self, alert: ResourceAlert) -> None:
        """Trigger alert callback safely."""
        try:
            logger.warning(
                f"Resource threshold breached: {alert.container_name} "
                f"{alert.resource_type.value}={alert.current_value:.1f}% "
                f"(threshold={alert.threshold}%)"
            )
            
            if asyncio.iscoroutinefunction(self.alert_callback):
                await self.alert_callback(alert)
            else:
                self.alert_callback(alert)
                
        except Exception as e:
            logger.error(f"Error triggering alert: {e}")
    
    def get_current_stats(self) -> Dict[str, ContainerStats]:
        """Get current stats for all monitored containers."""
        return self._current_stats.copy()
    
    def get_container_stats(self, container_id: str) -> Optional[ContainerStats]:
        """Get current stats for a specific container."""
        return self._current_stats.get(container_id)
