"""
llm_client.py
-------------
A tiny, provider-agnostic wrapper around OpenAI / Anthropic (Claude) / Gemini.

Why this exists
================
The automation should work with "either of OpenAI/Gemini/Claude API".
Rather than locking the whole app to one SDK, every other module talks to
this one class. Swapping providers is a single environment variable:

    LLM_PROVIDER=openai      (default)
    LLM_PROVIDER=anthropic   (Claude)
    LLM_PROVIDER=gemini

Two capabilities are exposed:

    chat(system, messages)                -> plain text reply
    chat_with_tools(system, messages, tools) -> {"tool_calls": [...], "text": "..."}

`tools` is always described in one neutral format (OpenAI-style JSON Schema):

    {
        "name": "capture_lead",
        "description": "...",
        "parameters": {"type": "object", "properties": {...}, "required": [...]}
    }

so the rest of the codebase never has to know which provider is active.
"""

from __future__ import annotations

import json
import os
from typing import Any

# Values people typically leave behind in a copied .env.example. Treated the
# same as a missing key, so the failure is a clear "not configured" message
# rather than an opaque upstream 401/500.
_PLACEHOLDER_KEYS = {
    "",
    "sk-...",
    "sk-xxxxxxxx",
    "your-api-key",
    "your_api_key_here",
    "changeme",
    "none",
    "null",
}


def _api_key(env_var: str, provider: str) -> str:
    """Read an API key from the environment, rejecting blanks and placeholders."""
    raw = (os.getenv(env_var) or "").strip()
    if raw.lower() in _PLACEHOLDER_KEYS or (raw and set(raw) == {"."}):
        raise RuntimeError(
            f"{env_var} is not set to a real key (check your .env file). "
            f"Get one from your {provider} account, then restart the server."
        )
    return raw


