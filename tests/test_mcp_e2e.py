import json

import anyio
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client


def test_mcp_stdio_smoke():
    async def run() -> None:
        params = StdioServerParameters(
            command=".venv/bin/python",
            args=["-m", "spec_sheet_mcp.server"],
            cwd=".",
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                init = await session.initialize()
                assert init.serverInfo.name == "Spec Sheet MCP"

                tools = await session.list_tools()
                tool_names = {tool.name for tool in tools.tools}
                assert "list_execution_adapter_capabilities" in tool_names
                assert "list_provider_presets" in tool_names
                assert "get_live_execution_policy" in tool_names
                assert "list_workflow_runs" in tool_names
                assert "get_ops_summary" in tool_names
                assert "get_execution_transport_events" in tool_names
                assert "get_transport_auth_configuration" in tool_names
                assert "get_workbook_summary" in tool_names
                assert "workflow_research_workbook" in tool_names
                assert "workflow_discuss_workbook" in tool_names
                assert "get_workflow_next_action" in tool_names
                assert "workflow_execute" in tool_names

                prompts = await session.list_prompts()
                prompt_names = {prompt.name for prompt in prompts.prompts}
                assert "spec_workflow" in prompt_names
                assert "spec_review" in prompt_names

                resource_templates = await session.list_resource_templates()
                template_uris = {template.uriTemplate for template in resource_templates.resourceTemplates}
                assert "workflow://{spreadsheet_id}/{sheet_name}/{phase}" in template_uris
                assert "workflow://{spreadsheet_id}/{sheet_name}/audit" in template_uris
                assert "execution://capabilities/{adapter}" in template_uris
                assert "execution://provider-presets/{adapter}" in template_uris
                assert "ops://workflow-execution/{run_id}" in template_uris
                assert "ops://workflow-execution/{run_id}/{request_id}" in template_uris
                assert "spec://workbook-summary/{spreadsheet_id}" in template_uris

                capability_result = await session.call_tool(
                    "list_execution_adapter_capabilities", {}
                )
                capability_payload = json.loads(capability_result.content[0].text)
                assert capability_payload["default_adapter"] == "filesystem-worklog"
                assert any(
                    item["name"] == "github-issues"
                    for item in capability_payload["adapters"]
                )
                assert any(item["name"] == "jira" for item in capability_payload["adapters"])

                resource_result = await session.read_resource("execution://capabilities")
                resource_payload = json.loads(resource_result.contents[0].text)
                assert any(
                    item["name"] == "linear" for item in resource_payload["adapters"]
                )

                preset_resource = await session.read_resource("execution://provider-presets")
                preset_payload = json.loads(preset_resource.contents[0].text)
                assert any(item["adapter"] == "jira" for item in preset_payload["providers"])

                policy_resource = await session.read_resource("execution://policy")
                policy_payload = json.loads(policy_resource.contents[0].text)
                assert "mode" in policy_payload

                ops_resource = await session.read_resource("ops://summary")
                ops_payload = json.loads(ops_resource.contents[0].text)
                assert ops_payload["status"] == "ok"
                assert ops_payload["execution_adapters"]["default_adapter"] == "filesystem-worklog"
                assert "provider_transport_logs" in ops_payload
                assert "live_execution_policy" in ops_payload

                transport_log_resource = await session.read_resource("ops://provider-transport-log")
                assert isinstance(transport_log_resource.contents[0].text, str)

                transport_resource = await session.read_resource("transport://auth")
                transport_payload = json.loads(transport_resource.contents[0].text)
                assert transport_payload["transport"] == "streamable-http"

                runs_resource = await session.read_resource("workflow://runs")
                runs_payload = json.loads(runs_resource.contents[0].text)
                assert "runs" in runs_payload

                prompt_result = await session.get_prompt(
                    "spec_workflow",
                    {"spreadsheet_url": "sheet-url", "task_description": "demo"},
                )
                prompt_text = prompt_result.messages[0].content.text
                assert "preview_spec_selection" in prompt_text
                assert "read_spec" in prompt_text
                assert "workflow_research" in prompt_text
                assert "workflow_execute" in prompt_text

                review_prompt = await session.get_prompt(
                    "spec_review",
                    {"spreadsheet_url": "sheet-url", "sheet_name": "Spec"},
                )
                review_text = review_prompt.messages[0].content.text
                assert "preview_spec_selection" in review_text
                assert "discover_structure" in review_text
                assert "read_spec" in review_text

                compare_prompt = await session.get_prompt(
                    "spec_compare",
                    {"spreadsheet_url": "sheet-url"},
                )
                compare_text = compare_prompt.messages[0].content.text
                assert "preview_spec_selection" in compare_text
                assert "get_spec_summary" in compare_text
                assert "discover_structure" in compare_text

    anyio.run(run)
