import json
from abc import ABC, abstractmethod
from typing import Any

from aidial_client import AsyncDial
from aidial_sdk.chat_completion import Message, Role, CustomContent
from pydantic import StrictStr

from task.tools.base import BaseTool
from task.tools.models import ToolCallParams


class DeploymentTool(BaseTool, ABC):

    def __init__(self, endpoint: str):
        self.endpoint = endpoint

    @property
    @abstractmethod
    def deployment_name(self) -> str:
        pass

    @property
    def tool_parameters(self) -> dict[str, Any]:
        return {}

    async def _execute(self, tool_call_params: ToolCallParams) -> str | Message:
        arguments = json.loads(tool_call_params.tool_call.function.arguments)
        prompt = arguments.pop("prompt")

        stage = tool_call_params.stage

        client = AsyncDial(base_url=self.endpoint, api_key=tool_call_params.api_key)
        messages = []
        if hasattr(self, 'system_prompt') and self.system_prompt:
            messages.append({"role": "system", "content": self.system_prompt})
        messages.append({"role": "user", "content": prompt})

        stream = await client.chat.completions.create(
            messages=messages,
            stream=True,
            deployment_name=self.deployment_name,
            extra_body={"custom_fields": arguments} if arguments else None,
            **self.tool_parameters,
        )

        content = ""
        attachments = []

        async for chunk in stream:
            if chunk.choices:
                delta = chunk.choices[0].delta
                if delta:
                    if delta.content:
                        stage.append_content(delta.content)
                        content += delta.content
                    if hasattr(delta, 'custom_content') and delta.custom_content:
                        cc = delta.custom_content
                        if hasattr(cc, 'attachments') and cc.attachments:
                            for att in cc.attachments:
                                stage.add_attachment(
                                    type=att.type,
                                    title=att.title,
                                    url=att.url,
                                    data=att.data,
                                    reference_url=att.reference_url,
                                    reference_type=att.reference_type,
                                )
                                attachments.append(att)

        custom_content = CustomContent(attachments=attachments) if attachments else None

        return Message(
            role=Role.TOOL,
            content=StrictStr(content) if content else None,
            custom_content=custom_content,
            tool_call_id=StrictStr(tool_call_params.tool_call.id),
        )
