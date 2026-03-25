import importlib
import json

from spec_sheet_mcp.sheets.models import SpecItem, SpecSheet
from spec_sheet_mcp.workflow.models import WorkflowContext, WorkflowState


def test_execution_adapter_capabilities_contract():
    server = importlib.import_module("spec_sheet_mcp.server")

    payload = json.loads(server.list_execution_adapter_capabilities())
    assert set(payload) == {"default_adapter", "adapters"}
    assert payload["default_adapter"] == "filesystem-worklog"
    assert all(
        set(adapter) == {
            "name",
            "description",
            "category",
            "supports_live_execution",
            "supported_profiles",
            "output_formats",
            "supported_execution_modes",
            "recommended_execution_mode",
            "requires_provider_config",
            "draft_behavior",
            "live_behavior",
            "runtime_options",
            "provider_config_schema",
        }
        for adapter in payload["adapters"]
    )


def test_execution_adapter_single_capability_contract():
    server = importlib.import_module("spec_sheet_mcp.server")

    payload = json.loads(server.get_execution_adapter_capability("github-issues"))
    assert payload["name"] == "github-issues"
    assert payload["category"] == "provider-work-items"
    assert payload["provider_config_schema"]["properties"]["provider"]["const"] == "github-issues"
    assert payload["provider_config_schema"]["required_by_mode"]["live"] == [
        "provider",
        "repository",
    ]


def test_jira_adapter_capability_contract():
    server = importlib.import_module("spec_sheet_mcp.server")

    payload = json.loads(server.get_execution_adapter_capability("jira"))
    assert payload["name"] == "jira"
    assert payload["category"] == "provider-work-items"
    assert payload["provider_config_schema"]["properties"]["provider"]["const"] == "jira"
    assert payload["provider_config_schema"]["required_by_mode"]["live"] == [
        "provider",
        "project",
        "base_url",
    ]


def test_transport_auth_configuration_contract():
    server = importlib.import_module("spec_sheet_mcp.server")

    payload = json.loads(server.get_transport_auth_configuration())
    assert set(payload) >= {
        "transport",
        "mcp_endpoint_path",
        "health_endpoint_path",
        "auth_mode",
        "required_scopes",
        "spec_compliance",
        "authorization_servers",
        "resource_server_url",
        "protected_resource_metadata_url",
        "notes",
    }


def test_workbook_summary_contract():
    server = importlib.import_module("spec_sheet_mcp.server")

    payload = json.loads(
        server.get_workbook_summary(
            "https://docs.google.com/spreadsheets/d/sheet-123/edit?gid=0#gid=0"
        )
    )

    if payload.get("status") == "error":
        assert payload["error_detail"]["code"] in {
            "workbook_summary_failed",
            "validation_profile_invalid",
        }
        return

    assert set(payload) == {
        "spreadsheet_id",
        "spreadsheet_title",
        "access_mode",
        "screen_count",
        "validation_profile",
        "validation_profile_description",
        "confidence_counts",
        "screens",
        "warnings",
    }


def test_workbook_research_contract():
    server = importlib.import_module("spec_sheet_mcp.server")

    payload = json.loads(
        server.workflow_research_workbook(
            "https://docs.google.com/spreadsheets/d/sheet-123/edit?gid=0#gid=0"
        )
    )

    if payload.get("status") == "error":
        assert payload["error_detail"]["code"] in {
            "workbook_research_failed",
            "validation_profile_invalid",
        }
        return

    assert set(payload) == {
        "status",
        "run_id",
        "request_id",
        "screen_count",
        "report",
        "artifact_path",
        "artifact_json_path",
        "audit_log_path",
        "validation_profile",
        "output_preview",
        "next_step",
    }
    assert payload["status"] == "workbook_research_complete"
    assert set(payload["report"]) == {
        "spreadsheet_id",
        "spreadsheet_title",
        "access_mode",
        "screen_count",
        "validation_profile",
        "focus_area",
        "screens",
        "navigation_links",
        "root_screen_candidates",
        "hub_screen_candidates",
        "findings",
        "technical_considerations",
        "warnings",
    }


def test_workbook_discussion_contract():
    server = importlib.import_module("spec_sheet_mcp.server")

    payload = json.loads(
        server.workflow_discuss_workbook(
            "https://docs.google.com/spreadsheets/d/sheet-123/edit?gid=0#gid=0"
        )
    )

    if payload.get("status") == "error":
        assert payload["error_detail"]["code"] in {
            "workbook_discussion_failed",
            "validation_profile_invalid",
        }
        return

    assert set(payload) == {
        "status",
        "run_id",
        "request_id",
        "report",
        "artifact_path",
        "artifact_json_path",
        "audit_log_path",
        "validation_profile",
        "output_preview",
        "next_step",
    }
    assert set(payload["report"]) == {
        "spreadsheet_id",
        "spreadsheet_title",
        "validation_profile",
        "selected_screens",
        "decisions",
        "assumptions",
        "open_questions",
        "ambiguities",
        "recommended_next_step",
    }


