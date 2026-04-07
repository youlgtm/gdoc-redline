import os
import sys
import unittest


sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from tracked_diff import apply_tracked_diff, expand_span_to_sentence_, plan_tracked_diff_, tokenize_text_


class TrackedDiffTests(unittest.TestCase):
    def test_tokenizer_preserves_words_punctuation_and_whitespace(self):
        tokens = tokenize_text_("Hello, world!\nNew draft.")
        self.assertEqual(
            [token["text"] for token in tokens],
            ["Hello", ",", " ", "world", "!", "\n", "New", " ", "draft", "."],
        )

    def test_plan_tracked_diff_handles_substitution(self):
        plan = plan_tracked_diff_("hello world", "hello client")
        self.assertEqual(plan["op_count"], 2)
        self.assertEqual(plan["deletions"][0]["start"], 6)
        self.assertEqual(plan["insertions"][0]["anchor"], 11)

    def test_plan_tracked_diff_handles_insertion(self):
        plan = plan_tracked_diff_("alpha beta", "alpha bold beta")
        self.assertEqual(plan["op_count"], 1)
        self.assertEqual(plan["insertions"][0]["text"], "bold ")

    def test_plan_tracked_diff_handles_deletion(self):
        plan = plan_tracked_diff_("alpha beta gamma", "alpha gamma")
        self.assertEqual(plan["op_count"], 1)
        self.assertEqual(plan["deletions"][0]["start"], 6)

    def test_apply_tracked_diff_returns_none_for_identical_text(self):
        self.assertEqual(apply_tracked_diff(None, "same text", "same text"), "none")

    def test_sentence_expansion_stops_at_punctuation(self):
        text = "First sentence. Second sentence! Third line"
        start, end = expand_span_to_sentence_(text, 18, 24)
        self.assertEqual(text[start:end], "Second sentence!")

    def test_sentence_expansion_stops_at_line_breaks(self):
        text = "Alpha line\nBeta line\nGamma line"
        start, end = expand_span_to_sentence_(text, 12, 16)
        self.assertEqual(text[start:end], "Beta line")


if __name__ == "__main__":
    unittest.main()
