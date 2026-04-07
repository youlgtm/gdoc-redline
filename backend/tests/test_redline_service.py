import base64
import os
import sys
import unittest
from unittest import mock


sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from redline_service import (
    RequestValidationError,
    build_output_name,
    decode_docx_payload_,
    handle_prompt_request,
    handle_selection_request,
)


class RedlineServiceTests(unittest.TestCase):
    def test_build_output_name_uses_public_suffix(self):
        self.assertEqual(
            build_output_name("Contract.docx"),
            "Contract (Redlined Copy).docx",
        )

    def test_decode_docx_payload_rejects_invalid_base64(self):
        with self.assertRaises(RequestValidationError):
            decode_docx_payload_({"docxBase64": "###"})

    @mock.patch("redline_service.apply_selected_redline")
    def test_handle_selection_request_shapes_success_payload(self, mock_apply):
        mock_apply.return_value = {
            "summary": "done",
            "model_used": "openrouter/auto",
            "strategy_used": "token",
            "no_changes": False,
            "buffer": b"docx",
        }
        payload = handle_selection_request(
            {
                "fileName": "Input.docx",
                "docxBase64": base64.b64encode(b"input").decode("ascii"),
                "selection": {"selectedText": "hello", "paragraphText": "hello"},
            },
            request_id="test123",
        )
        self.assertEqual(payload["strategyUsed"], "token")
        self.assertTrue(payload["docxBase64"])

    @mock.patch("redline_service.apply_prompt_redline")
    def test_handle_prompt_request_shapes_no_changes_payload(self, mock_apply):
        mock_apply.return_value = {
            "summary": "no changes",
            "model_used": "openrouter/auto",
            "strategy_used": "none",
            "no_changes": True,
            "buffer": b"",
        }
        payload = handle_prompt_request(
            {
                "fileName": "Input.docx",
                "docxBase64": base64.b64encode(b"input").decode("ascii"),
                "prompt": "tighten the language",
            },
            request_id="test456",
        )
        self.assertTrue(payload["noChanges"])
        self.assertNotIn("docxBase64", payload)


if __name__ == "__main__":
    unittest.main()
