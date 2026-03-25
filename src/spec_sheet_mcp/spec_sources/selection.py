from __future__ import annotations

from dataclasses import dataclass

from spec_sheet_mcp.sheets.models import SpecSheet
from spec_sheet_mcp.sheets.parser import normalize_text

from .models import (
    SpecCandidateAssessment,
    SpecSelectionPolicy,
    SpecSelectionReport,
    SpecValidationProfile,
)

DEFAULT_SPEC_SELECTION_POLICY = SpecSelectionPolicy(
    required_column_groups=["item_name"],
    preferred_column_groups=[
        "identifier",
        "item_type",
        "required",
        "validation",
        "condition",
        "action",
        "destination",
        "notes",
    ],
    header_aliases={
        "identifier": ["no", "no.", "id", "identifier", "番号", "項番"],
        "item_name": [
            "item name",
            "field name",
            "name",
            "label",
            "項目名",
            "名称",
            "フィールド名",
        ],
        "item_type": [
            "type",
            "item type",
            "field type",
            "data type",
            "datatype",
            "項目タイプ",
            "型",
            "データ型",
        ],
        "required": [
            "required",
            "mandatory",
            "required/optional",
            "必須",
            "必須/任意",
        ],
        "validation": [
            "validation",
            "constraint",
            "constraints",
            "rule",
            "rules",
            "input constraints",
            "入力制限",
            "制約",
            "バリデーション",
        ],
        "condition": [
            "condition",
            "display condition",
            "visibility",
            "表示条件",
            "条件",
        ],
        "action": ["action", "behavior", "アクション", "動作"],
        "destination": ["destination", "target", "link target", "遷移先", "遷移"],
        "notes": ["notes", "remarks", "comment", "備考", "注記"],
    },
)

DEFAULT_SPEC_VALIDATION_PROFILE = SpecValidationProfile(
    name="default",
    description=(
        "Balanced bilingual profile. Requires an item-name column and prefers "
        "common English/Japanese spec headers."
    ),
    policy=DEFAULT_SPEC_SELECTION_POLICY,
)

STRICT_EN_SPEC_VALIDATION_PROFILE = SpecValidationProfile(
    name="strict_en",
    description=(
        "English-leaning profile. Requires English-style item name, type, and "
        "required columns to reduce ambiguous bilingual selection."
    ),
    policy=SpecSelectionPolicy(
        required_column_groups=["item_name_en", "item_type_en", "required_en"],
        preferred_column_groups=["identifier_en", "validation_en", "notes_en"],
        header_aliases={
            "identifier_en": ["no", "no.", "id", "identifier"],
            "item_name_en": ["item name", "field name", "name", "label"],
            "item_type_en": ["type", "item type", "field type", "data type", "datatype"],
            "required_en": ["required", "mandatory", "required/optional"],
            "validation_en": [
                "validation",
                "constraint",
                "constraints",
                "rule",
                "rules",
                "input constraints",
            ],
            "notes_en": ["notes", "remarks", "comment"],
        },
        minimum_data_rows=1,
        minimum_score=10.0,
        ambiguity_score_delta=1.5,
        fail_on_ambiguity=True,
    ),
)

STRICT_JA_SPEC_VALIDATION_PROFILE = SpecValidationProfile(
    name="strict_ja",
    description=(
        "Japanese-leaning profile. Requires Japanese-style item name, type, and "
        "required columns to reduce ambiguous bilingual selection."
    ),
    policy=SpecSelectionPolicy(
        required_column_groups=["item_name_ja", "item_type_ja", "required_ja"],
        preferred_column_groups=["identifier_ja", "validation_ja", "notes_ja"],
        header_aliases={
            "identifier_ja": ["番号", "項番", "no"],
            "item_name_ja": ["項目名", "名称", "フィールド名"],
            "item_type_ja": ["項目タイプ", "型", "データ型"],
            "required_ja": ["必須", "必須/任意"],
            "validation_ja": ["入力制限", "制約", "バリデーション"],
            "notes_ja": ["備考", "注記"],
        },
        minimum_data_rows=1,
        minimum_score=10.0,
        ambiguity_score_delta=1.5,
        fail_on_ambiguity=True,
    ),
)

BUILTIN_SPEC_VALIDATION_PROFILES: dict[str, SpecValidationProfile] = {
    DEFAULT_SPEC_VALIDATION_PROFILE.name: DEFAULT_SPEC_VALIDATION_PROFILE,
    STRICT_EN_SPEC_VALIDATION_PROFILE.name: STRICT_EN_SPEC_VALIDATION_PROFILE,
    STRICT_JA_SPEC_VALIDATION_PROFILE.name: STRICT_JA_SPEC_VALIDATION_PROFILE,
}


