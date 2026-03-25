import json
import tempfile
from pathlib import Path

import httpx

from spec_sheet_mcp.sheets.models import SpecItem, SpecSheet
from spec_sheet_mcp.workflow.engine import WorkflowEngine
from spec_sheet_mcp.workflow.executor import (
    apply_execution_adapter,
    build_execution_report,
    generate_execution_output,
)
from spec_sheet_mcp.workflow.models import WorkflowContext, WorkflowState
from spec_sheet_mcp.workflow.planner import generate_plan_output
from spec_sheet_mcp.workflow.research import generate_research_output
from spec_sheet_mcp.workflow.verifier import build_verification_report, generate_verification_output
from spec_sheet_mcp.workflow.work_items import build_work_item_plan


def _sample_spec() -> SpecSheet:
    return SpecSheet(
        sheet_name="Test_A001",
        headers=["No", "Item Name", "Type", "Display Conditions", "Actions"],
        header_row_index=0,
        column_count=5,
        detected_language="en",
        items=[
            SpecItem(
                row_index=1,
                fields={
                    "No": "1",
                    "Item Name": "Popular Video Ranking",
                    "Type": "text",
                    "Display Conditions": "Display the text 'Popular Video Ranking (Last 30 Days)'",
                },
            ),
            SpecItem(
                row_index=2,
                fields={
                    "No": "2",
                    "Item Name": "Video Sort Order",
                    "Type": "card",
                    "Display Conditions": "Sort by click count descending",
                },
            ),
            SpecItem(
                row_index=3,
                fields={
                    "No": "3",
                    "Item Name": "Side Menu",
                    "Type": "button",
                    "Actions": "Navigate to menu",
                },
            ),
        ],
    )


def test_research_output():
    spec = _sample_spec()
    output = generate_research_output(spec)
    assert "# Research: Test_A001" in output
    assert "Popular Video Ranking" in output
    assert "Data rows**: 3" in output


def test_research_with_focus():
    spec = _sample_spec()
    output = generate_research_output(spec, focus_area="ranking")
    assert "Focus Area: ranking" in output
    assert "Popular Video Ranking" in output


def test_plan_output():
    spec = _sample_spec()
    research = generate_research_output(spec)
    output = generate_plan_output(spec, research)
    assert "# Implementation Plan" in output
    assert "Task" in output
    assert "Video Sort Order" in output


def test_plan_shows_all_columns():
    spec = _sample_spec()
    output = generate_plan_output(spec, "mock research")
    assert "Column Mapping" in output
    for header in spec.headers:
        assert header in output


def test_execution_output():
    spec = _sample_spec()
    output = generate_execution_output(spec, "mock plan")
    assert "# Execution Report" in output
    assert "Popular Video Ranking" in output


def test_execution_single_step():
    spec = _sample_spec()
    output = generate_execution_output(spec, "mock plan", step=1)
    assert "Row 1" in output
    assert "Popular Video Ranking" in output


def test_verification_output():
    spec = _sample_spec()
    execution = "Implementation of Popular Video Ranking and Video Sort Order."
    output = generate_verification_output(spec, execution)
    assert "# Verification Report" in output
    assert "PASS" in output or "FAIL" in output
    assert "Summary" in output


def test_execution_and_verification_skip_note_rows():
    spec = SpecSheet(
        sheet_name="Test_A001",
        headers=["No", "Item Name", "Type"],
        header_row_index=0,
        column_count=3,
        detected_language="en",
        items=[
            SpecItem(row_index=1, fields={"No": "1", "Item Name": "Search", "Type": "feature"}),
            SpecItem(
                row_index=2,
                fields={"No": "other", "Item Name": "Misc instruction", "Type": "note"},
                kind="note",
                classification_reasons=[
                    "repeated_long_instruction_across_columns",
                    "non_element_identifier",
                ],
            ),
        ],
    )

    execution_report = build_execution_report(spec, "mock plan")
    assert len(execution_report.tasks) == 1
    assert execution_report.tasks[0].label == "Search"
    assert execution_report.skipped_notes == [
        {
            "row_index": 2,
            "label": "Misc instruction",
            "kind": "note",
            "classification_reasons": [
                "repeated_long_instruction_across_columns",
                "non_element_identifier",
            ],
        }
    ]

    verification_report = build_verification_report(spec, "Implemented Search")
    assert verification_report.summary.total_items == 1
    assert verification_report.summary.referenced_items == 1
    assert verification_report.summary.coverage_percent == 100.0
    assert verification_report.skipped_notes == execution_report.skipped_notes


