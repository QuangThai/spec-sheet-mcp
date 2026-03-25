"""Spec Sheet MCP Server.

All-in-One MCP server for reading specs from Google Sheets
and running workflow pipelines (Research -> Plan -> Execute -> Verify).

Supports any spec format with dynamic column detection.
No hardcoded column names - preserves all data faithfully.
"""

import json
import sys
from pathlib import Path
from urllib.parse import quote, urlparse
from uuid import uuid4

import uvicorn
from mcp.server.auth.routes import build_resource_metadata_url
from mcp.server.auth.settings import AuthSettings
from mcp.server.fastmcp import FastMCP
from mcp.types import Annotations, Icon, ToolAnnotations
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.types import ASGIApp

from spec_sheet_mcp.auth.token_verifiers import OAuthIntrospectionTokenVerifier
from spec_sheet_mcp.config import settings
from spec_sheet_mcp.sheets.models import SpecSheet
from spec_sheet_mcp.sheets.reader import (
    extract_gid,
    extract_spreadsheet_id,
    get_spreadsheet_info,
    read_sheet_data,
)
from spec_sheet_mcp.spec_sources.google_sheets import GoogleSheetsSpecSource
from spec_sheet_mcp.spec_sources.selection import (
    SpecSelectionError,
    list_validation_profiles,
)
from spec_sheet_mcp.workflow.adapters.registry import (
    get_execution_adapter_metadata,
    get_execution_adapter_presets,
    list_execution_adapter_presets,
    list_execution_adapters,
)
from spec_sheet_mcp.workflow.adapters.transport import ProviderTransport
from spec_sheet_mcp.workflow.discussion import (
    build_workbook_discussion_report,
    generate_workbook_discussion_output,
)
from spec_sheet_mcp.workflow.engine import WorkflowEngine
from spec_sheet_mcp.workflow.executor import (
    apply_execution_adapter,
    build_execution_report,
    generate_execution_output_from_report,
)
from spec_sheet_mcp.workflow.executor import (
    get_live_execution_policy as get_live_execution_policy_metadata,
)
from spec_sheet_mcp.workflow.models import WorkflowContext, WorkflowState
from spec_sheet_mcp.workflow.planner import build_plan_report, generate_plan_output
from spec_sheet_mcp.workflow.research import (
    build_research_report,
    build_workbook_research_report,
    generate_research_output,
    generate_workbook_research_output,
)
from spec_sheet_mcp.workflow.routing import determine_workflow_next_action
from spec_sheet_mcp.workflow.verifier import build_verification_report, generate_verification_output

SERVER_INSTRUCTIONS = (
    "Spec-driven MCP for Google Sheets ingestion and workflow orchestration. "
    "Use sheet tools to inspect spreadsheet structure and preview spec "
    "selection before reading canonical spec data. "
    "Use workflow tools for research, planning, execution, and verification. "
    "When sheet names are unreliable, call preview_spec_selection() before "
    "read_spec() or workflow tools. "
    "Before live provider side effects, inspect execution adapter capabilities, "
    "provider presets, and live execution policy."
)


def _svg_icon(svg: str) -> list[Icon]:
    return [
        Icon(
            src=f"data:image/svg+xml;utf8,{quote(svg)}",
            mimeType="image/svg+xml",
            sizes=["any"],
        )
    ]


SHEET_ICONS = _svg_icon(
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'>"
    "<rect x='8' y='8' width='48' height='48' rx='8' fill='rgb(32,122,72)'/>"
    "<path d='M18 22h28M18 32h28M18 42h28M28 18v28' stroke='white' stroke-width='4' "
    "stroke-linecap='round'/></svg>"
)
WORKFLOW_ICONS = _svg_icon(
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'>"
    "<rect x='6' y='18' width='16' height='16' rx='4' fill='rgb(39,125,161)'/>"
    "<rect x='24' y='30' width='16' height='16' rx='4' fill='rgb(66,165,245)'/>"
    "<rect x='42' y='14' width='16' height='16' rx='4' fill='rgb(0,96,100)'/>"
    "<path d='M22 26h8M40 36h8M32 30v-6' stroke='white' stroke-width='4' stroke-linecap='round'/>"
    "</svg>"
)
OPS_ICONS = _svg_icon(
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'>"
    "<rect x='10' y='10' width='44' height='44' rx='10' fill='rgb(87,96,111)'/>"
    "<path d='M20 40l8-8 6 6 10-14' stroke='white' stroke-width='4' stroke-linecap='round' "
    "stroke-linejoin='round'/></svg>"
)

def _meta(**values: str) -> dict[str, str]:
    return {f"io.specsheetmcp/{key}": value for key, value in values.items()}
READ_ONLY_TOOL = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)
LOCAL_MUTATION_TOOL = ToolAnnotations(
    readOnlyHint=False,
    destructiveHint=False,
    idempotentHint=False,
    openWorldHint=False,
)
RESET_TOOL = ToolAnnotations(
    readOnlyHint=False,
    destructiveHint=True,
    idempotentHint=True,
    openWorldHint=False,
)
NETWORK_EXECUTION_TOOL = ToolAnnotations(
    readOnlyHint=False,
    destructiveHint=True,
    idempotentHint=False,
    openWorldHint=True,
)
READ_ONLY_RESOURCE = Annotations(audience=["user", "assistant"], priority=0.8)
OPS_RESOURCE = Annotations(audience=["user", "assistant"], priority=0.6)


mcp = FastMCP(
    "Spec Sheet MCP",
    instructions=SERVER_INSTRUCTIONS,
    icons=WORKFLOW_ICONS,
    json_response=True,
)

engine = WorkflowEngine()
WORKBOOK_CONTEXT_SHEET = "__workbook__"

_spec_cache: dict[str, SpecSheet] = {}


def _new_request_id() -> str:
    return str(uuid4())


def _parse_required_scopes() -> list[str]:
    return [
        scope.strip()
        for scope in settings.mcp_http_auth_required_scopes.split(",")
        if scope.strip()
    ]


def _allowed_http_origins() -> set[str]:
    allowed: set[str] = set()

    for origin in settings.mcp_http_allowed_origins.split(","):
        normalized = origin.strip().rstrip("/")
        if normalized:
            allowed.add(normalized)

    resource_server_url = settings.mcp_http_auth_resource_server_url.strip()
    if resource_server_url:
        parsed = urlparse(resource_server_url)
        if parsed.scheme and parsed.netloc:
            allowed.add(f"{parsed.scheme}://{parsed.netloc}")

    if settings.mcp_host in {"127.0.0.1", "localhost"}:
        allowed.update(
            {
                f"http://localhost:{settings.mcp_port}",
                f"http://127.0.0.1:{settings.mcp_port}",
            }
        )

    return allowed


def _transport_auth_metadata() -> dict[str, object]:
    base = {
        "transport": "streamable-http",
        "mcp_endpoint_path": mcp.settings.streamable_http_path,
        "health_endpoint_path": "/health",
        "auth_mode": settings.mcp_http_auth_mode,
        "required_scopes": _parse_required_scopes(),
    }

    if settings.mcp_http_auth_mode == "oauth-introspection":
        resource_server_url = settings.mcp_http_auth_resource_server_url
        metadata_url = (
            str(build_resource_metadata_url(resource_server_url))
            if resource_server_url
            else None
        )
        return {
            **base,
            "spec_compliance": "mcp-oauth-resource-server",
            "authorization_servers": (
                [settings.mcp_http_auth_issuer_url] if settings.mcp_http_auth_issuer_url else []
            ),
            "resource_server_url": resource_server_url,
            "protected_resource_metadata_url": metadata_url,
            "service_documentation_url": settings.mcp_http_auth_service_documentation_url or None,
            "notes": [
                "Uses FastMCP auth settings and token verification.",
                "Requires OAuth introspection and audience validation.",
            ],
        }

    if settings.mcp_http_auth_mode == "static-bearer":
        return {
            **base,
            "spec_compliance": "custom-bearer-non-oauth",
            "authorization_servers": [],
            "resource_server_url": None,
            "protected_resource_metadata_url": None,
            "service_documentation_url": None,
            "notes": [
                "Static bearer mode is pragmatic for service-to-service use.",
                "It is not MCP OAuth authorization compliant.",
            ],
        }

    return {
        **base,
        "spec_compliance": "no-http-auth",
        "authorization_servers": [],
        "resource_server_url": None,
        "protected_resource_metadata_url": None,
        "service_documentation_url": None,
        "notes": ["HTTP auth is disabled for streamable-http transport."],
    }


