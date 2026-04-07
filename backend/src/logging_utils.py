import json
from datetime import UTC, datetime


def emit_log(event, **fields):
    payload = {
        "timestamp": datetime.now(UTC).isoformat(),
        "event": event,
        **fields,
    }
    print(json.dumps(payload, sort_keys=True))
