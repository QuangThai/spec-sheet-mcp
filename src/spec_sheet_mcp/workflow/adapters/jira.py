import base64
import json
import os
import re
from pathlib import Path

from spec_sheet_mcp.workflow.contracts import ExecutionReport, ProviderConfig, WorkItemResult
from spec_sheet_mcp.workflow.models import WorkflowContext
from spec_sheet_mcp.workflow.work_items import build_work_item_plan

from .base import ExecutionAdapter, ProviderExecutionError


class JiraExecutionAdapter(ExecutionAdapter):
    """Prepare Jira issue drafts and optionally create issues via the Jira REST API."""

    name = "jira"
    description = "Prepare Jira-compatible issue drafts with project and issue-type mapping."
    category = "provider-work-items"
    supported_profiles = ["project-key", "default"]
    output_formats = ["json"]
    supported_execution_modes = ["draft", "live"]
    supports_live_execution = True
    requires_provider_config = False
    draft_behavior = "Writes Jira issue payload drafts to local JSON artifacts."
    live_behavior = "Creates Jira issues through the REST API and stores API result artifacts."
    provider_config_required_fields = {"live": ["provider", "project", "base_url"]}
    provider_config_optional_fields = [
        "mode",
        "target",
        "token_env_var",
        "additional",
        "additional.timeout_seconds",
        "additional.max_attempts",
        "additional.backoff_seconds",
    ]
    provider_config_examples = [
        {
            "provider": "jira",
            "mode": "draft",
            "project": "ENG",
            "base_url": "https://your-domain.atlassian.net",
        },
        {
            "provider": "jira",
            "mode": "live",
            "project": "ENG",
            "base_url": "https://your-domain.atlassian.net",
            "token_env_var": "JIRA_API_TOKEN",
        },
    ]
    provider_presets = [
        {
            "name": "jira-project-draft",
            "description": "Prepare Jira issue drafts for a project without network calls.",
            "execution_mode": "draft",
            "profile_hint": "project-key",
            "provider_config": {
                "provider": "jira",
                "mode": "draft",
            },
        },
        {
            "name": "jira-project-live-bearer",
            "description": "Create Jira issues with bearer auth using JIRA_API_TOKEN.",
            "execution_mode": "live",
            "profile_hint": "project-key",
            "provider_config": {
                "provider": "jira",
                "mode": "live",
                "token_env_var": "JIRA_API_TOKEN",
            },
        },
        {
            "name": "jira-project-live-basic",
            "description": (
                "Create Jira issues with basic auth using email_env_var + "
                "JIRA_API_TOKEN."
            ),
            "execution_mode": "live",
            "profile_hint": "project-key",
            "provider_config": {
                "provider": "jira",
                "mode": "live",
                "token_env_var": "JIRA_API_TOKEN",
                "additional": {"email_env_var": "JIRA_EMAIL"},
            },
        },
    ]

    def execute(
        self,
        ctx: WorkflowContext,
        report: ExecutionReport,
        workflow_dir: Path,
        profile: str | None = None,
        provider_config: ProviderConfig | None = None,
    ) -> ExecutionReport:
        issues_dir = workflow_dir / "jira"
        issues_dir.mkdir(parents=True, exist_ok=True)

        plan = build_work_item_plan(report, profile=profile or "jira")
        plan_path = issues_dir / "work_items.jira.json"
        prepared_items = []
        results = []
        updated_tasks = []

        for item, task in zip(plan.items, report.tasks, strict=False):
            issue_payload = {
                "item_id": item.item_id,
                "provider": self.name,
                "profile": profile or "default",
                "summary": _format_summary(item.title),
                "description": _format_description(item),
                "labels": _normalize_labels(item.labels),
                "priority": item.priority.lower(),
                "project_key": (
                    provider_config.project
                    if provider_config and provider_config.project
                    else profile or None
                ),
                "issue_type": _resolve_issue_type(item, provider_config),
                "metadata": {
                    "source_row_index": item.source_row_index,
                    "dependencies": item.dependencies,
                    "source_fields": item.source_fields,
                    "provider_metadata": item.provider_metadata,
                },
            }
            prepared_items.append(issue_payload)

            artifact_path = issues_dir / f"{item.item_id}.jira.json"
            artifact_path.write_text(json.dumps(issue_payload, ensure_ascii=False, indent=2))

            if report.execution_mode == "live":
                live_result = self._create_live_issue(
                    issue_payload,
                    issues_dir,
                    provider_config,
                    profile=profile,
                )
                results.append(live_result)
                task_status = "created"
                task_notes = [
                    *task.notes,
                    "Jira issue created via API",
                    f"Profile: {profile or 'default'}",
                ]
                task_artifacts = [
                    *task.artifact_paths,
                    str(artifact_path),
                    *live_result.artifact_paths,
                ]
                external_refs = [ref for ref in [live_result.url, live_result.external_id] if ref]
            else:
                results.append(
                    WorkItemResult(
                        item_id=item.item_id,
                        title=issue_payload["summary"],
                        provider=self.name,
                        status="drafted",
                        artifact_paths=[str(artifact_path)],
                        notes=[
                            "Jira issue draft prepared locally.",
                            "No external provider was called.",
                        ],
                    )
                )
                task_status = "drafted"
                task_notes = [
                    *task.notes,
                    "Jira issue draft generated",
                    f"Profile: {profile or 'default'}",
                ]
                task_artifacts = [*task.artifact_paths, str(artifact_path)]
                external_refs = []

            updated_tasks.append(
                task.model_copy(
                    update={
                        "status": task_status,
                        "adapter": self.name,
                        "artifact_paths": task_artifacts,
                        "external_refs": [*task.external_refs, *external_refs],
                        "notes": task_notes,
                    }
                )
            )

        plan_path.write_text(
            json.dumps(
                {
                    "provider": self.name,
                    "profile": profile or "default",
                    "sheet_name": report.sheet_name,
                    "issues": prepared_items,
                },
                ensure_ascii=False,
                indent=2,
            )
        )

        return report.model_copy(
            update={
                "adapter": self.name,
                "profile": profile or "default",
                "tasks": updated_tasks,
                "work_items": results,
                "notes": [
                    *report.notes,
                    (
                        f"Jira issue drafts written to {plan_path}"
                        if report.execution_mode == "draft"
                        else f"Jira issue execution artifacts written to {plan_path}"
                    ),
                ],
            }
        )

    def _create_live_issue(
        self,
        issue_payload: dict[str, object],
        issues_dir: Path,
        provider_config: ProviderConfig | None,
        *,
        profile: str | None,
    ) -> WorkItemResult:
        if provider_config is None:
            raise ProviderExecutionError(
                provider=self.name,
                code="provider_config_missing",
                message=(
                    "Jira live execution requires provider_config with project, "
                    "base_url, and token settings."
                ),
                details={"required_fields": ["provider", "project", "base_url"]},
            )
        self.runtime_options(provider_config)

        project_key = provider_config.project or provider_config.target or profile
        if not project_key:
            raise ProviderExecutionError(
                provider=self.name,
                code="project_missing",
                message="Jira live execution requires provider_config.project or profile.",
                details={"profile": profile},
            )

        base_url = (provider_config.base_url or "").rstrip("/")
        if not base_url:
            raise ProviderExecutionError(
                provider=self.name,
                code="base_url_missing",
                message="Jira live execution requires provider_config.base_url.",
            )

        token_env_var = provider_config.token_env_var or "JIRA_API_TOKEN"
        token = os.getenv(token_env_var)
        if not token:
            raise ProviderExecutionError(
                provider=self.name,
                code="token_missing",
                message=f"Jira live execution requires token in env var '{token_env_var}'.",
                details={"token_env_var": token_env_var},
            )

        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        email_env_var = (
            provider_config.additional.get("email_env_var")
            if provider_config.additional
            else None
        )
        email = os.getenv(email_env_var) if email_env_var else None
        if email:
            basic = base64.b64encode(f"{email}:{token}".encode("utf-8")).decode("utf-8")
            headers["Authorization"] = f"Basic {basic}"
        else:
            headers["Authorization"] = f"Bearer {token}"

        response = self.post_json_with_retries(
            url=f"{base_url}/rest/api/3/issue",
            headers=headers,
            payload={
                "fields": {
                    "project": {"key": project_key},
                    "summary": issue_payload["summary"],
                    "description": issue_payload["description"],
                    "issuetype": {"name": issue_payload["issue_type"]},
                    "labels": issue_payload["labels"],
                }
            },
            provider_config=provider_config,
            error_message="Jira API request failed",
            error_details={"project": project_key, "base_url": base_url},
        )
        issue = response.json()

        result_path = issues_dir / f"{issue_payload['item_id']}.jira.result.json"
        result_path.write_text(json.dumps(issue, ensure_ascii=False, indent=2))

        issue_key = str(issue.get("key")) if issue.get("key") else None
        issue_url = issue.get("self") or (f"{base_url}/browse/{issue_key}" if issue_key else None)
        return WorkItemResult(
            item_id=str(issue_payload["item_id"]),
            title=str(issue_payload["summary"]),
            provider=self.name,
            status="created",
            provider_request_id=response.extensions.get("provider_request_id"),
            external_id=issue_key,
            url=issue_url,
            artifact_paths=[str(result_path)],
            notes=[
                f"Jira issue created in project {project_key}.",
                f"Token source: {token_env_var}",
                f"Auth mode: {'basic' if email else 'bearer'}",
            ],
        )


