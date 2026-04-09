"""
Azure Service Bus publish/subscribe helpers.

Azure SDK best practice: reuse the ServiceBusClient — it manages an AMQP
connection pool internally. Creating one per message send pays a full TCP +
AMQP handshake on every call. We cache the client and only create a new
short-lived Sender (cheap) for each send operation.
"""
from __future__ import annotations

import json
from functools import lru_cache

from azure.identity import DefaultAzureCredential
from azure.servicebus import ServiceBusClient, ServiceBusMessage

from shared.config import config
from shared.models import PipelineMessage


@lru_cache(maxsize=None)
def _get_client() -> ServiceBusClient:
    """Return a cached ServiceBusClient. Created once per process lifetime."""
    if config.SERVICEBUS_CONNECTION_STRING:
        return ServiceBusClient.from_connection_string(config.SERVICEBUS_CONNECTION_STRING)
    # Managed Identity path — no connection string in code for production
    return ServiceBusClient(
        fully_qualified_namespace=f"{config.SERVICEBUS_NAMESPACE}.servicebus.windows.net",
        credential=DefaultAzureCredential(),
    )


def publish_message(message: PipelineMessage) -> None:
    """
    Serialize a PipelineMessage and send it to the shared topic.

    The AgentTarget application property is set so each subscription's
    SQL filter (e.g. "AgentTarget = 'extract'") routes the message to
    only the correct agent.
    """
    payload = message.model_dump_json()
    sb_message = ServiceBusMessage(
        body=payload,
        application_properties={"AgentTarget": message.agent_target},
        correlation_id=message.correlation_id,
        message_id=message.run_id,
    )
    # Reuse the cached client; only the Sender (lightweight) is created per send
    with _get_client().get_topic_sender(topic_name=config.SERVICEBUS_TOPIC) as sender:
        sender.send_messages(sb_message)


def parse_message(raw_body: str | bytes, model_class) -> PipelineMessage:
    """Deserialize a raw Service Bus message body into the given Pydantic model."""
    if isinstance(raw_body, (bytes, bytearray)):
        raw_body = raw_body.decode("utf-8")
    return model_class(**json.loads(raw_body))
