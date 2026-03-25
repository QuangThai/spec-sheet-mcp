import json
import os
import re
from pathlib import Path

from spec_sheet_mcp.workflow.contracts import ExecutionReport, ProviderConfig, WorkItemResult
from spec_sheet_mcp.workflow.models import WorkflowContext
from spec_sheet_mcp.workflow.work_items import build_work_item_plan

from .base import ExecutionAdapter, ProviderExecutionError


class GitHubIssuesExecutionAdapter(ExecutionAdapter):
    """Prepare GitHub Issues-ready artifacts without calling the GitHub API."""

    name = "github-issues"
    description = "Prepare GitHub Issues-compatible title, body, and label drafts."
    category = "provider-work-items"
    supported_profiles = ["owner/repo", "default"]
    output_formats = ["json"]
    supported_execution_modes = ["draft", "live"]
    supports_live_execution = True
    requires_provider_config = False
    draft_behavior = "Writes GitHub Issues payload drafts to local JSON artifacts."
    live_behavior = "Creates GitHub Issues through the REST API and stores API result artifacts."
    provider_config_required_fields = {"live": ["provider", "repository"]}
    provider_config_optional_fields = [
        "mode",
        "target",
        "base_url",
        "token_env_var",
        "additional",
        "additional.timeout_seconds",
        "additional.max_attempts",
        "additional.backoff_seconds",
    ]
    provider_config_examples = [
        {
            "provider": "github-issues",
            "mode": "draft",
            "repository": "owner/repo",
        },
        {
            "provider": "github-issues",
            "mode": "live",
            "repository": "owner/repo",
            "token_env_var": "GITHUB_TOKEN",
        },
    ]
    provider_presets = [
        {
            "name": "github-repo-draft",
            "description": (
                "Prepare GitHub Issues drafts for a target repository without "
                "network calls."
            ),
            "execution_mode": "draft",
            "profile_hint": "owner/repo",
            "provider_config": {"provider": "github-issues", "mode": "draft"},
        },
        {
            "name": "github-repo-live",
            "description": "Create GitHub Issues in a target repository using GITHUB_TOKEN.",
            "execution_mode": "live",
            "profile_hint": "owner/repo",
            "provider_config": {
                "provider": "github-issues",
                "mode": "live",
                "token_env_var": "GITHUB_TOKEN",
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
        issues_dir = workflow_dir / "github-issues"
        issues_dir.mkdir(parents=True, exist_ok=True)

        plan = build_work_item_plan(report, profile=profile or "github")
        plan_path = issues_dir / "work_items.github.json"
        prepared_items = []
        results = []
        updated_tasks = []

        for item, task in zip(plan.items, report.tasks, strict=False):
            issue_payload = {
                "item_id": item.item_id,
                "provider": self.name,
                "profile": profile or "default",
                "title": _format_issue_title(item.title),
                "body": _format_issue_body(item),
                "labels": _normalize_labels(item.labels),
                "assignees": [item.assignee_hint] if item.assignee_hint else [],
                "metadata": {
                    "source_row_index": item.source_row_index,
                    "priority": item.priority,
                    "dependencies": item.dependencies,
                    "source_fields": item.source_fields,
                    "provider_metadata": item.provider_metadata,
                },
            }
            prepared_items.append(issue_payload)

            artifact_path = issues_dir / f"{item.item_id}.github-issue.json"
            artifact_path.write_text(
                json.dumps(issue_payload, ensure_ascii=False, indent=2)
            )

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
                    "GitHub Issue created via API",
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
                        title=issue_payload["title"],
                        provider=self.name,
                        status="drafted",
                        artifact_paths=[str(artifact_path)],
                        notes=[
                            "GitHub Issue draft prepared locally.",
                            "No external provider was called.",
                        ],
                    )
                )
                task_status = "drafted"
                task_notes = [
                    *task.notes,
                    "GitHub Issue draft generated",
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
                        f"GitHub Issue drafts written to {plan_path}"
                        if report.execution_mode == "draft"
                        else f"GitHub Issue execution artifacts written to {plan_path}"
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
                    "GitHub live execution requires provider_config with repository and "
                    "token_env_var."
                ),
                details={"required_fields": ["provider", "repository"]},
            )
        self.runtime_options(provider_config)

        repository = provider_config.repository or provider_config.target or profile
        if not repository:
            raise ProviderExecutionError(
                provider=self.name,
                code="repository_missing",
                message="GitHub live execution requires provider_config.repository or profile.",
                details={"profile": profile},
            )

        token_env_var = provider_config.token_env_var or "GITHUB_TOKEN"
        token = os.getenv(token_env_var)
        if not token:
            raise ProviderExecutionError(
                provider=self.name,
                code="token_missing",
                message=f"GitHub live execution requires token in env var '{token_env_var}'.",
                details={"token_env_var": token_env_var},
            )

        base_url = (provider_config.base_url or "https://api.github.com").rstrip("/")
        response = self.post_json_with_retries(
            url=f"{base_url}/repos/{repository}/issues",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            payload={
                "title": issue_payload["title"],
                "body": issue_payload["body"],
                "labels": issue_payload["labels"],
                "assignees": issue_payload["assignees"],
            },
            provider_config=provider_config,
            error_message="GitHub API request failed",
            error_details={"repository": repository, "base_url": base_url},
        )
        issue = response.json()

        result_path = issues_dir / f"{issue_payload['item_id']}.github-issue.result.json"
        result_path.write_text(json.dumps(issue, ensure_ascii=False, indent=2))

        return WorkItemResult(
            item_id=str(issue_payload["item_id"]),
            title=str(issue["title"]),
            provider=self.name,
            status="created",
            provider_request_id=response.extensions.get("provider_request_id"),
            external_id=str(issue["number"]),
            url=issue.get("html_url"),
            artifact_paths=[str(result_path)],
            notes=[
                f"GitHub Issue created in {repository}.",
                f"Token source: {token_env_var}",
            ],
        )


def _format_issue_title(title: str) -> str:
    cleaned = " ".join(title.split())
    return cleaned[:120]


def _format_issue_body(item) -> str:
    sections = [
        "## Summary",
        item.description,
        "",
        "## Acceptance Criteria",
    ]
    if item.acceptance_criteria:
        sections.extend(f"- [ ] {criterion}" for criterion in item.acceptance_criteria)
    else:
        sections.append("- [ ] Define acceptance criteria")

    sections.extend(["", "## Source Fields"])
    for key, value in item.source_fields.items():
        sections.append(f"- **{key}**: {value}")

    if item.dependencies:
        sections.extend(["", "## Dependencies"])
        sections.extend(f"- {dependency}" for dependency in item.dependencies)

    sections.extend(
        [
            "",
            "## Traceability",
            f"- Source row: {item.source_row_index}",
            f"- Work item id: {item.item_id}",
        ]
    )
    return "\n".join(sections)


def _normalize_labels(labels: list[str]) -> list[str]:
    normalized = []
    for label in labels:
        slug = re.sub(r"[^0-9A-Za-z._/-]+", "-", label.strip()).strip("-").lower()
        if slug:
            normalized.append(slug[:50])

    deduped = []
    for label in normalized:
        if label not in deduped:
            deduped.append(label)
    return deduped
