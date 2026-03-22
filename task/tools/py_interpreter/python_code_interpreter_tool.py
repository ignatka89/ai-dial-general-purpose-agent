import base64
import json
from typing import Any, Optional

from aidial_client import Dial
from aidial_sdk.chat_completion import Message, Attachment
from pydantic import StrictStr, AnyUrl

from task.tools.base import BaseTool
from task.tools.py_interpreter._response import _ExecutionResult
from task.tools.mcp.mcp_client import MCPClient
from task.tools.mcp.mcp_tool_model import MCPToolModel
from task.tools.models import ToolCallParams


class PythonCodeInterpreterTool(BaseTool):
    """
    Uses https://github.com/khshanovskyi/mcp-python-code-interpreter PyInterpreter MCP Server.

    ⚠️ Pay attention that this tool will wrap all the work with PyInterpreter MCP Server.
    """

    def __init__(
            self,
            mcp_client: MCPClient,
            mcp_tool_models: list[MCPToolModel],
            tool_name: str,
            dial_endpoint: str,
            dial_api_key: str,
    ):
        self._dial_endpoint = dial_endpoint
        self._dial_api_key = dial_api_key
        self._mcp_client = mcp_client
        self._code_execute_tool: Optional[MCPToolModel] = None
        for tool_model in mcp_tool_models:
            if tool_model.name == tool_name:
                self._code_execute_tool = tool_model
                break
        if self._code_execute_tool is None:
            raise ValueError(f"Tool '{tool_name}' not found in MCP server tools")

    @classmethod
    async def create(
            cls,
            mcp_url: str,
            tool_name: str,
            dial_endpoint: str,
            dial_api_key: str = "",
    ) -> 'PythonCodeInterpreterTool':
        """Async factory method to create PythonCodeInterpreterTool"""
        mcp_client = await MCPClient.create(mcp_url)
        tools = await mcp_client.get_tools()
        return cls(mcp_client, tools, tool_name, dial_endpoint, dial_api_key)

    @property
    def show_in_stage(self) -> bool:
        return False

    @property
    def name(self) -> str:
        return self._code_execute_tool.name

    @property
    def description(self) -> str:
        return self._code_execute_tool.description

    @property
    def parameters(self) -> dict[str, Any]:
        return self._code_execute_tool.parameters

    async def _execute(self, tool_call_params: ToolCallParams) -> str | Message:
        arguments = json.loads(tool_call_params.tool_call.function.arguments)
        code = arguments["code"]
        session_id = arguments.get("session_id")
        stage = tool_call_params.stage

        stage.append_content("## Request arguments: \n")
        stage.append_content(f"```python\n\r{code}\n\r```\n\r")
        if session_id and session_id != 0:
            stage.append_content(f"**session_id**: {session_id}\n\r")
        else:
            stage.append_content("New session will be created\n\r")

        raw_result = await self._mcp_client.call_tool(self._code_execute_tool.name, arguments)
        result_dict = json.loads(raw_result)
        execution_result = _ExecutionResult.model_validate(result_dict)

        if execution_result.files:
            dial_client = Dial(base_url=self._dial_endpoint, api_key=self._dial_api_key or tool_call_params.api_key)
            files_home = dial_client.my_files_home()

            for file_ref in execution_result.files:
                file_name = file_ref.name
                mime_type = file_ref.mime_type

                resource = await self._mcp_client.get_resource(AnyUrl(file_ref.uri))

                is_text = mime_type.startswith("text/") or mime_type in ("application/json", "application/xml")
                if is_text:
                    file_bytes = resource.encode("utf-8") if isinstance(resource, str) else resource
                else:
                    file_bytes = base64.b64decode(resource)

                upload_path = (files_home / file_name).as_posix()
                dial_client.files.upload(upload_path, (file_name, file_bytes, mime_type))

                stage.add_attachment(url=upload_path, type=mime_type, title=file_name)
                tool_call_params.choice.add_attachment(url=upload_path, type=mime_type, title=file_name)

            execution_result = execution_result.model_copy(update={"files": []})

        if execution_result.output:
            execution_result.output = [o[:1000] for o in execution_result.output]

        stage.append_content(f"```json\n\r{execution_result.model_dump_json(indent=2)}\n\r```\n\r")
        return execution_result.model_dump_json()