def test_workflow_engine_state_machine():
    with tempfile.TemporaryDirectory() as tmpdir:
        eng = WorkflowEngine(output_dir=Path(tmpdir))
        ctx = WorkflowContext(
            spreadsheet_url="test-spreadsheet-id-12345",
            sheet_name="Test_A001",
        )
        assert ctx.state == WorkflowState.IDLE

        eng.transition(ctx, WorkflowState.RESEARCHING)
        assert ctx.state == WorkflowState.RESEARCHING

        eng.transition(ctx, WorkflowState.PLANNING)
        assert ctx.state == WorkflowState.PLANNING

        eng.transition(ctx, WorkflowState.EXECUTING)
        assert ctx.state == WorkflowState.EXECUTING

        eng.transition(ctx, WorkflowState.VERIFYING)
        assert ctx.state == WorkflowState.VERIFYING

        eng.transition(ctx, WorkflowState.COMPLETED)
        assert ctx.state == WorkflowState.COMPLETED


def test_workflow_engine_invalid_transition():
    with tempfile.TemporaryDirectory() as tmpdir:
        eng = WorkflowEngine(output_dir=Path(tmpdir))
        ctx = WorkflowContext(
            spreadsheet_url="test-spreadsheet-id-12345",
            sheet_name="Test_A001",
        )
        try:
            eng.transition(ctx, WorkflowState.VERIFYING)
            assert False, "Should have raised ValueError"
        except ValueError:
            pass


def test_workflow_save_and_load():
    with tempfile.TemporaryDirectory() as tmpdir:
        eng = WorkflowEngine(output_dir=Path(tmpdir))
        ctx = WorkflowContext(
            spreadsheet_url="test-spreadsheet-id-12345",
            sheet_name="Test_A001",
        )
        eng.transition(ctx, WorkflowState.RESEARCHING)
        ctx.research_output = "test research"
        eng.save_context(ctx)

        loaded = eng.load_context("test-spreadsheet-id-12345", "Test_A001")
        assert loaded is not None
        assert loaded.state == WorkflowState.RESEARCHING
        assert loaded.research_output == "test research"


def test_workflow_save_phase_output():
    with tempfile.TemporaryDirectory() as tmpdir:
        eng = WorkflowEngine(output_dir=Path(tmpdir))
        ctx = WorkflowContext(
            spreadsheet_url="test-spreadsheet-id-12345",
            sheet_name="Test_A001",
        )
        eng.transition(ctx, WorkflowState.RESEARCHING)
        path = eng.save_phase_output(ctx, "research", "# Research Content")
        assert path.exists()
        assert path.read_text() == "# Research Content"


def test_workflow_save_phase_artifacts():
    with tempfile.TemporaryDirectory() as tmpdir:
        eng = WorkflowEngine(output_dir=Path(tmpdir))
        ctx = WorkflowContext(
            spreadsheet_url="test-spreadsheet-id-12345",
            sheet_name="Test_A001",
        )
        eng.transition(ctx, WorkflowState.RESEARCHING)
        paths = eng.save_phase_artifacts(
            ctx,
            "research",
            "# Research Content",
            {"sheet_name": "Test_A001", "items": 3},
        )

        assert paths["markdown"].exists()
        assert paths["json"].exists()
        assert paths["markdown_latest"].read_text() == "# Research Content"
        assert '"sheet_name": "Test_A001"' in paths["json_latest"].read_text()


