"""Application Insights telemetry helpers via OpenTelemetry."""
from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)

_configured = False


def configure() -> None:
    global _configured
    if _configured:
        return
    conn_str = os.environ.get("APPLICATIONINSIGHTS_CONNECTION_STRING", "")
    if conn_str:
        try:
            from azure.monitor.opentelemetry import configure_azure_monitor
            configure_azure_monitor(connection_string=conn_str)
        except ImportError:
            logger.warning("azure-monitor-opentelemetry not installed; skipping App Insights setup.")
    _configured = True


def track_event(name: str, properties: dict | None = None) -> None:
    """Emit a named custom event with optional string properties."""
    logger.info("EVENT %s | %s", name, properties or {})
    # When azure-monitor-opentelemetry is configured, standard logging is
    # automatically forwarded to App Insights as traces.


def track_metric(name: str, value: float, properties: dict | None = None) -> None:
    """Emit a numeric custom metric."""
    logger.info("METRIC %s = %s | %s", name, value, properties or {})
