from pathlib import Path
from urllib.parse import urlparse

from spec_sheet_mcp.config import settings
from spec_sheet_mcp.sheets.models import SpecSheet
from spec_sheet_mcp.workflow.adapters import get_execution_adapter
from spec_sheet_mcp.workflow.contracts import (
    ExecutionReport,
    ExecutionTaskResult,
    ProviderConfig,
)
from spec_sheet_mcp.workflow.labels import get_item_label
from spec_sheet_mcp.workflow.models import WorkflowContext

_LIVE_TARGET_ALLOWLIST_FIELDS = {
    "github-issues": ("repository", "live_execution_allowed_github_repositories"),
    "linear": ("team", "live_execution_allowed_linear_teams"),
    "jira": ("project", "live_execution_allowed_jira_projects"),
}

_DEFAULT_LIVE_BASE_URLS = {
    "github-issues": "https://api.github.com",
    "linear": "https://api.linear.app/graphql",
}


def build_execution_report(
    spec: SpecSheet, plan_content: str, step: int | None = None
) -> ExecutionReport:
    skipped_notes = [
        {
            "row_index": item.row_index,
            "label": get_item_label(item),
            "kind": item.kind,
            "classification_reasons": item.classification_reasons,
        }
        for item in spec.items
        if item.kind != "element"
    ]
    if step is not None:
        items = [item for item in spec.items if item.row_index == step and item.kind == "element"]
        tasks = []
        for item in items:
            label = get_item_label(item)
            tasks.append(
                ExecutionTaskResult(
                    row_index=item.row_index,
                    label=label,
                    status="pending",
                    fields=item.fields,
                    notes=[
                        "Component creation pending",
                        "Logic implementation pending",
                        "Tests pending",
                    ],
                )
            )
        return ExecutionReport(
            sheet_name=spec.sheet_name,
            mode="single-step",
            requested_step=step,
            tasks=tasks,
            skipped_notes=skipped_notes,
            notes=[
                "Review each implementation against the original spec",
                "Run verification phase after completion",
            ],
        )

    tasks = []
    for item in spec.items:
        if item.kind != "element":
            continue
        label = get_item_label(item)
        tasks.append(
            ExecutionTaskResult(
                row_index=item.row_index,
                label=label,
                status="pending",
                fields=item.fields,
            )
        )

    return ExecutionReport(
        sheet_name=spec.sheet_name,
        mode="full",
        tasks=tasks,
        skipped_notes=skipped_notes,
        notes=[
            "Review each implementation against the original spec",
            "Run verification phase after completion",
        ],
    )


def apply_execution_adapter(
    ctx: WorkflowContext,
    report: ExecutionReport,
    workflow_dir: str,
    adapter_name: str | None = None,
    profile: str | None = None,
    execution_mode: str = "draft",
    provider_config: dict[str, str] | None = None,
) -> ExecutionReport:
    adapter = get_execution_adapter(adapter_name)
    if execution_mode not in adapter.supported_execution_modes:
        raise ValueError(
            f"Execution mode '{execution_mode}' is not supported by adapter '{adapter.name}'. "
            f"Supported modes: {', '.join(adapter.supported_execution_modes)}"
        )
    if execution_mode == "live" and not adapter.supports_live_execution:
        raise ValueError(f"Adapter '{adapter.name}' does not support live execution yet.")

    config_summary: dict[str, str] = {}
    config: ProviderConfig | None = None
    if provider_config:
        config = ProviderConfig(**provider_config)
        if config.provider != adapter.name:
            raise ValueError(
                "Provider config targets "
                f"'{config.provider}', but adapter '{adapter.name}' was requested."
            )
        config_summary = config.summary()
    elif adapter.requires_provider_config:
        raise ValueError(f"Adapter '{adapter.name}' requires provider_config.")

    _validate_live_execution_policy(
        adapter_name=adapter.name,
        profile=profile,
        execution_mode=execution_mode,
        provider_config=config,
    )

    updated_report = report.model_copy(
        update={
            "execution_mode": execution_mode,
            "provider_config": config_summary,
        }
    )
    return adapter.execute(
        ctx,
        updated_report,
        Path(workflow_dir),
        profile=profile,
        provider_config=config,
    )


def get_live_execution_policy() -> dict[str, object]:
    return {
        "mode": settings.live_execution_policy_mode,
        "allowlists": {
            "github_repositories": _split_csv(settings.live_execution_allowed_github_repositories),
            "linear_teams": _split_csv(settings.live_execution_allowed_linear_teams),
            "jira_projects": _split_csv(settings.live_execution_allowed_jira_projects),
            "base_urls": _split_csv(settings.live_execution_allowed_base_urls),
        },
        "notes": [
            "Draft execution is always allowed.",
            "Live execution policy is enforced before provider API calls are attempted.",
            "When allowlist mode is enabled, target repo/team/project must be explicitly allowed.",
        ],
    }


