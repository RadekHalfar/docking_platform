"""The Tool refusal: an error whose message a Tool-call reply carries to the caller as written.

Kept apart from ``common.mcp_base`` (the HTTP server) so a service's Tool logic can raise it
without importing the transport; ``common.mcp_base`` re-exports it."""


class MCPToolError(RuntimeError):
    """A deliberate refusal by a Tool: its message goes to the caller as written.

    Any other exception a handler raises (apart from ``ValueError``, also a refusal) is answered
    with a generic message and a ref; its text and traceback stay in the service log."""