def test_workflow_append_audit_event():
    with tempfile.TemporaryDirectory() as tmpdir:
        eng = WorkflowEngine(output_dir=Path(tmpdir))
        ctx = WorkflowContext(
            spreadsheet_url="test-spreadsheet-id-12345",
            sheet_name="Test_A001",
        )

        audit_path = eng.append_audit_event(
            ctx,
            event_type="phase_completed",
            request_id="req_123",
            phase="research",
            details={"items_analyzed": 3},
        )

        lines = audit_path.read_text().strip().splitlines()
        assert len(lines) == 1
        payload = json.loads(lines[0])
        assert payload["run_id"] == ctx.run_id
        assert payload["request_id"] == "req_123"
        assert payload["phase"] == "research"
        assert payload["details"]["items_analyzed"] == 3


def test_workflow_append_audit_event_retention(monkeypatch):
    monkeypatch.setattr("spec_sheet_mcp.config.settings.workflow_audit_log_max_events", 2)
    with tempfile.TemporaryDirectory() as tmpdir:
        eng = WorkflowEngine(output_dir=Path(tmpdir))
        ctx = WorkflowContext(
            spreadsheet_url="test-spreadsheet-id-12345",
            sheet_name="Test_A001",
        )

        eng.append_audit_event(ctx, event_type="phase_completed", request_id="req_1", phase="research")
        eng.append_audit_event(ctx, event_type="phase_completed", request_id="req_2", phase="plan")
        audit_path = eng.append_audit_event(
            ctx,
            event_type="phase_completed",
            request_id="req_3",
            phase="execution",
        )

        lines = audit_path.read_text(encoding="utf-8").splitlines()
        assert len(lines) == 2
        payloads = [json.loads(line) for line in lines]
        assert [payload["request_id"] for payload in payloads] == ["req_2", "req_3"]


def test_apply_execution_adapter_creates_worklog():
    with tempfile.TemporaryDirectory() as tmpdir:
        ctx = WorkflowContext(
            spreadsheet_url="test-spreadsheet-id-12345",
            sheet_name="Test_A001",
        )
        report = build_execution_report(_sample_spec(), "mock plan")
        updated = apply_execution_adapter(
            ctx,
            report,
            tmpdir,
        )

        assert updated.adapter == "filesystem-worklog"
        assert updated.tasks[0].status == "prepared"
        assert updated.tasks[0].artifact_paths
        assert Path(updated.tasks[0].artifact_paths[0]).exists()


def test_build_work_item_plan():
    report = build_execution_report(_sample_spec(), "mock plan")
    plan = build_work_item_plan(report, profile="github")
    assert plan.sheet_name == "Test_A001"
    assert plan.profile == "github"
    assert plan.items[0].title == "Popular Video Ranking"
    assert plan.items[0].item_id == "row-1"


def test_apply_dry_run_work_items_adapter():
    with tempfile.TemporaryDirectory() as tmpdir:
        ctx = WorkflowContext(
            spreadsheet_url="test-spreadsheet-id-12345",
            sheet_name="Test_A001",
        )
        report = build_execution_report(_sample_spec(), "mock plan")
        updated = apply_execution_adapter(
            ctx,
            report,
            tmpdir,
            adapter_name="dry-run-work-items",
            profile="github",
        )

        assert updated.adapter == "dry-run-work-items"
        assert updated.work_items
        assert updated.work_items[0].provider == "dry-run-work-items"
        assert updated.work_items[0].status == "planned"
        assert Path(updated.work_items[0].artifact_paths[0]).exists()