def _validate_live_execution_policy(
    *,
    adapter_name: str,
    profile: str | None,
    execution_mode: str,
    provider_config: ProviderConfig | None,
) -> None:
    if execution_mode != "live" or settings.live_execution_policy_mode != "allowlist":
        return

    target_config = _LIVE_TARGET_ALLOWLIST_FIELDS.get(adapter_name)
    if target_config is None:
        raise ValueError(
            f"Live execution policy does not define an allowlist for adapter '{adapter_name}'."
        )

    target_field, allowlist_setting = target_config
    allowed_targets = set(_split_csv(getattr(settings, allowlist_setting)))
    if not allowed_targets:
        raise ValueError(
            f"Live execution policy is allowlist, but no entries are configured for "
            f"adapter '{adapter_name}' ({allowlist_setting})."
        )

    target = _resolve_live_target(
        adapter_name=adapter_name,
        provider_config=provider_config,
        profile=profile,
    )
    if target and target not in allowed_targets:
        raise ValueError(
            f"Live execution target '{target}' is not allowed for adapter '{adapter_name}'."
        )

    base_url = _resolve_live_base_url(adapter_name=adapter_name, provider_config=provider_config)
    if base_url is None:
        return

    allowed_base_urls = set(_split_csv(settings.live_execution_allowed_base_urls))
    default_base_url = _DEFAULT_LIVE_BASE_URLS.get(adapter_name)
    if default_base_url and base_url == default_base_url:
        return
    if base_url not in allowed_base_urls:
        raise ValueError(
            f"Live execution base_url '{base_url}' is not allowed for adapter '{adapter_name}'."
        )


def _resolve_live_target(
    *, adapter_name: str, provider_config: ProviderConfig | None, profile: str | None
) -> str | None:
    if adapter_name == "github-issues":
        return _first_non_empty(
            provider_config.repository if provider_config else None,
            provider_config.target if provider_config else None,
            profile,
        )
    if adapter_name == "linear":
        return _first_non_empty(
            provider_config.team if provider_config else None,
            provider_config.target if provider_config else None,
            profile,
        )
    if adapter_name == "jira":
        return _first_non_empty(
            provider_config.project if provider_config else None,
            provider_config.target if provider_config else None,
            profile,
        )
    return profile


def _resolve_live_base_url(
    *, adapter_name: str, provider_config: ProviderConfig | None
) -> str | None:
    if provider_config and provider_config.base_url:
        return _normalize_base_url(provider_config.base_url)
    default = _DEFAULT_LIVE_BASE_URLS.get(adapter_name)
    return _normalize_base_url(default) if default else None


def _split_csv(raw_value: str) -> list[str]:
    return [item.strip() for item in raw_value.split(",") if item.strip()]


def _first_non_empty(*values: str | None) -> str | None:
    for value in values:
        if value:
            return value
    return None


def _normalize_base_url(raw_url: str | None) -> str | None:
    if not raw_url:
        return None
    normalized = raw_url.rstrip("/")
    parsed = urlparse(normalized)
    if parsed.scheme and parsed.netloc:
        return normalized
    return normalized


def generate_execution_output(
    spec: SpecSheet, plan_content: str, step: int | None = None
) -> str:
    report = build_execution_report(spec, plan_content, step)
    return generate_execution_output_from_report(report)


def generate_execution_output_from_report(report: ExecutionReport) -> str:
    sections = []

    sections.append(f"# Execution Report: {report.sheet_name}")
    sections.append("")
    sections.append(f"- **Execution mode**: {report.execution_mode}")
    if report.provider_config:
        sections.append(f"- **Provider config**: {report.provider_config}")
    sections.append("")

    if report.mode == "single-step":
        if report.tasks:
            task = report.tasks[0]
            sections.append(f"## Executing Step (Row {report.requested_step}): {task.label}")
            sections.append("")
            sections.append("### Spec Data")
            for key, value in task.fields.items():
                sections.append(f"- **{key}**: {value}")
            sections.append("")
            sections.append("### Status")
            sections.append(f"- **Current status**: {task.status.upper()}")
            for note in task.notes:
                sections.append(f"- {note}")
            for artifact_path in task.artifact_paths:
                sections.append(f"- Artifact: {artifact_path}")
        else:
            sections.append(f"## Row {report.requested_step} not found in spec items")
    else:
        sections.append("## Full Execution Summary")
        sections.append("")
        for task in report.tasks:
            sections.append(f"### Row {task.row_index}: {task.label}")
            for key, value in task.fields.items():
                sections.append(f"- **{key}**: {value}")
            sections.append(f"- **Status**: {task.status.upper()}")
            if task.adapter:
                sections.append(f"- **Adapter**: {task.adapter}")
            for artifact_path in task.artifact_paths:
                sections.append(f"- **Artifact**: {artifact_path}")
            sections.append("")

    if report.skipped_notes:
        sections.append("## Skipped Notes / Instructions")
        for item in report.skipped_notes:
            reasons = ", ".join(item.get("classification_reasons", [])) or "n/a"
            sections.append(
                f"- Row {item['row_index']}: {item['label']} ({item['kind']}; reasons: {reasons})"
            )
        sections.append("")

    if report.work_items:
        sections.append("## Work Items")
        for item in report.work_items:
            sections.append(f"- **{item.title}** [{item.status}] via {item.provider}")
            if item.external_id:
                sections.append(f"  External ID: {item.external_id}")
            if item.url:
                sections.append(f"  URL: {item.url}")
            for artifact_path in item.artifact_paths:
                sections.append(f"  Artifact: {artifact_path}")
        sections.append("")

    sections.append("## Notes")
    for note in report.notes:
        sections.append(f"- {note}")

    return "\n".join(sections)
