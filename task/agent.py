import asyncio
import json
from typing import Any

from aidial_client import AsyncDial
from aidial_client.types.chat.legacy.chat_completion import CustomContent, ToolCall
from aidial_sdk.chat_completion import Message, Role, Choice, Request, Response

from task.tools.base import BaseTool
from task.tools.models import ToolCallParams
from task.utils.constants import TOOL_CALL_HISTORY_KEY
from task.utils.history import unpack_messages
from task.utils.stage import StageProcessor


class GeneralPurposeAgent:

    def __init__(
            self,
            endpoint: str,
            system_prompt: str,
            tools: list[BaseTool],
    ):
        self._endpoint = endpoint
        self._system_prompt = system_prompt
        self._tools = tools
        self._tools_dict = {tool.name: tool for tool in tools}
        self._state = {TOOL_CALL_HISTORY_KEY: []}

    async def handle_request(self, deployment_name: str, choice: Choice, request: Request, response: Response) -> Message:
        client = AsyncDial(base_url=self._endpoint, api_key=request.api_key)
        chunks = await client.chat.completions.create(
            messages=self._prepare_messages(request.messages),
            tools=[tool.schema for tool in self._tools] if self._tools else None,
            deployment_name=deployment_name,
            stream=True,
        )

        tool_call_index_map: dict[int, Any] = {}
        content = ""

        async for chunk in chunks:
            if chunk.choices:
                delta = chunk.choices[0].delta
                if delta:
                    if delta.content:
                        choice.append_content(delta.content)
                        content += delta.content
                    if delta.tool_calls:
                        for tool_call_delta in delta.tool_calls:
                            if tool_call_delta.id:
                                tool_call_index_map[tool_call_delta.index] = tool_call_delta
                            else:
                                existing = tool_call_index_map[tool_call_delta.index]
                                if tool_call_delta.function:
                                    argument_chunk = tool_call_delta.function.arguments or ""
                                    existing.function.arguments += argument_chunk

        assistant_message = Message(
            role=Role.ASSISTANT,
            content=content,
            tool_calls=[ToolCall.validate(tc) for tc in tool_call_index_map.values()] or None,
        )

        if assistant_message.tool_calls:
            conversation_id = request.headers.get("x-conversation-id", "")
            tasks = [
                self._process_tool_call(tool_call, choice, request.api_key, conversation_id)
                for tool_call in assistant_message.tool_calls
            ]
            tool_messages = await asyncio.gather(*tasks)

            self._state[TOOL_CALL_HISTORY_KEY].append(assistant_message.dict(exclude_none=True))
            self._state[TOOL_CALL_HISTORY_KEY].extend(tool_messages)

            return await self.handle_request(deployment_name, choice, request, response)

        choice.set_state(self._state)
        return assistant_message

    def _prepare_messages(self, messages: list[Message]) -> list[dict[str, Any]]:
        unpacked = unpack_messages(messages, self._state[TOOL_CALL_HISTORY_KEY])
        unpacked.insert(0, {"role": Role.SYSTEM.value, "content": self._system_prompt})
        for msg in unpacked:
            print(json.dumps(msg, default=str))
        return unpacked

    async def _process_tool_call(self, tool_call: ToolCall, choice: Choice, api_key: str, conversation_id: str) -> dict[str, Any]:
        tool_name = tool_call.function.name
        stage = StageProcessor.open_stage(choice, tool_name)
        tool = self._tools_dict.get(tool_name)

        if tool and tool.show_in_stage:
            stage.append_content("## Request arguments: \n")
            stage.append_content(f"```json\n\r{json.dumps(json.loads(tool_call.function.arguments), indent=2)}\n\r```\n\r")
            stage.append_content("## Response: \n")

        tool_message = await tool.execute(
            ToolCallParams(
                tool_call=tool_call,
                stage=stage,
                choice=choice,
                api_key=api_key,
                conversation_id=conversation_id,
            )
        )

        StageProcessor.close_stage_safely(stage)
        return tool_message.dict(exclude_none=True)
