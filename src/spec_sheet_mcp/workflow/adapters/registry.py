from .base import ExecutionAdapter
from .filesystem import FilesystemWorklogExecutionAdapter
from .github_issues import GitHubIssuesExecutionAdapter
from .jira import JiraExecutionAdapter
from .linear import LinearExecutionAdapter
from .work_items_dry_run import DryRunWorkItemsExecutionAdapter


def get_execution_adapter(name: str | None = None) -> ExecutionAdapter:
    adapter_name = name or FilesystemWorklogExecutionAdapter.name
    adapters = _build_adapters()
    if adapter_name not in adapters:
        raise ValueError(
            f"Unknown execution adapter: {adapter_name}. "
            f"Available adapters: {', '.join(sorted(adapters))}"
        )
    return adapters[adapter_name]


def get_execution_adapter_metadata(name: str) -> dict[str, object]:
    return get_execution_adapter(name).capability_metadata()


def get_execution_adapter_presets(name: str) -> dict[str, object]:
    return get_execution_adapter(name).preset_metadata()


def list_execution_adapter_presets() -> list[dict[str, object]]:
    presets = []
    for adapter in _build_adapters().values():
        presets.append(adapter.preset_metadata())
    return sorted(presets, key=lambda item: str(item["adapter"]))


def list_execution_adapters() -> list[dict[str, object]]:
    adapters = []
    for adapter in _build_adapters().values():
        adapters.append(adapter.capability_metadata())
    return sorted(adapters, key=lambda item: str(item["name"]))


def _build_adapters() -> dict[str, ExecutionAdapter]:
    return {
        FilesystemWorklogExecutionAdapter.name: FilesystemWorklogExecutionAdapter(),
        GitHubIssuesExecutionAdapter.name: GitHubIssuesExecutionAdapter(),
        JiraExecutionAdapter.name: JiraExecutionAdapter(),
        LinearExecutionAdapter.name: LinearExecutionAdapter(),
        DryRunWorkItemsExecutionAdapter.name: DryRunWorkItemsExecutionAdapter(),
    }
