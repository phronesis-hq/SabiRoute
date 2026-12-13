"""TBR-15 — A2A (inbound) and ACP (outbound) agent protocols.

Both are off by default. A2A registers no route when disabled; ACP builds no
client. Neither can be reached by a request that was not already authorized
by the gateway's own key store.
"""

from .a2a import (
    A2APeer,
    A2ASettings,
    A2ATask,
    A2ATaskRequest,
    TaskStore,
    agent_card,
    build_router,
    validate_a2a_peers,
)
from .acp import (
    AcpClient,
    AcpPeer,
    AcpSettings,
    InsecurePeerError,
    UnknownPeerError,
    validate_peers,
)

__all__ = [
    "A2APeer",
    "A2ASettings",
    "A2ATask",
    "A2ATaskRequest",
    "AcpClient",
    "AcpPeer",
    "AcpSettings",
    "InsecurePeerError",
    "TaskStore",
    "UnknownPeerError",
    "agent_card",
    "build_router",
    "validate_a2a_peers",
    "validate_peers",
]
