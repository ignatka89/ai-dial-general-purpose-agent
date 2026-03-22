# Implementation Notes

Differences from the original assignment and implementation quirks.

## Image generation model

`dall-e-3` is not available on `ai-proxy.lab.epam.com` — returns `Unknown deployment: dall-e-3`.

**Fix:** use `gpt-image-1.5-2025-12-16` instead.

`core/config.json`:
```json
"gpt-image-1.5-2025-12-16": {
  "endpoint": "http://adapter-dial:5000/openai/deployments/gpt-image-1.5-2025-12-16/chat/completions",
  "upstreams": [{ "endpoint": "https://ai-proxy.lab.epam.com/openai/deployments/gpt-image-1.5-2025-12-16/chat/completions" }]
}
```

`task/tools/deployment/image_generation_tool.py`:
```python
@property
def deployment_name(self) -> str:
    return "gpt-image-1.5-2025-12-16"
```

## AsyncDial does not support async context manager

`async with AsyncDial(...) as client:` raises `TypeError: 'AsyncDial' object does not support the asynchronous context manager protocol`.

**Fix:** instantiate the client directly without `async with`:
```python
client = AsyncDial(base_url=self._endpoint, api_key=api_key)
```

## FileDownloadResponse — use `get_content()` to read bytes

`FileDownloadResponse` has no `.content` or `.read()` attributes.

**Fix:** use `get_content()` (sync) or `aget_content()` (async):
```python
file_content = response.get_content()
```

## AsyncDial uses `deployment_name` instead of `model`

`AsyncChatCompletions.create()` requires `deployment_name`, not the standard OpenAI `model` parameter.

**Fix:**
```python
await client.chat.completions.create(
    deployment_name=deployment_name,
    ...
)
```

## Python interpreter file uploads: use a fixed API key, not the forwarded token

With `forwardAuthToken: true` in `core/config.json`, DIAL Core forwards a per-request ephemeral token to the application as `request.api_key`. Uploading files with this ephemeral token stores them in a temporary bucket that the Chat frontend (which uses the real `dial_api_key`) cannot access — resulting in 403 Forbidden on download.

**Fix:** pass the real `DIAL_API_KEY` env var to `PythonCodeInterpreterTool` and use it for `Dial(api_key=...)` uploads:

`task/app.py`:
```python
DIAL_API_KEY = os.getenv('DIAL_API_KEY', "dial_api_key")
tools.append(await PythonCodeInterpreterTool.create(..., dial_api_key=DIAL_API_KEY))
```

`task/tools/py_interpreter/python_code_interpreter_tool.py`:
```python
dial_client = Dial(base_url=self._dial_endpoint, api_key=self._dial_api_key or tool_call_params.api_key)
```