def test_apply_github_issues_adapter():
    with tempfile.TemporaryDirectory() as tmpdir:
        ctx = WorkflowContext(
            spreadsheet_url="test-spreadsheet-id-12345",
            sheet_name="Test_A001",
        )
        report = build_execution_report(_sample_spec(), "mock plan")
        updated = apply_execution_adapter(
            ctx,
            report,
            tmpdir,
            adapter_name="github-issues",
            profile="owner/repo",
        )

        assert updated.adapter == "github-issues"
        assert updated.profile == "owner/repo"
        assert updated.tasks[0].status == "drafted"
        assert updated.work_items[0].provider == "github-issues"
        assert updated.work_items[0].status == "drafted"

        artifact_path = Path(updated.work_items[0].artifact_paths[0])
        payload = artifact_path.read_text()
        assert artifact_path.exists()
        assert '"title": "Popular Video Ranking"' in payload
        assert '"profile": "owner/repo"' in payload
        assert '"labels": [' in payload


def test_apply_linear_adapter():
    with tempfile.TemporaryDirectory() as tmpdir:
        ctx = WorkflowContext(
            spreadsheet_url="test-spreadsheet-id-12345",
            sheet_name="Test_A001",
        )
        report = build_execution_report(_sample_spec(), "mock plan")
        updated = apply_execution_adapter(
            ctx,
            report,
            tmpdir,
            adapter_name="linear",
            profile="ENG",
        )

        assert updated.adapter == "linear"
        assert updated.profile == "ENG"
        assert updated.tasks[0].status == "drafted"
        assert updated.work_items[0].provider == "linear"
        assert updated.work_items[0].status == "drafted"

        artifact_path = Path(updated.work_items[0].artifact_paths[0])
        payload = artifact_path.read_text()
        assert artifact_path.exists()
        assert '"team_key": "ENG"' in payload
        assert '"priority": 2' in payload


def test_apply_jira_adapter():
    with tempfile.TemporaryDirectory() as tmpdir:
        ctx = WorkflowContext(
            spreadsheet_url="test-spreadsheet-id-12345",
            sheet_name="Test_A001",
        )
        report = build_execution_report(_sample_spec(), "mock plan")
        updated = apply_execution_adapter(
            ctx,
            report,
            tmpdir,
            adapter_name="jira",
            profile="ENG",
        )

        assert updated.adapter == "jira"
        assert updated.profile == "ENG"
        assert updated.tasks[0].status == "drafted"
        assert updated.work_items[0].provider == "jira"
        assert updated.work_items[0].status == "drafted"

        artifact_path = Path(updated.work_items[0].artifact_paths[0])
        payload = artifact_path.read_text()
        assert artifact_path.exists()
        assert '"project_key": "ENG"' in payload
        assert '"issue_type": "Story"' in payload


def test_apply_execution_adapter_rejects_live_mode_for_draft_adapter():
    with tempfile.TemporaryDirectory() as tmpdir:
        ctx = WorkflowContext(
            spreadsheet_url="test-spreadsheet-id-12345",
            sheet_name="Test_A001",
        )
        report = build_execution_report(_sample_spec(), "mock plan")
        try:
            apply_execution_adapter(
                ctx,
                report,
                tmpdir,
                adapter_name="filesystem-worklog",
                execution_mode="live",
            )
            assert False, "Should raise ValueError"
        except ValueError as exc:
            assert "Execution mode 'live' is not supported" in str(exc)


