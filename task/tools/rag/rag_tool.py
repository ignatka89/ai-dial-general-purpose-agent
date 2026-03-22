import json
from typing import Any

import faiss
import numpy as np
from aidial_client import AsyncDial
from aidial_sdk.chat_completion import Message, Role
from langchain_text_splitters import RecursiveCharacterTextSplitter
from sentence_transformers import SentenceTransformer

from task.tools.base import BaseTool
from task.tools.models import ToolCallParams
from task.tools.rag.document_cache import DocumentCache
from task.utils.dial_file_conent_extractor import DialFileContentExtractor

_SYSTEM_PROMPT = """
You are a precise document question-answering assistant.
You are given relevant excerpts from a document and a user question.
Answer the question based solely on the provided context.
If the context does not contain enough information to answer, say so clearly.
Be concise and accurate.
"""


class RagTool(BaseTool):
    """
    Performs semantic search on documents to find and answer questions based on relevant content.
    Supports: PDF, TXT, CSV, HTML.
    """

    def __init__(self, endpoint: str, deployment_name: str, document_cache: DocumentCache):
        self._endpoint = endpoint
        self._deployment_name = deployment_name
        self._document_cache = document_cache
        self._model = SentenceTransformer(model_name_or_path='all-MiniLM-L6-v2', device='cpu')
        self._text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=500,
            chunk_overlap=50,
            length_function=len,
            separators=["\n\n", "\n", ". ", " ", ""]
        )

    @property
    def show_in_stage(self) -> bool:
        return False

    @property
    def name(self) -> str:
        return "rag_search"

    @property
    def description(self) -> str:
        return (
            "Performs semantic search over a document to find relevant sections and answer a question. "
            "Use this tool for large documents where full content extraction is inefficient. "
            "Prefer this tool over file_content_extraction when the document is paginated (has multiple pages) "
            "or when a specific piece of information needs to be found within a large file. "
            "Supports: PDF, TXT, CSV, HTML."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "request": {
                    "type": "string",
                    "description": "The search query or question to search for in the document"
                },
                "file_url": {
                    "type": "string",
                    "description": "URL of the file to search in"
                }
            },
            "required": ["request", "file_url"]
        }

    async def _execute(self, tool_call_params: ToolCallParams) -> str | Message:
        args = json.loads(tool_call_params.tool_call.function.arguments)
        request = args["request"]
        file_url = args["file_url"]
        stage = tool_call_params.stage

        stage.append_content("## Request arguments: \n")
        stage.append_content(f"**Request**: {request}\n\r")
        stage.append_content(f"**File URL**: {file_url}\n\r")

        cache_document_key = f"{tool_call_params.conversation_id}::{file_url}"
        cached_data = self._document_cache.get(cache_document_key)

        if cached_data is not None:
            index, chunks = cached_data
        else:
            extractor = DialFileContentExtractor(self._endpoint, tool_call_params.api_key)
            text_content = extractor.extract_text(file_url)

            if not text_content:
                stage.append_content("File content not found.\n\r")
                return "Error: File content not found."

            chunks = self._text_splitter.split_text(text_content)
            embeddings = self._model.encode(chunks)
            index = faiss.IndexFlatL2(384)
            index.add(np.array(embeddings, dtype='float32'))
            self._document_cache.set(cache_document_key, index, chunks)

        query_embedding = self._model.encode([request]).astype('float32')
        distances, indices = index.search(query_embedding, k=3)
        retrieved_chunks = [chunks[idx] for idx in indices[0] if idx < len(chunks)]

        augmented_prompt = self.__augmentation(request, retrieved_chunks)

        stage.append_content("## RAG Request: \n")
        stage.append_content(f"```text\n\r{augmented_prompt}\n\r```\n\r")
        stage.append_content("## Response: \n")

        client = AsyncDial(base_url=self._endpoint, api_key=tool_call_params.api_key)
        stream = await client.chat.completions.create(
            deployment_name=self._deployment_name,
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": augmented_prompt},
            ],
            stream=True,
        )

        content = ""
        async for chunk in stream:
            if chunk.choices:
                delta = chunk.choices[0].delta
                if delta and delta.content:
                    stage.append_content(delta.content)
                    content += delta.content

        return content

    def __augmentation(self, request: str, chunks: list[str]) -> str:
        context = "\n\n---\n\n".join(chunks)
        return (
            f"Context from document:\n\n{context}\n\n"
            f"---\n\n"
            f"Question: {request}"
        )
