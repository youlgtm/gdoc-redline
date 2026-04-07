"""Tracked diff planning and application for LibreOffice UNO ranges.

This module ports the core ideas from Word add-in range diffing into a
LibreOffice-friendly shape:

- tokenize visible text into words, punctuation, and whitespace
- encode token streams into a word-mode diff-match-patch input
- compute minimal insert/delete operations
- apply deletions first and insertions second against a live UNO range
- fall back from token edits to sentence replacement and then block replacement
"""

import re

from diff_match_patch import diff_match_patch


DIFF_EQUAL = 0
DIFF_INSERT = 1
DIFF_DELETE = -1
TOKEN_PATTERN = re.compile(r"\s+|\w+|[^\w\s]", re.UNICODE)


class TokenMappingError(RuntimeError):
    pass


def apply_tracked_diff(target_range, original_text, revised_text, fallback_context=None, target_mode="selection"):
    original_text = normalize_newlines_(original_text)
    revised_text = normalize_newlines_(revised_text)

    diff_plan = plan_tracked_diff_(original_text, revised_text)
    if diff_plan["op_count"] == 0:
        log_diff_result_(target_mode, diff_plan, "none")
        return "none"

    try:
        token_map = build_live_token_map_(target_range, original_text)
        apply_token_plan_(target_range, token_map, diff_plan)
        log_diff_result_(target_mode, diff_plan, "token")
        return "token"
    except TokenMappingError:
        pass

    if fallback_context:
        try:
            apply_sentence_fallback_(fallback_context, diff_plan)
            log_diff_result_(target_mode, diff_plan, "sentence")
            return "sentence"
        except Exception:
            pass

    target_range.setString(revised_text)
    log_diff_result_(target_mode, diff_plan, "block")
    return "block"


def tokenize_text_(text):
    normalized = normalize_newlines_(text)
    return [
        {
            "text": match.group(0),
            "start": match.start(),
            "end": match.end(),
        }
        for match in TOKEN_PATTERN.finditer(normalized)
    ]


def plan_tracked_diff_(original_text, revised_text):
    original_tokens = tokenize_text_(original_text)
    revised_tokens = tokenize_text_(revised_text)

    if "".join(token["text"] for token in original_tokens) != original_text:
        raise TokenMappingError("Original text tokenization did not round-trip cleanly.")
    if "".join(token["text"] for token in revised_tokens) != revised_text:
        raise TokenMappingError("Revised text tokenization did not round-trip cleanly.")

    dmp = diff_match_patch()
    encoded_original, encoded_revised = encode_token_sequences_(original_tokens, revised_tokens)
    diffs = dmp.diff_main(encoded_original, encoded_revised, False)
    dmp.diff_cleanupSemantic(diffs)

    deletions = []
    insertions = []
    original_index = 0
    revised_index = 0
    changed_old_start = None
    changed_old_end = None
    changed_new_start = None
    changed_new_end = None
    op_count = 0

    for operation, payload in diffs:
        token_count = len(payload)

        if operation == DIFF_EQUAL:
            original_index += token_count
            revised_index += token_count
            continue

        if operation == DIFF_DELETE:
            if token_count:
                start_offset = original_tokens[original_index]["start"]
                end_offset = original_tokens[original_index + token_count - 1]["end"]
                deletions.append(
                    {
                        "start": start_offset,
                        "end": end_offset,
                    }
                )
                changed_old_start = choose_min_(changed_old_start, start_offset)
                changed_old_end = choose_max_(changed_old_end, end_offset)
                op_count += 1
            original_index += token_count
            continue

        if operation == DIFF_INSERT:
            inserted_tokens = revised_tokens[revised_index:revised_index + token_count]
            anchor_offset = original_tokens[original_index]["start"] if original_index < len(original_tokens) else len(original_text)
            inserted_text = "".join(token["text"] for token in inserted_tokens)
            insertions.append(
                {
                    "anchor": anchor_offset,
                    "text": inserted_text,
                }
            )
            if inserted_tokens:
                new_start = inserted_tokens[0]["start"]
                new_end = inserted_tokens[-1]["end"]
                changed_new_start = choose_min_(changed_new_start, new_start)
                changed_new_end = choose_max_(changed_new_end, new_end)
                changed_old_start = choose_min_(changed_old_start, anchor_offset)
                changed_old_end = choose_max_(changed_old_end, anchor_offset)
                op_count += 1
            revised_index += token_count

    return {
        "original_text": original_text,
        "revised_text": revised_text,
        "original_tokens": original_tokens,
        "revised_tokens": revised_tokens,
        "deletions": deletions,
        "insertions": insertions,
        "op_count": op_count,
        "changed_old_span": (
            0 if changed_old_start is None else changed_old_start,
            0 if changed_old_end is None else changed_old_end,
        ),
        "changed_new_span": (
            0 if changed_new_start is None else changed_new_start,
            0 if changed_new_end is None else changed_new_end,
        ),
    }


def build_live_token_map_(target_range, original_text):
    live_text = normalize_newlines_(target_range.getString())
    if live_text != original_text:
        raise TokenMappingError("Live UNO range text did not match the expected original text.")

    return tokenize_text_(live_text)


