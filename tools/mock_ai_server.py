#!/usr/bin/env python3
"""Tiny OpenAI-compatible server for tests: python3 tools/mock_ai_server.py PORT. Replies 'MOCK: <last user line>'."""
import json, re, sys
from http.server import BaseHTTPRequestHandler, HTTPServer


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        last = [m for m in b["messages"] if m["role"] == "user"][-1]["content"].strip().splitlines()[-1]
        used_tool = any(m["role"] == "tool" for m in b["messages"])
        msg = {"role": "assistant", "content": "MOCK: " + last[:80]}
        mm = re.search(r"(RENAME_DEMO|TRASH_DEMO|OPEN_DEMO|NEBULA_DEMO)\s+(\S+)(?:\s+(\S+))?", last)
        if mm and "tools" in b and not used_tool:
            kind, a1, a2 = mm.groups()
            name, args = {"RENAME_DEMO": ("move_path", {"src": a1, "dst": a2}), "TRASH_DEMO": ("trash_path", {"path": a1}),
                          "OPEN_DEMO": ("open_app", {"name": a1}), "NEBULA_DEMO": ("nebula", {"args": [a1]})}[kind]
            msg = {"role": "assistant", "content": "On it.", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}
        elif used_tool:
            msg = {"role": "assistant", "content": "All done. I did what you asked."}
        out = json.dumps({"choices": [{"message": msg, "finish_reason": "stop"}],
                          "usage": {"total_tokens": 5}}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)


HTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
