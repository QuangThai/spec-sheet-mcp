import json
import os

import pytest

from spec_sheet_mcp.sheets.reader import extract_gid
from spec_sheet_mcp.spec_sources.google_sheets import GoogleSheetsSpecSource


def _require_env(*names: str) -> tuple[str, ...]:
    values = []
    missing = []
    for name in names:
        value = os.getenv(name)
        if value:
            values.append(value)
        else:
            missing.append(name)

    if missing:
        pytest.skip(f"missing live integration env vars: {', '.join(missing)}")
    return tuple(values)


def _require_public_gid_url() -> str:
    gid_url = os.getenv("SPEC_SHEET_MCP_PUBLIC_GID_URL")
    if gid_url:
        return gid_url

    fallback_url = os.getenv("SPEC_SHEET_MCP_PUBLIC_SHEET_URL")
    if fallback_url and extract_gid(fallback_url):
        return fallback_url

    pytest.skip(
        "missing live integration env var: SPEC_SHEET_MCP_PUBLIC_GID_URL "
        "(or provide SPEC_SHEET_MCP_PUBLIC_SHEET_URL with gid in the URL)"
    )


@pytest.mark.live_integration
def test_live_public_google_sheet_source_loads():
    spreadsheet_url, sheet_name = _require_env(
        "SPEC_SHEET_MCP_PUBLIC_SHEET_URL",
        "SPEC_SHEET_MCP_PUBLIC_SHEET_NAME",
    )

    loaded = GoogleSheetsSpecSource(spreadsheet_url, sheet_name=sheet_name).load()

    assert loaded.spec.sheet_name == sheet_name
    assert loaded.spec.headers
    assert loaded.spec.column_count > 0
    assert loaded.source.access_mode in {"authenticated", "public_fallback"}
    assert len(loaded.spec.items) > 0


@pytest.mark.live_integration
def test_live_public_google_sheet_source_loads_from_gid_url_without_sheet_name():
    spreadsheet_url = _require_public_gid_url()

    loaded = GoogleSheetsSpecSource(spreadsheet_url).load()

    assert loaded.spec.sheet_name
    assert loaded.spec.sheet_name.startswith("gid_")
    assert loaded.spec.headers
    assert loaded.spec.column_count > 0
    assert loaded.source.access_mode == "public_fallback"
    assert len(loaded.spec.items) > 0


@pytest.mark.live_integration
def test_live_private_google_sheet_source_loads():
    spreadsheet_url, sheet_name = _require_env(
        "SPEC_SHEET_MCP_PRIVATE_SHEET_URL",
        "SPEC_SHEET_MCP_PRIVATE_SHEET_NAME",
    )

    loaded = GoogleSheetsSpecSource(spreadsheet_url, sheet_name=sheet_name).load()

    assert loaded.spec.sheet_name == sheet_name
    assert loaded.spec.headers
    assert loaded.spec.column_count > 0
    assert len(loaded.spec.items) > 0


@pytest.mark.live_integration
def test_live_public_workflow_research_contract():
    spreadsheet_url, sheet_name = _require_env(
        "SPEC_SHEET_MCP_PUBLIC_SHEET_URL",
        "SPEC_SHEET_MCP_PUBLIC_SHEET_NAME",
    )

    from spec_sheet_mcp import server

    server._invalidate_cache(spreadsheet_url, sheet_name)
    payload = json.loads(server.workflow_research(spreadsheet_url, sheet_name))

    assert payload["status"] == "research_complete"
    assert payload["report"]["sheet_name"] == sheet_name
    assert payload["report"]["headers"]
    assert payload["items_analyzed"] > 0
    assert os.path.exists(payload["artifact_path"])
    assert os.path.exists(payload["artifact_json_path"])


