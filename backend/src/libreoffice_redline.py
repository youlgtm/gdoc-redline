import os
import re
import socket
import subprocess
import tempfile
import time

import uno
from com.sun.star.beans import PropertyValue

from openrouter_client import (
    OpenRouterError,
    generate_prompt_suggestions,
    rewrite_selected_text,
)
from redline_errors import RedlineError, SelectionError
from tracked_diff import apply_tracked_diff


DOCX_FILTER_NAME = "Office Open XML Text"
MAX_PROMPT_PARAGRAPHS = 12
MAX_PROMPT_SUGGESTIONS = 6


def apply_selected_redline(docx_bytes, selection, author="Docs Redliner"):
    validate_selection_(selection)

    with tempfile.TemporaryDirectory(prefix="redline-lo-") as temp_root:
        input_path = os.path.join(temp_root, "input.docx")
        output_path = os.path.join(temp_root, "output.docx")

        with open(input_path, "wb") as input_file:
            input_file.write(docx_bytes)

        office_process = launch_office_(temp_root)
        document = None

        try:
            desktop = connect_desktop_(office_process)
            document = load_document_(desktop, input_path)
            enable_track_changes_(document)

            selection_match = resolve_selection_(document, selection)
            rewrite_result = rewrite_selected_text(
                selection_match["selected_text"],
                selection_match["paragraph_text"],
            )

            revised_text = normalize_newlines_(rewrite_result["revised_text"]).strip()
            original_text = normalize_newlines_(selection_match["selected_text"]).strip()

            if not revised_text or normalize_for_match_(revised_text) == normalize_for_match_(original_text):
                return {
                    "buffer": b"",
                    "summary": "OpenRouter produced no meaningful change for the selected text.",
                    "model_used": rewrite_result["model_used"],
                    "strategy_used": "none",
                    "no_changes": True,
                }

            strategy_used = apply_tracked_diff(
                selection_match["range"],
                original_text,
                revised_text,
                fallback_context=build_selection_fallback_context_(
                    selection_match,
                    revised_text,
                ),
                target_mode="selection",
            )
            save_document_(document, output_path)

            with open(output_path, "rb") as output_file:
                output_buffer = output_file.read()

            return {
                "buffer": output_buffer,
                "summary": "Redlined the selected text using OpenRouter and LibreOffice tracked changes.",
                "model_used": rewrite_result["model_used"],
                "strategy_used": strategy_used,
                "no_changes": False,
            }
        except OpenRouterError as error:
            raise RedlineError(str(error))
        finally:
            close_document_(document)
            terminate_office_(office_process)