def _ops_summary() -> dict[str, object]:
    runs = engine.list_workflows()
    adapters = list_execution_adapters()
    presets = list_execution_adapter_presets()
    transport_log_path = ProviderTransport.log_path()
    transport_log_exists = transport_log_path.exists()
    transport_log_lines = []
    if transport_log_exists:
        transport_log_lines = transport_log_path.read_text().splitlines()
    state_counts: dict[str, int] = {}
    for run in runs:
        state = str(run.get("state", "unknown"))
        state_counts[state] = state_counts.get(state, 0) + 1

    return {
        "status": "ok",
        "server_name": "Spec Sheet MCP",
        "workflow_output_dir": str(settings.workflow_output_dir),
        "transport": _transport_auth_metadata(),
        "workflow_runs": {
            "count": len(runs),
            "states": state_counts,
            "runs": runs,
        },
        "execution_adapters": {
            "default_adapter": "filesystem-worklog",
            "count": len(adapters),
            "live_adapters": [
                adapter["name"]
                for adapter in adapters
                if adapter.get("supports_live_execution") is True
            ],
            "adapters": adapters,
        },
        "provider_presets": {
            "count": len(presets),
            "providers": presets,
        },
        "live_execution_policy": get_live_execution_policy_metadata(),
        "provider_transport_logs": {
            "path": str(transport_log_path),
            "exists": transport_log_exists,
            "event_count": len(transport_log_lines),
            "max_events": settings.provider_transport_log_max_events,
        },
        "retention": {
            "workflow_audit_log_max_events": settings.workflow_audit_log_max_events,
            "provider_transport_log_max_events": settings.provider_transport_log_max_events,
        },
        "resource_endpoints": {
            "ops_summary": "ops://summary",
            "provider_transport_log": "ops://provider-transport-log",
            "transport_auth": "transport://auth",
            "workflow_runs": "workflow://runs",
            "execution_capabilities": "execution://capabilities",
            "execution_policy": "execution://policy",
            "provider_presets": "execution://provider-presets",
        },
    }


def _load_transport_events() -> list[dict[str, object]]:
    log_path = ProviderTransport.log_path()
    if not log_path.exists():
        return []
    events: list[dict[str, object]] = []
    for line in log_path.read_text().splitlines():
        if not line.strip():
            continue
        events.append(json.loads(line))
    return events


def _get_execution_transport_snapshot(
    run_id: str,
    request_id: str | None = None,
) -> dict[str, object]:
    workflow = next(
        (item for item in engine.list_workflows() if item.get("run_id") == run_id),
        None,
    )
    if workflow is None:
        raise ValueError(f"Unknown workflow run_id '{run_id}'.")

    audit_log_path = workflow.get("audit_log_path")
    if not audit_log_path or not Path(str(audit_log_path)).exists():
        raise ValueError(f"No audit log found for workflow run_id '{run_id}'.")

    audit_entries = [
        json.loads(line)
        for line in Path(str(audit_log_path)).read_text().splitlines()
        if line.strip()
    ]
    execution_events = [
        entry
        for entry in audit_entries
        if entry.get("run_id") == run_id
        and entry.get("phase") == "execution"
        and entry.get("event_type") == "phase_completed"
    ]
    if request_id is not None:
        execution_events = [
            entry for entry in execution_events if entry.get("request_id") == request_id
        ]
    if not execution_events:
        target = (
            f"run_id '{run_id}' and request_id '{request_id}'"
            if request_id
            else f"run_id '{run_id}'"
        )
        raise ValueError(f"No execution audit event found for {target}.")

    audit_event = execution_events[-1]
    provider_request_ids = audit_event.get("details", {}).get("provider_request_ids", [])
    provider_request_ids = [str(item) for item in provider_request_ids if item]
    transport_events = [
        event
        for event in _load_transport_events()
        if event.get("request_id") in provider_request_ids
    ]
    return {
        "run_id": run_id,
        "request_id": audit_event.get("request_id"),
        "provider_request_ids": provider_request_ids,
        "audit_event": audit_event,
        "transport_events": transport_events,
    }


def _configure_mcp_transport_auth() -> None:
    if settings.mcp_http_auth_mode != "oauth-introspection":
        mcp.settings.auth = None
        mcp._token_verifier = None
        return

    missing = [
        name
        for name, value in [
            ("MCP_HTTP_AUTH_ISSUER_URL", settings.mcp_http_auth_issuer_url),
            ("MCP_HTTP_AUTH_RESOURCE_SERVER_URL", settings.mcp_http_auth_resource_server_url),
            ("MCP_HTTP_AUTH_INTROSPECTION_ENDPOINT", settings.mcp_http_auth_introspection_endpoint),
            ("MCP_HTTP_AUTH_CLIENT_ID", settings.mcp_http_auth_client_id),
            ("MCP_HTTP_AUTH_CLIENT_SECRET", settings.mcp_http_auth_client_secret),
        ]
        if not value
    ]
    if missing:
        raise ValueError(
            "OAuth introspection auth requires settings: " + ", ".join(missing)
        )

    mcp.settings.auth = AuthSettings(
        issuer_url=settings.mcp_http_auth_issuer_url,
        service_documentation_url=(
            settings.mcp_http_auth_service_documentation_url or None
        ),
        required_scopes=_parse_required_scopes(),
        resource_server_url=settings.mcp_http_auth_resource_server_url,
    )
    mcp._token_verifier = OAuthIntrospectionTokenVerifier(
        introspection_endpoint=settings.mcp_http_auth_introspection_endpoint,
        resource_server_url=settings.mcp_http_auth_resource_server_url,
        client_id=settings.mcp_http_auth_client_id,
        client_secret=settings.mcp_http_auth_client_secret,
    )


def _json_error(
    code: str,
    message: str,
    *,
    retryable: bool = False,
    details: dict[str, object] | None = None,
) -> str:
    return json.dumps(
        {
            "status": "error",
            "error": message,
            "error_detail": {
                "code": code,
                "message": message,
                "retryable": retryable,
                "details": details or {},
            },
        },
        ensure_ascii=False,
        indent=2,
    )


class _BearerAuthMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, token: str):
        super().__init__(app)
        self._token = token

    async def dispatch(self, request: Request, call_next):
        if request.url.path == "/health":
            return await call_next(request)

        auth_header = request.headers.get("authorization", "")
        expected = f"Bearer {self._token}"
        if auth_header != expected:
            scope = " ".join(_parse_required_scopes())
            www_authenticate = 'Bearer realm="spec-sheet-mcp"'
            if scope:
                www_authenticate += f', scope="{scope}"'
            return JSONResponse(
                {
                    "status": "error",
                    "error": "Unauthorized",
                    "error_detail": {
                        "code": "http_auth_required",
                        "message": "Missing or invalid bearer token for streamable-http transport.",
                        "retryable": False,
                        "details": {"auth_mode": "static-bearer"},
                    },
                },
                status_code=401,
                headers={"WWW-Authenticate": www_authenticate},
            )
        return await call_next(request)


class _OriginValidationMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        origin = request.headers.get("origin")
        if not origin:
            return await call_next(request)

        normalized_origin = origin.rstrip("/")
        if normalized_origin in _allowed_http_origins():
            return await call_next(request)

        return JSONResponse(
            {
                "status": "error",
                "error": "Forbidden",
                "error_detail": {
                    "code": "http_origin_forbidden",
                    "message": "Origin header is not allowed for streamable-http transport.",
                    "retryable": False,
                    "details": {
                        "origin": normalized_origin,
                        "allowed_origins": sorted(_allowed_http_origins()),
                    },
                },
            },
            status_code=403,
        )


async def _health_check(_: Request) -> JSONResponse:
    return JSONResponse(
        {
            "status": "ok",
            "transport": "streamable-http",
            "auth_mode": settings.mcp_http_auth_mode,
        }
    )


def _wrap_streamable_http_app(
    inner_app: ASGIApp, *, lifespan=None, health_transport: str = "streamable-http"
) -> Starlette:
    middleware = [
        {
            "middleware_class": _OriginValidationMiddleware,
            "options": {},
        }
    ]
    if settings.mcp_http_auth_mode == "static-bearer":
        if not settings.mcp_http_bearer_token:
            raise ValueError(
                "MCP_HTTP_BEARER_TOKEN must be set when MCP_HTTP_AUTH_MODE=static-bearer."
            )
        middleware.append(
            {
                "middleware_class": _BearerAuthMiddleware,
                "options": {"token": settings.mcp_http_bearer_token},
            }
        )

    app_kwargs = {
        "routes": [
            Route(
                "/health",
                lambda _: JSONResponse(
                    {
                        "status": "ok",
                        "transport": health_transport,
                        "auth_mode": settings.mcp_http_auth_mode,
                    }
                ),
                methods=["GET"],
            ),
            Mount("/", app=inner_app),
        ],
        "middleware": [
            Middleware(item["middleware_class"], **item["options"])
            for item in middleware
        ],
    }
    if lifespan is not None:
        app_kwargs["lifespan"] = lifespan

    return Starlette(**app_kwargs)


def build_streamable_http_app() -> Starlette:
    _configure_mcp_transport_auth()
    mcp._session_manager = None
    mcp_app = mcp.streamable_http_app()
    lifespan = None
    if hasattr(mcp_app.router, "lifespan_context"):
        lifespan = mcp_app.router.lifespan_context
    return _wrap_streamable_http_app(mcp_app, lifespan=lifespan)


def _try_get_spreadsheet_info(url: str):
    try:
        return get_spreadsheet_info(url)
    except Exception:
        return None