class SpecSelectionError(ValueError):
    def __init__(
        self,
        code: str,
        message: str,
        report: SpecSelectionReport,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.report = report


@dataclass
class ParsedSheetCandidate:
    sheet_name: str
    spec: SpecSheet


def list_validation_profiles() -> list[dict[str, object]]:
    return [
        {
            "name": profile.name,
            "description": profile.description,
            "policy": profile.policy.model_dump(),
        }
        for profile in BUILTIN_SPEC_VALIDATION_PROFILES.values()
    ]


def resolve_validation_profile(
    profile: str | dict[str, object] | SpecValidationProfile | None,
) -> SpecValidationProfile:
    if profile is None:
        return DEFAULT_SPEC_VALIDATION_PROFILE
    if isinstance(profile, SpecValidationProfile):
        return profile
    if isinstance(profile, str):
        builtin = BUILTIN_SPEC_VALIDATION_PROFILES.get(profile)
        if builtin is None:
            raise ValueError(
                f"Unknown validation profile: {profile}. "
                f"Available profiles: {', '.join(BUILTIN_SPEC_VALIDATION_PROFILES)}"
            )
        return builtin
    return SpecValidationProfile.model_validate(profile)


def _normalized_header_set(spec: SpecSheet) -> set[str]:
    return {
        normalize_text(header).lower()
        for header in spec.headers
        if normalize_text(header)
    }


def assess_spec_candidate(
    spec: SpecSheet,
    policy: SpecSelectionPolicy = DEFAULT_SPEC_SELECTION_POLICY,
) -> SpecCandidateAssessment:
    header_set = _normalized_header_set(spec)
    matched_groups: list[str] = []
    reasons: list[str] = []
    score = 0.0

    if spec.header_row_index >= 0:
        score += 8.0
        reasons.append("header_row_detected")
    else:
        reasons.append("no_header_row_detected")

    if spec.headers:
        header_bonus = min(len(spec.headers) * 0.25, 4.0)
        score += header_bonus
        reasons.append(f"header_count={len(spec.headers)}")

    if spec.items:
        item_bonus = min(len(spec.items) * 0.5, 6.0)
        score += item_bonus
        reasons.append(f"item_count={len(spec.items)}")

    for group, aliases in policy.header_aliases.items():
        alias_set = {normalize_text(alias).lower() for alias in aliases}
        if header_set & alias_set:
            matched_groups.append(group)
            if group in policy.required_column_groups:
                score += 4.0
            elif group in policy.preferred_column_groups:
                score += 2.0
            else:
                score += 1.0

    missing_required = [
        group for group in policy.required_column_groups if group not in matched_groups
    ]
    if missing_required:
        score -= 4.0 * len(missing_required)
        reasons.append(f"missing_required={','.join(missing_required)}")

    generic_headers = sum(1 for header in spec.headers if header.startswith("column"))
    if generic_headers and generic_headers == len(spec.headers):
        score -= 2.0
        reasons.append("all_headers_generic")

    if len(spec.items) < policy.minimum_data_rows:
        score -= 2.0
        reasons.append("below_minimum_data_rows")

    if not matched_groups:
        reasons.append("no_alias_matches")

    if (
        not missing_required
        and spec.header_row_index >= 0
        and len(spec.items) >= policy.minimum_data_rows
        and score >= max(policy.minimum_score + 3.0, 12.0)
    ):
        confidence = "high"
    elif (
        not missing_required
        and spec.header_row_index >= 0
        and score >= policy.minimum_score
    ):
        confidence = "medium"
    else:
        confidence = "low"

    return SpecCandidateAssessment(
        sheet_name=spec.sheet_name,
        score=round(score, 2),
        confidence=confidence,
        matched_column_groups=matched_groups,
        missing_required_groups=missing_required,
        header_count=len(spec.headers),
        item_count=len(spec.items),
        header_row_index=spec.header_row_index,
        detected_language=spec.detected_language,
        reasons=reasons,
    )


def select_best_candidate(
    candidates: list[ParsedSheetCandidate],
    policy: SpecSelectionPolicy = DEFAULT_SPEC_SELECTION_POLICY,
) -> tuple[ParsedSheetCandidate, SpecSelectionReport]:
    report = preview_candidate_selection(candidates, policy)
    ranked = report.candidates

    if not ranked:
        raise SpecSelectionError(
            "spec_selection_failed",
            "No candidate sheets were available to evaluate.",
            report,
        )

    if report.selected_sheet_name is None:
        code = "spec_selection_ambiguous" if report.ambiguity_detected else "spec_selection_failed"
        message = (
            "Automatic spec selection is ambiguous across multiple candidate sheets."
            if code == "spec_selection_ambiguous"
            else "Could not identify a confident spec sheet automatically."
        )
        raise SpecSelectionError(code, message, report)

    chosen = next(
        candidate for candidate in candidates if candidate.sheet_name == report.selected_sheet_name
    )
    return chosen, report


def preview_candidate_selection(
    candidates: list[ParsedSheetCandidate],
    policy: SpecSelectionPolicy = DEFAULT_SPEC_SELECTION_POLICY,
) -> SpecSelectionReport:
    assessments = [assess_spec_candidate(candidate.spec, policy) for candidate in candidates]
    ranked = sorted(assessments, key=lambda assessment: assessment.score, reverse=True)

    if not ranked:
        return SpecSelectionReport(
            strategy="structure_and_alias_scoring",
            ambiguity_detected=True,
            ambiguity_reason="No candidate sheets were available to evaluate.",
            candidates=[],
        )

    best = ranked[0]
    report = SpecSelectionReport(
        strategy="structure_and_alias_scoring",
        selected_sheet_name=best.sheet_name,
        confidence=best.confidence,
        candidates=ranked,
    )

    if best.score < policy.minimum_score or best.confidence == "low":
        report.selected_sheet_name = None
        report.ambiguity_detected = True
        report.ambiguity_reason = (
            "No sheet matched the minimum confidence required for automatic spec selection."
        )
        return report

    if len(ranked) > 1:
        runner_up = ranked[1]
        close_scores = (best.score - runner_up.score) <= policy.ambiguity_score_delta
        if close_scores and runner_up.confidence in {"high", "medium"} and policy.fail_on_ambiguity:
            report.selected_sheet_name = None
            report.ambiguity_detected = True
            report.ambiguity_reason = (
                "Multiple sheets look like plausible specs. Pass sheet_name explicitly "
                "or inspect the candidate report before continuing."
            )
            return report

    return report