def apply_prompt_redline(docx_bytes, prompt, author="Docs Redliner"):
    prompt_text = str(prompt or "").strip()
    if not prompt_text:
        raise SelectionError("Enter prompt instructions before generating document-wide redlines.")

    with tempfile.TemporaryDirectory(prefix="redline-lo-") as temp_root:
        input_path = os.path.join(temp_root, "input.docx")
        output_path = os.path.join(temp_root, "output.docx")

        with open(input_path, "wb") as input_file:
            input_file.write(docx_bytes)

        office_process = launch_office_(temp_root)
        document = None

        try:
            desktop = connect_desktop_(office_process)
            document = load_document_(desktop, input_path)
            enable_track_changes_(document)

            paragraph_targets = collect_prompt_paragraph_targets_(document)
            if not paragraph_targets:
                return {
                    "buffer": b"",
                    "summary": "No eligible paragraphs were found for prompt-driven redlining.",
                    "model_used": "openrouter/auto",
                    "strategy_used": "none",
                    "no_changes": True,
                }

            rewrite_result = generate_prompt_suggestions(
                prompt_text,
                [
                    {
                        "index": paragraph["index"],
                        "text": paragraph["text"],
                    }
                    for paragraph in paragraph_targets[:MAX_PROMPT_PARAGRAPHS]
                ],
            )

            suggestions = rewrite_result["suggestions"][:MAX_PROMPT_SUGGESTIONS]
            if not suggestions:
                return {
                    "buffer": b"",
                    "summary": "OpenRouter did not suggest any prompt-driven redlines.",
                    "model_used": rewrite_result["model_used"],
                    "strategy_used": "none",
                    "no_changes": True,
                }

            paragraph_by_index = {
                paragraph["index"]: paragraph
                for paragraph in paragraph_targets
            }
            unique_suggestions = []
            seen_indexes = set()

            for suggestion in suggestions:
                paragraph_index = suggestion["paragraph_index"]
                if paragraph_index in seen_indexes:
                    continue
                if paragraph_index not in paragraph_by_index:
                    continue
                seen_indexes.add(paragraph_index)
                unique_suggestions.append(suggestion)

            applied_count = 0
            strategies = []

            for suggestion in sorted(
                unique_suggestions,
                key=lambda item: item["paragraph_index"],
                reverse=True,
            ):
                paragraph = paragraph_by_index.get(suggestion["paragraph_index"])
                if not paragraph:
                    continue

                original_text = normalize_newlines_(paragraph["text"]).strip()
                revised_text = normalize_newlines_(suggestion["revised_text"]).strip()

                if (
                    not revised_text
                    or normalize_for_match_(revised_text) == normalize_for_match_(original_text)
                ):
                    continue

                strategy = apply_tracked_diff(
                    paragraph["range"],
                    original_text,
                    revised_text,
                    fallback_context=build_paragraph_fallback_context_(
                        paragraph,
                        revised_text,
                    ),
                    target_mode="prompt",
                )
                strategies.append(strategy)
                applied_count += 1

            if applied_count == 0:
                return {
                    "buffer": b"",
                    "summary": "Prompt-driven analysis did not yield any new redline changes.",
                    "model_used": rewrite_result["model_used"],
                    "strategy_used": "none",
                    "no_changes": True,
                }

            save_document_(document, output_path)

            with open(output_path, "rb") as output_file:
                output_buffer = output_file.read()

            strategy_used = "mixed" if len(set(strategies)) > 1 else strategies[0]

            return {
                "buffer": output_buffer,
                "summary": f"Generated {applied_count} prompt-driven redline suggestion{'s' if applied_count != 1 else ''}.",
                "model_used": rewrite_result["model_used"],
                "strategy_used": strategy_used,
                "no_changes": False,
            }
        except OpenRouterError as error:
            raise RedlineError(str(error))
        finally:
            close_document_(document)
            terminate_office_(office_process)


def validate_selection_(selection):
    if not isinstance(selection, dict):
        raise SelectionError("Selection payload is required.")

    selected_text = str(selection.get("selectedText") or "").strip()
    paragraph_text = str(selection.get("paragraphText") or "").strip()

    if not selected_text:
        raise SelectionError("Select text before creating a redlined copy.")
    if not paragraph_text:
        raise SelectionError("Selection paragraph context is required.")