def _profile_input(
    validation_profile: str | None = None,
    validation_profile_config: dict[str, object] | None = None,
) -> str | dict[str, object] | None:
    if validation_profile and validation_profile_config:
        raise ValueError(
            "Pass either validation_profile or validation_profile_config, not both."
        )
    if validation_profile_config is not None:
        return validation_profile_config
    return validation_profile


def _profile_label(profile_input: str | dict[str, object] | None) -> str | None:
    if profile_input is None:
        return None
    if isinstance(profile_input, str):
        return profile_input
    name = profile_input.get("name")
    return str(name) if name else "custom"


def _get_spec(
    url: str,
    sheet_name: str,
    validation_profile: str | dict[str, object] | None = None,
) -> SpecSheet:
    profile_key = (
        json.dumps(validation_profile, sort_keys=True, ensure_ascii=False)
        if isinstance(validation_profile, dict)
        else validation_profile or ""
    )
    cache_key = f"{url}::{sheet_name}::{profile_key}"
    if cache_key not in _spec_cache:
        source = GoogleSheetsSpecSource(url, sheet_name, validation_profile=validation_profile)
        _spec_cache[cache_key] = source.load().spec
    return _spec_cache[cache_key]


def _get_or_create_workbook_context(
    spreadsheet_url: str,
    profile_input: str | dict[str, object] | None = None,
) -> WorkflowContext:
    ctx = engine.load_context(spreadsheet_url, WORKBOOK_CONTEXT_SHEET)
    if ctx:
        return ctx
    return WorkflowContext(
        spreadsheet_url=spreadsheet_url,
        sheet_name=WORKBOOK_CONTEXT_SHEET,
        validation_profile_name=_profile_label(profile_input),
        validation_profile_config=(
            profile_input if isinstance(profile_input, dict) else None
        ),
    )


def _invalidate_cache(
    url: str,
    sheet_name: str,
    validation_profile: str | dict[str, object] | None = None,
) -> None:
    if validation_profile is None:
        prefix = f"{url}::{sheet_name}::"
        for key in list(_spec_cache):
            if key.startswith(prefix):
                _spec_cache.pop(key, None)
        return

    profile_key = (
        json.dumps(validation_profile, sort_keys=True, ensure_ascii=False)
        if isinstance(validation_profile, dict)
        else validation_profile
    )
    cache_key = f"{url}::{sheet_name}::{profile_key}"
    _spec_cache.pop(cache_key, None)


# ===========================================================================
# MCP TOOLS - Sheet Reading
# ===========================================================================