def _format_summary(title: str) -> str:
    return " ".join(title.split())[:255]


def _resolve_issue_type(item, provider_config: ProviderConfig | None) -> str:
    if provider_config and provider_config.additional.get("issue_type"):
        return provider_config.additional["issue_type"]

    item_type = (
        item.provider_metadata.get("issue_type")
        or item.source_fields.get("Type")
        or ""
    ).lower()
    if item_type in {"bug", "defect"}:
        return "Bug"
    if item_type in {"task", "chore"}:
        return "Task"
    return "Story"


def _format_description(item) -> dict[str, object]:
    lines = [
        item.description,
        "",
        "Acceptance criteria:",
    ]
    if item.acceptance_criteria:
        lines.extend(f"- {criterion}" for criterion in item.acceptance_criteria)
    else:
        lines.append("- Define acceptance criteria")

    lines.extend(["", "Source fields:"])
    for key, value in item.source_fields.items():
        lines.append(f"- {key}: {value}")

    if item.dependencies:
        lines.extend(["", "Dependencies:"])
        lines.extend(f"- {dependency}" for dependency in item.dependencies)

    lines.extend(
        [
            "",
            f"Traceability: source row {item.source_row_index}, work item {item.item_id}",
        ]
    )

    return {
        "type": "doc",
        "version": 1,
        "content": [
            {
                "type": "paragraph",
                "content": [{"type": "text", "text": "\n".join(lines)}],
            }
        ],
    }


def _normalize_labels(labels: list[str]) -> list[str]:
    normalized = []
    for label in labels:
        slug = re.sub(r"[^0-9A-Za-z._-]+", "-", label.strip()).strip("-").lower()
        if slug:
            normalized.append(slug[:255])

    deduped = []
    for label in normalized:
        if label not in deduped:
            deduped.append(label)
    return deduped
