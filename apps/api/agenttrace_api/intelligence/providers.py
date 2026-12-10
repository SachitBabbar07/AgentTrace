import json
import os
from datetime import UTC, datetime
from time import monotonic
from urllib.parse import quote

import httpx

from ..pricing import estimate
from .schemas import Variant

_LOCAL_MODELS = ["extractive", "keyword-brief"]
_PROVIDER_IDS = ("openai", "anthropic", "gemini", "ollama")
_STREAMING_PROVIDERS = {"openai", "ollama"}
_BYTE_LIMIT = 131_072
_OUTPUT_LIMIT = 12_000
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


def provider_request(variant: Variant, prompt: str, system_prompt: str, temperature: float):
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
        auth_token = key if provider == "openai" else os.getenv("AGENTTRACE_OLLAMA_BEARER_TOKEN")
        if auth_token:
            headers["Authorization"] = f"Bearer {auth_token}"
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
    return url, headers, payload


def provider_client():
    return httpx.Client(
        timeout=httpx.Timeout(10.0, connect=4.0), follow_redirects=False, trust_env=False
    )


def bounded_chunks(response, deadline):
    count = 0
    for chunk in response.iter_bytes():
        count += len(chunk)
        if count > _BYTE_LIMIT or monotonic() > deadline:
            raise ValueError("Provider response exceeded the processing limit.")
        yield chunk


def model_cost(variant, input_tokens, output_tokens, cached_tokens, *, cache_writes=False):
    if variant.provider == "ollama" and os.getenv("AGENTTRACE_OLLAMA_ZERO_COST") == "1":
        return 0
    if cache_writes or (cached_tokens is not None and cached_tokens > (input_tokens or 0)):
        return None
    provider = "google" if variant.provider == "gemini" else variant.provider
    cost = estimate(
        provider, variant.model, datetime.now(UTC).date(), input_tokens, output_tokens, cached_tokens
    )
    return float(cost) if cost is not None else None


def chat_usage(usage):
    return (
        token_int(usage, "prompt_tokens"),
        token_int(usage, "completion_tokens"),
        token_int(usage.get("prompt_tokens_details") or {}, "cached_tokens"),
    )


def call_provider(variant: Variant, prompt: str, system_prompt: str, temperature: float):
    url, headers, payload = provider_request(variant, prompt, system_prompt, temperature)
    deadline = monotonic() + 20
    with provider_client() as client:
        with client.stream("POST", url, json=payload, headers=headers) as response:
            response.raise_for_status()
            data = json.loads(b"".join(bounded_chunks(response, deadline)))

    cache_writes = False
    if variant.provider == "anthropic":
        output = "\n".join(
            part.get("text", "") for part in data["content"] if part.get("type") == "text"
        )
        usage = data.get("usage") or {}
        input_tokens = token_int(usage, "input_tokens")
        output_tokens = token_int(usage, "output_tokens")
        cached_tokens = token_int(usage, "cache_read_input_tokens")
        cache_creation = token_int(usage, "cache_creation_input_tokens") or 0
        cache_writes = cache_creation > 0
        if input_tokens is not None:
            input_tokens += (cached_tokens or 0) + cache_creation
    elif variant.provider == "gemini":
        output = "\n".join(
            part.get("text", "")
            for part in data["candidates"][0]["content"]["parts"]
            if isinstance(part.get("text"), str) and not part.get("thought")
        )
        usage = data.get("usageMetadata") or {}
        input_tokens = token_int(usage, "promptTokenCount")
        output_tokens = token_int(usage, "candidatesTokenCount")
        cached_tokens = token_int(usage, "cachedContentTokenCount")
        if output_tokens is not None:
            output_tokens += token_int(usage, "thoughtsTokenCount") or 0
    else:
        output = data["choices"][0]["message"]["content"]
        input_tokens, output_tokens, cached_tokens = chat_usage(data.get("usage") or {})
    if not isinstance(output, str) or not output.strip():
        raise ValueError("Provider returned no text.")
    cost = model_cost(variant, input_tokens, output_tokens, cached_tokens, cache_writes=cache_writes)
    return output[:_OUTPUT_LIMIT], input_tokens, output_tokens, cost


def chat_stream(variant, prompt, system_prompt, temperature):
    url, headers, payload = provider_request(variant, prompt, system_prompt, temperature)
    payload.update(stream=True, stream_options={"include_usage": True})
    deadline = monotonic() + 20
    pending = b""
    with provider_client() as client:
        with client.stream("POST", url, json=payload, headers=headers) as response:
            response.raise_for_status()
            for chunk in bounded_chunks(response, deadline):
                *lines, pending = (pending + chunk).split(b"\n")
                for line in lines:
                    if not line.startswith(b"data:"):
                        continue
                    event = line[5:].strip()
                    if event == b"[DONE]":
                        return
                    payload = json.loads(event)
                    if payload.get("error"):
                        raise ValueError("Provider reported an error.")
                    if isinstance(usage := payload.get("usage"), dict):
                        yield usage
                    choices = payload.get("choices") or []
                    text = choices[0].get("delta", {}).get("content") if choices else None
                    if isinstance(text, str) and text:
                        yield text
    raise ValueError("Provider stream ended before its completion marker.")


def generation_events(
    variant: Variant,
    prompt: str,
    *,
    system_prompt: str = "",
    temperature: float = 0,
    send_to_provider: bool = False,
    context: list[str] | None = None,
    stream: bool = False,
):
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
            if stream and variant.provider in _STREAMING_PROVIDERS:
                output = ""
                usage = {}
                for part in chat_stream(variant, prompt, system_prompt, temperature):
                    if isinstance(part, dict):
                        usage.update(part)
                    else:
                        delta = part[: _OUTPUT_LIMIT - len(output)]
                        if delta:
                            output += delta
                            yield "delta", delta
                if not output.strip():
                    raise ValueError("Provider returned no text.")
                input_tokens, output_tokens, cached_tokens = chat_usage(usage)
                cost = model_cost(variant, input_tokens, output_tokens, cached_tokens)
            else:
                output, input_tokens, output_tokens, cost = call_provider(
                    variant, prompt, system_prompt, temperature
                )
            result.update(
                output=output,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost_usd=cost,
                status="completed",
            )
        except httpx.TimeoutException:
            result["error"] = "The provider did not respond before the deadline."
        except httpx.HTTPStatusError as error:
            result["error"] = f"The provider returned HTTP {error.response.status_code}."
            if error.response.status_code == 429:
                result["error"] = "The provider rate limit was exceeded. Try again later."
                retry_after = error.response.headers.get("Retry-After", "")
                if retry_after.isascii() and retry_after.isdecimal() and len(retry_after) <= 4:
                    result["retry_after_seconds"] = min(int(retry_after), 3600)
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
    yield "result", result


def generate(
    variant: Variant,
    prompt: str,
    *,
    system_prompt: str = "",
    temperature: float = 0,
    send_to_provider: bool = False,
    context: list[str] | None = None,
) -> dict:
    _, result = next(
        generation_events(
            variant,
            prompt,
            system_prompt=system_prompt,
            temperature=temperature,
            send_to_provider=send_to_provider,
            context=context,
        )
    )
    return result