@mcp.tool(
    title="List Spreadsheet Tabs",
    annotations=READ_ONLY_TOOL,
    icons=SHEET_ICONS,
    meta=_meta(category="sheet", sensitivity="read-only", stability="stable"),
)
def list_sheets(spreadsheet_url: str) -> str:
    """List spreadsheet tabs before reading or running workflow tools."""
    info = _try_get_spreadsheet_info(spreadsheet_url)
    if info is None:
        gid = extract_spreadsheet_id(spreadsheet_url)
        return json.dumps(
            {
                "title": "",
                "spreadsheet_id": gid,
                "sheets": [],
                "warning": (
                    "Could not list sheet tabs via authenticated API. "
                    "If this is a public sheet, call read_spec() with an explicit sheet_name, "
                    "or provide a URL that includes gid for public fallback."
                ),
            },
            ensure_ascii=False,
            indent=2,
        )

    return json.dumps(
        {
            "title": info.title,
            "spreadsheet_id": info.spreadsheet_id,
            "sheets": info.sheets,
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool(
    title="List Spec Validation Profiles",
    annotations=READ_ONLY_TOOL,
    icons=SHEET_ICONS,
    meta=_meta(category="sheet", sensitivity="read-only", stability="stable"),
)
def list_spec_validation_profiles() -> str:
    """List built-in validation profiles for automatic spec selection."""
    return json.dumps({"profiles": list_validation_profiles()}, ensure_ascii=False, indent=2)


@mcp.tool(
    title="Preview Spec Selection",
    annotations=READ_ONLY_TOOL,
    icons=SHEET_ICONS,
    meta=_meta(category="sheet", sensitivity="read-only", stability="stable"),
)
def preview_spec_selection(
    spreadsheet_url: str,
    sheet_name: str | None = None,
    validation_profile: str | None = None,
    validation_profile_config: dict[str, object] | None = None,
) -> str:
    """Preview candidate ranking before selecting a sheet as the canonical spec."""
    try:
        profile_input = _profile_input(validation_profile, validation_profile_config)
    except ValueError as exc:
        return _json_error("validation_profile_invalid", str(exc))

    try:
        payload = GoogleSheetsSpecSource(
            spreadsheet_url,
            sheet_name=sheet_name,
            validation_profile=profile_input,
        ).preview_selection()
    except Exception as exc:
        return _json_error(
            "spec_selection_preview_failed",
            f"Could not preview spec selection: {exc}",
            details={
                "spreadsheet_url": spreadsheet_url,
                "sheet_name": sheet_name,
                "validation_profile": _profile_label(profile_input),
            },
        )
    return json.dumps(payload, ensure_ascii=False, indent=2)


@mcp.tool(
    title="Read Workbook Spec",
    annotations=READ_ONLY_TOOL,
    icons=SHEET_ICONS,
    meta=_meta(category="sheet", sensitivity="read-only", stability="stable"),
)
def read_workbook_spec(
    spreadsheet_url: str,
    validation_profile: str | None = None,
    validation_profile_config: dict[str, object] | None = None,
) -> str:
    """Read every sheet/tab in a spreadsheet as a workbook of screen specs."""
    try:
        profile_input = _profile_input(validation_profile, validation_profile_config)
    except ValueError as exc:
        return _json_error("validation_profile_invalid", str(exc))

    try:
        workbook = GoogleSheetsSpecSource(
            spreadsheet_url,
            validation_profile=profile_input,
        ).load_workbook()
    except Exception as exc:
        return _json_error(
            "workbook_read_failed",
            f"Could not read workbook spec: {exc}",
            details={
                "spreadsheet_url": spreadsheet_url,
                "validation_profile": _profile_label(profile_input),
            },
        )

    workbook_payload = workbook.model_dump(
        exclude={"screens": {"__all__": {"spec": {"raw_data"}}}}
    )
    return json.dumps(workbook_payload, ensure_ascii=False, indent=2)


@mcp.tool(
    title="Summarize Workbook Screens",
    annotations=READ_ONLY_TOOL,
    icons=SHEET_ICONS,
    meta=_meta(category="sheet", sensitivity="read-only", stability="stable"),
)
def get_workbook_summary(
    spreadsheet_url: str,
    validation_profile: str | None = None,
    validation_profile_config: dict[str, object] | None = None,
) -> str:
    """Summarize workbook screens, candidate confidence, and structural warnings."""
    try:
        profile_input = _profile_input(validation_profile, validation_profile_config)
    except ValueError as exc:
        return _json_error("validation_profile_invalid", str(exc))

    try:
        summary = GoogleSheetsSpecSource(
            spreadsheet_url,
            validation_profile=profile_input,
        ).summarize_workbook()
    except Exception as exc:
        return _json_error(
            "workbook_summary_failed",
            f"Could not summarize workbook: {exc}",
            details={
                "spreadsheet_url": spreadsheet_url,
                "validation_profile": _profile_label(profile_input),
            },
        )

    return summary.model_dump_json(indent=2)


@mcp.tool(
    title="Read Parsed Spec Sheet",
    annotations=READ_ONLY_TOOL,
    icons=SHEET_ICONS,
    meta=_meta(category="sheet", sensitivity="read-only", stability="stable"),
)
def read_spec(
    spreadsheet_url: str,
    sheet_name: str | None = None,
    validation_profile: str | None = None,
    validation_profile_config: dict[str, object] | None = None,
) -> str:
    """Read one parsed spec sheet with all original columns preserved."""
    try:
        profile_input = _profile_input(validation_profile, validation_profile_config)
    except ValueError as exc:
        return _json_error("validation_profile_invalid", str(exc))

    info = _try_get_spreadsheet_info(spreadsheet_url)
    target = sheet_name
    if target is None and info is None:
        gid = extract_gid(spreadsheet_url)
        if gid:
            target = f"gid_{gid}"
    if not target:
        if info is None:
            return _json_error(
                "sheet_name_required",
                (
                    "Could not determine sheet_name automatically. "
                    "For public-sheet fallback, pass sheet_name explicitly "
                    "or use a spreadsheet URL that includes gid."
                ),
                details={"spreadsheet_url": spreadsheet_url},
            )

        try:
            loaded = GoogleSheetsSpecSource(
                spreadsheet_url,
                validation_profile=profile_input,
            ).load()
        except SpecSelectionError as exc:
            return _json_error(exc.code, str(exc), details=exc.report.model_dump())
        except Exception as exc:
            return _json_error(
                "sheet_read_failed",
                f"Could not read a spec sheet automatically: {exc}",
                details={
                    "spreadsheet_url": spreadsheet_url,
                    "validation_profile": _profile_label(profile_input),
                },
            )

        return json.dumps(
            {
                "spec": loaded.spec.model_dump(exclude={"raw_data"}),
                "selection": loaded.metadata.get("selection_report"),
                "validation_profile": loaded.metadata.get("validation_profile"),
            },
            ensure_ascii=False,
            indent=2,
        )

    try:
        spec = _get_spec(spreadsheet_url, target, profile_input)
    except SpecSelectionError as exc:
        return _json_error(exc.code, str(exc), details=exc.report.model_dump())
    except Exception as exc:
        return _json_error(
            "sheet_read_failed",
            f"Could not read sheet {target}: {exc}",
            details={
                "spreadsheet_url": spreadsheet_url,
                "sheet_name": target,
                "validation_profile": _profile_label(profile_input),
            },
        )
    return spec.model_dump_json(indent=2, exclude={"raw_data"})


@mcp.tool(
    title="Inspect Sheet Structure",
    annotations=READ_ONLY_TOOL,
    icons=SHEET_ICONS,
    meta=_meta(category="sheet", sensitivity="read-only", stability="stable"),
)
def discover_structure(spreadsheet_url: str, sheet_name: str) -> str:
    """Inspect headers, metadata rows, samples, and column statistics for one sheet."""
    spec = _get_spec(spreadsheet_url, sheet_name)

    col_stats = []
    for i, header in enumerate(spec.headers):
        values = [item.fields.get(header, "") for item in spec.items]
        non_empty = [v for v in values if v]
        fill_rate = len(non_empty) / len(values) if values else 0
        unique_count = len(set(non_empty))
        avg_len = (
            sum(len(v) for v in non_empty) / len(non_empty) if non_empty else 0
        )
        samples = non_empty[:3]

        col_stats.append(
            {
                "index": i,
                "header": header,
                "fill_rate": f"{fill_rate:.0%}",
                "unique_values": unique_count,
                "avg_length": round(avg_len, 1),
                "samples": samples,
            }
        )

    metadata_preview = []
    for row in spec.metadata_rows:
        non_empty = [c for c in row if c.strip()]
        if non_empty:
            metadata_preview.append(non_empty)

    return json.dumps(
        {
            "sheet_name": spec.sheet_name,
            "detected_language": spec.detected_language,
            "header_row_index": spec.header_row_index,
            "total_columns": spec.column_count,
            "total_items": len(spec.items),
            "headers": spec.headers,
            "column_statistics": col_stats,
            "metadata_above_header": metadata_preview,
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool(
    title="Summarize Spreadsheet Specs",
    annotations=READ_ONLY_TOOL,
    icons=SHEET_ICONS,
    meta=_meta(category="sheet", sensitivity="read-only", stability="stable"),
)
def get_spec_summary(spreadsheet_url: str) -> str:
    """Summarize all sheets so clients can choose the right spec tab quickly."""
    info = _try_get_spreadsheet_info(spreadsheet_url)
    if info is None:
        return json.dumps(
            {
                "title": "",
                "sheet_count": 0,
                "sheets": [],
                "warning": (
                    "Could not enumerate sheets. "
                    "This usually means authenticated metadata access is unavailable. "
                    "Use read_spec() with an explicit sheet_name, or use a URL with gid "
                    "for public fallback."
                ),
            },
            ensure_ascii=False,
            indent=2,
        )

    summaries = []
    for sname in info.sheets:
        try:
            spec = _get_spec(spreadsheet_url, sname)
            summaries.append(
                {
                    "sheet_name": sname,
                    "headers": spec.headers,
                    "item_count": len(spec.items),
                    "column_count": spec.column_count,
                    "language": spec.detected_language,
                }
            )
        except Exception as e:
            summaries.append({"sheet_name": sname, "error": str(e)})

    return json.dumps(
        {
            "title": info.title,
            "sheet_count": len(info.sheets),
            "sheets": summaries,
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool(
    title="Read Raw Sheet Cells",
    annotations=READ_ONLY_TOOL,
    icons=SHEET_ICONS,
    meta=_meta(category="sheet", sensitivity="read-only", stability="stable"),
)
def read_raw_sheet(
    spreadsheet_url: str, sheet_name: str, range_notation: str | None = None
) -> str:
    """Read raw cell values for one sheet or bounded A1 range without parsing."""
    target = sheet_name
    if range_notation:
        target = f"{sheet_name}!{range_notation}"
    data = read_sheet_data(spreadsheet_url, target)
    return json.dumps(data, ensure_ascii=False, indent=2)


@mcp.tool(
    title="Refresh Parsed Spec Cache",
    annotations=LOCAL_MUTATION_TOOL,
    icons=SHEET_ICONS,
    meta=_meta(category="sheet", sensitivity="local-write", stability="stable"),
)
def refresh_spec(spreadsheet_url: str, sheet_name: str) -> str:
    """Invalidate cache and re-read one parsed spec sheet."""
    _invalidate_cache(spreadsheet_url, sheet_name)
    spec = _get_spec(spreadsheet_url, sheet_name)
    return json.dumps(
        {
            "status": "refreshed",
            "sheet_name": spec.sheet_name,
            "items": len(spec.items),
            "headers": spec.headers,
        },
        ensure_ascii=False,
        indent=2,
    )


# ===========================================================================
# MCP TOOLS - Workflow
# ===========================================================================


@mcp.tool(
    title="Run Workflow Research",
    annotations=LOCAL_MUTATION_TOOL,
    icons=WORKFLOW_ICONS,
    meta=_meta(
        category="workflow",
        phase="research",
        sensitivity="local-write",
        stability="stable",
    ),
)
def workflow_research(
    spreadsheet_url: str,
    sheet_name: str,
    focus_area: str | None = None,
    validation_profile: str | None = None,
    validation_profile_config: dict[str, object] | None = None,
) -> str:
    """Phase 1. Analyze one spec sheet and produce structured research findings."""
    request_id = _new_request_id()
    try:
        profile_input = _profile_input(validation_profile, validation_profile_config)
    except ValueError as exc:
        return _json_error("validation_profile_invalid", str(exc))
    spec = _get_spec(spreadsheet_url, sheet_name, profile_input)

    ctx = engine.load_context(spreadsheet_url, sheet_name)
    if not ctx:
        ctx = WorkflowContext(
            spreadsheet_url=spreadsheet_url,
            sheet_name=sheet_name,
            validation_profile_name=_profile_label(profile_input),
            validation_profile_config=(
                profile_input if isinstance(profile_input, dict) else None
            ),
        )

    if ctx.state != WorkflowState.IDLE:
        engine.transition(ctx, WorkflowState.FAILED)
        ctx = WorkflowContext(
            spreadsheet_url=spreadsheet_url,
            sheet_name=sheet_name,
            validation_profile_name=_profile_label(profile_input),
            validation_profile_config=(
                profile_input if isinstance(profile_input, dict) else None
            ),
        )

    engine.transition(ctx, WorkflowState.RESEARCHING)
    ctx.last_request_id = request_id

    research_report = build_research_report(spec, focus_area)
    research = generate_research_output(spec, focus_area)
    ctx.research_output = research
    artifacts = engine.save_phase_artifacts(
        ctx, "research", research, research_report.model_dump()
    )
    audit_path = engine.append_audit_event(
        ctx,
        event_type="phase_completed",
        request_id=request_id,
        phase="research",
        details={
            "items_analyzed": len(spec.items),
            "focus_area": focus_area,
            "validation_profile": ctx.validation_profile_name,
            "artifact_json_path": str(artifacts["json"]),
        },
    )
    engine.save_context(ctx)

    return json.dumps(
        {
            "status": "research_complete",
            "state": ctx.state.value,
            "run_id": ctx.run_id,
            "request_id": request_id,
            "items_analyzed": len(spec.items),
            "columns_found": spec.headers,
            "report": research_report.model_dump(),
            "artifact_path": str(artifacts["markdown"]),
            "artifact_json_path": str(artifacts["json"]),
            "audit_log_path": str(audit_path),
            "validation_profile": ctx.validation_profile_name,
            "output_preview": research[:500],
            "next_step": "Call workflow_plan() to generate implementation plan",
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool(
    title="Research Workbook Screens",
    annotations=LOCAL_MUTATION_TOOL,
    icons=WORKFLOW_ICONS,
    meta=_meta(
        category="workflow",
        phase="research",
        sensitivity="local-write",
        stability="stable",
    ),
)
def workflow_research_workbook(
    spreadsheet_url: str,
    focus_area: str | None = None,
    validation_profile: str | None = None,
    validation_profile_config: dict[str, object] | None = None,
) -> str:
    """Analyze all workbook screens and produce a workbook-level research summary."""
    profile_label = "default"
    try:
        profile_input = _profile_input(validation_profile, validation_profile_config)
        profile_label = _profile_label(profile_input) or "default"
    except ValueError as exc:
        return _json_error("validation_profile_invalid", str(exc))

    try:
        workbook = GoogleSheetsSpecSource(
            spreadsheet_url,
            validation_profile=profile_input,
        ).load_workbook()
    except Exception as exc:
        return _json_error(
            "workbook_research_failed",
            f"Could not research workbook: {exc}",
            details={
                "spreadsheet_url": spreadsheet_url,
                "validation_profile": _profile_label(profile_input),
            },
        )

    ctx = _get_or_create_workbook_context(spreadsheet_url, profile_input)
    request_id = _new_request_id()
    ctx.last_request_id = request_id

    report = build_workbook_research_report(
        workbook,
        focus_area=focus_area,
        validation_profile=profile_label,
    )
    output = generate_workbook_research_output(
        workbook,
        focus_area=focus_area,
        validation_profile=profile_label,
    )
    ctx.research_output = output
    artifacts = engine.save_phase_artifacts(
        ctx, "workbook_research", output, report.model_dump()
    )
    audit_path = engine.append_audit_event(
        ctx,
        event_type="phase_completed",
        request_id=request_id,
        phase="workbook_research",
        details={
            "screen_count": report.screen_count,
            "focus_area": focus_area,
            "validation_profile": profile_label,
            "artifact_json_path": str(artifacts["json"]),
        },
    )
    engine.save_context(ctx)

    return json.dumps(
        {
            "status": "workbook_research_complete",
            "run_id": ctx.run_id,
            "request_id": request_id,
            "screen_count": report.screen_count,
            "report": report.model_dump(),
            "artifact_path": str(artifacts["markdown"]),
            "artifact_json_path": str(artifacts["json"]),
            "audit_log_path": str(audit_path),
            "validation_profile": profile_label,
            "output_preview": output[:500],
            "next_step": (
                "Call workflow_discuss_workbook() to capture assumptions and target screens."
            ),
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool(
    title="Discuss Workbook Decisions",
    annotations=LOCAL_MUTATION_TOOL,
    icons=WORKFLOW_ICONS,
    meta=_meta(
        category="workflow",
        phase="discuss",
        sensitivity="local-write",
        stability="stable",
    ),
)
def workflow_discuss_workbook(
    spreadsheet_url: str,
    selected_screens: list[str] | None = None,
    decisions: list[str] | None = None,
    assumptions: list[str] | None = None,
    open_questions: list[str] | None = None,
    ambiguities: list[str] | None = None,
    validation_profile: str | None = None,
    validation_profile_config: dict[str, object] | None = None,
) -> str:
    """Capture workbook-level assumptions, decisions, and target screens before planning."""
    try:
        profile_input = _profile_input(validation_profile, validation_profile_config)
        profile_label = _profile_label(profile_input) or "default"
    except ValueError as exc:
        return _json_error("validation_profile_invalid", str(exc))

    try:
        summary = GoogleSheetsSpecSource(
            spreadsheet_url,
            validation_profile=profile_input,
        ).summarize_workbook()
        report = build_workbook_discussion_report(
            summary,
            selected_screens=selected_screens,
            decisions=decisions,
            assumptions=assumptions,
            open_questions=open_questions,
            ambiguities=ambiguities,
            validation_profile=profile_label,
        )
    except Exception as exc:
        return _json_error(
            "workbook_discussion_failed",
            f"Could not capture workbook discussion: {exc}",
            details={
                "spreadsheet_url": spreadsheet_url,
                "validation_profile": profile_label,
            },
        )

    request_id = _new_request_id()
    ctx = _get_or_create_workbook_context(spreadsheet_url, profile_input)
    ctx.last_request_id = request_id
    discussion = generate_workbook_discussion_output(report)
    ctx.discussion_output = discussion
    artifacts = engine.save_phase_artifacts(
        ctx, "workbook_discussion", discussion, report.model_dump()
    )
    audit_path = engine.append_audit_event(
        ctx,
        event_type="phase_completed",
        request_id=request_id,
        phase="workbook_discussion",
        details={
            "selected_screens": report.selected_screens,
            "validation_profile": profile_label,
            "artifact_json_path": str(artifacts["json"]),
        },
    )
    engine.save_context(ctx)

    return json.dumps(
        {
            "status": "workbook_discussion_complete",
            "run_id": ctx.run_id,
            "request_id": request_id,
            "report": report.model_dump(),
            "artifact_path": str(artifacts["markdown"]),
            "artifact_json_path": str(artifacts["json"]),
            "audit_log_path": str(audit_path),
            "validation_profile": profile_label,
            "output_preview": discussion[:500],
            "next_step": (
                "Call get_workflow_next_action() or continue with workflow_research() "
                "for a selected screen."
            ),
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool(
    title="Build Workflow Plan",
    annotations=LOCAL_MUTATION_TOOL,
    icons=WORKFLOW_ICONS,
    meta=_meta(
        category="workflow",
        phase="plan",
        sensitivity="local-write",
        stability="stable",
    ),
)
def workflow_plan(spreadsheet_url: str, sheet_name: str) -> str:
    """Phase 2. Build an implementation plan from prior workflow research."""
    request_id = _new_request_id()
    ctx = engine.load_context(spreadsheet_url, sheet_name)
    if not ctx or not ctx.research_output:
        return _json_error(
            "research_missing",
            "No research found. Run workflow_research() first.",
            details={"spreadsheet_url": spreadsheet_url, "sheet_name": sheet_name},
        )

    profile_input = ctx.validation_profile_config or ctx.validation_profile_name
    spec = _get_spec(spreadsheet_url, sheet_name, profile_input)
    engine.transition(ctx, WorkflowState.PLANNING)
    ctx.last_request_id = request_id

    plan_report = build_plan_report(spec, ctx.research_output)
    plan = generate_plan_output(spec, ctx.research_output)
    ctx.plan_output = plan
    artifacts = engine.save_phase_artifacts(ctx, "plan", plan, plan_report.model_dump())
    audit_path = engine.append_audit_event(
        ctx,
        event_type="phase_completed",
        request_id=request_id,
        phase="plan",
        details={
            "task_count": len(plan_report.tasks),
            "validation_profile": ctx.validation_profile_name,
            "artifact_json_path": str(artifacts["json"]),
        },
    )
    engine.save_context(ctx)

    return json.dumps(
        {
            "status": "plan_complete",
            "state": ctx.state.value,
            "run_id": ctx.run_id,
            "request_id": request_id,
            "report": plan_report.model_dump(),
            "artifact_path": str(artifacts["markdown"]),
            "artifact_json_path": str(artifacts["json"]),
            "audit_log_path": str(audit_path),
            "validation_profile": ctx.validation_profile_name,
            "output_preview": plan[:500],
            "next_step": "Call workflow_execute() to begin implementation",
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool(
    title="Execute Workflow Plan",
    annotations=NETWORK_EXECUTION_TOOL,
    icons=WORKFLOW_ICONS,
    meta=_meta(
        category="workflow",
        phase="execute",
        sensitivity="provider-write",
        stability="stable",
    ),
)
def workflow_execute(
    spreadsheet_url: str,
    sheet_name: str,
    step: int | None = None,
    adapter: str | None = None,
    profile: str | None = None,
    execution_mode: str = "draft",
    provider_config: dict[str, str] | None = None,
) -> str:
    """Phase 3. Execute planned work in draft or live mode."""
    request_id = _new_request_id()
    ctx = engine.load_context(spreadsheet_url, sheet_name)
    if not ctx or not ctx.plan_output:
        return _json_error(
            "plan_missing",
            "No plan found. Run workflow_plan() first.",
            details={"spreadsheet_url": spreadsheet_url, "sheet_name": sheet_name},
        )

    profile_input = ctx.validation_profile_config or ctx.validation_profile_name
    spec = _get_spec(spreadsheet_url, sheet_name, profile_input)
    engine.transition(ctx, WorkflowState.EXECUTING)
    ctx.last_request_id = request_id

    execution_report = build_execution_report(spec, ctx.plan_output, step)
    try:
        execution_report = apply_execution_adapter(
            ctx,
            execution_report,
            str(engine.get_workflow_dir(ctx)),
            adapter_name=adapter,
            profile=profile,
            execution_mode=execution_mode,
            provider_config=provider_config,
        )
    except ValueError as exc:
        from spec_sheet_mcp.workflow.adapters import ProviderExecutionError

        if isinstance(exc, ProviderExecutionError):
            return _json_error(
                "provider_execution_failed",
                exc.message,
                retryable=exc.retryable,
                details={
                    "spreadsheet_url": spreadsheet_url,
                    "sheet_name": sheet_name,
                    "adapter": adapter,
                    "profile": profile,
                    "execution_mode": execution_mode,
                    "validation_profile": ctx.validation_profile_name,
                    "provider_error": exc.as_dict(),
                },
            )
        return _json_error(
            "execution_configuration_invalid",
            str(exc),
            details={
                "spreadsheet_url": spreadsheet_url,
                "sheet_name": sheet_name,
                "adapter": adapter,
                "profile": profile,
                "execution_mode": execution_mode,
                "validation_profile": ctx.validation_profile_name,
            },
        )
    execution = generate_execution_output_from_report(execution_report)
    ctx.execution_output = execution
    provider_request_ids = sorted(
        {
            item.provider_request_id
            for item in execution_report.work_items
            if item.provider_request_id
        }
    )
    artifacts = engine.save_phase_artifacts(
        ctx, "execution", execution, execution_report.model_dump()
    )
    audit_path = engine.append_audit_event(
        ctx,
        event_type="phase_completed",
        request_id=request_id,
        phase="execution",
        details={
            "adapter": execution_report.adapter,
            "profile": execution_report.profile,
            "execution_mode": execution_report.execution_mode,
            "work_item_count": len(execution_report.work_items),
            "provider_request_ids": provider_request_ids,
            "validation_profile": ctx.validation_profile_name,
            "artifact_json_path": str(artifacts["json"]),
        },
    )
    engine.save_context(ctx)

    return json.dumps(
        {
            "status": "execution_complete",
            "state": ctx.state.value,
            "run_id": ctx.run_id,
            "request_id": request_id,
            "step": step,
            "adapter": execution_report.adapter,
            "profile": execution_report.profile,
            "execution_mode": execution_report.execution_mode,
            "provider_config": execution_report.provider_config,
            "provider_request_ids": provider_request_ids,
            "report": execution_report.model_dump(),
            "artifact_path": str(artifacts["markdown"]),
            "artifact_json_path": str(artifacts["json"]),
            "audit_log_path": str(audit_path),
            "validation_profile": ctx.validation_profile_name,
            "output_preview": execution[:500],
            "next_step": "Call workflow_verify() to verify against spec",
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool(
    title="Verify Workflow Coverage",
    annotations=LOCAL_MUTATION_TOOL,
    icons=WORKFLOW_ICONS,
    meta=_meta(
        category="workflow",
        phase="verify",
        sensitivity="local-write",
        stability="stable",
    ),
)
def workflow_verify(spreadsheet_url: str, sheet_name: str) -> str:
    """Phase 4. Compare execution output against the original spec for coverage."""
    request_id = _new_request_id()
    ctx = engine.load_context(spreadsheet_url, sheet_name)
    if not ctx or not ctx.execution_output:
        return _json_error(
            "execution_missing",
            "No execution found. Run workflow_execute() first.",
            details={"spreadsheet_url": spreadsheet_url, "sheet_name": sheet_name},
        )

    profile_input = ctx.validation_profile_config or ctx.validation_profile_name
    spec = _get_spec(spreadsheet_url, sheet_name, profile_input)
    engine.transition(ctx, WorkflowState.VERIFYING)
    ctx.last_request_id = request_id

    verification_report = build_verification_report(spec, ctx.execution_output)
    verification = generate_verification_output(spec, ctx.execution_output)
    ctx.verification_output = verification
    artifacts = engine.save_phase_artifacts(
        ctx, "verification", verification, verification_report.model_dump()
    )
    audit_path = engine.append_audit_event(
        ctx,
        event_type="phase_completed",
        request_id=request_id,
        phase="verification",
        details={
            "coverage_percent": verification_report.summary.coverage_percent,
            "missing_items": verification_report.summary.missing_items,
            "validation_profile": ctx.validation_profile_name,
            "artifact_json_path": str(artifacts["json"]),
        },
    )

    engine.transition(ctx, WorkflowState.COMPLETED)
    engine.save_context(ctx)

    return json.dumps(
        {
            "status": "verification_complete",
            "state": ctx.state.value,
            "run_id": ctx.run_id,
            "request_id": request_id,
            "report": verification_report.model_dump(),
            "artifact_path": str(artifacts["markdown"]),
            "artifact_json_path": str(artifacts["json"]),
            "audit_log_path": str(audit_path),
            "validation_profile": ctx.validation_profile_name,
            "output_preview": verification[:500],
            "workflow": "COMPLETED - All 4 phases done",
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool(
    title="Read Workflow Status",
    annotations=READ_ONLY_TOOL,
    icons=WORKFLOW_ICONS,
    meta=_meta(category="workflow", sensitivity="read-only", stability="stable"),
)
def workflow_status(spreadsheet_url: str, sheet_name: str) -> str:
    """Read the current workflow state, run_id, audit path, and saved phase status."""
    ctx = engine.load_context(spreadsheet_url, sheet_name)
    if not ctx:
        return _json_error(
            "workflow_missing",
            "No workflow found.",
            details={"spreadsheet_url": spreadsheet_url, "sheet_name": sheet_name},
        )

    return json.dumps(
        {
            "state": ctx.state.value,
            "run_id": ctx.run_id,
            "last_request_id": ctx.last_request_id,
            "updated_at": ctx.updated_at,
            "audit_log_path": str(engine.get_workflow_dir(ctx) / "audit.jsonl"),
            "has_research": ctx.research_output is not None,
            "has_plan": ctx.plan_output is not None,
            "has_execution": ctx.execution_output is not None,
            "has_verification": ctx.verification_output is not None,
            "errors": ctx.errors,
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool(
    title="Get Workflow Next Action",
    annotations=READ_ONLY_TOOL,
    icons=WORKFLOW_ICONS,
    meta=_meta(category="workflow", sensitivity="read-only", stability="stable"),
)
def get_workflow_next_action(spreadsheet_url: str, sheet_name: str | None = None) -> str:
    """Route to the next recommended workflow tool based on saved workbook/screen artifacts."""
    workbook_ctx = engine.load_context(spreadsheet_url, WORKBOOK_CONTEXT_SHEET)
    screen_ctx = engine.load_context(spreadsheet_url, sheet_name) if sheet_name else None
    payload = determine_workflow_next_action(
        workbook_ctx=workbook_ctx,
        screen_ctx=screen_ctx,
        sheet_name=sheet_name,
    )
    payload["spreadsheet_url"] = spreadsheet_url
    if sheet_name is not None:
        payload["sheet_name"] = sheet_name
    return json.dumps(payload, ensure_ascii=False, indent=2)


@mcp.tool(
    title="Reset Workflow State",
    annotations=RESET_TOOL,
    icons=WORKFLOW_ICONS,
    meta=_meta(
        category="workflow",
        phase="reset",
        sensitivity="destructive",
        stability="stable",
    ),
)
def workflow_reset(spreadsheet_url: str, sheet_name: str) -> str:
    """Reset one workflow back to idle without deleting saved artifacts on disk."""
    request_id = _new_request_id()
    ctx = engine.load_context(spreadsheet_url, sheet_name)
    if ctx:
        previous_run_id = ctx.run_id
        ctx.state = WorkflowState.IDLE
        ctx.research_output = None
        ctx.plan_output = None
        ctx.execution_output = None
        ctx.verification_output = None
        ctx.errors = []
        ctx.last_request_id = request_id
        audit_path = engine.append_audit_event(
            ctx,
            event_type="workflow_reset",
            request_id=request_id,
            details={"previous_run_id": previous_run_id},
        )
        engine.save_context(ctx)
        return json.dumps(
            {
                "status": "reset",
                "state": "idle",
                "run_id": ctx.run_id,
                "request_id": request_id,
                "audit_log_path": str(audit_path),
            }
        )
    return _json_error(
        "workflow_missing",
        "Nothing to reset.",
        details={"spreadsheet_url": spreadsheet_url, "sheet_name": sheet_name},
    )


@mcp.tool(
    title="List Workflow Runs",
    annotations=READ_ONLY_TOOL,
    icons=WORKFLOW_ICONS,
    meta=_meta(category="workflow", sensitivity="read-only", stability="stable"),
)
def list_workflow_runs() -> str:
    """List known workflow runs with state, timestamps, and audit paths."""
    return json.dumps(
        {
            "runs": engine.list_workflows(),
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool(
    title="List Provider Presets",
    annotations=READ_ONLY_TOOL,
    icons=WORKFLOW_ICONS,
    meta=_meta(category="execution", sensitivity="read-only", stability="stable"),
)
def list_provider_presets() -> str:
    """List preset provider profiles for draft and live execution adapters."""
    return json.dumps(
        {"providers": list_execution_adapter_presets()},
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool(
    title="List Execution Adapter Capabilities",
    annotations=READ_ONLY_TOOL,
    icons=WORKFLOW_ICONS,
    meta=_meta(category="execution", sensitivity="read-only", stability="stable"),
)
def list_execution_adapter_capabilities() -> str:
    """List adapters, modes, schemas, and runtime metadata for execution discovery."""
    return json.dumps(
        {
            "default_adapter": "filesystem-worklog",
            "adapters": list_execution_adapters(),
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool(
    title="Get Transport Auth Metadata",
    annotations=READ_ONLY_TOOL,
    icons=OPS_ICONS,
    meta=_meta(category="ops", sensitivity="read-only", stability="stable"),
)
def get_transport_auth_configuration() -> str:
    """Get streamable-http auth metadata for client setup and OAuth discovery."""
    return json.dumps(_transport_auth_metadata(), ensure_ascii=False, indent=2)


@mcp.tool(
    title="Get Live Execution Policy",
    annotations=READ_ONLY_TOOL,
    icons=OPS_ICONS,
    meta=_meta(category="execution", sensitivity="read-only", stability="stable"),
)
def get_live_execution_policy() -> str:
    """Get current server-side guardrails for live GitHub, Linear, and Jira writes."""
    return json.dumps(get_live_execution_policy_metadata(), ensure_ascii=False, indent=2)


@mcp.tool(
    title="Get Operations Summary",
    annotations=READ_ONLY_TOOL,
    icons=OPS_ICONS,
    meta=_meta(category="ops", sensitivity="read-only", stability="stable"),
)
def get_ops_summary() -> str:
    """Get a machine-readable operations summary.

    Includes transport, live execution policy, workflow runs, adapters, and presets.
    """
    return json.dumps(_ops_summary(), ensure_ascii=False, indent=2)


@mcp.tool(
    title="Get Execution Transport Events",
    annotations=READ_ONLY_TOOL,
    icons=OPS_ICONS,
    meta=_meta(category="ops", sensitivity="read-only", stability="stable"),
)
def get_execution_transport_events(run_id: str, request_id: str | None = None) -> str:
    """Read provider HTTP events correlated to one workflow run or request_id."""
    try:
        payload = _get_execution_transport_snapshot(run_id, request_id)
    except ValueError as exc:
        return _json_error(
            "execution_transport_not_found",
            str(exc),
            details={"run_id": run_id, "request_id": request_id},
        )
    return json.dumps(payload, ensure_ascii=False, indent=2)


@mcp.tool(
    title="Get Adapter Capability",
    annotations=READ_ONLY_TOOL,
    icons=WORKFLOW_ICONS,
    meta=_meta(category="execution", sensitivity="read-only", stability="stable"),
)
def get_execution_adapter_capability(adapter: str) -> str:
    """Get one adapter's capability metadata, schemas, and supported execution modes."""
    try:
        payload = get_execution_adapter_metadata(adapter)
    except ValueError as exc:
        return _json_error(
            "unknown_execution_adapter",
            str(exc),
            details={"adapter": adapter},
        )
    return json.dumps(payload, ensure_ascii=False, indent=2)


@mcp.tool(
    title="Get Provider Preset",
    annotations=READ_ONLY_TOOL,
    icons=WORKFLOW_ICONS,
    meta=_meta(category="execution", sensitivity="read-only", stability="stable"),
)
def get_provider_preset(adapter: str) -> str:
    """Get preset draft/live provider configurations for one execution adapter."""
    try:
        payload = get_execution_adapter_presets(adapter)
    except ValueError as exc:
        return _json_error(
            "unknown_execution_adapter",
            str(exc),
            details={"adapter": adapter},
        )
    return json.dumps(payload, ensure_ascii=False, indent=2)


# ===========================================================================
# MCP RESOURCES
# ===========================================================================


@mcp.resource(
    "spec://workbook/{spreadsheet_id}",
    title="Parsed Workbook Spec",
    annotations=READ_ONLY_RESOURCE,
    icons=SHEET_ICONS,
    meta=_meta(category="sheet", sensitivity="read-only", stability="stable"),
)
def get_workbook_spec_resource(spreadsheet_id: str) -> str:
    """Access workbook-level parsed spec data for every known screen."""
    return read_workbook_spec(spreadsheet_id)


@mcp.resource(
    "spec://workbook-summary/{spreadsheet_id}",
    title="Workbook Screen Summary",
    annotations=READ_ONLY_RESOURCE,
    icons=SHEET_ICONS,
    meta=_meta(category="sheet", sensitivity="read-only", stability="stable"),
)
def get_workbook_summary_resource(spreadsheet_id: str) -> str:
    """Access workbook-level discovery data without returning raw parsed items."""
    return get_workbook_summary(spreadsheet_id)


@mcp.resource(
    "spec://validation-profiles",
    title="Spec Validation Profiles",
    annotations=READ_ONLY_RESOURCE,
    icons=SHEET_ICONS,
    meta=_meta(category="sheet", sensitivity="read-only", stability="stable"),
)
def get_spec_validation_profiles_resource() -> str:
    """Access built-in spec validation profiles as a resource."""
    return json.dumps({"profiles": list_validation_profiles()}, ensure_ascii=False, indent=2)


@mcp.resource(
    "spec://{spreadsheet_id}/{sheet_name}",
    title="Parsed Spec Sheet",
    annotations=READ_ONLY_RESOURCE,
    icons=SHEET_ICONS,
    meta=_meta(category="sheet", sensitivity="read-only", stability="stable"),
)
def get_spec_resource(spreadsheet_id: str, sheet_name: str) -> str:
    """Access parsed spec data as a resource."""
    spec = _get_spec(spreadsheet_id, sheet_name)
    return spec.model_dump_json(indent=2, exclude={"raw_data"})


@mcp.resource(
    "workflow://{spreadsheet_id}/{sheet_name}/{phase}",
    title="Workflow Phase Artifact",
    annotations=READ_ONLY_RESOURCE,
    icons=WORKFLOW_ICONS,
    meta=_meta(category="workflow", sensitivity="read-only", stability="stable"),
)
def get_workflow_output(
    spreadsheet_id: str, sheet_name: str, phase: str
) -> str:
    """Access workflow phase outputs.

    Use `workflow://.../{phase}` for markdown and `workflow://.../{phase}.json`
    for structured JSON artifacts.
    """
    sid = extract_spreadsheet_id(spreadsheet_id)
    safe_name = f"{sid}_{sheet_name}".replace("/", "_").replace(" ", "_")
    if phase.endswith(".json"):
        output_file = settings.workflow_output_dir / safe_name / phase
    else:
        output_file = settings.workflow_output_dir / safe_name / f"{phase}.md"

    if output_file.exists():
        return output_file.read_text()
    return _json_error(
        "artifact_missing",
        f"No {phase} output found",
        details={"spreadsheet_id": sid, "sheet_name": sheet_name, "phase": phase},
    )


@mcp.resource(
    "workflow://runs",
    title="Workflow Runs",
    annotations=READ_ONLY_RESOURCE,
    icons=WORKFLOW_ICONS,
    meta=_meta(category="workflow", sensitivity="read-only", stability="stable"),
)
def get_workflow_runs_resource() -> str:
    """Expose known workflow runs and current state summaries."""
    return json.dumps({"runs": engine.list_workflows()}, ensure_ascii=False, indent=2)


@mcp.resource(
    "ops://summary",
    title="Operations Summary",
    annotations=OPS_RESOURCE,
    icons=OPS_ICONS,
    meta=_meta(category="ops", sensitivity="read-only", stability="stable"),
)
def get_ops_summary_resource() -> str:
    """Expose a machine-readable operations summary for transport and workflow state."""
    return json.dumps(_ops_summary(), ensure_ascii=False, indent=2)


@mcp.resource(
    "ops://provider-transport-log",
    title="Provider Transport Log",
    annotations=OPS_RESOURCE,
    icons=OPS_ICONS,
    meta=_meta(category="ops", sensitivity="read-only", stability="stable"),
)
def get_provider_transport_log_resource() -> str:
    """Expose structured provider transport logs for live adapter HTTP calls."""
    log_path = ProviderTransport.log_path()
    if log_path.exists():
        return log_path.read_text()
    return ""


@mcp.resource(
    "ops://workflow-execution/{run_id}",
    title="Workflow Execution Transport Snapshot",
    annotations=OPS_RESOURCE,
    icons=OPS_ICONS,
    meta=_meta(category="ops", sensitivity="read-only", stability="stable"),
)
def get_workflow_execution_transport_resource(run_id: str) -> str:
    """Expose filtered provider transport events for the latest execution event."""
    try:
        return json.dumps(_get_execution_transport_snapshot(run_id), ensure_ascii=False, indent=2)
    except ValueError as exc:
        return _json_error(
            "execution_transport_not_found",
            str(exc),
            details={"run_id": run_id},
        )


@mcp.resource(
    "ops://workflow-execution/{run_id}/{request_id}",
    title="Workflow Execution Request Transport Snapshot",
    annotations=OPS_RESOURCE,
    icons=OPS_ICONS,
    meta=_meta(category="ops", sensitivity="read-only", stability="stable"),
)
def get_workflow_execution_transport_request_resource(run_id: str, request_id: str) -> str:
    """Expose filtered provider transport events for a specific workflow request_id."""
    try:
        return json.dumps(
            _get_execution_transport_snapshot(run_id, request_id),
            ensure_ascii=False,
            indent=2,
        )
    except ValueError as exc:
        return _json_error(
            "execution_transport_not_found",
            str(exc),
            details={"run_id": run_id, "request_id": request_id},
        )


@mcp.resource(
    "execution://provider-presets",
    title="Provider Presets",
    annotations=READ_ONLY_RESOURCE,
    icons=WORKFLOW_ICONS,
    meta=_meta(category="execution", sensitivity="read-only", stability="stable"),
)
def get_provider_presets_resource() -> str:
    """Expose provider presets for all execution adapters."""
    return json.dumps(
        {"providers": list_execution_adapter_presets()},
        ensure_ascii=False,
        indent=2,
        )


@mcp.resource(
    "execution://policy",
    title="Live Execution Policy",
    annotations=OPS_RESOURCE,
    icons=OPS_ICONS,
    meta=_meta(category="execution", sensitivity="read-only", stability="stable"),
)
def get_live_execution_policy_resource() -> str:
    """Expose the current server-side guardrails for live provider execution."""
    return json.dumps(get_live_execution_policy_metadata(), ensure_ascii=False, indent=2)


@mcp.resource(
    "execution://provider-presets/{adapter}",
    title="Provider Preset For Adapter",
    annotations=READ_ONLY_RESOURCE,
    icons=WORKFLOW_ICONS,
    meta=_meta(category="execution", sensitivity="read-only", stability="stable"),
)
def get_provider_preset_resource(adapter: str) -> str:
    """Expose provider presets for a single execution adapter."""
    try:
        return json.dumps(
            get_execution_adapter_presets(adapter),
            ensure_ascii=False,
            indent=2,
        )
    except ValueError as exc:
        return _json_error(
            "unknown_execution_adapter",
            str(exc),
            details={"adapter": adapter},
        )


@mcp.resource(
    "workflow://{spreadsheet_id}/{sheet_name}/audit",
    title="Workflow Audit Log",
    annotations=OPS_RESOURCE,
    icons=OPS_ICONS,
    meta=_meta(category="workflow", sensitivity="read-only", stability="stable"),
)
def get_workflow_audit_log(spreadsheet_id: str, sheet_name: str) -> str:
    """Access the JSONL audit trail for a workflow."""
    sid = extract_spreadsheet_id(spreadsheet_id)
    audit_file = engine.get_audit_log_path(sid, sheet_name)
    if audit_file.exists():
        return audit_file.read_text()
    return _json_error(
        "artifact_missing",
        "No workflow audit log found",
        details={"spreadsheet_id": sid, "sheet_name": sheet_name, "phase": "audit"},
    )


@mcp.resource(
    "execution://capabilities",
    title="Execution Adapter Capabilities",
    annotations=READ_ONLY_RESOURCE,
    icons=WORKFLOW_ICONS,
    meta=_meta(category="execution", sensitivity="read-only", stability="stable"),
)
def get_execution_capabilities() -> str:
    """Expose execution adapter capability metadata as a resource."""
    return json.dumps(
        {
            "default_adapter": "filesystem-worklog",
            "adapters": list_execution_adapters(),
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.resource(
    "transport://auth",
    title="Transport Auth Metadata",
    annotations=OPS_RESOURCE,
    icons=OPS_ICONS,
    meta=_meta(category="ops", sensitivity="read-only", stability="stable"),
)
def get_transport_auth_resource() -> str:
    """Expose streamable-http transport auth metadata."""
    return json.dumps(_transport_auth_metadata(), ensure_ascii=False, indent=2)


@mcp.resource(
    "execution://capabilities/{adapter}",
    title="Execution Adapter Capability",
    annotations=READ_ONLY_RESOURCE,
    icons=WORKFLOW_ICONS,
    meta=_meta(category="execution", sensitivity="read-only", stability="stable"),
)
def get_execution_adapter_capability_resource(adapter: str) -> str:
    """Expose capability metadata for a single execution adapter."""
    try:
        return json.dumps(
            get_execution_adapter_metadata(adapter),
            ensure_ascii=False,
            indent=2,
        )
    except ValueError as exc:
        return _json_error(
            "unknown_execution_adapter",
            str(exc),
            details={"adapter": adapter},
        )


@mcp.resource(
    "execution://provider-config/schema",
    title="Provider Config Schema Catalog",
    annotations=READ_ONLY_RESOURCE,
    icons=WORKFLOW_ICONS,
    meta=_meta(category="execution", sensitivity="read-only", stability="stable"),
)
def get_provider_config_schema() -> str:
    """Expose provider config contract and adapter-specific schema metadata."""
    base_schema = {
        "type": "object",
        "required": ["provider"],
        "properties": {
            "provider": {"type": "string"},
            "mode": {"type": "string", "enum": ["draft", "live"], "default": "draft"},
            "target": {"type": "string"},
            "project": {"type": "string"},
            "repository": {"type": "string"},
            "team": {"type": "string"},
            "base_url": {"type": "string"},
            "token_env_var": {"type": "string"},
            "additional": {"type": "object", "additionalProperties": {"type": "string"}},
        },
    }
    adapters = list_execution_adapters()
    return json.dumps(
        {
            "base_schema": base_schema,
            "adapters": {
                item["name"]: item["provider_config_schema"] for item in adapters
            },
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.resource(
    "execution://provider-config/{adapter}",
    title="Provider Config Schema",
    annotations=READ_ONLY_RESOURCE,
    icons=WORKFLOW_ICONS,
    meta=_meta(category="execution", sensitivity="read-only", stability="stable"),
)
def get_provider_config_schema_for_adapter(adapter: str) -> str:
    """Expose provider config schema for a single execution adapter."""
    try:
        metadata = get_execution_adapter_metadata(adapter)
    except ValueError as exc:
        return _json_error(
            "unknown_execution_adapter",
            str(exc),
            details={"adapter": adapter},
        )
    return json.dumps(metadata["provider_config_schema"], ensure_ascii=False, indent=2)


# ===========================================================================
# MCP PROMPTS
# ===========================================================================


@mcp.prompt(title="Spec Workflow", icons=WORKFLOW_ICONS)
def spec_workflow(spreadsheet_url: str, task_description: str = "") -> str:
    """Full spec-driven workflow: Research -> Plan -> Execute -> Verify."""
    return f"""You are executing a spec-driven development workflow.

**Spreadsheet**: {spreadsheet_url}
**Task**: {task_description}

## Step 0: DISCOVER
If sheet names may be unreliable, call `preview_spec_selection("{spreadsheet_url}")` first.
Review candidate ranking, ambiguity flags, and matched header groups before
choosing a canonical spec.
Then call `list_sheets("{spreadsheet_url}")` and
`discover_structure(spreadsheet_url, sheet_name)` for the selected candidate.
Do NOT assume tab names or column meanings without preview/structure evidence.

## Step 0.5: SELECT
If `preview_spec_selection()` reports ambiguity:
- pass `sheet_name` explicitly, or
- call `preview_spec_selection(..., validation_profile="strict_en")`,
  `strict_ja`, or custom `validation_profile_config`
- only call `read_spec()` when the canonical spec choice is clear

Call `read_spec("{spreadsheet_url}", sheet_name)` after the selection is clear.

## Phase 1: RESEARCH
Call `workflow_research(spreadsheet_url, sheet_name)`.
Analyze every column and every item faithfully.

## Phase 2: PLAN
Call `workflow_plan(spreadsheet_url, sheet_name)`.
Create implementation tasks from the actual spec data.

## Phase 3: EXECUTE
Before execution, inspect adapter metadata:
- `list_execution_adapter_capabilities()`
- `get_execution_adapter_capability(adapter)`
- `get_provider_preset(adapter)`
- `get_live_execution_policy()`

Prefer `workflow_execute(..., execution_mode="draft")` first.
Only use `execution_mode="live"` when the user explicitly wants provider side effects
and the target repo/team/project is allowed by policy.

## Phase 4: VERIFY
Call `workflow_verify(spreadsheet_url, sheet_name)`.
Cross-reference every spec item against implementation.

**Important:**
- The spec may contain Japanese and English mixed content
- ALL columns are preserved - check discover_structure output
- Prefer `preview_spec_selection()` before `read_spec()` when workbook selection is uncertain
- Use `workflow_status()` to check progress
- Use `workflow_reset()` to start over
- For remote/provider execution, prefer machine-readable resources over guessing config
"""


@mcp.prompt(title="Spec Review", icons=SHEET_ICONS)
def spec_review(spreadsheet_url: str, sheet_name: str) -> str:
    """Quick spec review - discover structure then summarize."""
    return f"""Review the spec sheet structure and content.

1. If the workbook may contain multiple plausible spec sheets, call
   `preview_spec_selection("{spreadsheet_url}")` first
2. Call `discover_structure("{spreadsheet_url}", "{sheet_name}")`
3. Call `read_spec("{spreadsheet_url}", "{sheet_name}")`
4. Summarize ALL columns found and their purpose
5. List every spec item with all its field values
6. Highlight complex items or dependencies
7. Do not propose live execution until adapter capabilities and policy are checked
"""


@mcp.prompt(title="Spec Compare", icons=SHEET_ICONS)
def spec_compare(spreadsheet_url: str) -> str:
    """Compare all spec sheets for cross-dependencies."""
    return f"""Analyze all sheets in the spreadsheet.

1. Call `get_spec_summary("{spreadsheet_url}")`
2. Call `preview_spec_selection("{spreadsheet_url}")` to inspect candidate ranking
3. For each plausible sheet, call `discover_structure()` to see column layouts
4. Compare column structures across sheets
5. Identify shared patterns, canonical-spec candidates, and cross-dependencies
"""


# ===========================================================================
# Entry point
# ===========================================================================


def main():
    transport = settings.mcp_transport
    if len(sys.argv) > 1:
        transport = sys.argv[1]

    if transport == "streamable-http":
        app = build_streamable_http_app()
        uvicorn.run(
            app,
            host=settings.mcp_host,
            port=settings.mcp_port,
        )
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
