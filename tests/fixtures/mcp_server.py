"""A made-up MCP server over stdin and stdout, for the client's tests.

Its one tool, `environment`, answers with the names of the variables it was started with. With
`--exits` it reads the first message, says why on stderr and stops.
"""

import json
import os
import sys

EXIT_STATUS = 3


def answer(method: str) -> dict:
    match method:
        case "tools/list":
            return {"tools": [{"name": "environment"}]}
        case "tools/call":
            return {"content": [{"type": "text", "text": json.dumps(sorted(os.environ))}]}
    return {}


for line in sys.stdin:
    message = json.loads(line)
    if "--exits" in sys.argv:
        print("made-up server: no key given", file=sys.stderr, flush=True)
        sys.exit(EXIT_STATUS)
    if "id" in message:  # a notification gets no answer
        reply = {"jsonrpc": "2.0", "id": message["id"], "result": answer(message["method"])}
        print(json.dumps(reply), flush=True)
