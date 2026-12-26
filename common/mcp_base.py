"""
Base MCP Server implementation.

Provides common functionality for all MCP services:
- JSON-RPC 2.0 message handling
- Tool registration and discovery
- HTTP endpoints (`/mcp`, `/health`)
- Error handling
"""
import hmac
import json
import logging
import secrets
from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple
from flask import Flask, request, jsonify
from common.config import ALLOWED_HOSTS_ENV, ServerSettings, host_allowed
from common.path_confinement import NOT_A_STRING, PathRefused, confine
from common.schemas import MCPToolDefinition, MCPToolParameter
from common.tool_errors import MCPToolError

logger = logging.getLogger(__name__)


class JSONRPCErrorCodes:
    """The JSON-RPC error codes the services answer with (docs/API.md); the only place they are
    written down."""

    PARSE_ERROR = -32700
    INVALID_REQUEST = -32600
    METHOD_NOT_FOUND = -32601
    INVALID_PARAMS = -32602
    INTERNAL_ERROR = -32603
    # Custom application errors start at -32000
    TOOL_EXECUTION_ERROR = -32000
    VALIDATION_ERROR = -32001
    RESOURCE_NOT_FOUND = -32002
    TIMEOUT_ERROR = -32003
    UNAUTHORIZED = -32004


Codes = JSONRPCErrorCodes


#: The exceptions whose message a Tool-call reply keeps.
REFUSALS = (MCPToolError, ValueError)

# Pool sizes come from ServerSettings (common/config.py), read when a server is
# built. waitress's own thread pool (see MCPServer.run()) must be sized *larger*
# than the tool-executor pool, not equal to it: every in-flight tool call
# occupies one waitress thread (blocked on future.result(...)) *and* one
# tool-executor thread at once, so if both pools were the same size, N
# concurrent long-running tool calls would exhaust both simultaneously,
# leaving zero waitress threads free to answer /health -- exactly the
# healthcheck-flapping failure mode the timeout/executor split was meant to
# prevent. The health reserve keeps lightweight endpoints (/health,
# tools/list) responsive regardless of how busy the tool executor is.


class MCPTool:
    """Represents a single MCP tool with its metadata and handler."""
    
    def __init__(
        self,
        name: str,
        description: str,
        parameters: List[MCPToolParameter],
        handler: Callable,
        returns: Optional[Dict[str, Any]] = None,
        on_timeout: Optional[Callable[[Dict[str, Any]], Optional[bool]]] = None,
        path_arguments: Tuple[str, ...] = (),
    ):
        self.name = name
        self.description = description
        self.parameters = parameters
        self.handler = handler
        self.returns = returns or {}
        # Called with the call's arguments when the handler outlives the tool
        # timeout, so a tool can stop the work it started (moldina-runner
        # writes its run's stop flag). Returning False means nothing was
        # stopped.
        self.on_timeout = on_timeout
        # The arguments that hold paths (a name, or ``list[].field``); the server keeps each call
        # inside one work folder under its path roots (common/path_confinement.py).
        self.path_arguments = tuple(path_arguments)
    
    def to_definition(self) -> MCPToolDefinition:
        """Convert to MCP tool definition for tools/list."""
        return MCPToolDefinition.model_validate({
            "name": self.name,
            "description": self.description,
            "parameters": [p.model_dump() for p in self.parameters],
            "returns": self.returns,
        })
    
    def validate_arguments(self, arguments: Dict[str, Any]) -> tuple[bool, Optional[str]]:
        """Validate tool arguments against parameter definitions."""
        for param in self.parameters:
            # A required argument sent as null counts as present, so the Tool answers it; refuse
            # it here if a Tool ever fails on one instead of naming it.
            if param.required and param.name not in arguments:
                return False, f"Missing required parameter: {param.name}"
        declared = {param.name for param in self.parameters}
        unknown = [name for name in arguments if name not in declared]
        if unknown:
            return False, f"Unknown parameter(s): {', '.join(unknown)}"
        for param in self.parameters:
            value = arguments.get(param.name)
            if value is not None and not _has_declared_type(value, param.type):
                return False, (f"Invalid params: {param.name} must be {_with_article(param.type)}, "
                               f"not {_with_article(_json_type(value))}")
        return True, None


