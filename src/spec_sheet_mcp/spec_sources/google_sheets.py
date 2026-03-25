from spec_sheet_mcp.sheets.parser import parse_sheet
from spec_sheet_mcp.sheets.reader import (
    extract_gid,
    extract_spreadsheet_id,
    get_spreadsheet_info,
    read_sheet_with_fallback,
)

from .base import SpecSource
from .models import (
    LoadedSpec,
    LoadedWorkbookSpec,
    SourceKind,
    SourceMetadata,
    WorkbookScreen,
    WorkbookScreenSummary,
    WorkbookSummary,
)
from .selection import (
    ParsedSheetCandidate,
    assess_spec_candidate,
    preview_candidate_selection,
    resolve_validation_profile,
    select_best_candidate,
)


class GoogleSheetsSpecSource(SpecSource):
    """Google Sheets backed spec source.

    Uses authenticated Sheets API access when available.
    Falls back to public CSV export when the spreadsheet is publicly readable.
    """

    def __init__(
        self,
        spreadsheet_url: str,
        sheet_name: str | None = None,
        validation_profile: str | dict[str, object] | None = None,
    ):
        self.spreadsheet_url = spreadsheet_url
        self.sheet_name = sheet_name
        self.validation_profile = validation_profile

    def load(self) -> LoadedSpec:
        spreadsheet_id = extract_spreadsheet_id(self.spreadsheet_url)
        access_mode = "authenticated"
        sheet_names: list[str] = []
        profile = resolve_validation_profile(self.validation_profile)

        try:
            sheet_info = get_spreadsheet_info(self.spreadsheet_url)
            sheet_names = list(sheet_info.sheets)
            if not sheet_names:
                raise ValueError("No sheets found in spreadsheet")
            target_sheet = self.sheet_name
        except Exception:
            access_mode = "public_fallback"
            inferred_name = self.sheet_name
            if inferred_name is None:
                gid = extract_gid(self.spreadsheet_url)
                inferred_name = f"gid_{gid}" if gid else None
            if inferred_name is None:
                raise ValueError(
                    "Public sheet fallback requires sheet_name or gid in the spreadsheet URL"
                )
            info = SourceMetadata(
                kind=SourceKind.GOOGLE_SHEET,
                identifier=spreadsheet_id,
                title="",
                location=self.spreadsheet_url,
                access_mode=access_mode,
                extra={"sheet_name": inferred_name},
            )
            target_sheet = inferred_name
        else:
            info = SourceMetadata(
                kind=SourceKind.GOOGLE_SHEET,
                identifier=spreadsheet_id,
                title=sheet_info.title,
                location=self.spreadsheet_url,
                access_mode=access_mode,
                extra={"sheet_name": target_sheet} if target_sheet else {},
            )

        selection_mode = "explicit"
        selection_report: dict[str, object] | None = None

        if access_mode == "authenticated" and target_sheet is None:
            parsed_candidates: list[ParsedSheetCandidate] = []
            for candidate_name in sheet_names:
                resolved_sheet_name, data = read_sheet_with_fallback(
                    self.spreadsheet_url, candidate_name
                )
                parsed_candidates.append(
                    ParsedSheetCandidate(
                        sheet_name=resolved_sheet_name,
                        spec=parse_sheet(resolved_sheet_name, data),
                    )
                )

            if len(parsed_candidates) == 1:
                chosen = parsed_candidates[0]
                report = {
                    "strategy": "single_sheet_default",
                    "selected_sheet_name": chosen.sheet_name,
                    "confidence": "high",
                    "candidates": [
                        assess_spec_candidate(
                            chosen.spec, profile.policy
                        ).model_dump()
                    ],
                    "ambiguity_detected": False,
                    "ambiguity_reason": None,
                }
            else:
                chosen, report_model = select_best_candidate(
                    parsed_candidates, profile.policy
                )
                report = report_model.model_dump()

            resolved_sheet_name = chosen.sheet_name
            spec = chosen.spec
            selection_mode = "policy_auto"
            selection_report = report
            info.extra["sheet_name"] = resolved_sheet_name
        else:
            resolved_sheet_name, data = read_sheet_with_fallback(
                self.spreadsheet_url, target_sheet
            )
            spec = parse_sheet(resolved_sheet_name, data)

        return LoadedSpec(
            source=info,
            spec=spec,
            metadata={
                "spreadsheet_title": info.title,
                "sheet_name": resolved_sheet_name,
                "selection_mode": selection_mode,
                "selection_report": selection_report,
                "validation_profile": profile.name,
                "validation_profile_description": profile.description,
            },
        )

    def preview_selection(self) -> dict[str, object]:
        spreadsheet_id = extract_spreadsheet_id(self.spreadsheet_url)
        profile = resolve_validation_profile(self.validation_profile)

        try:
            sheet_info = get_spreadsheet_info(self.spreadsheet_url)
            sheet_names = list(sheet_info.sheets)
            access_mode = "authenticated"
        except Exception:
            inferred_name = self.sheet_name
            if inferred_name is None:
                gid = extract_gid(self.spreadsheet_url)
                inferred_name = f"gid_{gid}" if gid else None
            if inferred_name is None:
                raise ValueError(
                    "Public sheet fallback requires sheet_name or gid in the spreadsheet URL"
                )
            resolved_sheet_name, data = read_sheet_with_fallback(
                self.spreadsheet_url, inferred_name
            )
            spec = parse_sheet(resolved_sheet_name, data)
            return {
                "spreadsheet_id": spreadsheet_id,
                "spreadsheet_title": "",
                "access_mode": "public_fallback",
                "validation_profile": profile.name,
                "validation_profile_description": profile.description,
                "selection": {
                    "strategy": "explicit_public_fallback",
                    "selected_sheet_name": resolved_sheet_name,
                    "confidence": "high",
                    "ambiguity_detected": False,
                    "ambiguity_reason": None,
                    "candidates": [
                        assess_spec_candidate(spec, profile.policy).model_dump()
                    ],
                },
            }

        parsed_candidates: list[ParsedSheetCandidate] = []
        if self.sheet_name is not None:
            resolved_sheet_name, data = read_sheet_with_fallback(
                self.spreadsheet_url, self.sheet_name
            )
            spec = parse_sheet(resolved_sheet_name, data)
            return {
                "spreadsheet_id": spreadsheet_id,
                "spreadsheet_title": sheet_info.title,
                "access_mode": access_mode,
                "validation_profile": profile.name,
                "validation_profile_description": profile.description,
                "selection": {
                    "strategy": "explicit_sheet_name",
                    "selected_sheet_name": resolved_sheet_name,
                    "confidence": "high",
                    "ambiguity_detected": False,
                    "ambiguity_reason": None,
                    "candidates": [
                        assess_spec_candidate(spec, profile.policy).model_dump()
                    ],
                },
            }

        for candidate_name in sheet_names:
            resolved_sheet_name, data = read_sheet_with_fallback(
                self.spreadsheet_url, candidate_name
            )
            parsed_candidates.append(
                ParsedSheetCandidate(
                    sheet_name=resolved_sheet_name,
                    spec=parse_sheet(resolved_sheet_name, data),
                )
            )

        if len(parsed_candidates) == 1:
            selection = {
                "strategy": "single_sheet_default",
                "selected_sheet_name": parsed_candidates[0].sheet_name,
                "confidence": "high",
                "ambiguity_detected": False,
                "ambiguity_reason": None,
                "candidates": [
                    assess_spec_candidate(
                        parsed_candidates[0].spec, profile.policy
                    ).model_dump()
                ],
            }
        else:
            selection = preview_candidate_selection(
                parsed_candidates, profile.policy
            ).model_dump()

        return {
            "spreadsheet_id": spreadsheet_id,
            "spreadsheet_title": sheet_info.title,
            "access_mode": access_mode,
            "validation_profile": profile.name,
            "validation_profile_description": profile.description,
            "selection": selection,
        }

    def load_workbook(self) -> LoadedWorkbookSpec:
        spreadsheet_id = extract_spreadsheet_id(self.spreadsheet_url)
        profile = resolve_validation_profile(self.validation_profile)

        try:
            sheet_info = get_spreadsheet_info(self.spreadsheet_url)
            sheet_names = list(sheet_info.sheets)
            access_mode = "authenticated"
        except Exception:
            access_mode = "public_fallback"
            inferred_name = self.sheet_name
            if inferred_name is None:
                gid = extract_gid(self.spreadsheet_url)
                inferred_name = f"gid_{gid}" if gid else None
            if inferred_name is None:
                raise ValueError(
                    "Public sheet fallback requires sheet_name or gid in the spreadsheet URL"
                )

            resolved_sheet_name, data = read_sheet_with_fallback(
                self.spreadsheet_url, inferred_name
            )
            spec = parse_sheet(resolved_sheet_name, data)
            assessment = assess_spec_candidate(spec, profile.policy)
            return LoadedWorkbookSpec(
                source=SourceMetadata(
                    kind=SourceKind.GOOGLE_SHEET,
                    identifier=spreadsheet_id,
                    title="",
                    location=self.spreadsheet_url,
                    access_mode=access_mode,
                    extra={"sheet_name": inferred_name},
                ),
                screens=[
                    WorkbookScreen(
                        sheet_name=resolved_sheet_name,
                        spec=spec,
                        assessment=assessment,
                    )
                ],
                metadata={
                    "screen_count": 1,
                    "validation_profile": profile.name,
                    "validation_profile_description": profile.description,
                },
            )

        screens: list[WorkbookScreen] = []
        for candidate_name in sheet_names:
            resolved_sheet_name, data = read_sheet_with_fallback(
                self.spreadsheet_url, candidate_name
            )
            spec = parse_sheet(resolved_sheet_name, data)
            screens.append(
                WorkbookScreen(
                    sheet_name=resolved_sheet_name,
                    spec=spec,
                    assessment=assess_spec_candidate(spec, profile.policy),
                )
            )

        return LoadedWorkbookSpec(
            source=SourceMetadata(
                kind=SourceKind.GOOGLE_SHEET,
                identifier=spreadsheet_id,
                title=sheet_info.title,
                location=self.spreadsheet_url,
                access_mode=access_mode,
            ),
            screens=screens,
            metadata={
                "screen_count": len(screens),
                "validation_profile": profile.name,
                "validation_profile_description": profile.description,
            },
        )

    def summarize_workbook(self) -> WorkbookSummary:
        profile = resolve_validation_profile(self.validation_profile)
        workbook = self.load_workbook()

        screen_summaries: list[WorkbookScreenSummary] = []
        confidence_counts = {"high": 0, "medium": 0, "low": 0, "unknown": 0}
        workbook_warnings: list[str] = []

        for screen in workbook.screens:
            assessment = screen.assessment
            warnings: list[str] = []

            if not screen.spec.items:
                warnings.append("no_items_detected")
            if screen.spec.header_row_index < 0:
                warnings.append("header_row_not_detected")

            if assessment is not None:
                confidence = assessment.confidence
                confidence_counts[confidence] = confidence_counts.get(confidence, 0) + 1
                if assessment.missing_required_groups:
                    warnings.append("missing_required_groups")
                if confidence == "low":
                    warnings.append("low_selection_confidence")
            else:
                confidence_counts["unknown"] = confidence_counts.get("unknown", 0) + 1
                confidence = None

            screen_summaries.append(
                WorkbookScreenSummary(
                    sheet_name=screen.sheet_name,
                    item_count=len(screen.spec.items),
                    column_count=screen.spec.column_count,
                    header_count=len(screen.spec.headers),
                    header_row_index=screen.spec.header_row_index,
                    detected_language=screen.spec.detected_language,
                    score=assessment.score if assessment else None,
                    confidence=confidence,
                    matched_column_groups=(
                        assessment.matched_column_groups if assessment else []
                    ),
                    missing_required_groups=(
                        assessment.missing_required_groups if assessment else []
                    ),
                    sample_headers=screen.spec.headers[:8],
                    warnings=warnings,
                )
            )

        if len(workbook.screens) > 1:
            top_screens = sorted(
                workbook.screens,
                key=lambda screen: screen.assessment.score if screen.assessment else 0.0,
                reverse=True,
            )
            if len(top_screens) > 1:
                top_score = top_screens[0].assessment.score if top_screens[0].assessment else 0.0
                runner_up_score = (
                    top_screens[1].assessment.score if top_screens[1].assessment else 0.0
                )
                if abs(top_score - runner_up_score) <= profile.policy.ambiguity_score_delta:
                    workbook_warnings.append("multiple_plausible_screen_specs")

        return WorkbookSummary(
            spreadsheet_id=workbook.source.identifier,
            spreadsheet_title=workbook.source.title,
            access_mode=workbook.source.access_mode,
            screen_count=len(workbook.screens),
            validation_profile=profile.name,
            validation_profile_description=profile.description,
            confidence_counts=confidence_counts,
            screens=screen_summaries,
            warnings=workbook_warnings,
        )
