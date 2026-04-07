import base64
import binascii
import time

from logging_utils import emit_log
from redline_errors import NoChangesResult, RedlineError, SelectionError


class RequestValidationError(ValueError):
    pass


def handle_selection_request(body, request_id):
    return process_redline_request_(
        mode="selection",
        request_id=request_id,
        file_name=body.get("fileName"),
        operation=lambda docx_bytes: apply_selected_redline(
            docx_bytes, require_selection_(body), author="Docs Redliner"
        ),
        body=body,
    )


def handle_prompt_request(body, request_id):
    return process_redline_request_(
        mode="prompt",
        request_id=request_id,
        file_name=body.get("fileName"),
        operation=lambda docx_bytes: apply_prompt_redline(
            docx_bytes, require_prompt_(body), author="Docs Redliner"
        ),
        body=body,
    )


def process_redline_request_(mode, request_id, file_name, operation, body):
    started_at = time.perf_counter()
    docx_bytes = decode_docx_payload_(body)

    emit_log(
        "request.started",
        request_id=request_id,
        mode=mode,
        file_name=file_name or "",
        payload_bytes=len(docx_bytes),
    )

    try:
        result = operation(docx_bytes)
        response = build_success_payload(file_name, result)
        emit_log(
            "request.completed",
            request_id=request_id,
            mode=mode,
            model_used=result["model_used"],
            strategy_used=result["strategy_used"],
            no_changes=result["no_changes"],
            elapsed_ms=elapsed_ms_(started_at),
        )
        return response
    except NoChangesResult as error:
        emit_log(
            "request.no_changes",
            request_id=request_id,
            mode=mode,
            model_used=error.model_used,
            elapsed_ms=elapsed_ms_(started_at),
        )
        return {
            "fileName": build_output_name(file_name),
            "summary": str(error),
            "modelUsed": error.model_used,
            "strategyUsed": "none",
            "noChanges": True,
        }
    except (SelectionError, RequestValidationError):
        emit_log(
            "request.validation_failed",
            request_id=request_id,
            mode=mode,
            elapsed_ms=elapsed_ms_(started_at),
        )
        raise
    except RedlineError:
        emit_log(
            "request.redline_failed",
            request_id=request_id,
            mode=mode,
            elapsed_ms=elapsed_ms_(started_at),
        )
        raise
    except Exception:
        emit_log(
            "request.unhandled_failed",
            request_id=request_id,
            mode=mode,
            elapsed_ms=elapsed_ms_(started_at),
        )
        raise


def decode_docx_payload_(body):
    docx_base64 = body.get("docxBase64")
    if not isinstance(docx_base64, str) or not docx_base64:
        raise RequestValidationError(
            "Expected JSON body with a Base64-encoded docxBase64 field."
        )

    try:
        return base64.b64decode(docx_base64, validate=True)
    except (binascii.Error, ValueError) as error:
        raise RequestValidationError(f"Invalid Base64 document payload: {error}")


def require_selection_(body):
    selection = body.get("selection")
    if not isinstance(selection, dict):
        raise RequestValidationError("Expected JSON body with a selection object.")
    return selection


def require_prompt_(body):
    prompt = body.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise RequestValidationError(
            "Expected JSON body with a non-empty prompt string."
        )
    return prompt


def build_success_payload(input_name, result):
    payload = {
        "fileName": build_output_name(input_name),
        "summary": result["summary"],
        "modelUsed": result["model_used"],
        "strategyUsed": result["strategy_used"],
        "noChanges": result["no_changes"],
    }

    if not result["no_changes"]:
        payload["docxBase64"] = base64.b64encode(result["buffer"]).decode("ascii")

    return payload


def build_output_name(input_name):
    if isinstance(input_name, str) and input_name.lower().endswith(".docx"):
        return f"{input_name[:-5]} (Redlined Copy).docx"
    if isinstance(input_name, str) and input_name:
        return f"{input_name} (Redlined Copy).docx"
    return "Document (Redlined Copy).docx"


def elapsed_ms_(started_at):
    return round((time.perf_counter() - started_at) * 1000, 2)


def apply_selected_redline(docx_bytes, selection, author):
    from libreoffice_redline import apply_selected_redline as implementation

    return implementation(docx_bytes, selection, author=author)


def apply_prompt_redline(docx_bytes, prompt, author):
    from libreoffice_redline import apply_prompt_redline as implementation

    return implementation(docx_bytes, prompt, author=author)
