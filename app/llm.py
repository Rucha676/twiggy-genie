"""Provider boundary: Gemini native function calling, with no commerce authority."""
from dataclasses import dataclass, field
import re
import httpx


class ProviderError(Exception):
    """Sanitized, user-actionable failures; never expose provider bodies/keys."""
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


@dataclass
class ModelTurn:
    content: dict
    usage: dict = field(default_factory=dict)


class GeminiProvider:
    def __init__(self, key, model, *, transport=None):
        self.key, self.model, self.transport = key, model, transport

    async def generate(self, instruction, contents, tools):
        if not self.key:
            raise ProviderError("LLM_NOT_CONFIGURED", "Genie needs a Gemini API key in the server configuration.")
        if not re.fullmatch(r"gemini-[A-Za-z0-9.\-_]+", self.model):
            raise ProviderError("LLM_CONFIG", "Invalid Gemini model configuration.")
        body = {
            "systemInstruction": {"parts": [{"text": instruction}]},
            "contents": contents,
            "tools": [{"functionDeclarations": tools}],
            "toolConfig": {"functionCallingConfig": {"mode": "AUTO"}},
            "generationConfig": {"maxOutputTokens": 1600, "candidateCount": 1},
        }
        try:
            async with httpx.AsyncClient(timeout=20, trust_env=False, transport=self.transport) as client:
                response = await client.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
                    headers={"x-goog-api-key": self.key}, json=body,
                )
        except httpx.HTTPError:
            raise ProviderError("LLM_UNAVAILABLE", "Gemini is temporarily unreachable. Try again shortly.") from None
        if response.status_code == 429:
            raise ProviderError("LLM_QUOTA", "Gemini quota or rate limit reached. Try again later.")
        if response.status_code in (401, 403):
            raise ProviderError("LLM_AUTH", "Gemini key or project access is not authorized. Check AI Studio.")
        if response.status_code == 404:
            raise ProviderError("LLM_MODEL", "Gemini model is unavailable for this project. Check GEMINI_MODEL.")
        if not response.is_success:
            raise ProviderError("LLM_REQUEST", f"Gemini could not complete the request (HTTP {response.status_code}).")
        try:
            data = response.json()
            candidate = data["candidates"][0]
            content = candidate["content"]
            if content["role"] != "model" or not content["parts"]:
                raise ValueError("missing model message")
            # Preserve every original Part, including thoughtSignature and function-call IDs.
            return ModelTurn(content, data.get("usageMetadata", {}))
        except (KeyError, IndexError, TypeError, ValueError):
            raise ProviderError("LLM_EMPTY", "Gemini returned no usable response. Try rephrasing.") from None