def test_workflow_next_action_contract():
    server = importlib.import_module("spec_sheet_mcp.server")
    payload = json.loads(server.get_workflow_next_action("sheet-url"))
    assert set(payload) >= {
        "scope",
        "target",
        "recommended_tool",
        "reason",
        "missing_artifacts",
        "spreadsheet_url",
    }


def test_ops_summary_contract():
    server = importlib.import_module("spec_sheet_mcp.server")

    payload = json.loads(server.get_ops_summary())
    assert set(payload) == {
        "status",
        "server_name",
        "workflow_output_dir",
        "transport",
        "workflow_runs",
        "execution_adapters",
        "provider_presets",
        "live_execution_policy",
        "provider_transport_logs",
        "retention",
        "resource_endpoints",
    }
    assert set(payload["workflow_runs"]) == {"count", "states", "runs"}
    assert set(payload["execution_adapters"]) == {
        "default_adapter",
        "count",
        "live_adapters",
        "adapters",
    }
    assert set(payload["provider_presets"]) == {"count", "providers"}
    assert set(payload["live_execution_policy"]) == {"mode", "allowlists", "notes"}
    assert set(payload["provider_transport_logs"]) == {"path", "exists", "event_count", "max_events"}
    assert set(payload["retention"]) == {
        "workflow_audit_log_max_events",
        "provider_transport_log_max_events",
    }


def test_workflow_runs_contract():
    server = importlib.import_module("spec_sheet_mcp.server")

    payload = json.loads(server.list_workflow_runs())
    assert set(payload) == {"runs"}


def test_execution_transport_events_not_found_contract():
    server = importlib.import_module("spec_sheet_mcp.server")

    payload = json.loads(server.get_execution_transport_events("missing-run"))
    assert payload["status"] == "error"
    assert payload["error_detail"]["code"] == "execution_transport_not_found"


def test_provider_presets_contract():
    server = importlib.import_module("spec_sheet_mcp.server")

    payload = json.loads(server.list_provider_presets())
    assert set(payload) == {"providers"}


def test_live_execution_policy_contract():
    server = importlib.import_module("spec_sheet_mcp.server")

    payload = json.loads(server.get_live_execution_policy())
    assert set(payload) == {"mode", "allowlists", "notes"}
    assert set(payload["allowlists"]) == {
        "github_repositories",
        "linear_teams",
        "jira_projects",
        "base_urls",
    }


def test_error_contract_for_missing_research(monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    monkeypatch.setattr(server.engine, "load_context", lambda url, sheet_name: None)

    payload = json.loads(server.workflow_plan("sheet-url", "Spec"))
    assert payload["status"] == "error"
    assert isinstance(payload["error"], str)
    assert set(payload["error_detail"]) == {"code", "message", "retryable", "details"}
    assert payload["error_detail"]["code"] == "research_missing"
    assert payload["error_detail"]["retryable"] is False


def test_workflow_execute_contract_shape(tmp_path, monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    monkeypatch.setattr(server.engine, "output_dir", tmp_path)

    spec = SpecSheet(
        sheet_name="Spec",
        headers=["No", "Item Name", "Type"],
        items=[
            SpecItem(
                row_index=1,
                fields={"No": "1", "Item Name": "Search", "Type": "feature"},
            )
        ],
        column_count=3,
        detected_language="en",
    )
    ctx = WorkflowContext(
        spreadsheet_url="https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms/edit",
        sheet_name="Spec",
        state=WorkflowState.PLANNING,
        plan_output="mock plan",
    )

    monkeypatch.setattr(server, "_get_spec", lambda url, sheet_name, validation_profile=None: spec)
    monkeypatch.setattr(server.engine, "load_context", lambda url, sheet_name: ctx)
    monkeypatch.setattr(server.engine, "save_context", lambda ctx: None)

    payload = json.loads(
        server.workflow_execute(
            ctx.spreadsheet_url,
            "Spec",
            adapter="github-issues",
            profile="owner/repo",
        )
    )
    assert set(payload) == {
        "status",
        "state",
        "run_id",
        "request_id",
        "step",
        "adapter",
        "profile",
        "execution_mode",
        "provider_config",
        "provider_request_ids",
        "report",
        "artifact_path",
        "artifact_json_path",
        "audit_log_path",
        "validation_profile",
        "output_preview",
        "next_step",
    }
    assert payload["status"] == "execution_complete"
    assert payload["adapter"] == "github-issues"
    assert set(payload["report"]) >= {
        "sheet_name",
        "mode",
        "adapter",
        "profile",
        "tasks",
        "notes",
        "work_items",
    }