def apply_token_plan_(target_range, live_token_map, diff_plan):
    if len(live_token_map) != len(diff_plan["original_tokens"]):
        raise TokenMappingError("Live UNO token map length did not match the diff plan.")

    for live_token, planned_token in zip(live_token_map, diff_plan["original_tokens"]):
        if live_token["text"] != planned_token["text"]:
            raise TokenMappingError("Live UNO token map diverged from the planned token stream.")

    deletions = sorted(diff_plan["deletions"], key=lambda item: item["start"], reverse=True)
    insertions = sorted(diff_plan["insertions"], key=lambda item: item["anchor"], reverse=True)

    for deletion in deletions:
        delete_relative_range_(target_range, deletion["start"], deletion["end"])

    for insertion in insertions:
        adjusted_anchor = insertion["anchor"] - deleted_chars_before_(insertion["anchor"], diff_plan["deletions"])
        insert_relative_text_(target_range, adjusted_anchor, insertion["text"])


def apply_sentence_fallback_(fallback_context, diff_plan):
    original_container_text = normalize_newlines_(fallback_context["original_container_text"])
    revised_container_text = normalize_newlines_(fallback_context["revised_container_text"])
    container_range = fallback_context["container_range"]

    old_change_start, old_change_end = diff_plan["changed_old_span"]
    new_change_start, new_change_end = diff_plan["changed_new_span"]

    absolute_old_start = fallback_context["selection_start"] + old_change_start
    absolute_old_end = fallback_context["selection_start"] + old_change_end
    absolute_new_start = fallback_context["revised_selection_start"] + new_change_start
    absolute_new_end = fallback_context["revised_selection_start"] + new_change_end

    old_sentence_start, old_sentence_end = expand_span_to_sentence_(original_container_text, absolute_old_start, absolute_old_end)
    new_sentence_start, new_sentence_end = expand_span_to_sentence_(revised_container_text, absolute_new_start, absolute_new_end)

    sentence_cursor = create_relative_cursor_(container_range, old_sentence_start, old_sentence_end)
    sentence_cursor.setString(revised_container_text[new_sentence_start:new_sentence_end])


def encode_token_sequences_(original_tokens, revised_tokens):
    token_to_character = {}
    next_codepoint = 1

    def encode(tokens):
        nonlocal next_codepoint
        encoded = []

        for token in tokens:
            token_text = token["text"]
            if token_text not in token_to_character:
                token_to_character[token_text] = chr(next_codepoint)
                next_codepoint += 1
            encoded.append(token_to_character[token_text])

        return "".join(encoded)

    return encode(original_tokens), encode(revised_tokens)


def deleted_chars_before_(anchor, deletions):
    deleted = 0

    for deletion in deletions:
        if deletion["end"] <= anchor:
            deleted += deletion["end"] - deletion["start"]

    return deleted


def delete_relative_range_(target_range, start_offset, end_offset):
    if end_offset <= start_offset:
        return

    cursor = create_relative_cursor_(target_range, start_offset, end_offset)
    cursor.setString("")


def insert_relative_text_(target_range, anchor_offset, text):
    if not text:
        return

    cursor = create_relative_cursor_(target_range, anchor_offset, anchor_offset)
    cursor.setString(text)


def create_relative_cursor_(target_range, start_offset, end_offset):
    text = target_range.getText()
    cursor = text.createTextCursorByRange(target_range.getStart())

    if start_offset:
        cursor.goRight(start_offset, False)
    if end_offset > start_offset:
        cursor.goRight(end_offset - start_offset, True)

    return cursor


def expand_span_to_sentence_(text, start_offset, end_offset):
    length = len(text)
    if length == 0:
        return 0, 0

    start_offset = clamp_(start_offset, 0, length)
    end_offset = clamp_(end_offset, start_offset, length)

    left = start_offset
    while left > 0:
        previous_char = text[left - 1]
        next_char = text[left] if left < length else ""
        if previous_char == "\n":
            break
        if previous_char in ".!?" and (not next_char or next_char.isspace()):
            break
        left -= 1

    while left < start_offset and left < length and text[left].isspace():
        left += 1

    right = end_offset
    while right < length:
        current_char = text[right]
        next_char = text[right + 1] if right + 1 < length else ""
        if current_char == "\n":
            break
        right += 1
        if current_char in ".!?" and (not next_char or next_char.isspace()):
            break

    while right > left and text[right - 1].isspace() and text[right - 1] != "\n":
        right -= 1

    return left, right


def log_diff_result_(target_mode, diff_plan, strategy_used):
    print(
        "[tracked-diff]",
        f"mode={target_mode}",
        f"original_tokens={len(diff_plan['original_tokens'])}",
        f"revised_tokens={len(diff_plan['revised_tokens'])}",
        f"strategy={strategy_used}",
        f"ops={diff_plan['op_count']}",
    )


def normalize_newlines_(text):
    return str(text or "").replace("\r\n", "\n").replace("\r", "\n")


def choose_min_(current, value):
    if current is None:
        return value
    return min(current, value)


def choose_max_(current, value):
    if current is None:
        return value
    return max(current, value)


def clamp_(value, lower, upper):
    return max(lower, min(upper, value))
