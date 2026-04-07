import os
import sys
import unittest


sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from openrouter_client import OpenRouterError, extract_prompt_suggestions_, extract_single_rewrite_


class OpenRouterClientTests(unittest.TestCase):
    def test_extract_single_rewrite_from_json(self):
        parsed = extract_single_rewrite_('{"revised_text":"Tighter rewrite."}')
        self.assertEqual(parsed["revised_text"], "Tighter rewrite.")

    def test_extract_single_rewrite_from_plain_text(self):
        parsed = extract_single_rewrite_("Plain rewrite")
        self.assertEqual(parsed["revised_text"], "Plain rewrite")

    def test_extract_prompt_suggestions_filters_invalid_items(self):
        parsed = extract_prompt_suggestions_(
            '{"suggestions":[{"paragraph_index":1,"revised_text":"A"},{"paragraph_index":"x","revised_text":"B"}]}'
        )
        self.assertEqual(parsed["suggestions"], [{"paragraph_index": 1, "revised_text": "A"}])

    def test_extract_prompt_suggestions_requires_array(self):
        with self.assertRaises(OpenRouterError):
            extract_prompt_suggestions_('{"suggestions":"nope"}')


if __name__ == "__main__":
    unittest.main()