class LLMClient:
    def __init__(self, provider: str | None = None):
        self.provider = (provider or os.getenv("LLM_PROVIDER", "openai")).lower().strip()

        if self.provider == "openai":
            from openai import OpenAI  # pip install openai

            api_key = _api_key("OPENAI_API_KEY", "OpenAI")
            self._client = OpenAI(api_key=api_key)
            self.model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

        elif self.provider in ("anthropic", "claude"):
            from anthropic import Anthropic  # pip install anthropic

            api_key = _api_key("ANTHROPIC_API_KEY", "Anthropic")
            self._client = Anthropic(api_key=api_key)
            self.model = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5")

        elif self.provider == "gemini":
            # NOTE: the older `google-generativeai` package is deprecated by
            # Google in favour of `google-genai` (confirmed at build time -
            # `google-generativeai` now prints a hard deprecation warning on
            # import). This client uses the current `google-genai` SDK.
            from google import genai  # pip install google-genai

            api_key = _api_key("GEMINI_API_KEY", "Google AI Studio")
            self._genai_client = genai.Client(api_key=api_key)
            self.model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

        else:
            raise ValueError(
                f"Unsupported LLM_PROVIDER='{self.provider}'. Use openai | anthropic | gemini."
            )

    # ------------------------------------------------------------------ #
    # Plain chat (no tools)
    # ------------------------------------------------------------------ #
    def chat(
        self,
        system: str,
        messages: list[dict[str, str]],
        temperature: float = 0.3,
        max_tokens: int = 700,
    ) -> str:
        """messages: [{"role": "user"|"assistant", "content": "..."}]"""

        if self.provider == "openai":
            resp = self._client.chat.completions.create(
                model=self.model,
                messages=[{"role": "system", "content": system}, *messages],
                temperature=temperature,
                max_tokens=max_tokens,
            )
            return resp.choices[0].message.content or ""

        if self.provider in ("anthropic", "claude"):
            resp = self._client.messages.create(
                model=self.model,
                system=system,
                max_tokens=max_tokens,
                temperature=temperature,
                messages=messages,
            )
            return "".join(b.text for b in resp.content if getattr(b, "type", None) == "text")

        if self.provider == "gemini":
            from google.genai import types

            config = types.GenerateContentConfig(
                system_instruction=system,
                temperature=temperature,
                max_output_tokens=max_tokens,
            )
            resp = self._genai_client.models.generate_content(
                model=self.model,
                contents=_to_gemini_contents(messages),
                config=config,
            )
            return resp.text or ""

        raise RuntimeError("unreachable")

    # ------------------------------------------------------------------ #
    # Chat with function/tool calling
    # ------------------------------------------------------------------ #
    def chat_with_tools(
        self,
        system: str,
        messages: list[dict[str, str]],
        tools: list[dict[str, Any]],
        temperature: float = 0.1,
        max_tokens: int = 800,
        force_tool: str | None = None,
    ) -> dict[str, Any]:
        """
        Returns: {"tool_calls": [{"name": str, "arguments": dict}, ...], "text": str}

        force_tool: if set to a tool name, the model is required to call that
        tool (used e.g. for structured extraction where free text is not useful).
        """

        if self.provider == "openai":
            openai_tools = [
                {
                    "type": "function",
                    "function": {
                        "name": t["name"],
                        "description": t["description"],
                        "parameters": t["parameters"],
                    },
                }
                for t in tools
            ]
            tool_choice = "auto"
            if force_tool:
                tool_choice = {"type": "function", "function": {"name": force_tool}}

            resp = self._client.chat.completions.create(
                model=self.model,
                messages=[{"role": "system", "content": system}, *messages],
                tools=openai_tools,
                tool_choice=tool_choice,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            msg = resp.choices[0].message
            calls = []
            for tc in msg.tool_calls or []:
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}
                calls.append({"name": tc.function.name, "arguments": args})
            return {"tool_calls": calls, "text": msg.content or ""}

        if self.provider in ("anthropic", "claude"):
            anthropic_tools = [
                {
                    "name": t["name"],
                    "description": t["description"],
                    "input_schema": t["parameters"],
                }
                for t in tools
            ]
            kwargs = {
                "model": self.model,
                "system": system,
                "max_tokens": max_tokens,
                "temperature": temperature,
                "messages": messages,
                "tools": anthropic_tools,
            }
            if force_tool:
                kwargs["tool_choice"] = {"type": "tool", "name": force_tool}

            resp = self._client.messages.create(**kwargs)
            calls, text_parts = [], []
            for block in resp.content:
                if block.type == "tool_use":
                    calls.append({"name": block.name, "arguments": block.input})
                elif block.type == "text":
                    text_parts.append(block.text)
            return {"tool_calls": calls, "text": "".join(text_parts)}

        if self.provider == "gemini":
            from google.genai import types

            function_declarations = [
                types.FunctionDeclaration(
                    name=t["name"],
                    description=t["description"],
                    parameters_json_schema=t["parameters"],
                )
                for t in tools
            ]
            gemini_tools = [types.Tool(function_declarations=function_declarations)]

            tool_config = None
            if force_tool:
                tool_config = types.ToolConfig(
                    function_calling_config=types.FunctionCallingConfig(
                        mode="ANY", allowed_function_names=[force_tool]
                    )
                )

            config = types.GenerateContentConfig(
                system_instruction=system,
                temperature=temperature,
                max_output_tokens=max_tokens,
                tools=gemini_tools,
                tool_config=tool_config,
            )
            resp = self._genai_client.models.generate_content(
                model=self.model,
                contents=_to_gemini_contents(messages),
                config=config,
            )

            calls, text_parts = [], []
            for candidate in resp.candidates or []:
                for part in candidate.content.parts or []:
                    if part.function_call and part.function_call.name:
                        calls.append(
                            {
                                "name": part.function_call.name,
                                "arguments": dict(part.function_call.args or {}),
                            }
                        )
                    elif part.text:
                        text_parts.append(part.text)
            return {"tool_calls": calls, "text": "".join(text_parts)}

        raise RuntimeError("unreachable")


def _to_gemini_contents(messages: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Gemini uses role 'model' instead of 'assistant'."""
    out = []
    for m in messages:
        role = "model" if m["role"] == "assistant" else "user"
        out.append({"role": role, "parts": [m["content"]]})
    return out
