import json
import os
import re
from pathlib import Path

from spec_sheet_mcp.workflow.contracts import ExecutionReport, ProviderConfig, WorkItemResult
from spec_sheet_mcp.workflow.models import WorkflowContext
from spec_sheet_mcp.workflow.work_items import build_work_item_plan

from .base import ExecutionAdapter, ProviderExecutionError


class LinearExecutionAdapter(ExecutionAdapter):
    """Prepare Linear-ready issue drafts without calling the Linear API."""

    name = "linear"
    description = "Prepare Linear-compatible issue drafts with mapped priority and team metadata."
    category = "provider-work-items"
    supported_profiles = ["team-key", "default"]
    output_formats = ["json"]
    supported_execution_modes = ["draft", "live"]
    supports_live_execution = True
    requires_provider_config = False
    draft_behavior = "Writes Linear-ready issue payload drafts to local JSON artifacts."
    live_behavior = "Creates Linear issues through the GraphQL API and stores API result artifacts."
    provider_config_required_fields = {"live": ["provider", "team"]}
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
            "provider": "linear",
            "mode": "draft",
            "team": "ENG",
        },
        {
            "provider": "linear",
            "mode": "live",
            "team": "ENG",
            "token_env_var": "LINEAR_API_KEY",
        },
    ]
    provider_presets = [
        {
            "name": "linear-team-draft",
            "description": "Prepare Linear issue drafts for a team without network calls.",
            "execution_mode": "draft",
            "profile_hint": "team-key",
            "provider_config": {"provider": "linear", "mode": "draft"},
        },
        {
            "name": "linear-team-live",
            "description": "Create Linear issues for a team using LINEAR_API_KEY.",
            "execution_mode": "live",
            "profile_hint": "team-key",
            "provider_config": {
                "provider": "linear",
                "mode": "live",
                "token_env_var": "LINEAR_API_KEY",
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
        issues_dir = workflow_dir / "linear"
        issues_dir.mkdir(parents=True, exist_ok=True)

        plan = build_work_item_plan(report, profile=profile or "linear")
        plan_path = issues_dir / "work_items.linear.json"
        prepared_items = []
        results = []
        updated_tasks = []

        for item, task in zip(plan.items, report.tasks, strict=False):
            issue_payload = {
                "item_id": item.item_id,
                "provider": self.name,
                "profile": profile or "default",
                "title": _format_title(item.title),
                "description": _format_description(item),
                "labels": _normalize_labels(item.labels),
                "priority": _map_priority(item.priority),
                "team_key": profile or None,
                "assignee_email": item.assignee_hint,
                "metadata": {
                    "source_row_index": item.source_row_index,
                    "dependencies": item.dependencies,
                    "source_fields": item.source_fields,
                    "provider_metadata": item.provider_metadata,
                },
            }
            prepared_items.append(issue_payload)

            artifact_path = issues_dir / f"{item.item_id}.linear.json"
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
                    "Linear issue created via API",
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
                            "Linear issue draft prepared locally.",
                            "No external provider was called.",
                        ],
                    )
                )
                task_status = "drafted"
                task_notes = [
                    *task.notes,
                    "Linear issue draft generated",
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
                        f"Linear issue drafts written to {plan_path}"
                        if report.execution_mode == "draft"
                        else f"Linear issue execution artifacts written to {plan_path}"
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
                    "Linear live execution requires provider_config with team and "
                    "token_env_var."
                ),
                details={"required_fields": ["provider", "team"]},
            )
        self.runtime_options(provider_config)

        team_key = provider_config.team or provider_config.target or profile
        if not team_key:
            raise ProviderExecutionError(
                provider=self.name,
                code="team_missing",
                message="Linear live execution requires provider_config.team or profile.",
                details={"profile": profile},
            )

        token_env_var = provider_config.token_env_var or "LINEAR_API_KEY"
        token = os.getenv(token_env_var)
        if not token:
            raise ProviderExecutionError(
                provider=self.name,
                code="token_missing",
                message=f"Linear live execution requires token in env var '{token_env_var}'.",
                details={"token_env_var": token_env_var},
            )

        base_url = (provider_config.base_url or "https://api.linear.app/graphql").rstrip("/")
        team_id = self._resolve_team_id(base_url, token, team_key, provider_config)

        response = self.post_json_with_retries(
            url=base_url,
            headers={
                "Authorization": token,
                "Content-Type": "application/json",
            },
            payload={
                "query": """
                    mutation IssueCreate($input: IssueCreateInput!) {
                      issueCreate(input: $input) {
                        success
                        issue {
                          id
                          identifier
                          title
                          url
                        }
                      }
                    }
                """,
                "variables": {
                    "input": {
                        "teamId": team_id,
                        "title": issue_payload["title"],
                        "description": issue_payload["description"],
                        "priority": issue_payload["priority"],
                    }
                },
            },
            provider_config=provider_config,
            error_message="Linear API request failed",
            error_details={"team": team_key, "base_url": base_url},
        )
        payload = response.json()
        if payload.get("errors"):
            raise ProviderExecutionError(
                provider=self.name,
                code="provider_api_error",
                message=f"Linear API error: {payload['errors']}",
                retryable=False,
                details={"team": team_key},
            )

        issue = payload["data"]["issueCreate"]["issue"]
        result_path = issues_dir / f"{issue_payload['item_id']}.linear.result.json"
        result_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2))

        return WorkItemResult(
            item_id=str(issue_payload["item_id"]),
            title=str(issue["title"]),
            provider=self.name,
            status="created",
            provider_request_id=response.extensions.get("provider_request_id"),
            external_id=str(issue["identifier"]),
            url=issue.get("url"),
            artifact_paths=[str(result_path)],
            notes=[
                f"Linear issue created for team {team_key}.",
                f"Token source: {token_env_var}",
            ],
        )

    def _resolve_team_id(
        self,
        base_url: str,
        token: str,
        team_key: str,
        provider_config: ProviderConfig | None,
    ) -> str:
        response = self.post_json_with_retries(
            url=base_url,
            headers={
                "Authorization": token,
                "Content-Type": "application/json",
            },
            payload={
                "query": """
                    query Teams {
                      teams {
                        nodes {
                          id
                          key
                          name
                        }
                      }
                    }
                """
            },
            provider_config=provider_config,
            error_message="Linear team lookup failed",
            error_details={"team": team_key, "base_url": base_url},
        )
        payload = response.json()
        if payload.get("errors"):
            raise ProviderExecutionError(
                provider=self.name,
                code="provider_api_error",
                message=f"Linear API error: {payload['errors']}",
                details={"team": team_key},
            )

        for team in payload["data"]["teams"]["nodes"]:
            if team.get("key") == team_key or team.get("name") == team_key:
                return team["id"]
        raise ProviderExecutionError(
            provider=self.name,
            code="team_not_found",
            message=f"Linear team '{team_key}' was not found.",
            details={"team": team_key},
        )


def _format_title(title: str) -> str:
    return " ".join(title.split())[:120]


def _format_description(item) -> str:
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

    lines.extend(
        [
            "",
            f"Traceability: source row {item.source_row_index}, work item {item.item_id}",
        ]
    )
    return "\n".join(lines)


def _normalize_labels(labels: list[str]) -> list[str]:
    normalized = []
    for label in labels:
        slug = re.sub(r"[^0-9A-Za-z._/-]+", "-", label.strip()).strip("-").lower()
        if slug:
            normalized.append(slug[:40])

    deduped = []
    for label in normalized:
        if label not in deduped:
            deduped.append(label)
    return deduped


def _map_priority(priority: str) -> int:
    return {
        "low": 3,
        "medium": 2,
        "high": 1,
    }.get(priority.lower(), 2)