def _json_type(value: Any) -> str:
    """The JSON type name of a decoded JSON value."""
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def _has_declared_type(value: Any, declared: str) -> bool:
    """Whether *value* has the JSON type a parameter declares. `any`, and a name that is not a
    JSON type, take every value; `integer` takes an integral number but not a boolean."""
    if declared == "integer":
        return _json_type(value) == "number" and float(value).is_integer()
    if declared in ("string", "number", "boolean", "array", "object"):
        return _json_type(value) == declared
    return True


def _with_article(name: str) -> str:
    return f"{'an' if name[:1] in 'aeiou' else 'a'} {name}"


class MCPServer(ABC):
    """
    Base class for MCP servers.
    
    Provides JSON-RPC 2.0 endpoints and tool registration.
    Each service should inherit from this and register its tools.
    """
    
    def __init__(self, name: str, port: int, host: str = "0.0.0.0", *, settings: ServerSettings,
                 shared_secret: str):
        # Both come from the service's main() (the composition root), which reads and checks
        # them before building anything; a server reads no environment variable itself.
        self.settings = settings
        self._expected_authorization = f"Bearer {shared_secret}".encode()
        self.name = name
        self.port = port
        self.host = host
        self.tools: Dict[str, MCPTool] = {}
        self.tool_timeout_seconds = self.settings.tool_runtime_seconds

        # Runs tool handlers off the request-handling thread so a call that
        # exceeds tool_timeout_seconds can be answered with a timeout error
        # instead of leaving the HTTP client hanging indefinitely. This does
        # NOT cancel the handler itself -- Python can't safely force-kill a
        # running thread -- so a runaway handler keeps consuming a worker
        # slot in the background until it finishes on its own. A tool can
        # end it sooner through its on_timeout hook (moldina_runner writes
        # its run's stop flag), and the subprocess-level timeouts inside
        # individual handlers (moldina_runner's 3600 s per ligand) bound it.
        self._tool_executor = ThreadPoolExecutor(
            max_workers=self.settings.tool_threads, thread_name_prefix=f"{name}-tool"
        )

        # Setup Flask app
        self.app = Flask(name)
        self._setup_routes()
        
        # Logging is configured by the service's main() (mcp_bootstrap.
        # configure_service_logging), not by building a server object.
        self.logger = logging.getLogger(name)
    
    def _setup_routes(self):
        """Setup Flask routes for MCP endpoints."""

        @self.app.before_request
        def refuse_foreign_host():
            """The Host rule (docs/API.md), before every route and before the secret check: a
            request whose raw Host header is missing or names no allowed host is refused, so a
            page on another site cannot reach the service through a rebound DNS name. The raw
            header, not ``request.host``: Werkzeug fills that from SERVER_NAME when it is missing."""
            if host_allowed(request.environ.get("HTTP_HOST"), self.settings.allowed_hosts):
                return None
            return jsonify(self._error_response(
                None, Codes.INVALID_REQUEST,
                f"Invalid Request: Host not allowed (add the name to {ALLOWED_HOSTS_ENV})",
            )), 400

        @self.app.route('/health', methods=['GET'])
        def health():
            """Health check endpoint."""
            return jsonify({"status": "ok", "service": self.name})
        
        @self.app.route('/mcp', methods=['POST'])
        def mcp_endpoint():
            """Main MCP JSON-RPC endpoint: the request rules in docs/API.md, in order."""
            try:
                body, status = self._answer(request)
            except Exception:
                ref = secrets.token_hex(4)
                self.logger.error("Error handling request (ref %s)", ref, exc_info=True)
                body, status = self._error_response(
                    None, Codes.INTERNAL_ERROR, f"Internal error (ref {ref})"
                ), 500
            return jsonify(body), status

    def _authorized(self, authorization: str) -> bool:
        """Whether *authorization* is exactly `Bearer <shared secret>` (compared in constant time)."""
        return hmac.compare_digest(authorization.encode(), self._expected_authorization)

    def _answer(self, incoming) -> Tuple[Dict[str, Any], int]:
        """The reply to one /mcp request and its HTTP status."""
        if not self._authorized(incoming.headers.get("Authorization", "")):
            return self._error_response(
                None, Codes.UNAUTHORIZED,
                "Unauthorized: send Authorization: Bearer <MCP_SHARED_SECRET>",
            ), 401
        try:
            data = json.loads(incoming.get_data(as_text=True))
        except (ValueError, RecursionError):
            # RecursionError, not ValueError, is what a body nested past the interpreter's limit
            # raises; either way the body did not parse, which is a parse error and not ours.
            return self._error_response(None, Codes.PARSE_ERROR, "Parse error: Invalid JSON"), 400
        if not isinstance(data, dict):
            return self._error_response(
                None, Codes.INVALID_REQUEST, "Invalid Request: the body must be a JSON object, not an array or a value"
            ), 400
        request_id = data.get('id')
        if data.get('jsonrpc') != '2.0':
            return self._error_response(
                request_id, Codes.INVALID_REQUEST, "Invalid Request: jsonrpc must be '2.0'"
            ), 400
        method = data.get('method')
        if not isinstance(method, str):
            return self._error_response(
                request_id, Codes.INVALID_REQUEST, "Invalid Request: method must be a string"
            ), 400
        if method not in ('tools/list', 'tool_call'):
            return self._error_response(
                request_id, Codes.METHOD_NOT_FOUND, f"Method not found: {method}"
            ), 404
        params = data.get('params', {})
        if not isinstance(params, dict):
            return self._error_response(
                request_id, Codes.INVALID_PARAMS, "Invalid params: params must be an object"
            ), 200
        if method == 'tools/list':
            return self._handle_tools_list(request_id), 200
        return self._handle_tool_call(request_id, params), 200

    def _handle_tools_list(self, request_id: Any) -> Dict[str, Any]:
        """Handle tools/list request."""
        tools = [tool.to_definition().model_dump() for tool in self.tools.values()]
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "tools": tools
            }
        }
    
    def _handle_tool_call(self, request_id: Any, params: Dict[str, Any]) -> Dict[str, Any]:
        """Handle tool_call request."""
        tool_name = params.get('name')
        arguments = params.get('arguments', {})

        if not tool_name:
            return self._error_response(request_id, Codes.INVALID_PARAMS, "Missing 'name' in params")
        if not isinstance(tool_name, str):
            # Without this, an unhashable name (a list, an object) raises on the lookup below and
            # the caller gets an internal error for a request the envelope can refuse as bad params.
            return self._error_response(
                request_id, Codes.INVALID_PARAMS, "Invalid params: name must be a string"
            )
        if not isinstance(arguments, dict):
            return self._error_response(
                request_id, Codes.INVALID_PARAMS, "Invalid params: arguments must be an object"
            )

        if tool_name not in self.tools:
            return self._error_response(
                request_id, Codes.METHOD_NOT_FOUND, f"Tool not found: {tool_name}"
            )
        
        tool = self.tools[tool_name]
        
        # Validate arguments
        valid, error_msg = tool.validate_arguments(arguments)
        if not valid:
            return self._error_response(request_id, Codes.INVALID_PARAMS, error_msg or "Invalid params")
        try:
            required = {param.name for param in tool.parameters if param.required}
            for name in tool.path_arguments:
                if name in required and arguments.get(name) is None:
                    raise PathRefused(name, NOT_A_STRING)
            confine(arguments, tool.path_arguments, self.settings.path_roots)
        except PathRefused as refused:
            self.logger.warning("Tool '%s' refused a path: %s", tool_name, refused.argument)
            return self._error_response(request_id, Codes.INVALID_PARAMS, f"Invalid params: {refused}")
        
        # Execute tool off-thread so a call that hangs past tool_timeout_seconds
        # can be answered instead of leaving the client waiting indefinitely.
        try:
            # Argument names only: values can carry paths, ligand data or tokens.
            self.logger.info("Executing tool: %s with arguments: %s", tool_name, sorted(arguments))
            future = self._tool_executor.submit(tool.handler, **arguments)
            try:
                result = future.result(timeout=self.tool_timeout_seconds)
            except FutureTimeoutError:
                self.logger.error(
                    f"Tool '{tool_name}' timed out after {self.tool_timeout_seconds}s "
                    "(handler keeps running in the background until it stops on its own "
                    "or through the tool's on_timeout hook)"
                )
                message = f"Tool '{tool_name}' timed out after {self.tool_timeout_seconds}s"
                if self._run_timeout_hook(tool, arguments):
                    message += "; stop requested"
                return self._error_response(request_id, Codes.TIMEOUT_ERROR, message)
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": result
            }
        except REFUSALS as e:
            self.logger.warning("Tool '%s' refused: %s", tool_name, e)
            return self._error_response(
                request_id, Codes.TOOL_EXECUTION_ERROR, f"Tool execution failed: {e}"
            )
        except Exception:
            ref = secrets.token_hex(4)
            self.logger.error("Tool '%s' failed (ref %s)", tool_name, ref, exc_info=True)
            return self._error_response(
                request_id, Codes.TOOL_EXECUTION_ERROR, f"Tool execution failed: internal error (ref {ref})"
            )
    
    def _run_timeout_hook(self, tool: "MCPTool", arguments: Dict[str, Any]) -> bool:
        """Run *tool*'s on_timeout hook; True when it ran and requested a stop.

        A failing hook is logged and never changes the timeout reply.
        """
        if tool.on_timeout is None:
            return False
        try:
            return tool.on_timeout(dict(arguments)) is not False
        except Exception as exc:
            self.logger.error(f"on_timeout hook of '{tool.name}' failed: {exc}", exc_info=True)
            return False

    def _error_response(self, request_id: Any, code: int, message: str) -> Dict[str, Any]:
        """Create JSON-RPC error response."""
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {
                "code": code,
                "message": message
            }
        }
    
    #: Each Tool's path arguments, by Tool name: a service's table of what it confines to one
    #: work folder (common/path_confinement.py), given to a Tool registered without its own.
    TOOL_PATH_ARGUMENTS: Mapping[str, Tuple[str, ...]] = {}

    def register_tool(self, tool: MCPTool):
        """Register a tool with this server."""
        if not tool.path_arguments:
            tool.path_arguments = tuple(self.TOOL_PATH_ARGUMENTS.get(tool.name, ()))
        self.tools[tool.name] = tool
        self.logger.info(f"Registered tool: {tool.name}")

    def check_path_arguments(self) -> None:
        """Raise ``ValueError`` when :attr:`TOOL_PATH_ARGUMENTS` names a Tool this server has not
        registered, or a parameter (the part before ``[]``) that Tool does not declare: a
        misspelt entry would otherwise leave that argument unconfined without a word."""
        for tool_name, names in self.TOOL_PATH_ARGUMENTS.items():
            tool = self.tools.get(tool_name)
            if tool is None:
                raise ValueError(f"{self.name}: TOOL_PATH_ARGUMENTS names {tool_name!r}, "
                                 "which is not a registered Tool")
            declared = {param.name for param in tool.parameters}
            for name in names:
                if name.split("[]", 1)[0] not in declared:
                    raise ValueError(f"{self.name}: TOOL_PATH_ARGUMENTS names {name!r}, "
                                     f"which is not a parameter of {tool_name!r}")
    
    @abstractmethod
    def setup_tools(self):
        """
        Setup and register all tools for this service.
        Must be implemented by subclasses.
        """
        pass
    
    def run(self):
        """Start the MCP server."""
        self.setup_tools()
        self.check_path_arguments()
        self.logger.info(f"Starting {self.name} on {self.host}:{self.port}")
        self.logger.info(f"Registered tools: {list(self.tools.keys())}")
        # Flask's own app.run() is a development server not meant to serve
        # real traffic (single-process, and threaded=True spawns one thread
        # per request with no upper bound). waitress is a production-grade,
        # pure-Python/cross-platform WSGI server with a bounded thread pool —
        # sized (settings.waitress_threads, larger than the tool pool) so /health
        # can still be served promptly even when every tool-executor slot is
        # busy with a long-running call, without accepting unlimited
        # concurrent requests.
        from waitress import serve

        # max_request_body_size: waitress answers a larger body 413 without reading it, before
        # the request reaches Flask (and the secret check).
        serve(self.app, host=self.host, port=self.port, threads=self.settings.waitress_threads,
              max_request_body_size=self.settings.max_request_body_bytes)