def test_apply_github_issues_live_adapter(monkeypatch):
    with tempfile.TemporaryDirectory() as tmpdir:
        ctx = WorkflowContext(
            spreadsheet_url="test-spreadsheet-id-12345",
            sheet_name="Test_A001",
        )
        report = build_execution_report(_sample_spec(), "mock plan")

        class FakeClient:
            def __init__(self, *, timeout):
                assert timeout == 30.0

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def post(self, url, headers, json):
                class FakeResponse:
                    def raise_for_status(self):
                        return None

                    def json(self):
                        return {
                            "number": 42,
                            "title": json["title"],
                            "html_url": "https://github.com/owner/repo/issues/42",
                        }

                assert url == "https://api.github.com/repos/owner/repo/issues"
                assert headers["Authorization"] == "Bearer ghs_test"
                assert json["title"] in {
                    "Popular Video Ranking",
                    "Video Sort Order",
                    "Side Menu",
                }
                return FakeResponse()

        monkeypatch.setenv("GITHUB_TOKEN_TEST", "ghs_test")
        monkeypatch.setattr("spec_sheet_mcp.workflow.adapters.transport.httpx.Client", FakeClient)

        updated = apply_execution_adapter(
            ctx,
            report,
            tmpdir,
            adapter_name="github-issues",
            profile="owner/repo",
            execution_mode="live",
            provider_config={
                "provider": "github-issues",
                "mode": "live",
                "repository": "owner/repo",
                "token_env_var": "GITHUB_TOKEN_TEST",
            },
        )

        assert updated.adapter == "github-issues"
        assert updated.execution_mode == "live"
        assert updated.tasks[0].status == "created"
        assert updated.work_items[0].status == "created"
        assert updated.work_items[0].external_id == "42"
        assert updated.work_items[0].url == "https://github.com/owner/repo/issues/42"
        assert len(updated.work_items) == 3
        result_payload = json.loads(Path(updated.work_items[0].artifact_paths[0]).read_text())
        assert result_payload["number"] == 42


def test_apply_github_issues_live_adapter_retries(monkeypatch):
    with tempfile.TemporaryDirectory() as tmpdir:
        ctx = WorkflowContext(
            spreadsheet_url="test-spreadsheet-id-12345",
            sheet_name="Test_A001",
        )
        report = build_execution_report(_sample_spec(), "mock plan")
        calls = {"count": 0}

        class FakeClient:
            def __init__(self, *, timeout):
                assert timeout == 15.0

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def post(self, url, headers, json):
                calls["count"] += 1
                if calls["count"] == 1:
                    raise httpx.ReadTimeout("temporary timeout")

                class FakeResponse:
                    def raise_for_status(self):
                        return None

                    def json(self):
                        return {
                            "number": 99,
                            "title": json["title"],
                            "html_url": "https://github.com/owner/repo/issues/99",
                        }

                assert url == "https://api.github.com/repos/owner/repo/issues"
                assert headers["Authorization"] == "Bearer ghs_test"
                return FakeResponse()

        monkeypatch.setenv("GITHUB_TOKEN_TEST", "ghs_test")
        monkeypatch.setattr("spec_sheet_mcp.workflow.adapters.transport.httpx.Client", FakeClient)

        updated = apply_execution_adapter(
            ctx,
            report,
            tmpdir,
            adapter_name="github-issues",
            profile="owner/repo",
            execution_mode="live",
            provider_config={
                "provider": "github-issues",
                "mode": "live",
                "repository": "owner/repo",
                "token_env_var": "GITHUB_TOKEN_TEST",
                "additional": {
                    "timeout_seconds": "15",
                    "max_attempts": "2",
                    "backoff_seconds": "0",
                },
            },
        )

        assert calls["count"] == 4
        assert updated.work_items[0].external_id == "99"


def test_apply_execution_adapter_rejects_invalid_runtime_options():
    with tempfile.TemporaryDirectory() as tmpdir:
        ctx = WorkflowContext(
            spreadsheet_url="test-spreadsheet-id-12345",
            sheet_name="Test_A001",
        )
        report = build_execution_report(_sample_spec(), "mock plan")

        try:
            apply_execution_adapter(
                ctx,
                report,
                tmpdir,
                adapter_name="github-issues",
                profile="owner/repo",
                execution_mode="live",
                provider_config={
                    "provider": "github-issues",
                    "mode": "live",
                    "repository": "owner/repo",
                    "token_env_var": "GITHUB_TOKEN_TEST",
                    "additional": {
                        "max_attempts": "0",
                    },
                },
            )
            assert False, "Should raise ValueError"
        except ValueError as exc:
            assert "additional.max_attempts" in str(exc)


