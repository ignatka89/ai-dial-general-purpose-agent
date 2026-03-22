from typing import Any

from aidial_sdk.chat_completion import Message
from pydantic import StrictStr

from task.tools.deployment.base import DeploymentTool
from task.tools.models import ToolCallParams


class ImageGenerationTool(DeploymentTool):

    async def _execute(self, tool_call_params: ToolCallParams) -> str | Message:
        message = await super()._execute(tool_call_params)

        if message.custom_content and message.custom_content.attachments:
            images = [
                att for att in message.custom_content.attachments
                if att.type in ("image/png", "image/jpeg")
            ]
            for att in images:
                tool_call_params.choice.append_content(f"\n\r![image]({att.url})\n\r")

            if not message.content:
                message.content = StrictStr(
                    "The image has been successfully generated according to request and shown to user!"
                )

        return message

    @property
    def deployment_name(self) -> str:
        return "gpt-image-1.5-2025-12-16"

    @property
    def name(self) -> str:
        return "image_generation"

    @property
    def description(self) -> str:
        return (
            "Generates an image based on a text description using DALL-E-3. "
            "Use this tool when the user asks to create, draw, or generate a picture or image. "
            "The generated image will be displayed directly in the chat."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "prompt": {
                    "type": "string",
                    "description": "Extensive description of the image that should be generated."
                },
                "size": {
                    "type": "string",
                    "enum": ["1024x1024", "1792x1024", "1024x1792"],
                    "description": "The size of the generated image."
                },
                "quality": {
                    "type": "string",
                    "enum": ["standard", "hd"],
                    "description": "The quality of the generated image."
                },
                "style": {
                    "type": "string",
                    "enum": ["vivid", "natural"],
                    "description": "The style of the generated image."
                }
            },
            "required": ["prompt"]
        }
