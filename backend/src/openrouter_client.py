"""OpenRouter request helpers and response parsers for rewrite operations."""

import json
import os
import urllib.error
import urllib.request


OPENROUTER_API_URL = "https://openrouter.ai/api/v1/chat/completions"


class OpenRouterError(RuntimeError):
    pass


def rewrite_selected_text(selected_text, paragraph_text):
    return request_openrouter_json_(
        system_prompt=(
            "You rewrite selected document text. "
            "Only rewrite the selected text. "
            "Return strict JSON with one key: revised_text."
        ),
        user_prompt=(
            "Context paragraph:\n"
            f"{paragraph_text}\n\n"
            "Selected text to rewrite:\n"
            f"{selected_text}\n\n"
            "Rewrite only the selected text for clarity and specificity. "
            "Do not include commentary."
        ),
        extractor=extract_single_rewrite_,
    )


def generate_prompt_suggestions(prompt, paragraphs):
    paragraph_lines = []

    for paragraph in paragraphs:
        paragraph_lines.append(
            f"[{paragraph['index']}] {paragraph['text']}"
        )

    return request_openrouter_json_(
        system_prompt=(
            "You generate redline suggestions for a document. "
            "Return strict JSON with one key suggestions, which is an array of "
            "objects containing paragraph_index and revised_text. "
            "Only suggest replacements for paragraphs that should change."
        ),
        user_prompt=(
            "User instructions:\n"
            f"{prompt}\n\n"
            "Document paragraphs:\n"
            f"{chr(10).join(paragraph_lines)}\n\n"
            "Choose up to 6 paragraphs to improve according to the instructions. "
            "Do not invent paragraph indexes that are not present."
        ),
        extractor=extract_prompt_suggestions_,
    )


def request_openrouter_json_(system_prompt, user_prompt, extractor):
    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        raise OpenRouterError("OPENROUTER_API_KEY is not configured.")

    payload = {
        "model": os.environ.get("OPENROUTER_MODEL", "openrouter/auto"),
        "temperature": 0.2,
        "messages": [
            {
                "role": "system",
                "content": system_prompt,
            },
            {
                "role": "user",
                "content": user_prompt,
            },
        ],
        "response_format": {"type": "json_object"},
    }

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    referer = os.environ.get("OPENROUTER_HTTP_REFERER", "").strip()
    title = os.environ.get("OPENROUTER_APP_TITLE", "googledoc-redlining").strip()

    if referer:
        headers["HTTP-Referer"] = referer
    if title:
        headers["X-Title"] = title

    request = urllib.request.Request(
        OPENROUTER_API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            raw_response = response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        details = error.read().decode("utf-8", errors="replace")
        raise OpenRouterError(f"OpenRouter request failed ({error.code}): {details}")
    except urllib.error.URLError as error:
        raise OpenRouterError(f"OpenRouter request failed: {error}")

    parsed = json.loads(raw_response)
    choice = ((parsed.get("choices") or [{}])[0]).get("message") or {}
    content = choice.get("content", "")

    if isinstance(content, list):
        content = "".join(
            part.get("text", "")
            for part in content
            if isinstance(part, dict)
        )

    model_used = parsed.get("model") or payload["model"]
    extracted_payload = extractor(content)

    return {
        "model_used": model_used,
        **extracted_payload,
    }


def extract_single_rewrite_(content):
    text = str(content or "").strip()

    if text.startswith("```"):
        text = text.strip("`").strip()
        if text.lower().startswith("json"):
            text = text[4:].strip()

    try:
        parsed = json.loads(text)
        revised_text = parsed.get("revised_text")
        revised_text = str(revised_text or "").strip()
        if not revised_text:
            raise OpenRouterError("OpenRouter returned an empty revised_text value.")
        return {"revised_text": revised_text}
    except json.JSONDecodeError:
        if not text:
            raise OpenRouterError("OpenRouter returned an empty revised_text value.")
        return {"revised_text": text}


def extract_prompt_suggestions_(content):
    text = str(content or "").strip()

    if text.startswith("```"):
        text = text.strip("`").strip()
        if text.lower().startswith("json"):
            text = text[4:].strip()

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as error:
        raise OpenRouterError(f"OpenRouter returned invalid JSON for prompt suggestions: {error}")

    suggestions = parsed.get("suggestions")
    if not isinstance(suggestions, list):
        raise OpenRouterError("OpenRouter prompt suggestions response did not contain a suggestions array.")

    normalized = []

    for item in suggestions:
        if not isinstance(item, dict):
            continue

        paragraph_index = item.get("paragraph_index")
        revised_text = str(item.get("revised_text") or "").strip()

        if not isinstance(paragraph_index, int) or not revised_text:
            continue

        normalized.append(
            {
                "paragraph_index": paragraph_index,
                "revised_text": revised_text,
            }
        )

    return {"suggestions": normalized}
