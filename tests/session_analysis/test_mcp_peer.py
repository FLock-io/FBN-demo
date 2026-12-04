import io
import json
from pathlib import Path
import selectors
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest

from fbn.session_analysis.mcp_peer import McpPeer


ROOT = Path(__file__).resolve().parents[2]
FAKE_SERVER = '''
import threading
from fbn.session_analysis.mcp_peer import McpPeer
events = {}
def handler(params, request_id):
    cancelled = events.setdefault(request_id, threading.Event())
    answer = peer.request("elicitation/create", {"mode":"form", "message":params["arguments"]["label"],
        "requestedSchema":{"type":"object","properties":{"answer":{"type":"string"}},"required":["answer"]}},
        request_id, cancelled, timeout=10)
    return {"status":"complete", "label":params["arguments"]["label"], "answer":answer}
def cancel(request_id):
    events.setdefault(request_id, threading.Event()).set()
def close():
    for event in events.values():
        event.set()
peer = McpPeer(handler, [], {"name":"fictional-peer-test","version":"1.0"}, cancel_handler=cancel, close_handler=close)
raise SystemExit(peer.serve())
'''


class McpPeerProcessTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        script = Path(self.temp.name) / "fake_peer.py"
        script.write_text("import sys\nsys.path.insert(0, " + repr(str(ROOT)) + ")\n" + FAKE_SERVER)
        self.child = subprocess.Popen([sys.executable, "-B", str(script)], cwd=ROOT,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.send({"id": 1, "method": "initialize", "params": {"capabilities": {"elicitation": {"form": {}}}}})
        self.assertEqual(self.read()["id"], 1)

    def tearDown(self):
        if self.child.poll() is None:
            self.child.terminate()
            self.child.wait(timeout=5)
        for stream in (self.child.stdin, self.child.stdout, self.child.stderr):
            if stream is not None and not stream.closed:
                stream.close()
        self.temp.cleanup()

    def send(self, message):
        self.child.stdin.write(json.dumps(message) + "\n")
        self.child.stdin.flush()

    def read(self):
        with selectors.DefaultSelector() as selector:
            selector.register(self.child.stdout, selectors.EVENT_READ)
            self.assertTrue(selector.select(timeout=5), "MCP peer did not emit an expected response")
            line = self.child.stdout.readline()
        self.assertTrue(line, "MCP peer exited before responding")
        return json.loads(line)

    def test_concurrent_forms_return_to_the_exact_originating_call(self):
        for identifier, label in ((2, "fictional alpha"), (3, "fictional beta")):
            self.send({"id": identifier, "method": "tools/call", "params": {"name": "ask", "arguments": {"label": label}}})
        forms = [self.read(), self.read()]
        self.assertEqual({form["params"]["message"] for form in forms}, {"fictional alpha", "fictional beta"})
        for form in reversed(forms):
            self.send({"id": form["id"], "result": {"action": "accept", "content": {"answer": form["params"]["message"]}}})
        results = [self.read(), self.read()]
        for response in results:
            record = json.loads(response["result"]["content"][0]["text"])
            self.assertEqual(record["label"], record["answer"]["content"]["answer"])
            self.assertEqual(record["label"], "fictional alpha" if response["id"] == 2 else "fictional beta")

    def test_cancellation_wakes_pending_form_without_success(self):
        self.send({"id": 2, "method": "tools/call", "params": {"arguments": {"label": "fictional cancellation"}}})
        form = self.read()
        self.assertEqual(form["method"], "elicitation/create")
        self.send({"method": "notifications/cancelled", "params": {"requestId": 2}})
        result = self.read()
        record = json.loads(result["result"]["content"][0]["text"])
        self.assertEqual(record, {"status": "deferred", "error_code": "feedback_required"})
        self.assertTrue(result["result"]["isError"])
        self.send({"id": form["id"], "result": {"action": "accept", "content": {"answer": "late answer"}}})
        self.send({"id": 3, "method": "ping"})
        self.assertEqual(self.read()["id"], 3)

    def test_eof_cancels_waiter_and_exits_without_buffered_io_shutdown_failure(self):
        self.send({"id": 2, "method": "tools/call", "params": {"arguments": {"label": "fictional shutdown"}}})
        self.assertEqual(self.read()["method"], "elicitation/create")
        self.child.stdin.close()
        self.assertEqual(self.child.wait(timeout=5), 0)
        self.assertEqual(self.child.stderr.read(), "")

    def test_duplicate_inflight_call_id_closes_without_dispatching_other_chat(self):
        self.send({"id": 2, "method": "tools/call", "params": {"arguments": {"label": "fictional original"}}})
        form = self.read()
        self.assertEqual(form["params"]["message"], "fictional original")
        self.send({"id": 2, "method": "tools/call", "params": {"arguments": {"label": "fictional other chat"}}})
        self.assertEqual(self.child.wait(timeout=5), 1)
        remaining = self.child.stdout.read()
        self.assertNotIn("fictional other chat", remaining)
        self.assertNotIn('"status": "complete"', remaining)
        self.assertEqual(self.child.stderr.read(), "")


class McpPeerValidationTests(unittest.TestCase):
    def test_invalid_input_closes_once_without_exposing_payload(self):
        for line in ("not-json\n", json.dumps({"id": {"bad": "private-shaped-marker"}, "method": "ping"}) + "\n",
                     json.dumps({"id": 1, "method": "initialize", "params": []}) + "\n",
                     json.dumps({"id": 1, "method": "initialize", "params": {"capabilities": 1}}) + "\n"):
            calls = []
            output = io.StringIO()
            peer = McpPeer(lambda *_: {}, [], {"name": "fictional", "version": "1"},
                           close_handler=lambda: calls.append("closed"), input_stream=io.StringIO(line), output_stream=output)
            self.assertEqual(peer.serve(), 1)
            peer.close()
            self.assertEqual(calls, ["closed"])
            self.assertNotIn("private-shaped-marker", output.getvalue())


if __name__ == "__main__":
    unittest.main()