@pytest.mark.live_integration
def test_live_github_issue_creation():
    if os.getenv("SPEC_SHEET_MCP_ENABLE_GITHUB_LIVE_TEST") != "1":
        pytest.skip("set SPEC_SHEET_MCP_ENABLE_GITHUB_LIVE_TEST=1 to enable live GitHub mutation test")

    repository, token = _require_env(
        "SPEC_SHEET_MCP_GITHUB_TEST_REPOSITORY",
        "GITHUB_TOKEN",
    )
    os.environ["GITHUB_TOKEN"] = token

    from spec_sheet_mcp.sheets.models import SpecItem, SpecSheet
    from spec_sheet_mcp.workflow.executor import apply_execution_adapter, build_execution_report
    from spec_sheet_mcp.workflow.models import WorkflowContext

    spec = SpecSheet(
        sheet_name="GitHubLive",
        headers=["No", "Item Name", "Type"],
        items=[
            SpecItem(
                row_index=1,
                fields={
                    "No": "1",
                    "Item Name": "spec-sheet-mcp live test issue",
                    "Type": "feature",
                },
            )
        ],
        column_count=3,
        detected_language="en",
    )
    ctx = WorkflowContext(
        spreadsheet_url="live-test",
        sheet_name="GitHubLive",
    )
    report = build_execution_report(spec, "live plan")
    updated = apply_execution_adapter(
        ctx,
        report,
        ".workflow/live-tests",
        adapter_name="github-issues",
        execution_mode="live",
        provider_config={
            "provider": "github-issues",
            "mode": "live",
            "repository": repository,
            "token_env_var": "GITHUB_TOKEN",
        },
    )

    assert updated.work_items[0].status == "created"
    assert updated.work_items[0].external_id is not None


@pytest.mark.live_integration
def test_live_linear_issue_creation():
    if os.getenv("SPEC_SHEET_MCP_ENABLE_LINEAR_LIVE_TEST") != "1":
        pytest.skip("set SPEC_SHEET_MCP_ENABLE_LINEAR_LIVE_TEST=1 to enable live Linear mutation test")

    team, token = _require_env(
        "SPEC_SHEET_MCP_LINEAR_TEST_TEAM",
        "LINEAR_API_KEY",
    )
    os.environ["LINEAR_API_KEY"] = token

    from spec_sheet_mcp.sheets.models import SpecItem, SpecSheet
    from spec_sheet_mcp.workflow.executor import apply_execution_adapter, build_execution_report
    from spec_sheet_mcp.workflow.models import WorkflowContext

    spec = SpecSheet(
        sheet_name="LinearLive",
        headers=["No", "Item Name", "Type"],
        items=[
            SpecItem(
                row_index=1,
                fields={
                    "No": "1",
                    "Item Name": "spec-sheet-mcp live linear issue",
                    "Type": "feature",
                },
            )
        ],
        column_count=3,
        detected_language="en",
    )
    ctx = WorkflowContext(
        spreadsheet_url="live-test",
        sheet_name="LinearLive",
    )
    report = build_execution_report(spec, "live plan")
    updated = apply_execution_adapter(
        ctx,
        report,
        ".workflow/live-tests",
        adapter_name="linear",
        execution_mode="live",
        provider_config={
            "provider": "linear",
            "mode": "live",
            "team": team,
            "token_env_var": "LINEAR_API_KEY",
        },
    )

    assert updated.work_items[0].status == "created"
    assert updated.work_items[0].external_id is not None


@pytest.mark.live_integration
def test_live_jira_issue_creation():
    if os.getenv("SPEC_SHEET_MCP_ENABLE_JIRA_LIVE_TEST") != "1":
        pytest.skip("set SPEC_SHEET_MCP_ENABLE_JIRA_LIVE_TEST=1 to enable live Jira mutation test")

    base_url, project, token = _require_env(
        "SPEC_SHEET_MCP_JIRA_BASE_URL",
        "SPEC_SHEET_MCP_JIRA_TEST_PROJECT",
        "JIRA_API_TOKEN",
    )
    os.environ["JIRA_API_TOKEN"] = token

    from spec_sheet_mcp.sheets.models import SpecItem, SpecSheet
    from spec_sheet_mcp.workflow.executor import apply_execution_adapter, build_execution_report
    from spec_sheet_mcp.workflow.models import WorkflowContext

    spec = SpecSheet(
        sheet_name="JiraLive",
        headers=["No", "Item Name", "Type"],
        items=[
            SpecItem(
                row_index=1,
                fields={
                    "No": "1",
                    "Item Name": "spec-sheet-mcp live jira issue",
                    "Type": "feature",
                },
            )
        ],
        column_count=3,
        detected_language="en",
    )
    ctx = WorkflowContext(
        spreadsheet_url="live-test",
        sheet_name="JiraLive",
    )
    report = build_execution_report(spec, "live plan")
    updated = apply_execution_adapter(
        ctx,
        report,
        ".workflow/live-tests",
        adapter_name="jira",
        execution_mode="live",
        provider_config={
            "provider": "jira",
            "mode": "live",
            "project": project,
            "base_url": base_url,
            "token_env_var": "JIRA_API_TOKEN",
        },
    )

    assert updated.work_items[0].status == "created"
    assert updated.work_items[0].external_id is not None
