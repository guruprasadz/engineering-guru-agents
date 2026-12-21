"""OpenAI Chat Completions-compatible provider using only the Python standard library.

The adapter supports hosted APIs and local compatible servers. It normalizes provider
responses into the platform contracts and never executes model-proposed tool calls.
"""
from __future__ import annotations

import json
import socket
from email.utils import parsedate_to_datetime
from time import time
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from engineering_guru.models.contracts import (
    ModelRequest,
    ModelResponse,
    ModelToolCall,
    ModelUsage,
    ProviderError,
    ProviderErrorKind,
)
from engineering_guru.models.provider import ModelProvider


class ModelHttpTransport(Protocol):
    def request(
        self, url: str, headers: dict[str, str], body: bytes, timeout_seconds: float
    ) -> tuple[int, bytes, dict[str, str]]: ...


class UrllibModelTransport:
    """Bounded HTTP transport. Error bodies are returned for typed classification."""

    def __init__(self, *, max_response_bytes: int = 4_000_000) -> None:
        if max_response_bytes <= 0:
            raise ValueError("max_response_bytes must be positive")
        self.max_response_bytes = max_response_bytes

    def request(
        self, url: str, headers: dict[str, str], body: bytes, timeout_seconds: float
    ) -> tuple[int, bytes, dict[str, str]]:
        request = Request(url, data=body, headers=headers, method="POST")
        try:
            with urlopen(request, timeout=timeout_seconds) as response:
                payload = response.read(self.max_response_bytes + 1)
                response_headers = dict(response.headers.items())
                status = response.status
        except HTTPError as error:
            payload = error.read(self.max_response_bytes + 1)
            response_headers = dict(error.headers.items()) if error.headers else {}
            status = error.code
        except (TimeoutError, socket.timeout) as error:
            raise ProviderError("Model provider request timed out.", ProviderErrorKind.TIMEOUT) from error
        except (URLError, OSError) as error:
            raise ProviderError("Model provider transport failed.", ProviderErrorKind.TRANSIENT) from error
        if len(payload) > self.max_response_bytes:
            raise ProviderError("Model provider response exceeded the configured size limit.",
                                ProviderErrorKind.INVALID_REQUEST)
        return status, payload, response_headers


class OpenAICompatibleProvider(ModelProvider):
    """Adapter for the /chat/completions endpoint used by OpenAI-compatible APIs."""

    def __init__(
        self,
        *,
        provider_id: str,
        base_url: str,
        api_key: str | None = None,
        transport: ModelHttpTransport | None = None,
    ) -> None:
        if not provider_id.strip():
            raise ValueError("provider_id must not be empty")
        parsed = urlsplit(base_url.rstrip("/"))
        local_host = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        if parsed.scheme != "https" and not (parsed.scheme == "http" and local_host):
            raise ValueError("Model endpoint must use HTTPS (HTTP is allowed only for localhost).")
        if not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("Model endpoint URL is invalid or contains credentials.")
        if api_key is not None and any(c in api_key for c in "\\r\\n"):
            raise ValueError("API key must be a single-line value")
        self._provider_id = provider_id
        self._endpoint = base_url.rstrip("/") + "/chat/completions"
        self._api_key = api_key
        self._transport = transport or UrllibModelTransport()

    @property
    def provider_id(self) -> str:
        return self._provider_id

    def generate(
        self, request: ModelRequest, *, model_id: str, timeout_seconds: float
    ) -> ModelResponse:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        messages = [
            {"role": item.role.value, "content": item.content}
            for item in request.messages
        ]
        payload: dict = {
            "model": model_id,
            "messages": messages,
            "max_tokens": request.max_output_tokens,
            "temperature": request.temperature,
        }
        if request.response_schema_name:
            payload["response_format"] = {"type": "json_object"}
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        try:
            status, raw, response_headers = self._transport.request(
                self._endpoint, headers, json.dumps(payload).encode("utf-8"), timeout_seconds
            )
        except ProviderError:
            raise
        except Exception as error:
            raise ProviderError("Model provider transport failed.", ProviderErrorKind.TRANSIENT) from error
        if status < 200 or status >= 300:
            self._raise_http_error(status, raw, response_headers)
        try:
            data = json.loads(raw)
            choice = data["choices"][0]
            message = choice["message"]
        except (ValueError, TypeError, KeyError, IndexError) as error:
            raise ProviderError("Model provider returned an invalid Chat Completions response.",
                                ProviderErrorKind.UNAVAILABLE) from error
        content = message.get("content") or ""
        if isinstance(content, list):
            content = "".join(
                part.get("text", "") for part in content if isinstance(part, dict)
            )
        if not isinstance(content, str):
            raise ProviderError("Model provider returned unsupported message content.",
                                ProviderErrorKind.UNAVAILABLE)
        calls = []
        for call in message.get("tool_calls") or []:
            function = call.get("function") or {}
            arguments = function.get("arguments", "{}")
            if not isinstance(arguments, str):
                arguments = json.dumps(arguments)
            calls.append(ModelToolCall(
                call_id=str(call.get("id") or "unknown"),
                name=str(function.get("name") or "unknown"),
                arguments_json=arguments,
            ))
        usage_data = data.get("usage") or {}
        prompt_tokens = int(usage_data.get("prompt_tokens") or 0)
        completion_tokens = int(usage_data.get("completion_tokens") or 0)
        usage = ModelUsage(
            input_tokens=prompt_tokens,
            output_tokens=completion_tokens,
            total_tokens=int(usage_data.get("total_tokens") or prompt_tokens + completion_tokens),
        )
        return ModelResponse(
            content=content,
            tool_calls=tuple(calls),
            usage=usage,
            provider_request_id=data.get("id"),
            finish_reason=choice.get("finish_reason"),
            raw_metadata={"model": str(data.get("model") or model_id)},
        )

    @staticmethod
    def _raise_http_error(status: int, raw: bytes, headers: dict[str, str]) -> None:
        try:
            body = json.loads(raw)
            detail = body.get("error", {}).get("message", "Provider request failed")
        except (ValueError, AttributeError):
            detail = "Provider request failed"
        if status == 401:
            kind = ProviderErrorKind.AUTHENTICATION
        elif status == 403:
            kind = ProviderErrorKind.PERMISSION
        elif status == 429:
            kind = ProviderErrorKind.RATE_LIMITED
        elif status in {408, 504}:
            kind = ProviderErrorKind.TIMEOUT
        elif status >= 500:
            kind = ProviderErrorKind.TRANSIENT
        else:
            kind = ProviderErrorKind.INVALID_REQUEST
        retry_after = None
        value = headers.get("Retry-After") or headers.get("retry-after")
        if value:
            try:
                retry_after = max(0.0, float(value))
            except ValueError:
                try:
                    retry_after = max(0.0, parsedate_to_datetime(value).timestamp() - time())
                except (TypeError, ValueError, OverflowError):
                    retry_after = None
        raise ProviderError(f"Model provider returned HTTP {status}: {str(detail)[:500]}",
                            kind, retry_after_seconds=retry_after)
