import importlib
import json

from spec_sheet_mcp.sheets.models import SpecItem, SpecSheet
from spec_sheet_mcp.workflow.adapters.transport import ProviderRuntimeOptions
from spec_sheet_mcp.workflow.models import WorkflowContext, WorkflowState


def test_server_module_imports():
    module = importlib.import_module("spec_sheet_mcp.server")
    assert hasattr(module, "mcp")
    assert callable(module.main)


def test_list_sheets_public_mode_warning(monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")

    def fail_info(url):
        raise RuntimeError("metadata unavailable")

    monkeypatch.setattr(server, "_try_get_spreadsheet_info", lambda url: None)

    payload = json.loads(
        server.list_sheets(
            "https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms/edit#gid=0"
        )
    )

    assert payload["sheets"] == []
    assert "warning" in payload
    assert "public sheet" in payload["warning"].lower()


def test_read_spec_public_mode_requires_sheet_hint(monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    monkeypatch.setattr(server, "_try_get_spreadsheet_info", lambda url: None)

    payload = json.loads(
        server.read_spec(
            "https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms/edit"
        )
    )

    assert "error" in payload
    assert "sheet_name" in payload["error"]
    assert payload["error_detail"]["code"] == "sheet_name_required"


def test_read_spec_auto_selects_best_sheet_when_sheet_name_missing(monkeypatch):
    from spec_sheet_mcp import server
    from spec_sheet_mcp.sheets.models import SpecItem, SpecSheet, SpreadsheetInfo
    from spec_sheet_mcp.spec_sources.models import LoadedSpec, SourceKind, SourceMetadata

    monkeypatch.setattr(
        server,
        "_try_get_spreadsheet_info",
        lambda url: SpreadsheetInfo(
            spreadsheet_id="sheet-123",
            title="Spec Book",
            sheets=["Overview", "Spec JA", "Notes"],
        ),
    )

    def fake_load(self):
        assert self.sheet_name is None
        return LoadedSpec(
            source=SourceMetadata(
                kind=SourceKind.GOOGLE_SHEET,
                identifier="sheet-123",
                title="Spec Book",
                location="https://docs.google.com/spreadsheets/d/sheet-123/edit",
                access_mode="authenticated",
            ),
            spec=SpecSheet(
                sheet_name="Spec JA",
                headers=["No", "項目名"],
                items=[SpecItem(row_index=1, fields={"No": "1", "項目名": "タイトル"})],
                column_count=2,
                detected_language="ja",
            ),
            metadata={
                "sheet_name": "Spec JA",
                "selection_mode": "policy_auto",
                "selection_report": {
                    "selected_sheet_name": "Spec JA",
                    "ambiguity_detected": False,
                },
            },
        )

    monkeypatch.setattr(server.GoogleSheetsSpecSource, "load", fake_load)

    payload = json.loads(server.read_spec("https://docs.google.com/spreadsheets/d/sheet-123/edit"))

    assert payload["spec"]["sheet_name"] == "Spec JA"
    assert payload["selection"]["selected_sheet_name"] == "Spec JA"


def test_read_spec_passes_validation_profile_for_auto_selection(monkeypatch):
    from spec_sheet_mcp import server
    from spec_sheet_mcp.sheets.models import SpecItem, SpecSheet, SpreadsheetInfo
    from spec_sheet_mcp.spec_sources.models import LoadedSpec, SourceKind, SourceMetadata

    monkeypatch.setattr(
        server,
        "_try_get_spreadsheet_info",
        lambda url: SpreadsheetInfo(
            spreadsheet_id="sheet-123",
            title="Spec Book",
            sheets=["Spec EN", "Spec JA"],
        ),
    )

    captured = {}

    def fake_init(self, spreadsheet_url, sheet_name=None, validation_profile=None):
        self.spreadsheet_url = spreadsheet_url
        self.sheet_name = sheet_name
        self.validation_profile = validation_profile
        captured["validation_profile"] = validation_profile

    def fake_load(self):
        return LoadedSpec(
            source=SourceMetadata(
                kind=SourceKind.GOOGLE_SHEET,
                identifier="sheet-123",
                title="Spec Book",
                location="https://docs.google.com/spreadsheets/d/sheet-123/edit",
                access_mode="authenticated",
            ),
            spec=SpecSheet(
                sheet_name="Spec EN",
                headers=["No", "Item Name"],
                items=[SpecItem(row_index=1, fields={"No": "1", "Item Name": "Title"})],
                column_count=2,
                detected_language="en",
            ),
            metadata={
                "sheet_name": "Spec EN",
                "selection_mode": "policy_auto",
                "selection_report": {
                    "selected_sheet_name": "Spec EN",
                    "ambiguity_detected": False,
                },
                "validation_profile": "strict_en",
            },
        )

    monkeypatch.setattr(server.GoogleSheetsSpecSource, "__init__", fake_init)
    monkeypatch.setattr(server.GoogleSheetsSpecSource, "load", fake_load)

    payload = json.loads(
        server.read_spec(
            "https://docs.google.com/spreadsheets/d/sheet-123/edit",
            validation_profile="strict_en",
        )
    )

    assert captured["validation_profile"] == "strict_en"
    assert payload["validation_profile"] == "strict_en"
    assert payload["spec"]["sheet_name"] == "Spec EN"


def test_read_spec_accepts_custom_validation_profile_config(monkeypatch):
    from spec_sheet_mcp import server
    from spec_sheet_mcp.sheets.models import SpecItem, SpecSheet, SpreadsheetInfo
    from spec_sheet_mcp.spec_sources.models import LoadedSpec, SourceKind, SourceMetadata

    monkeypatch.setattr(
        server,
        "_try_get_spreadsheet_info",
        lambda url: SpreadsheetInfo(
            spreadsheet_id="sheet-123",
            title="Spec Book",
            sheets=["Spec"],
        ),
    )

    captured = {}

    def fake_init(self, spreadsheet_url, sheet_name=None, validation_profile=None):
        self.spreadsheet_url = spreadsheet_url
        self.sheet_name = sheet_name
        self.validation_profile = validation_profile
        captured["validation_profile"] = validation_profile

    def fake_load(self):
        return LoadedSpec(
            source=SourceMetadata(
                kind=SourceKind.GOOGLE_SHEET,
                identifier="sheet-123",
                title="Spec Book",
                location="https://docs.google.com/spreadsheets/d/sheet-123/edit",
                access_mode="authenticated",
            ),
            spec=SpecSheet(
                sheet_name="Spec",
                headers=["No", "Item Name"],
                items=[SpecItem(row_index=1, fields={"No": "1", "Item Name": "Title"})],
                column_count=2,
                detected_language="en",
            ),
            metadata={
                "sheet_name": "Spec",
                "selection_mode": "policy_auto",
                "selection_report": {"selected_sheet_name": "Spec"},
                "validation_profile": "client_strict",
            },
        )

    monkeypatch.setattr(server.GoogleSheetsSpecSource, "__init__", fake_init)
    monkeypatch.setattr(server.GoogleSheetsSpecSource, "load", fake_load)

    payload = json.loads(
        server.read_spec(
            "https://docs.google.com/spreadsheets/d/sheet-123/edit",
            validation_profile_config={
                "name": "client_strict",
                "policy": {
                    "required_column_groups": ["item_name"],
                    "header_aliases": {"item_name": ["Item Name", "項目名"]},
                },
            },
        )
    )

    assert captured["validation_profile"]["name"] == "client_strict"
    assert payload["validation_profile"] == "client_strict"


def test_read_spec_rejects_both_validation_profile_inputs():
    from spec_sheet_mcp import server

    payload = json.loads(
        server.read_spec(
            "https://docs.google.com/spreadsheets/d/sheet-123/edit",
            validation_profile="strict_en",
            validation_profile_config={"name": "custom", "policy": {"header_aliases": {}}},
        )
    )

    assert payload["error_detail"]["code"] == "validation_profile_invalid"


def test_read_spec_returns_structured_error_for_ambiguous_auto_selection(monkeypatch):
    from spec_sheet_mcp import server
    from spec_sheet_mcp.sheets.models import SpreadsheetInfo
    from spec_sheet_mcp.spec_sources.models import (
        SpecCandidateAssessment,
        SpecSelectionReport,
    )
    from spec_sheet_mcp.spec_sources.selection import SpecSelectionError

    monkeypatch.setattr(
        server,
        "_try_get_spreadsheet_info",
        lambda url: SpreadsheetInfo(
            spreadsheet_id="sheet-123",
            title="Spec Book",
            sheets=["Spec EN", "Spec JA"],
        ),
    )

    def fake_load(self):
        raise SpecSelectionError(
            "spec_selection_ambiguous",
            "Automatic spec selection is ambiguous across multiple candidate sheets.",
            SpecSelectionReport(
                strategy="structure_and_alias_scoring",
                ambiguity_detected=True,
                ambiguity_reason="Multiple sheets look plausible.",
                candidates=[
                    SpecCandidateAssessment(
                        sheet_name="Spec EN",
                        score=16.0,
                        confidence="high",
                    ),
                    SpecCandidateAssessment(
                        sheet_name="Spec JA",
                        score=15.5,
                        confidence="high",
                    ),
                ],
            ),
        )

    monkeypatch.setattr(server.GoogleSheetsSpecSource, "load", fake_load)

    payload = json.loads(server.read_spec("https://docs.google.com/spreadsheets/d/sheet-123/edit"))

    assert payload["error_detail"]["code"] == "spec_selection_ambiguous"
    assert payload["error_detail"]["details"]["ambiguity_detected"] is True
    assert len(payload["error_detail"]["details"]["candidates"]) == 2


def test_read_spec_returns_structured_error_for_unknown_validation_profile(monkeypatch):
    from spec_sheet_mcp import server
    from spec_sheet_mcp.sheets.models import SpreadsheetInfo

    monkeypatch.setattr(
        server,
        "_try_get_spreadsheet_info",
        lambda url: SpreadsheetInfo(
            spreadsheet_id="sheet-123",
            title="Spec Book",
            sheets=["Spec EN", "Spec JA"],
        ),
    )

    payload = json.loads(
        server.read_spec(
            "https://docs.google.com/spreadsheets/d/sheet-123/edit",
            validation_profile="unknown_profile",
        )
    )

    assert payload["error_detail"]["code"] == "sheet_read_failed"
    assert payload["error_detail"]["details"]["validation_profile"] == "unknown_profile"


def test_read_spec_public_mode_with_explicit_sheet_name(monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    monkeypatch.setattr(server, "_try_get_spreadsheet_info", lambda url: None)
    monkeypatch.setattr(
        server,
        "_get_spec",
        lambda url, sheet_name, validation_profile=None: SpecSheet(
            sheet_name=sheet_name,
            headers=["No", "Item Name"],
            items=[SpecItem(row_index=1, fields={"No": "1", "Item Name": "Search"})],
            column_count=2,
            detected_language="en",
        ),
    )

    payload = json.loads(
        server.read_spec(
            "https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms/edit",
            sheet_name="Spec",
        )
    )

    assert payload["sheet_name"] == "Spec"
    assert payload["headers"] == ["No", "Item Name"]


def test_read_spec_public_mode_with_gid_hint(monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    monkeypatch.setattr(server, "_try_get_spreadsheet_info", lambda url: None)
    monkeypatch.setattr(
        server,
        "_get_spec",
        lambda url, sheet_name, validation_profile=None: SpecSheet(
            sheet_name=sheet_name,
            headers=["No", "Item Name"],
            items=[SpecItem(row_index=1, fields={"No": "1", "Item Name": "Search"})],
            column_count=2,
            detected_language="en",
        ),
    )

    payload = json.loads(
        server.read_spec(
            "https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms/edit#gid=12345"
        )
    )

    assert payload["sheet_name"] == "gid_12345"
    assert payload["headers"] == ["No", "Item Name"]


def test_get_spec_summary_public_mode_warning(monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    monkeypatch.setattr(server, "_try_get_spreadsheet_info", lambda url: None)

    payload = json.loads(
        server.get_spec_summary(
            "https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms/edit#gid=0"
        )
    )

    assert payload["sheet_count"] == 0
    assert payload["sheets"] == []
    assert "warning" in payload
    assert "explicit sheet_name" in payload["warning"]


def test_workflow_research_returns_structured_report(monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    spec = SpecSheet(
        sheet_name="Spec",
        headers=["No", "Item Name"],
        items=[SpecItem(row_index=1, fields={"No": "1", "Item Name": "Search"})],
        column_count=2,
        detected_language="en",
    )

    monkeypatch.setattr(server, "_get_spec", lambda url, sheet_name, validation_profile=None: spec)
    monkeypatch.setattr(server.engine, "load_context", lambda url, sheet_name: None)
    monkeypatch.setattr(server.engine, "transition", lambda ctx, state: setattr(ctx, "state", state) or ctx)
    monkeypatch.setattr(
        server.engine,
        "save_phase_artifacts",
        lambda ctx, phase, markdown, report: {
            "markdown": server.settings.workflow_output_dir / f"{phase}.md",
            "markdown_latest": server.settings.workflow_output_dir / f"{phase}.md",
            "json": server.settings.workflow_output_dir / f"{phase}.json",
            "json_latest": server.settings.workflow_output_dir / f"{phase}.json",
        },
    )
    monkeypatch.setattr(server.engine, "save_context", lambda ctx: None)

    payload = json.loads(
        server.workflow_research("sheet-url", "Spec", validation_profile="strict_ja")
    )
    assert payload["status"] == "research_complete"
    assert isinstance(payload["run_id"], str)
    assert isinstance(payload["request_id"], str)
    assert payload["report"]["sheet_name"] == "Spec"
    assert payload["report"]["items"][0]["label"] == "Search"
    assert payload["report"]["items"][0]["kind"] == "element"
    assert payload["artifact_path"].endswith("research.md")
    assert payload["artifact_json_path"].endswith("research.json")
    assert payload["validation_profile"] == "strict_ja"


def test_workflow_research_workbook_returns_structured_report(monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    from spec_sheet_mcp.spec_sources.models import (
        LoadedWorkbookSpec,
        SourceKind,
        SourceMetadata,
        WorkbookScreen,
    )

    workbook = LoadedWorkbookSpec(
        source=SourceMetadata(
            kind=SourceKind.GOOGLE_SHEET,
            identifier="sheet-123",
            title="Spec Book",
            location="https://docs.google.com/spreadsheets/d/sheet-123/edit",
            access_mode="authenticated",
        ),
        screens=[
            WorkbookScreen(
                sheet_name="Screen A",
                spec=SpecSheet(
                    sheet_name="Screen A",
                    headers=["No", "Item Name"],
                    items=[SpecItem(row_index=1, fields={"No": "1", "Item Name": "Search"})],
                    column_count=2,
                    detected_language="en",
                ),
            ),
            WorkbookScreen(
                sheet_name="Screen B",
                spec=SpecSheet(
                    sheet_name="Screen B",
                    headers=["No", "項目名", "Item Name"],
                    items=[SpecItem(row_index=1, fields={"No": "1", "項目名": "履歴", "Item Name": "History"})],
                    column_count=3,
                    detected_language="ja+en",
                ),
            ),
        ],
        metadata={"screen_count": 2, "validation_profile": "default"},
    )

    monkeypatch.setattr(server.GoogleSheetsSpecSource, "load_workbook", lambda self: workbook)
    monkeypatch.setattr(server.engine, "load_context", lambda url, sheet_name: None)
    monkeypatch.setattr(
        server.engine,
        "save_phase_artifacts",
        lambda ctx, phase, markdown, report: {
            "markdown": server.settings.workflow_output_dir / f"{phase}.md",
            "markdown_latest": server.settings.workflow_output_dir / f"{phase}.md",
            "json": server.settings.workflow_output_dir / f"{phase}.json",
            "json_latest": server.settings.workflow_output_dir / f"{phase}.json",
        },
    )
    monkeypatch.setattr(
        server.engine,
        "append_audit_event",
        lambda *args, **kwargs: server.settings.workflow_output_dir / "audit.jsonl",
    )
    monkeypatch.setattr(server.engine, "save_context", lambda ctx: None)

    payload = json.loads(
        server.workflow_research_workbook(
            "https://docs.google.com/spreadsheets/d/sheet-123/edit",
            focus_area="search",
            validation_profile="strict_en",
        )
    )

    assert payload["status"] == "workbook_research_complete"
    assert payload["screen_count"] == 2
    assert payload["validation_profile"] == "strict_en"
    assert payload["report"]["spreadsheet_id"] == "sheet-123"
    assert payload["report"]["screens"][0]["sheet_name"] == "Screen A"
    assert "navigation_links" in payload["report"]
    assert payload["artifact_path"].endswith("workbook_research.md")


def test_workflow_discuss_workbook_returns_structured_report(monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    from spec_sheet_mcp.spec_sources.models import WorkbookScreenSummary, WorkbookSummary

    summary = WorkbookSummary(
        spreadsheet_id="sheet-123",
        spreadsheet_title="Spec Book",
        access_mode="authenticated",
        screen_count=2,
        validation_profile="default",
        validation_profile_description="Balanced",
        confidence_counts={"high": 2, "medium": 0, "low": 0, "unknown": 0},
        screens=[
            WorkbookScreenSummary(
                sheet_name="Screen A",
                item_count=4,
                column_count=19,
                header_count=19,
                header_row_index=2,
                detected_language="ja+en",
            ),
            WorkbookScreenSummary(
                sheet_name="Screen B",
                item_count=3,
                column_count=19,
                header_count=19,
                header_row_index=2,
                detected_language="ja+en",
            ),
        ],
        warnings=["multiple_plausible_screen_specs"],
    )

    monkeypatch.setattr(server.GoogleSheetsSpecSource, "summarize_workbook", lambda self: summary)
    monkeypatch.setattr(server.engine, "load_context", lambda url, sheet_name: None)
    monkeypatch.setattr(
        server.engine,
        "save_phase_artifacts",
        lambda ctx, phase, markdown, report: {
            "markdown": server.settings.workflow_output_dir / f"{phase}.md",
            "markdown_latest": server.settings.workflow_output_dir / f"{phase}.md",
            "json": server.settings.workflow_output_dir / f"{phase}.json",
            "json_latest": server.settings.workflow_output_dir / f"{phase}.json",
        },
    )
    monkeypatch.setattr(
        server.engine,
        "append_audit_event",
        lambda *args, **kwargs: server.settings.workflow_output_dir / "audit.jsonl",
    )
    monkeypatch.setattr(server.engine, "save_context", lambda ctx: None)

    payload = json.loads(
        server.workflow_discuss_workbook(
            "https://docs.google.com/spreadsheets/d/sheet-123/edit",
            selected_screens=["Screen A"],
            decisions=["Start with Screen A"],
            assumptions=["Shared auth model already exists"],
        )
    )

    assert payload["status"] == "workbook_discussion_complete"
    assert payload["report"]["selected_screens"] == ["Screen A"]
    assert payload["report"]["decisions"] == ["Start with Screen A"]
    assert payload["artifact_path"].endswith("workbook_discussion.md")


def test_get_workflow_next_action_routes_from_workbook_to_discussion(monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")

    workbook_ctx = WorkflowContext(
        spreadsheet_url="sheet-url",
        sheet_name="__workbook__",
        research_output="workbook research",
    )

    monkeypatch.setattr(
        server.engine,
        "load_context",
        lambda url, sheet_name: workbook_ctx if sheet_name == "__workbook__" else None,
    )

    payload = json.loads(server.get_workflow_next_action("sheet-url"))
    assert payload["recommended_tool"] == "workflow_discuss_workbook"


def test_get_workflow_next_action_routes_screen_to_plan(monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")

    workbook_ctx = WorkflowContext(
        spreadsheet_url="sheet-url",
        sheet_name="__workbook__",
        research_output="workbook research",
        discussion_output="workbook discussion",
    )
    screen_ctx = WorkflowContext(
        spreadsheet_url="sheet-url",
        sheet_name="Screen A",
        research_output="screen research",
    )

    monkeypatch.setattr(
        server.engine,
        "load_context",
        lambda url, sheet_name: (
            workbook_ctx
            if sheet_name == "__workbook__"
            else screen_ctx if sheet_name == "Screen A" else None
        ),
    )

    payload = json.loads(server.get_workflow_next_action("sheet-url", "Screen A"))
    assert payload["recommended_tool"] == "workflow_plan"


def test_workflow_verify_returns_structured_report(monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    spec = SpecSheet(
        sheet_name="Spec",
        headers=["No", "Item Name"],
        items=[SpecItem(row_index=1, fields={"No": "1", "Item Name": "Search"})],
        column_count=2,
        detected_language="en",
    )
    ctx = WorkflowContext(
        spreadsheet_url="sheet-url",
        sheet_name="Spec",
        state=WorkflowState.EXECUTING,
        execution_output="Search",
    )

    monkeypatch.setattr(server, "_get_spec", lambda url, sheet_name, validation_profile=None: spec)
    monkeypatch.setattr(server.engine, "load_context", lambda url, sheet_name: ctx)
    monkeypatch.setattr(server.engine, "transition", lambda ctx, state: setattr(ctx, "state", state) or ctx)
    monkeypatch.setattr(
        server.engine,
        "save_phase_artifacts",
        lambda ctx, phase, markdown, report: {
            "markdown": server.settings.workflow_output_dir / f"{phase}.md",
            "markdown_latest": server.settings.workflow_output_dir / f"{phase}.md",
            "json": server.settings.workflow_output_dir / f"{phase}.json",
            "json_latest": server.settings.workflow_output_dir / f"{phase}.json",
        },
    )
    monkeypatch.setattr(server.engine, "save_context", lambda ctx: None)

    payload = json.loads(server.workflow_verify("sheet-url", "Spec"))
    assert payload["status"] == "verification_complete"
    assert payload["run_id"] == ctx.run_id
    assert isinstance(payload["request_id"], str)
    assert payload["report"]["summary"]["coverage_percent"] == 100.0
    assert payload["artifact_path"].endswith("verification.md")
    assert payload["artifact_json_path"].endswith("verification.json")
    assert payload["validation_profile"] is None


def test_workflow_execute_and_verify_skip_note_rows(tmp_path, monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    monkeypatch.setattr(server.engine, "output_dir", tmp_path)

    spec = SpecSheet(
        sheet_name="Spec",
        headers=["No", "Item Name"],
        items=[
            SpecItem(row_index=1, fields={"No": "1", "Item Name": "Search"}),
            SpecItem(
                row_index=2,
                fields={"No": "other", "Item Name": "Misc instruction"},
                kind="note",
                classification_reasons=["non_element_identifier"],
            ),
        ],
        column_count=2,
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

    execution_payload = json.loads(server.workflow_execute(ctx.spreadsheet_url, "Spec"))
    assert execution_payload["status"] == "execution_complete"
    assert len(execution_payload["report"]["tasks"]) == 1
    assert execution_payload["report"]["tasks"][0]["label"] == "Search"
    assert execution_payload["report"]["skipped_notes"] == [
        {
            "row_index": 2,
            "label": "Misc instruction",
            "kind": "note",
            "classification_reasons": ["non_element_identifier"],
        }
    ]

    verification_payload = json.loads(server.workflow_verify(ctx.spreadsheet_url, "Spec"))
    assert verification_payload["status"] == "verification_complete"
    assert verification_payload["report"]["summary"]["total_items"] == 1
    assert verification_payload["report"]["summary"]["coverage_percent"] == 100.0
    assert verification_payload["report"]["skipped_notes"] == execution_payload["report"]["skipped_notes"]


def test_workflow_execute_uses_default_adapter(tmp_path, monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    monkeypatch.setattr(server.engine, "output_dir", tmp_path)

    spec = SpecSheet(
        sheet_name="Spec",
        headers=["No", "Item Name"],
        items=[SpecItem(row_index=1, fields={"No": "1", "Item Name": "Search"})],
        column_count=2,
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

    payload = json.loads(server.workflow_execute(ctx.spreadsheet_url, "Spec"))
    assert payload["status"] == "execution_complete"
    assert payload["run_id"] == ctx.run_id
    assert isinstance(payload["request_id"], str)
    assert payload["adapter"] == "filesystem-worklog"
    assert payload["report"]["tasks"][0]["status"] == "prepared"
    assert payload["artifact_json_path"].endswith(".json")


def test_workflow_execute_dry_run_work_items(tmp_path, monkeypatch):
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
            adapter="dry-run-work-items",
            profile="github",
        )
    )
    assert payload["adapter"] == "dry-run-work-items"
    assert payload["run_id"] == ctx.run_id
    assert payload["profile"] == "github"
    assert payload["report"]["work_items"][0]["provider"] == "dry-run-work-items"
    assert payload["report"]["work_items"][0]["status"] == "planned"


def test_workflow_execute_github_issues_adapter(tmp_path, monkeypatch):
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
    assert payload["adapter"] == "github-issues"
    assert payload["run_id"] == ctx.run_id
    assert payload["profile"] == "owner/repo"
    assert payload["execution_mode"] == "draft"
    assert payload["report"]["work_items"][0]["provider"] == "github-issues"
    assert payload["report"]["work_items"][0]["status"] == "drafted"


def test_workflow_execute_linear_adapter(tmp_path, monkeypatch):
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
            adapter="linear",
            profile="ENG",
        )
    )
    assert payload["adapter"] == "linear"
    assert payload["run_id"] == ctx.run_id
    assert payload["profile"] == "ENG"
    assert payload["execution_mode"] == "draft"
    assert payload["report"]["work_items"][0]["provider"] == "linear"
    assert payload["report"]["work_items"][0]["status"] == "drafted"


def test_workflow_execute_jira_adapter(tmp_path, monkeypatch):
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
            adapter="jira",
            profile="ENG",
        )
    )
    assert payload["adapter"] == "jira"
    assert payload["run_id"] == ctx.run_id
    assert payload["profile"] == "ENG"
    assert payload["execution_mode"] == "draft"
    assert payload["report"]["work_items"][0]["provider"] == "jira"
    assert payload["report"]["work_items"][0]["status"] == "drafted"


def test_workflow_execute_linear_live_success(tmp_path, monkeypatch):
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
                                    "nodes": [{"id": "team_123", "key": "ENG", "name": "Engineering"}]
                                }
                            }
                        }
                    return {
                        "data": {
                            "issueCreate": {
                                "issue": {
                                    "identifier": "ENG-7",
                                    "title": request_json["variables"]["input"]["title"],
                                    "url": "https://linear.app/workspace/issue/ENG-7",
                                }
                            }
                        }
                    }

            assert url == "https://api.linear.app/graphql"
            calls["count"] += 1
            return FakeResponse()

    monkeypatch.setenv("LINEAR_API_KEY_TEST", "lin_test")
    monkeypatch.setattr("spec_sheet_mcp.workflow.adapters.transport.httpx.Client", FakeClient)
    monkeypatch.setattr(server, "_get_spec", lambda url, sheet_name, validation_profile=None: spec)
    monkeypatch.setattr(server.engine, "load_context", lambda url, sheet_name: ctx)
    monkeypatch.setattr(server.engine, "save_context", lambda ctx: None)

    payload = json.loads(
        server.workflow_execute(
            ctx.spreadsheet_url,
            "Spec",
            adapter="linear",
            profile="ENG",
            execution_mode="live",
            provider_config={
                "provider": "linear",
                "mode": "live",
                "team": "ENG",
                "token_env_var": "LINEAR_API_KEY_TEST",
            },
        )
    )
    assert payload["status"] == "execution_complete"
    assert payload["run_id"] == ctx.run_id
    assert payload["execution_mode"] == "live"
    assert payload["report"]["work_items"][0]["status"] == "created"
    assert payload["report"]["work_items"][0]["external_id"] == "ENG-7"


def test_workflow_execute_jira_live_success(tmp_path, monkeypatch):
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
                        "key": "ENG-7",
                        "self": "https://example.atlassian.net/rest/api/3/issue/10001",
                    }

            assert url == "https://example.atlassian.net/rest/api/3/issue"
            assert headers["Authorization"].startswith("Bearer ")
            assert json["fields"]["project"]["key"] == "ENG"
            return FakeResponse()

    monkeypatch.setenv("JIRA_API_TOKEN_TEST", "jira_test")
    monkeypatch.setattr("spec_sheet_mcp.workflow.adapters.transport.httpx.Client", FakeClient)
    monkeypatch.setattr(server, "_get_spec", lambda url, sheet_name, validation_profile=None: spec)
    monkeypatch.setattr(server.engine, "load_context", lambda url, sheet_name: ctx)
    monkeypatch.setattr(server.engine, "save_context", lambda ctx: None)

    payload = json.loads(
        server.workflow_execute(
            ctx.spreadsheet_url,
            "Spec",
            adapter="jira",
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
    )
    assert payload["status"] == "execution_complete"
    assert payload["run_id"] == ctx.run_id
    assert payload["execution_mode"] == "live"
    assert payload["report"]["work_items"][0]["status"] == "created"
    assert payload["report"]["work_items"][0]["external_id"] == "ENG-7"


def test_workflow_resource_reads_json_artifact(tmp_path, monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    monkeypatch.setattr(server.settings, "workflow_output_dir", tmp_path)
    spreadsheet_id = "1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms"
    workflow_dir = tmp_path / f"{spreadsheet_id}_Spec"
    workflow_dir.mkdir(parents=True)
    (workflow_dir / "research.json").write_text('{"sheet_name":"Spec"}')

    payload = server.get_workflow_output(spreadsheet_id, "Spec", "research.json")
    assert '"sheet_name":"Spec"' in payload


def test_workflow_runs_resource(tmp_path, monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    monkeypatch.setattr(server.engine, "output_dir", tmp_path)
    ctx = WorkflowContext(
        spreadsheet_url="https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms/edit",
        sheet_name="Spec",
        state=WorkflowState.PLANNING,
    )
    server.engine.save_context(ctx)

    payload = json.loads(server.get_workflow_runs_resource())

    assert payload["runs"][0]["run_id"] == ctx.run_id
    assert payload["runs"][0]["sheet_name"] == "Spec"


def test_workflow_audit_resource_reads_audit_log(tmp_path, monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    monkeypatch.setattr(server.engine, "output_dir", tmp_path)
    ctx = WorkflowContext(
        spreadsheet_url="https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms/edit",
        sheet_name="Spec",
    )
    server.engine.save_context(ctx)
    server.engine.append_audit_event(
        ctx,
        event_type="phase_completed",
        request_id="req_123",
        phase="research",
        details={"items_analyzed": 1},
    )

    payload = server.get_workflow_audit_log("1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms", "Spec")

    assert '"request_id": "req_123"' in payload
    assert '"phase": "research"' in payload


def test_list_execution_adapter_capabilities():
    server = importlib.import_module("spec_sheet_mcp.server")
    payload = json.loads(server.list_execution_adapter_capabilities())

    assert payload["default_adapter"] == "filesystem-worklog"
    assert any(item["name"] == "github-issues" for item in payload["adapters"])
    assert any(item["name"] == "jira" for item in payload["adapters"])
    assert any(item["name"] == "linear" for item in payload["adapters"])
    assert all("category" in item for item in payload["adapters"])
    assert all("recommended_execution_mode" in item for item in payload["adapters"])
    assert all("provider_config_schema" in item for item in payload["adapters"])


def test_list_workflow_runs_tool(tmp_path, monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    monkeypatch.setattr(server.engine, "output_dir", tmp_path)
    ctx = WorkflowContext(
        spreadsheet_url="https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms/edit",
        sheet_name="Spec",
    )
    server.engine.save_context(ctx)

    payload = json.loads(server.list_workflow_runs())

    assert payload["runs"][0]["run_id"] == ctx.run_id


def test_list_provider_presets_tool():
    server = importlib.import_module("spec_sheet_mcp.server")
    payload = json.loads(server.list_provider_presets())

    assert any(item["adapter"] == "github-issues" for item in payload["providers"])
    assert any(item["adapter"] == "jira" for item in payload["providers"])


def test_live_execution_policy_tool(monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    monkeypatch.setattr(server.settings, "live_execution_policy_mode", "allowlist")
    monkeypatch.setattr(
        server.settings, "live_execution_allowed_github_repositories", "openai/spec-sheet-mcp"
    )

    payload = json.loads(server.get_live_execution_policy())

    assert payload["mode"] == "allowlist"
    assert payload["allowlists"]["github_repositories"] == ["openai/spec-sheet-mcp"]


def test_execution_capabilities_resource():
    server = importlib.import_module("spec_sheet_mcp.server")
    payload = json.loads(server.get_execution_capabilities())

    assert payload["default_adapter"] == "filesystem-worklog"
    assert any(item["name"] == "dry-run-work-items" for item in payload["adapters"])
    assert all("supported_execution_modes" in item for item in payload["adapters"])
    assert all("requires_provider_config" in item for item in payload["adapters"])


def test_provider_presets_resource():
    server = importlib.import_module("spec_sheet_mcp.server")
    payload = json.loads(server.get_provider_presets_resource())

    assert any(item["adapter"] == "linear" for item in payload["providers"])


def test_live_execution_policy_resource(monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    monkeypatch.setattr(server.settings, "live_execution_policy_mode", "allowlist")
    monkeypatch.setattr(server.settings, "live_execution_allowed_linear_teams", "ENG")

    payload = json.loads(server.get_live_execution_policy_resource())

    assert payload["mode"] == "allowlist"
    assert payload["allowlists"]["linear_teams"] == ["ENG"]


def test_provider_preset_resource_for_adapter():
    server = importlib.import_module("spec_sheet_mcp.server")
    payload = json.loads(server.get_provider_preset_resource("jira"))

    assert payload["adapter"] == "jira"
    assert any(preset["name"] == "jira-project-live-bearer" for preset in payload["presets"])


def test_transport_auth_configuration_tool(monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    monkeypatch.setattr(server.settings, "mcp_http_auth_mode", "oauth-introspection")
    monkeypatch.setattr(server.settings, "mcp_http_auth_issuer_url", "https://auth.example.com")
    monkeypatch.setattr(
        server.settings,
        "mcp_http_auth_resource_server_url",
        "https://mcp.example.com/mcp",
    )
    payload = json.loads(server.get_transport_auth_configuration())

    assert payload["auth_mode"] == "oauth-introspection"
    assert payload["spec_compliance"] == "mcp-oauth-resource-server"
    assert payload["protected_resource_metadata_url"].endswith(
        "/.well-known/oauth-protected-resource/mcp"
    )


def test_transport_auth_resource(monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    monkeypatch.setattr(server.settings, "mcp_http_auth_mode", "static-bearer")
    payload = json.loads(server.get_transport_auth_resource())

    assert payload["auth_mode"] == "static-bearer"
    assert payload["spec_compliance"] == "custom-bearer-non-oauth"


def test_ops_summary_tool(tmp_path, monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    monkeypatch.setattr(server.engine, "output_dir", tmp_path)
    monkeypatch.setattr(server.settings, "workflow_output_dir", tmp_path)
    monkeypatch.setattr(server.settings, "workflow_audit_log_max_events", 111)
    monkeypatch.setattr(server.settings, "provider_transport_log_max_events", 222)
    monkeypatch.setattr(server.settings, "live_execution_policy_mode", "allowlist")

    payload = json.loads(server.get_ops_summary())

    assert payload["status"] == "ok"
    assert payload["transport"]["transport"] == "streamable-http"
    assert payload["execution_adapters"]["default_adapter"] == "filesystem-worklog"
    assert payload["resource_endpoints"]["ops_summary"] == "ops://summary"
    assert payload["provider_transport_logs"]["path"].endswith("provider_transport.jsonl")
    assert payload["provider_transport_logs"]["max_events"] == 222
    assert payload["live_execution_policy"]["mode"] == "allowlist"
    assert payload["retention"] == {
        "workflow_audit_log_max_events": 111,
        "provider_transport_log_max_events": 222,
    }


def test_ops_summary_resource(tmp_path, monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    monkeypatch.setattr(server.engine, "output_dir", tmp_path)
    monkeypatch.setattr(server.settings, "workflow_output_dir", tmp_path)

    payload = json.loads(server.get_ops_summary_resource())

    assert payload["status"] == "ok"
    assert "workflow_runs" in payload
    assert "provider_presets" in payload


def test_provider_transport_log_resource(tmp_path, monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    monkeypatch.setattr(server.settings, "workflow_output_dir", tmp_path)
    (tmp_path / "provider_transport.jsonl").write_text('{"provider":"github-issues","status":"success"}\n')

    payload = server.get_provider_transport_log_resource()

    assert '"provider":"github-issues"' in payload


def test_provider_transport_log_retention(tmp_path, monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    monkeypatch.setattr(server.settings, "workflow_output_dir", tmp_path)
    monkeypatch.setattr(server.settings, "provider_transport_log_max_events", 2)
    transport = server.ProviderTransport(
        provider="github-issues",
        options=ProviderRuntimeOptions(
            timeout_seconds=5.0,
            max_attempts=1,
            backoff_seconds=0.0,
        ),
    )

    transport._append_log_event(event={"request_id": "provider_req_1", "status": "success"})
    transport._append_log_event(event={"request_id": "provider_req_2", "status": "success"})
    transport._append_log_event(event={"request_id": "provider_req_3", "status": "success"})

    lines = (tmp_path / "provider_transport.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    payloads = [json.loads(line) for line in lines]
    assert [payload["request_id"] for payload in payloads] == [
        "provider_req_2",
        "provider_req_3",
    ]


def test_execution_transport_events_tool(tmp_path, monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    monkeypatch.setattr(server.engine, "output_dir", tmp_path)
    monkeypatch.setattr(server.settings, "workflow_output_dir", tmp_path)
    ctx = WorkflowContext(
        spreadsheet_url="https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms/edit",
        sheet_name="Spec",
        state=WorkflowState.EXECUTING,
    )
    server.engine.save_context(ctx)
    server.engine.append_audit_event(
        ctx,
        event_type="phase_completed",
        request_id="req_exec_1",
        phase="execution",
        details={"provider_request_ids": ["provider_req_abc"]},
    )
    (tmp_path / "provider_transport.jsonl").write_text(
        '{"request_id":"provider_req_abc","provider":"github-issues","status":"success"}\n'
        '{"request_id":"provider_req_other","provider":"jira","status":"success"}\n'
    )

    payload = json.loads(server.get_execution_transport_events(ctx.run_id))

    assert payload["run_id"] == ctx.run_id
    assert payload["request_id"] == "req_exec_1"
    assert payload["provider_request_ids"] == ["provider_req_abc"]
    assert len(payload["transport_events"]) == 1


def test_execution_transport_events_resource_not_found():
    server = importlib.import_module("spec_sheet_mcp.server")

    payload = json.loads(server.get_workflow_execution_transport_resource("missing-run"))

    assert payload["status"] == "error"
    assert payload["error_detail"]["code"] == "execution_transport_not_found"


def test_workflow_status_includes_observability_fields(tmp_path, monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    monkeypatch.setattr(server.engine, "output_dir", tmp_path)
    ctx = WorkflowContext(
        spreadsheet_url="sheet-url",
        sheet_name="Spec",
        state=WorkflowState.PLANNING,
        last_request_id="req_123",
        updated_at="2026-03-25T00:00:00+00:00",
    )
    monkeypatch.setattr(server.engine, "load_context", lambda url, sheet_name: ctx)

    payload = json.loads(server.workflow_status("sheet-url", "Spec"))

    assert payload["run_id"] == ctx.run_id
    assert payload["last_request_id"] == "req_123"
    assert payload["updated_at"] == "2026-03-25T00:00:00+00:00"
    assert payload["audit_log_path"].endswith("audit.jsonl")


def test_execution_adapter_capability_resource():
    server = importlib.import_module("spec_sheet_mcp.server")
    payload = json.loads(server.get_execution_adapter_capability_resource("linear"))

    assert payload["name"] == "linear"
    assert payload["provider_config_schema"]["properties"]["provider"]["const"] == "linear"
    assert payload["provider_config_schema"]["required_by_mode"]["live"] == [
        "provider",
        "team",
    ]


def test_workflow_plan_missing_research_returns_structured_error(monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    monkeypatch.setattr(server.engine, "load_context", lambda url, sheet_name: None)

    payload = json.loads(server.workflow_plan("sheet-url", "Spec"))
    assert payload["status"] == "error"
    assert payload["error_detail"]["code"] == "research_missing"


def test_missing_workflow_artifact_returns_structured_error(tmp_path, monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    monkeypatch.setattr(server.settings, "workflow_output_dir", tmp_path)

    payload = json.loads(
        server.get_workflow_output(
            "1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms", "Spec", "plan.json"
        )
    )
    assert payload["status"] == "error"
    assert payload["error_detail"]["code"] == "artifact_missing"


def test_provider_config_schema_resource():
    server = importlib.import_module("spec_sheet_mcp.server")
    payload = json.loads(server.get_provider_config_schema())

    assert payload["base_schema"]["type"] == "object"
    assert "provider" in payload["base_schema"]["required"]
    assert payload["base_schema"]["properties"]["mode"]["enum"] == ["draft", "live"]
    assert "github-issues" in payload["adapters"]


def test_list_spec_validation_profiles_tool():
    from spec_sheet_mcp import server

    payload = json.loads(server.list_spec_validation_profiles())

    assert {profile["name"] for profile in payload["profiles"]} >= {
        "default",
        "strict_en",
        "strict_ja",
    }


def test_preview_spec_selection_returns_ambiguity_report(monkeypatch):
    from spec_sheet_mcp import server

    def fake_preview(self):
        return {
            "spreadsheet_id": "sheet-123",
            "spreadsheet_title": "Spec Book",
            "access_mode": "authenticated",
            "validation_profile": "default",
            "selection": {
                "strategy": "structure_and_alias_scoring",
                "selected_sheet_name": None,
                "confidence": "high",
                "ambiguity_detected": True,
                "ambiguity_reason": "Multiple sheets look plausible.",
                "candidates": [
                    {"sheet_name": "Spec EN", "score": 16.0},
                    {"sheet_name": "Spec JA", "score": 15.5},
                ],
            },
        }

    monkeypatch.setattr(server.GoogleSheetsSpecSource, "preview_selection", fake_preview)

    payload = json.loads(server.preview_spec_selection("https://docs.google.com/spreadsheets/d/sheet-123/edit"))

    assert payload["selection"]["ambiguity_detected"] is True
    assert len(payload["selection"]["candidates"]) == 2


def test_preview_spec_selection_passes_custom_profile(monkeypatch):
    from spec_sheet_mcp import server

    captured = {}

    def fake_init(self, spreadsheet_url, sheet_name=None, validation_profile=None):
        self.spreadsheet_url = spreadsheet_url
        self.sheet_name = sheet_name
        self.validation_profile = validation_profile
        captured["validation_profile"] = validation_profile

    def fake_preview(self):
        return {
            "spreadsheet_id": "sheet-123",
            "spreadsheet_title": "Spec Book",
            "access_mode": "authenticated",
            "validation_profile": "custom_profile",
            "selection": {
                "strategy": "explicit_sheet_name",
                "selected_sheet_name": "Spec",
                "confidence": "high",
                "ambiguity_detected": False,
                "ambiguity_reason": None,
                "candidates": [{"sheet_name": "Spec", "score": 20.0}],
            },
        }

    monkeypatch.setattr(server.GoogleSheetsSpecSource, "__init__", fake_init)
    monkeypatch.setattr(server.GoogleSheetsSpecSource, "preview_selection", fake_preview)

    payload = json.loads(
        server.preview_spec_selection(
            "https://docs.google.com/spreadsheets/d/sheet-123/edit",
            sheet_name="Spec",
            validation_profile_config={
                "name": "custom_profile",
                "policy": {"required_column_groups": ["item_name"], "header_aliases": {}},
            },
        )
    )

    assert captured["validation_profile"]["name"] == "custom_profile"
    assert payload["selection"]["selected_sheet_name"] == "Spec"


def test_spec_validation_profiles_resource():
    from spec_sheet_mcp import server

    payload = json.loads(server.get_spec_validation_profiles_resource())

    assert {profile["name"] for profile in payload["profiles"]} >= {
        "default",
        "strict_en",
        "strict_ja",
    }


def test_read_workbook_spec_tool(monkeypatch):
    from spec_sheet_mcp import server
    from spec_sheet_mcp.sheets.models import SpecItem, SpecSheet
    from spec_sheet_mcp.spec_sources.models import (
        LoadedWorkbookSpec,
        SourceKind,
        SourceMetadata,
        WorkbookScreen,
    )

    def fake_load_workbook(self):
        return LoadedWorkbookSpec(
            source=SourceMetadata(
                kind=SourceKind.GOOGLE_SHEET,
                identifier="sheet-123",
                title="Spec Book",
                location="https://docs.google.com/spreadsheets/d/sheet-123/edit",
                access_mode="authenticated",
            ),
            screens=[
                WorkbookScreen(
                    sheet_name="Screen A",
                    spec=SpecSheet(
                        sheet_name="Screen A",
                        headers=["No", "Item Name"],
                        items=[
                            SpecItem(
                                row_index=1, fields={"No": "1", "Item Name": "Search"}
                            )
                        ],
                        column_count=2,
                        detected_language="en",
                    ),
                ),
                WorkbookScreen(
                    sheet_name="Screen B",
                    spec=SpecSheet(
                        sheet_name="Screen B",
                        headers=["No", "Item Name"],
                        items=[
                            SpecItem(
                                row_index=1, fields={"No": "1", "Item Name": "History"}
                            )
                        ],
                        column_count=2,
                        detected_language="en",
                    ),
                ),
            ],
            metadata={"screen_count": 2, "validation_profile": "default"},
        )

    monkeypatch.setattr(server.GoogleSheetsSpecSource, "load_workbook", fake_load_workbook)

    payload = json.loads(
        server.read_workbook_spec("https://docs.google.com/spreadsheets/d/sheet-123/edit")
    )

    assert payload["source"]["title"] == "Spec Book"
    assert payload["metadata"]["screen_count"] == 2
    assert [screen["sheet_name"] for screen in payload["screens"]] == [
        "Screen A",
        "Screen B",
    ]


def test_get_workbook_summary_tool(monkeypatch):
    from spec_sheet_mcp import server
    from spec_sheet_mcp.spec_sources.models import WorkbookScreenSummary, WorkbookSummary

    def fake_summarize_workbook(self):
        return WorkbookSummary(
            spreadsheet_id="sheet-123",
            spreadsheet_title="Spec Book",
            access_mode="authenticated",
            screen_count=2,
            validation_profile="default",
            validation_profile_description="Balanced",
            confidence_counts={"high": 1, "medium": 1, "low": 0, "unknown": 0},
            screens=[
                WorkbookScreenSummary(
                    sheet_name="Screen A",
                    item_count=4,
                    column_count=19,
                    header_count=19,
                    header_row_index=2,
                    detected_language="ja+en",
                    score=34.0,
                    confidence="high",
                    sample_headers=["No", "項目名", "Item Name"],
                ),
                WorkbookScreenSummary(
                    sheet_name="Screen B",
                    item_count=1,
                    column_count=19,
                    header_count=19,
                    header_row_index=2,
                    detected_language="ja+en",
                    score=12.0,
                    confidence="medium",
                    warnings=["missing_required_groups"],
                ),
            ],
            warnings=["multiple_plausible_screen_specs"],
        )

    monkeypatch.setattr(
        server.GoogleSheetsSpecSource,
        "summarize_workbook",
        fake_summarize_workbook,
    )

    payload = json.loads(
        server.get_workbook_summary("https://docs.google.com/spreadsheets/d/sheet-123/edit")
    )

    assert payload["spreadsheet_id"] == "sheet-123"
    assert payload["screen_count"] == 2
    assert payload["confidence_counts"]["high"] == 1
    assert payload["screens"][0]["sheet_name"] == "Screen A"
    assert payload["warnings"] == ["multiple_plausible_screen_specs"]


def test_workbook_spec_resource(monkeypatch):
    from spec_sheet_mcp import server

    monkeypatch.setattr(
        server,
        "read_workbook_spec",
        lambda spreadsheet_url, validation_profile=None, validation_profile_config=None: json.dumps(
            {"source": {"identifier": spreadsheet_url}, "screens": [], "metadata": {}}
        ),
    )

    payload = json.loads(server.get_workbook_spec_resource("sheet-123"))
    assert payload["source"]["identifier"] == "sheet-123"


def test_workbook_summary_resource(monkeypatch):
    from spec_sheet_mcp import server

    monkeypatch.setattr(
        server,
        "get_workbook_summary",
        lambda spreadsheet_id, validation_profile=None, validation_profile_config=None: json.dumps(
            {"spreadsheet_id": spreadsheet_id, "screen_count": 2}, ensure_ascii=False
        ),
    )

    payload = json.loads(server.get_workbook_summary_resource("sheet-123"))
    assert payload["spreadsheet_id"] == "sheet-123"
    assert payload["screen_count"] == 2


def test_provider_config_schema_for_adapter_resource():
    server = importlib.import_module("spec_sheet_mcp.server")
    payload = json.loads(server.get_provider_config_schema_for_adapter("github-issues"))

    assert payload["properties"]["provider"]["const"] == "github-issues"
    assert payload["required_by_mode"]["live"] == ["provider", "repository"]


def test_workflow_execute_rejects_live_mode(tmp_path, monkeypatch):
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
            execution_mode="live",
            provider_config={"provider": "github-issues", "mode": "live", "repository": "owner/repo"},
        )
    )
    assert payload["status"] == "error"
    assert payload["error_detail"]["code"] == "provider_execution_failed"
    assert payload["error_detail"]["details"]["provider_error"]["code"] == "token_missing"


def test_workflow_execute_rejects_live_mode_by_policy(tmp_path, monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    monkeypatch.setattr(server.engine, "output_dir", tmp_path)
    monkeypatch.setattr(server.settings, "live_execution_policy_mode", "allowlist")
    monkeypatch.setattr(
        server.settings, "live_execution_allowed_github_repositories", "allowed/repo"
    )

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
            profile="blocked/repo",
            execution_mode="live",
            provider_config={
                "provider": "github-issues",
                "mode": "live",
                "repository": "blocked/repo",
            },
        )
    )

    assert payload["status"] == "error"
    assert payload["error_detail"]["code"] == "execution_configuration_invalid"
    assert "not allowed" in payload["error_detail"]["message"]


def test_workflow_execute_github_live_success(tmp_path, monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    monkeypatch.setattr(server.engine, "output_dir", tmp_path)
    monkeypatch.setattr(server.settings, "workflow_output_dir", tmp_path)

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
                        "number": 7,
                        "title": json["title"],
                        "html_url": "https://github.com/owner/repo/issues/7",
                    }

            assert url == "https://api.github.com/repos/owner/repo/issues"
            return FakeResponse()

    monkeypatch.setenv("GITHUB_TOKEN_TEST", "ghs_test")
    monkeypatch.setattr("spec_sheet_mcp.workflow.adapters.transport.httpx.Client", FakeClient)
    monkeypatch.setattr(server, "_get_spec", lambda url, sheet_name, validation_profile=None: spec)
    monkeypatch.setattr(server.engine, "load_context", lambda url, sheet_name: ctx)
    monkeypatch.setattr(server.engine, "save_context", lambda ctx: None)

    payload = json.loads(
        server.workflow_execute(
            ctx.spreadsheet_url,
            "Spec",
            adapter="github-issues",
            profile="owner/repo",
            execution_mode="live",
            provider_config={
                "provider": "github-issues",
                "mode": "live",
                "repository": "owner/repo",
                "token_env_var": "GITHUB_TOKEN_TEST",
            },
        )
    )
    assert payload["status"] == "execution_complete"
    assert payload["run_id"] == ctx.run_id
    assert payload["execution_mode"] == "live"
    assert payload["provider_request_ids"]
    assert payload["provider_request_ids"][0].startswith("provider_req_")
    assert payload["report"]["work_items"][0]["status"] == "created"
    assert payload["report"]["work_items"][0]["provider_request_id"].startswith("provider_req_")
    assert payload["report"]["work_items"][0]["external_id"] == "7"
    transport_log = (tmp_path / "provider_transport.jsonl").read_text()
    assert '"provider": "github-issues"' in transport_log
    assert '"request_id": "provider_req_' in transport_log
    assert '"status": "success"' in transport_log


def test_workflow_execute_provider_error_is_normalized(tmp_path, monkeypatch):
    server = importlib.import_module("spec_sheet_mcp.server")
    import httpx

    monkeypatch.setattr(server.engine, "output_dir", tmp_path)
    monkeypatch.setattr(server.settings, "workflow_output_dir", tmp_path)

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

    class FakeResponse:
        headers = {"Retry-After": "60"}

        def raise_for_status(self):
            request = httpx.Request("POST", "https://api.github.com/repos/owner/repo/issues")
            response = httpx.Response(429, request=request, headers=self.headers)
            raise httpx.HTTPStatusError("rate limited", request=request, response=response)

        def json(self):
            return {}

    class FakeClient:
        def __init__(self, *, timeout):
            assert timeout == 30.0

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def post(self, url, headers, json):
            return FakeResponse()

    monkeypatch.setenv("GITHUB_TOKEN_TEST", "ghs_test")
    monkeypatch.setattr("spec_sheet_mcp.workflow.adapters.transport.httpx.Client", FakeClient)
    monkeypatch.setattr(server, "_get_spec", lambda url, sheet_name, validation_profile=None: spec)
    monkeypatch.setattr(server.engine, "load_context", lambda url, sheet_name: ctx)
    monkeypatch.setattr(server.engine, "save_context", lambda ctx: None)

    payload = json.loads(
        server.workflow_execute(
            ctx.spreadsheet_url,
            "Spec",
            adapter="github-issues",
            profile="owner/repo",
            execution_mode="live",
            provider_config={
                "provider": "github-issues",
                "mode": "live",
                "repository": "owner/repo",
                "token_env_var": "GITHUB_TOKEN_TEST",
            },
        )
    )
    assert payload["status"] == "error"
    assert payload["error_detail"]["code"] == "provider_execution_failed"
    assert payload["error_detail"]["details"]["provider_error"]["provider"] == "github-issues"
    assert payload["error_detail"]["details"]["provider_error"]["details"]["request_id"].startswith(
        "provider_req_"
    )
    assert payload["error_detail"]["details"]["provider_error"]["details"]["retry_after_seconds"] == 60.0
    transport_log = (tmp_path / "provider_transport.jsonl").read_text()
    assert '"provider": "github-issues"' in transport_log
    assert '"request_id": "provider_req_' in transport_log
    assert '"retry_after_seconds": 60.0' in transport_log
    assert '"status": "error"' in transport_log
