import base64
import json
import os
from pathlib import Path
from time import perf_counter

import httpx

from .provider import PROMPTS, assert_configured
from .settings import Settings
from .storage import digest, write_json

ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models"
MAX_OUTPUT_TOKENS = 3500


def gemini_usage(metadata):
    if not isinstance(metadata, dict):
        return None

    def count(key, default=None):
        value = metadata.get(key, default)
        return value if type(value) is int and value >= 0 else None

    candidates = count("candidatesTokenCount")
    thoughts = count("thoughtsTokenCount", 0)
    return {
        "input_tokens": count("promptTokenCount"),
        "output_tokens": candidates + thoughts
        if candidates is not None and thoughts is not None
        else None,
        "total_tokens": count("totalTokenCount"),
        "input_tokens_details": {"cached_tokens": count("cachedContentTokenCount", 0)},
        "output_tokens_details": {"reasoning_tokens": thoughts},
    }


class GeminiProvider:
    def __init__(
        self, settings: Settings, output: Path, *, transport: httpx.BaseTransport | None = None
    ):
        assert_configured(settings)
        self.models = settings.model_names()
        self.output = output
        self.max_calls = settings.max_model_calls
        self.calls: list[dict] = []
        self._key = os.environ["GEMINI_API_KEY"]
        self._transport = transport

    @property
    def remaining(self):
        return self.max_calls - len(self.calls)

    def ask(self, prompt, payload, response_model, role="fast", image=None, *, reserve=0):
        if self.remaining <= reserve:
            raise ValueError(
                f"{prompt} budget exhausted; {reserve} attempts reserved for later stages"
            )
        model = self.models[role]
        if not model:
            raise ValueError("Gemini role has no configured model")

        prompt_file = PROMPTS / f"{prompt}-v1.txt"
        instructions = prompt_file.read_text(encoding="utf-8")
        parts = [{"text": json.dumps(payload, ensure_ascii=False)}]
        if image:
            parts.append(
                {"inlineData": {"mimeType": "image/png", "data": base64.b64encode(image).decode()}}
            )
        request = {
            "systemInstruction": {"parts": [{"text": instructions}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {
                "maxOutputTokens": MAX_OUTPUT_TOKENS,
                "responseMimeType": "application/json",
                "responseJsonSchema": response_model.model_json_schema(),
            },
        }
        started = perf_counter()
        index = len(self.calls) + 1
        record = {
            "provider": "gemini",
            "requested_model": model,
            "returned_model": None,
            "api_version": "v1beta",
            "prompt": prompt_file.name,
            "prompt_sha256": digest(instructions.encode()),
            "max_output_tokens": MAX_OUTPUT_TOKENS,
            "status": "error",
            "usage": None,
        }
        self.calls.append(record)
        parsed = None
        try:
            with httpx.Client(
                transport=self._transport, timeout=45.0, follow_redirects=False
            ) as client:
                response = client.post(
                    f"{ENDPOINT}/{model}:generateContent",
                    headers={"x-goog-api-key": self._key},
                    json=request,
                )
                record["http_status"] = response.status_code
                response.raise_for_status()
                document = response.json()

            for field, key in (("returned_model", "modelVersion"), ("response_id", "responseId")):
                value = document.get(key)
                record[field] = value if isinstance(value, str) else None
            record["usage"] = gemini_usage(document.get("usageMetadata"))
            candidates = document.get("candidates") or []
            if not isinstance(candidates, list):
                raise ValueError("Gemini candidate list invalid")
            if not candidates or candidates[0].get("finishReason") != "STOP":
                record["status"] = "incomplete_or_refused"
                raise ValueError("Gemini output incomplete or refused")
            parts = (candidates[0].get("content") or {}).get("parts") or []
            body = "".join(part.get("text", "") for part in parts if not part.get("thought"))
            parsed = response_model.model_validate_json(body)
            record["status"] = "completed"
            return parsed
        except httpx.HTTPStatusError as error:
            record["error"] = type(error).__name__
            raise ValueError(f"Gemini request failed (HTTP {error.response.status_code})") from None
        except httpx.RequestError as error:
            record["error"] = type(error).__name__
            raise ValueError(f"Gemini request failed ({type(error).__name__})") from None
        except (AttributeError, TypeError, ValueError) as error:
            record["error"] = type(error).__name__
            if record["status"] == "error":
                record["status"] = "invalid_output"
            raise ValueError(f"Gemini output failed validation: {record['status']}") from None
        finally:
            record["seconds"] = perf_counter() - started
            write_json(
                self.output / f"provider/call-{index:03}.json",
                {
                    "request": {
                        "payload": payload,
                        "role": role,
                        "image_sha256": digest(image) if image else None,
                    },
                    "record": record,
                    "response": parsed.model_dump(mode="json") if parsed is not None else None,
                },
            )