def test_apply_linear_live_adapter(monkeypatch):
    with tempfile.TemporaryDirectory() as tmpdir:
        ctx = WorkflowContext(
            spreadsheet_url="test-spreadsheet-id-12345",
            sheet_name="Test_A001",
        )
        report = build_execution_report(_sample_spec(), "mock plan")
        calls = {"count": 0}

        class FakeClient:
            def __init__(self, *, timeout):
                assert timeout == 30.0

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def post(self, url, headers, json):
                request_json = json

                class FakeResponse:
                    def raise_for_status(self):
                        return None

                    def json(self):
                        if "variables" not in request_json:
                            return {
                                "data": {
                                    "teams": {
                                        "nodes": [
                                            {"id": "team_123", "key": "ENG", "name": "Engineering"}
                                        ]
                                    }
                                }
                            }
                        return {
                            "data": {
                                "issueCreate": {
                                    "issue": {
                                        "identifier": "ENG-42",
                                        "title": request_json["variables"]["input"]["title"],
                                        "url": "https://linear.app/workspace/issue/ENG-42",
                                    }
                                }
                            }
                        }

                assert url == "https://api.linear.app/graphql"
                assert headers["Authorization"] == "lin_test"
                calls["count"] += 1
                return FakeResponse()

        monkeypatch.setenv("LINEAR_API_KEY_TEST", "lin_test")
        monkeypatch.setattr("spec_sheet_mcp.workflow.adapters.transport.httpx.Client", FakeClient)

        updated = apply_execution_adapter(
            ctx,
            report,
            tmpdir,
            adapter_name="linear",
            profile="ENG",
            execution_mode="live",
            provider_config={
                "provider": "linear",
                "mode": "live",
                "team": "ENG",
                "token_env_var": "LINEAR_API_KEY_TEST",
            },
        )

        assert updated.adapter == "linear"
        assert updated.execution_mode == "live"
        assert updated.tasks[0].status == "created"
        assert updated.work_items[0].status == "created"
        assert updated.work_items[0].external_id == "ENG-42"
        assert updated.work_items[0].url == "https://linear.app/workspace/issue/ENG-42"
        result_payload = json.loads(Path(updated.work_items[0].artifact_paths[0]).read_text())
        assert result_payload["data"]["issueCreate"]["issue"]["identifier"] == "ENG-42"


def test_apply_jira_live_adapter(monkeypatch):
    with tempfile.TemporaryDirectory() as tmpdir:
        ctx = WorkflowContext(
            spreadsheet_url="test-spreadsheet-id-12345",
            sheet_name="Test_A001",
        )
        report = build_execution_report(_sample_spec(), "mock plan")

        class FakeClient:
            def __init__(self, *, timeout):
                assert timeout == 30.0

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def post(self, url, headers, json):
                class FakeResponse:
                    def raise_for_status(self):
                        return None

                    def json(self):
                        return {
                            "id": "10001",
                            "key": "ENG-42",
                            "self": "https://example.atlassian.net/rest/api/3/issue/10001",
                        }

                assert url == "https://example.atlassian.net/rest/api/3/issue"
                assert headers["Authorization"].startswith("Bearer ")
                assert json["fields"]["project"]["key"] == "ENG"
                assert json["fields"]["issuetype"]["name"] == "Story"
                return FakeResponse()

        monkeypatch.setenv("JIRA_API_TOKEN_TEST", "jira_test")
        monkeypatch.setattr("spec_sheet_mcp.workflow.adapters.transport.httpx.Client", FakeClient)

        updated = apply_execution_adapter(
            ctx,
            report,
            tmpdir,
            adapter_name="jira",
            profile="ENG",
            execution_mode="live",
            provider_config={
                "provider": "jira",
                "mode": "live",
                "project": "ENG",
                "base_url": "https://example.atlassian.net",
                "token_env_var": "JIRA_API_TOKEN_TEST",
            },
        )

        assert updated.adapter == "jira"
        assert updated.execution_mode == "live"
        assert updated.tasks[0].status == "created"
        assert updated.work_items[0].status == "created"
        assert updated.work_items[0].external_id == "ENG-42"
        result_payload = json.loads(Path(updated.work_items[0].artifact_paths[0]).read_text())
        assert result_payload["key"] == "ENG-42"
