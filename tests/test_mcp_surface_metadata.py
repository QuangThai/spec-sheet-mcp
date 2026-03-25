import anyio
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client


def test_mcp_surface_metadata_golden():
    async def run() -> None:
        params = StdioServerParameters(
            command=".venv/bin/python",
            args=["-m", "spec_sheet_mcp.server"],
            cwd=".",
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                init = await session.initialize()
                assert "Spec-driven MCP for Google Sheets ingestion" in (init.instructions or "")
                assert "preview spec selection before reading canonical spec data" in (
                    init.instructions or ""
                )
                assert "Before live provider side effects" in (init.instructions or "")
                assert init.serverInfo.icons

                tools = await session.list_tools()
                descriptions = {tool.name: tool.description for tool in tools.tools}
                titles = {tool.name: tool.title for tool in tools.tools}
                annotations = {tool.name: tool.annotations for tool in tools.tools}
                metas = {tool.name: tool.meta for tool in tools.tools}
                assert descriptions["list_sheets"] == (
                    "List spreadsheet tabs before reading or running workflow tools."
                )
                assert descriptions["workflow_execute"] == (
                    "Phase 3. Execute planned work in draft or live mode."
                )
                assert descriptions["get_live_execution_policy"] == (
                    "Get current server-side guardrails for live GitHub, Linear, and Jira writes."
                )
                assert descriptions["get_execution_adapter_capability"] == (
                    "Get one adapter's capability metadata, schemas, and supported execution modes."
                )
                assert titles["list_sheets"] == "List Spreadsheet Tabs"
                assert titles["workflow_execute"] == "Execute Workflow Plan"
                assert titles["get_ops_summary"] == "Get Operations Summary"
                assert annotations["list_sheets"].readOnlyHint is True
                assert annotations["list_sheets"].idempotentHint is True
                assert annotations["workflow_execute"].readOnlyHint is False
                assert annotations["workflow_execute"].destructiveHint is True
                assert annotations["workflow_execute"].openWorldHint is True
                assert annotations["workflow_reset"].destructiveHint is True
                assert annotations["workflow_reset"].idempotentHint is True
                assert metas["list_sheets"]["io.specsheetmcp/category"] == "sheet"
                assert (
                    metas["workflow_execute"]["io.specsheetmcp/phase"] == "execute"
                )
                assert (
                    metas["workflow_execute"]["io.specsheetmcp/sensitivity"]
                    == "provider-write"
                )
                assert metas["get_ops_summary"]["io.specsheetmcp/category"] == "ops"

                prompts = await session.list_prompts()
                prompt_descriptions = {
                    prompt.name: prompt.description for prompt in prompts.prompts
                }
                prompt_titles = {prompt.name: prompt.title for prompt in prompts.prompts}
                assert prompt_descriptions["spec_workflow"] == (
                    "Full spec-driven workflow: Research -> Plan -> Execute -> Verify."
                )
                assert prompt_descriptions["spec_review"] == (
                    "Quick spec review - discover structure then summarize."
                )
                assert prompt_titles["spec_workflow"] == "Spec Workflow"
                assert prompt_titles["spec_compare"] == "Spec Compare"

                templates = await session.list_resource_templates()
                template_map = {
                    template.uriTemplate: template
                    for template in templates.resourceTemplates
                }
                assert (
                    template_map["workflow://{spreadsheet_id}/{sheet_name}/{phase}"].title
                    == "Workflow Phase Artifact"
                )
                assert (
                    template_map["execution://capabilities/{adapter}"].annotations.priority
                    == 0.8
                )
                assert (
                    template_map["workflow://{spreadsheet_id}/{sheet_name}/{phase}"].meta[
                        "io.specsheetmcp/category"
                    ]
                    == "workflow"
                )
                assert (
                    template_map["execution://capabilities/{adapter}"].meta[
                        "io.specsheetmcp/category"
                    ]
                    == "execution"
                )

    anyio.run(run)
