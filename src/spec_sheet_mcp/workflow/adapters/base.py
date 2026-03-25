from abc import ABC, abstractmethod
from pathlib import Path

from spec_sheet_mcp.workflow.contracts import ExecutionReport, ProviderConfig
from spec_sheet_mcp.workflow.models import WorkflowContext


class ProviderExecutionError(ValueError):
    def __init__(
        self,
        *,
        provider: str,
        code: str,
        message: str,
        retryable: bool = False,
        details: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.code = code
        self.message = message
        self.retryable = retryable
        self.details = details or {}

    def as_dict(self) -> dict[str, object]:
        return {
            "provider": self.provider,
            "code": self.code,
            "message": self.message,
            "retryable": self.retryable,
            "details": self.details,
        }


class ExecutionAdapter(ABC):
    """Adapter interface for execution side effects."""

    name: str
    description: str = ""
    category: str = "generic"
    supports_live_execution: bool = False
    supported_profiles: list[str] = []
    output_formats: list[str] = []
    supported_execution_modes: list[str] = ["draft"]
    requires_provider_config: bool = False
    draft_behavior: str = ""
    live_behavior: str = ""
    provider_config_required_fields: dict[str, list[str]] = {}
    provider_config_optional_fields: list[str] = []
    provider_config_examples: list[dict[str, str]] = []
    provider_presets: list[dict[str, object]] = []

    @abstractmethod
    def execute(
        self,
        ctx: WorkflowContext,
        report: ExecutionReport,
        workflow_dir: Path,
        profile: str | None = None,
        provider_config: ProviderConfig | None = None,
    ) -> ExecutionReport:
        """Apply execution side effects and return an updated report."""

    def provider_config_schema(self) -> dict[str, object]:
        properties: dict[str, object] = {
            "provider": {"type": "string", "const": self.name},
            "mode": {
                "type": "string",
                "enum": self.supported_execution_modes,
                "default": self.supported_execution_modes[0],
            },
            "target": {"type": "string"},
            "project": {"type": "string"},
            "repository": {"type": "string"},
            "team": {"type": "string"},
            "base_url": {"type": "string"},
            "token_env_var": {"type": "string"},
            "additional": {
                "type": "object",
                "additionalProperties": {"type": "string"},
                "properties": {
                    "timeout_seconds": {"type": "string"},
                    "max_attempts": {"type": "string"},
                    "backoff_seconds": {"type": "string"},
                },
            },
        }
        return {
            "type": "object",
            "required": ["provider"],
            "properties": properties,
            "required_by_mode": self.provider_config_required_fields,
            "optional_fields": self.provider_config_optional_fields,
            "examples": self.provider_config_examples,
        }

    def runtime_options(self, provider_config: ProviderConfig | None) -> dict[str, float | int]:
        additional = provider_config.additional if provider_config else {}
        timeout_seconds = self._parse_float_option(
            additional.get("timeout_seconds"),
            option_name="timeout_seconds",
            default=30.0,
            minimum=0.1,
        )
        max_attempts = self._parse_int_option(
            additional.get("max_attempts"),
            option_name="max_attempts",
            default=1,
            minimum=1,
        )
        backoff_seconds = self._parse_float_option(
            additional.get("backoff_seconds"),
            option_name="backoff_seconds",
            default=0.0,
            minimum=0.0,
        )
        return {
            "timeout_seconds": timeout_seconds,
            "max_attempts": max_attempts,
            "backoff_seconds": backoff_seconds,
        }

    def build_transport(self, provider_config: ProviderConfig | None):
        from .transport import ProviderRuntimeOptions, ProviderTransport

        options = self.runtime_options(provider_config)
        return ProviderTransport(
            provider=self.name,
            options=ProviderRuntimeOptions(
                timeout_seconds=float(options["timeout_seconds"]),
                max_attempts=int(options["max_attempts"]),
                backoff_seconds=float(options["backoff_seconds"]),
            ),
        )

    def post_json_with_retries(
        self,
        *,
        url: str,
        headers: dict[str, str],
        payload: dict[str, object],
        provider_config: ProviderConfig | None,
        error_message: str,
        error_details: dict[str, object] | None = None,
    ):
        return self.build_transport(provider_config).post_json(
            url=url,
            headers=headers,
            payload=payload,
            error_message=error_message,
            error_details=error_details,
        )

    def _parse_float_option(
        self,
        raw_value: str | None,
        *,
        option_name: str,
        default: float,
        minimum: float,
    ) -> float:
        if raw_value in (None, ""):
            return default
        try:
            value = float(raw_value)
        except ValueError as exc:
            raise ValueError(
                f"Provider config additional.{option_name} must be a number, got '{raw_value}'."
            ) from exc
        if value < minimum:
            raise ValueError(
                f"Provider config additional.{option_name} must be >= {minimum}, got {value}."
            )
        return value

    def _parse_int_option(
        self,
        raw_value: str | None,
        *,
        option_name: str,
        default: int,
        minimum: int,
    ) -> int:
        if raw_value in (None, ""):
            return default
        try:
            value = int(raw_value)
        except ValueError as exc:
            raise ValueError(
                f"Provider config additional.{option_name} must be an integer, got '{raw_value}'."
            ) from exc
        if value < minimum:
            raise ValueError(
                f"Provider config additional.{option_name} must be >= {minimum}, got {value}."
            )
        return value

    def capability_metadata(self) -> dict[str, object]:
        recommended_mode = "live" if "live" in self.supported_execution_modes else "draft"
        return {
            "name": self.name,
            "description": self.description,
            "category": self.category,
            "supports_live_execution": self.supports_live_execution,
            "supported_profiles": self.supported_profiles,
            "output_formats": self.output_formats,
            "supported_execution_modes": self.supported_execution_modes,
            "recommended_execution_mode": recommended_mode,
            "requires_provider_config": self.requires_provider_config,
            "draft_behavior": self.draft_behavior,
            "live_behavior": self.live_behavior,
            "runtime_options": {
                "timeout_seconds": "HTTP timeout in seconds for live provider calls.",
                "max_attempts": "Maximum number of HTTP attempts for retryable provider calls.",
                "backoff_seconds": "Sleep interval between retry attempts.",
            },
            "provider_config_schema": self.provider_config_schema(),
        }

    def preset_metadata(self) -> dict[str, object]:
        return {
            "adapter": self.name,
            "category": self.category,
            "supported_profiles": self.supported_profiles,
            "presets": self.provider_presets,
            "examples": self.provider_config_examples,
        }