def launch_office_(temp_root):
    port = pick_free_port_()
    profile_dir = os.path.join(temp_root, "lo-profile")
    os.makedirs(profile_dir, exist_ok=True)

    process = subprocess.Popen(
        [
            "soffice",
            "--headless",
            "--nologo",
            "--nodefault",
            "--norestore",
            "--nolockcheck",
            "--nofirststartwizard",
            f"-env:UserInstallation={uno.systemPathToFileUrl(profile_dir)}",
            f"--accept=socket,host=127.0.0.1,port={port};urp;StarOffice.ComponentContext",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    process._uno_port = port  # noqa: SLF001 - local process metadata only
    return process


def connect_desktop_(office_process):
    local_context = uno.getComponentContext()
    resolver = local_context.ServiceManager.createInstanceWithContext(
        "com.sun.star.bridge.UnoUrlResolver",
        local_context,
    )
    port = office_process._uno_port  # noqa: SLF001 - local process metadata only
    connection_url = f"uno:socket,host=127.0.0.1,port={port};urp;StarOffice.ComponentContext"

    last_error = None
    for _ in range(60):
        if office_process.poll() is not None:
            stderr = office_process.stderr.read() if office_process.stderr else ""
            raise RedlineError(f"LibreOffice exited before connection: {stderr.strip()}")

        try:
            context = resolver.resolve(connection_url)
            return context.ServiceManager.createInstanceWithContext(
                "com.sun.star.frame.Desktop",
                context,
            )
        except Exception as error:  # pragma: no cover - UNO raises opaque runtime exceptions
            last_error = error
            time.sleep(0.5)

    raise RedlineError(f"Timed out connecting to LibreOffice: {last_error}")


def load_document_(desktop, input_path):
    return desktop.loadComponentFromURL(
        uno.systemPathToFileUrl(input_path),
        "_blank",
        0,
        (property_value_("Hidden", True),),
    )


def enable_track_changes_(document):
    try_set_property_(document, "RecordChanges", True)
    try_set_property_(document, "ShowChanges", True)


def resolve_selection_(document, selection):
    selected_text = normalize_newlines_(selection.get("selectedText", ""))
    paragraph_text = normalize_newlines_(selection.get("paragraphText", ""))
    previous_text = normalize_newlines_(selection.get("previousParagraphText", ""))
    next_text = normalize_newlines_(selection.get("nextParagraphText", ""))

    search_descriptor = document.createSearchDescriptor()
    search_descriptor.SearchString = selected_text
    search_descriptor.SearchCaseSensitive = True

    candidates = []
    found = document.findFirst(search_descriptor)

    while found:
        candidate_paragraph = extract_paragraph_text_(found)
        if normalize_for_match_(candidate_paragraph) == normalize_for_match_(paragraph_text):
            candidate_previous = extract_neighbor_paragraph_text_(found, -1)
            candidate_next = extract_neighbor_paragraph_text_(found, 1)

            if matches_neighbor_context_(previous_text, candidate_previous) and matches_neighbor_context_(
                next_text,
                candidate_next,
            ):
                candidates.append(
                    {
                        "range": found,
                        **build_selection_context_(found),
                    }
                )

        found = document.findNext(found.getEnd(), search_descriptor)

    if len(candidates) == 1:
        return candidates[0]
    if not candidates:
        raise SelectionError("Selection could not be matched in the DOCX export.")

    raise SelectionError("Selection matched more than once. Select a more specific sentence or phrase.")


def extract_paragraph_text_(text_range):
    cursor = text_range.getText().createTextCursorByRange(text_range.getStart())
    cursor.gotoStartOfParagraph(False)
    cursor.gotoEndOfParagraph(True)
    return normalize_newlines_(cursor.getString())


def extract_neighbor_paragraph_text_(text_range, direction):
    cursor = text_range.getText().createTextCursorByRange(text_range.getStart())
    cursor.gotoStartOfParagraph(False)

    moved = cursor.gotoPreviousParagraph(False) if direction < 0 else cursor.gotoNextParagraph(False)
    if not moved:
        return ""

    cursor.gotoStartOfParagraph(False)
    cursor.gotoEndOfParagraph(True)
    return normalize_newlines_(cursor.getString())


def matches_neighbor_context_(expected, actual):
    expected_norm = normalize_for_match_(expected)
    if not expected_norm:
        return True
    return expected_norm == normalize_for_match_(actual)


def collect_prompt_paragraph_targets_(document):
    text = document.Text
    enumeration = text.createEnumeration()
    paragraph_targets = []
    paragraph_index = 0

    while enumeration.hasMoreElements():
        paragraph = enumeration.nextElement()
        if not hasattr(paragraph, "createEnumeration"):
            continue

        paragraph_text = normalize_newlines_(paragraph.getString())
        if len(normalize_for_match_(paragraph_text)) < 20:
            paragraph_index += 1
            continue

        anchor = text.createTextCursorByRange(paragraph.getStart())
        anchor.gotoStartOfParagraph(False)
        anchor.gotoEndOfParagraph(True)

        paragraph_targets.append(
            {
                "index": paragraph_index,
                "text": paragraph_text,
                "range": anchor,
            }
        )
        paragraph_index += 1

    return paragraph_targets


def build_selection_context_(text_range):
    text = text_range.getText()
    paragraph_start_cursor = text.createTextCursorByRange(text_range.getStart())
    paragraph_start_cursor.gotoStartOfParagraph(False)
    paragraph_start = paragraph_start_cursor.getStart()

    paragraph_range = text.createTextCursorByRange(paragraph_start)
    paragraph_range.gotoEndOfParagraph(True)
    paragraph_text = normalize_newlines_(paragraph_range.getString())

    prefix_range = text.createTextCursorByRange(paragraph_start)
    prefix_range.gotoRange(text_range.getStart(), True)
    selected_start = len(normalize_newlines_(prefix_range.getString()))

    selected_range = text.createTextCursorByRange(text_range.getStart())
    selected_range.gotoRange(text_range.getEnd(), True)
    selected_text = normalize_newlines_(selected_range.getString())

    return {
        "selected_text": selected_text,
        "paragraph_text": paragraph_text,
        "paragraph_range": paragraph_range,
        "selected_start": selected_start,
        "selected_end": selected_start + len(selected_text),
    }


def build_selection_fallback_context_(selection_match, revised_text):
    original_paragraph = normalize_newlines_(selection_match["paragraph_text"])
    revised_paragraph = (
        original_paragraph[:selection_match["selected_start"]]
        + revised_text
        + original_paragraph[selection_match["selected_end"]:]
    )

    return {
        "container_range": selection_match["paragraph_range"],
        "original_container_text": original_paragraph,
        "revised_container_text": revised_paragraph,
        "selection_start": selection_match["selected_start"],
        "selection_end": selection_match["selected_end"],
        "revised_selection_start": selection_match["selected_start"],
        "revised_selection_end": selection_match["selected_start"] + len(revised_text),
    }


def build_paragraph_fallback_context_(paragraph, revised_text):
    original_text = normalize_newlines_(paragraph["text"])
    return {
        "container_range": paragraph["range"],
        "original_container_text": original_text,
        "revised_container_text": revised_text,
        "selection_start": 0,
        "selection_end": len(original_text),
        "revised_selection_start": 0,
        "revised_selection_end": len(revised_text),
    }


def save_document_(document, output_path):
    document.storeAsURL(
        uno.systemPathToFileUrl(output_path),
        (
            property_value_("FilterName", DOCX_FILTER_NAME),
            property_value_("Overwrite", True),
        ),
    )


def close_document_(document):
    if not document:
        return

    try:
        document.close(True)
    except Exception:
        try:
            document.dispose()
        except Exception:
            pass


def terminate_office_(office_process):
    if not office_process:
        return

    if office_process.poll() is None:
        office_process.terminate()
        try:
            office_process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            office_process.kill()


def property_value_(name, value):
    property_value = PropertyValue()
    property_value.Name = name
    property_value.Value = value
    return property_value


def try_set_property_(target, property_name, value):
    try:
        target.setPropertyValue(property_name, value)
        return
    except Exception:
        pass

    try:
        setattr(target, property_name, value)
    except Exception:
        pass


def normalize_newlines_(text):
    return str(text or "").replace("\r\n", "\n").replace("\r", "\n")


def normalize_for_match_(text):
    normalized = normalize_newlines_(text)
    normalized = re.sub(r"[ \t]+", " ", normalized)
    normalized = re.sub(r"\n+", "\n", normalized)
    return normalized.strip()


def pick_free_port_():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]
