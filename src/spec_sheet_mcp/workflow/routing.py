from spec_sheet_mcp.workflow.models import WorkflowContext


def determine_workflow_next_action(
    *,
    workbook_ctx: WorkflowContext | None = None,
    screen_ctx: WorkflowContext | None = None,
    sheet_name: str | None = None,
) -> dict[str, object]:
    if sheet_name:
        if not screen_ctx:
            return {
                "scope": "screen",
                "target": sheet_name,
                "recommended_tool": "workflow_research",
                "reason": "No per-screen workflow context exists yet.",
                "missing_artifacts": ["research"],
            }
        if not screen_ctx.research_output:
            return {
                "scope": "screen",
                "target": sheet_name,
                "recommended_tool": "workflow_research",
                "reason": "Per-screen research has not been completed.",
                "missing_artifacts": ["research"],
            }
        if not screen_ctx.plan_output:
            return {
                "scope": "screen",
                "target": sheet_name,
                "recommended_tool": "workflow_plan",
                "reason": "Research exists but no implementation plan is saved.",
                "missing_artifacts": ["plan"],
            }
        if not screen_ctx.execution_output:
            return {
                "scope": "screen",
                "target": sheet_name,
                "recommended_tool": "workflow_execute",
                "reason": "Plan exists but execution has not run yet.",
                "missing_artifacts": ["execution"],
            }
        if not screen_ctx.verification_output:
            return {
                "scope": "screen",
                "target": sheet_name,
                "recommended_tool": "workflow_verify",
                "reason": "Execution exists but verification is still missing.",
                "missing_artifacts": ["verification"],
            }
        return {
            "scope": "screen",
            "target": sheet_name,
            "recommended_tool": None,
            "reason": "Per-screen workflow is complete.",
            "missing_artifacts": [],
        }

    if not workbook_ctx or not workbook_ctx.research_output:
        return {
            "scope": "workbook",
            "target": "__workbook__",
            "recommended_tool": "workflow_research_workbook",
            "reason": "Workbook-level research has not been saved yet.",
            "missing_artifacts": ["workbook_research"],
        }
    if not workbook_ctx.discussion_output:
        return {
            "scope": "workbook",
            "target": "__workbook__",
            "recommended_tool": "workflow_discuss_workbook",
            "reason": "Workbook research exists but discussion decisions were not captured.",
            "missing_artifacts": ["workbook_discussion"],
        }
    return {
        "scope": "workbook",
        "target": "__workbook__",
        "recommended_tool": "workflow_research",
        "reason": "Workbook research and discussion are complete; continue with a target screen.",
        "missing_artifacts": [],
    }
