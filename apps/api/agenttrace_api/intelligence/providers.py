import json
import os
from time import monotonic
from urllib.parse import quote

import httpx

from .schemas import Variant

_LOCAL_MODELS = ["extractive", "keyword-brief"]
_PROVIDER_IDS = ("openai", "anthropic", "gemini", "ollama")
_WORDS = "the a an is are of for and to in by with on at as from please tell describe summarize what when how".split()


def comma_list(name: str) -> list[str]:
    return list(dict.fromkeys(part.strip() for part in os.getenv(name, "").split(",") if part.strip()))


def external_allowed(project_id: str) -> bool:
    return project_id != "demo" and project_id in comma_list("AGENTTRACE_EXTERNAL_PROJECTS")


def credential(provider: str) -> str | None:
    if provider == "ollama":
        return os.getenv("AGENTTRACE_OLLAMA_BASE_URL")
    return os.getenv(f"AGENTTRACE_{provider.upper()}_API_KEY")


def provider_catalog(include_external: bool = False) -> list[dict]:
    catalog = [{"id": "local", "models": list(_LOCAL_MODELS), "external": False}]
    for provider in _PROVIDER_IDS:
        models = comma_list(f"AGENTTRACE_{provider.upper()}_MODELS")
        if include_external and models and credential(provider):
            catalog.append({"id": provider, "models": models, "external": True})
    return catalog


def local_generate(model: str, prompt: str, context: list[str]) -> str:
    from .evaluators import clauses, words

    terms = words(prompt) - set(_WORDS)
    if model == "extractive":
        fragments = [fragment for block in context for fragment in clauses(block, 15)]
        if fragments:
            best = max(fragments, key=lambda part: len(terms & words(part)))
            return best if terms & words(best) else "No matching reference evidence was supplied."
        return f"Request summary: {' '.join(prompt.split()[:22])}"
    return "Keywords: " + ", ".join(sorted(terms)[:12]) if terms else "No descriptive keywords found."


def token_int(usage: dict, name: str) -> int | None:
    value = usage.get(name)
    return value if type(value) is int and 0 <= value <= 100_000_000 else None


def call_provider(variant: Variant, prompt: str, system_prompt: str, temperature: float):
    provider, model = variant.provider, variant.model
    key = credential(provider)
    headers = {}
    if provider == "anthropic":
        url = "https://api.anthropic.com/v1/messages"
        headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": 600,
            "temperature": temperature,
        }
        if system_prompt:
            payload["system"] = system_prompt
    elif provider == "gemini":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{quote(model, safe='')}:generateContent"
        headers = {"x-goog-api-key": key}
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": 600, "temperature": temperature},
        }
        if system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}
    else:
        base_url = (
            key
            if provider == "ollama"
            else os.getenv("AGENTTRACE_OPENAI_BASE_URL", "https://api.openai.com/v1")
        )
        url = base_url.rstrip("/") + "/chat/completions"
        headers = {"Authorization": f"Bearer {key}"} if provider == "openai" else {}
        messages = [{"role": "system", "content": system_prompt}] if system_prompt else []
        messages.append({"role": "user", "content": prompt})
        payload = {
            "model": model,
            "messages": messages,
            "max_completion_tokens": 600,
            "temperature": temperature,
        }
        if provider == "ollama":
            payload["max_tokens"] = payload.pop("max_completion_tokens")

    deadline = monotonic() + 20
    with httpx.Client(
        timeout=httpx.Timeout(10.0, connect=4.0), follow_redirects=False, trust_env=False
    ) as client:
        with client.stream("POST", url, json=payload, headers=headers) as response:
            response.raise_for_status()
            content = bytearray()
            for chunk in response.iter_bytes():
                if len(content) + len(chunk) > 131_072 or monotonic() > deadline:
                    raise ValueError("Provider response exceeded the processing limit.")
                content.extend(chunk)
    data = json.loads(content)

    if provider == "anthropic":
        output = "\n".join(
            part.get("text", "") for part in data["content"] if part.get("type") == "text"
        )
        usage, in_key, out_key = data.get("usage") or {}, "input_tokens", "output_tokens"
    elif provider == "gemini":
        output = "\n".join(
            part.get("text", "")
            for part in data["candidates"][0]["content"]["parts"]
            if isinstance(part.get("text"), str) and not part.get("thought")
        )
        usage, in_key, out_key = (
            data.get("usageMetadata") or {},
            "promptTokenCount",
            "candidatesTokenCount",
        )
    else:
        output = data["choices"][0]["message"]["content"]
        usage, in_key, out_key = data.get("usage") or {}, "prompt_tokens", "completion_tokens"
    if not isinstance(output, str) or not output.strip():
        raise ValueError("Provider returned no text.")
    return output[:12_000], token_int(usage, in_key), token_int(usage, out_key)


def generate(
    variant: Variant,
    prompt: str,
    *,
    system_prompt: str = "",
    temperature: float = 0,
    send_to_provider: bool = False,
    context: list[str] | None = None,
) -> dict:
    started = monotonic()
    result = {
        "provider": variant.provider,
        "model": variant.model,
        "status": "failed",
        "output": None,
        "error": None,
        "input_tokens": None,
        "output_tokens": None,
        "cost_usd": None,
    }
    models = next(
        (
            entry["models"]
            for entry in provider_catalog(include_external=send_to_provider)
            if entry["id"] == variant.provider
        ),
        [],
    )

    if variant.provider != "local" and not send_to_provider:
        result["error"] = "Explicit provider consent is required."
    elif variant.model not in models:
        result["error"] = "The selected provider or model is unavailable."
    elif variant.provider == "local":
        result.update(
            output=local_generate(variant.model, prompt, context or []), cost_usd=0, status="completed"
        )
    else:
        try:
            output, input_tokens, output_tokens = call_provider(
                variant, prompt, system_prompt, temperature
            )
            result.update(
                output=output, input_tokens=input_tokens, output_tokens=output_tokens, status="completed"
            )
        except httpx.TimeoutException:
            result["error"] = "The provider did not respond before the deadline."
        except httpx.HTTPStatusError as error:
            result["error"] = f"The provider returned HTTP {error.response.status_code}."
        except (
            httpx.HTTPError,
            httpx.InvalidURL,
            TypeError,
            ValueError,
            KeyError,
            AttributeError,
            IndexError,
        ):
            result["error"] = "A usable text response could not be obtained from the provider."
    result["latency_ms"] = round((monotonic() - started) * 1000, 2)
    return result
