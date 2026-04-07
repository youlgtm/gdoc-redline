import json
import os
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer

from logging_utils import emit_log
from redline_errors import RedlineError, SelectionError
from redline_service import RequestValidationError, handle_prompt_request, handle_selection_request


PORT = int(os.environ.get("PORT", "8080"))


class Handler(BaseHTTPRequestHandler):
    def do_OPTIONS(self):
        self.send_response(204)
        self._set_cors_headers()
        self.end_headers()

    def do_GET(self):
        if self.path == "/health":
            self._write_json(
                200,
                {
                    "ok": True,
                    "service": "googledoc-redlining-backend",
                },
            )
            return

        self._write_json(404, {"error": "Not found"})

    def do_POST(self):
        if self.path not in ("/redline/selection", "/redline/prompt"):
            self._write_json(404, {"error": "Not found"})
            return

        request_id = uuid.uuid4().hex[:12]

        try:
            body = self._read_json_body()

            if self.path == "/redline/selection":
                payload = handle_selection_request(body, request_id)
            else:
                payload = handle_prompt_request(body, request_id)
            self._write_json(200, payload)
        except RequestValidationError as error:
            emit_log("request.bad_request", request_id=request_id, path=self.path)
            self._write_json(400, {"error": str(error)})
        except SelectionError as error:
            emit_log("request.selection_error", request_id=request_id, path=self.path)
            self._write_json(422, {"error": str(error)})
        except RedlineError as error:
            emit_log("request.backend_error", request_id=request_id, path=self.path)
            self._write_json(500, {"error": str(error)})
        except Exception as error:  # pragma: no cover - defensive top-level handler
            emit_log("request.unhandled_error", request_id=request_id, path=self.path)
            self._write_json(500, {"error": str(error) or "Unknown server error"})

    def log_message(self, format_string, *args):
        print(
            f"{self.address_string()} - - "
            f"[{self.log_date_time_string()}] {format_string % args}"
        )

    def _read_json_body(self):
        content_length = int(self.headers.get("Content-Length", "0") or "0")
        raw_body = self.rfile.read(content_length).decode("utf-8") if content_length else "{}"
        return json.loads(raw_body or "{}")

    def _write_json(self, status_code, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status_code)
        self._set_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _set_cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")


def main():
    server = HTTPServer(("0.0.0.0", PORT), Handler)
    print(f"Redlining backend listening on http://0.0.0.0:{PORT}")
    server.serve_forever()


if __name__ == "__main__":
    main()
