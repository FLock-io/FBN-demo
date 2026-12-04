import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
import unittest

from fbn.session_analysis.config import ModelProfile
from fbn.session_analysis.transports.memory_codex import CodexMemoryExecutor, ModelError


class ControlledTransportTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_controlled_process_keeps_private_payload_on_stdin(self):
        worker = CodexMemoryExecutor(ModelProfile(), timeout=2)
        worker.set_cancellation(threading.Event())
        result = worker._execute([sys.executable, "-c", "import sys; print(len(sys.stdin.read()))"],
                                 "FICTIONAL_PRIVATE_TRANSPORT_MARKER")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), str(len("FICTIONAL_PRIVATE_TRANSPORT_MARKER")))
        self.assertEqual(result.stderr, "")
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertIsNone(worker._process)

    def test_pre_cancelled_execution_does_not_start_a_child(self):
        marker = self.root / "child-started"
        cancellation = threading.Event()
        cancellation.set()
        worker = CodexMemoryExecutor(ModelProfile(), timeout=1)
        worker.set_cancellation(cancellation)
        with self.assertRaises(ModelError) as error:
            worker._execute([sys.executable, "-c", "from pathlib import Path; Path(%r).touch()" % str(marker)], "private")
        self.assertEqual(error.exception.code, "cancelled")
        self.assertFalse(marker.exists())

    def test_timeout_reaps_the_controlled_child(self):
        worker = CodexMemoryExecutor(ModelProfile(), timeout=0.05)
        worker.set_cancellation(threading.Event())
        with self.assertRaises(subprocess.TimeoutExpired):
            worker._execute([sys.executable, "-c", "import sys,time; sys.stdin.read(); time.sleep(30)"], "private")
        self.assertIsNone(worker._process)

    def _check_exited_launcher_cleanup(self, cancel):
        ready, stopped = self.root / "descendant-ready.json", self.root / "descendant-stopped"
        descendant = self.root / "fictional-descendant.py"
        descendant.write_text(
            "import json,os,signal,sys,time\n"
            "from pathlib import Path\n"
            "def stop(signum,frame):\n"
            " Path(sys.argv[3]).touch()\n"
            " raise SystemExit(0)\n"
            "signal.signal(signal.SIGTERM,stop)\n"
            "while os.getppid()==int(sys.argv[1]): time.sleep(.01)\n"
            "Path(sys.argv[2]).write_text(json.dumps(os.getpid()))\n"
            "time.sleep(10)\n"
        )
        launcher = (
            "import os,subprocess,sys\n"
            "sys.stdin.read()\n"
            "subprocess.Popen([sys.executable,sys.argv[1],str(os.getpid()),sys.argv[2],sys.argv[3]])\n"
        )
        cancellation = threading.Event()
        worker = CodexMemoryExecutor(ModelProfile(), timeout=5 if cancel else 1)
        worker.set_cancellation(cancellation)
        outcomes = []

        def execute():
            try:
                worker._execute([sys.executable, "-c", launcher, str(descendant), str(ready), str(stopped)],
                                "FICTIONAL_PRIVATE_TRANSPORT_MARKER")
            except Exception as error:
                outcomes.append(error)

        thread = threading.Thread(target=execute)

        def cleanup():
            cancellation.set()
            worker.cancel()
            if ready.exists() and not stopped.exists():
                try:
                    os.kill(json.loads(ready.read_text()), signal.SIGTERM)
                except ProcessLookupError:
                    pass
            thread.join(4)

        self.addCleanup(cleanup)
        thread.start()
        deadline = time.monotonic() + 2
        while not ready.exists() and thread.is_alive() and time.monotonic() < deadline:
            threading.Event().wait(0.01)
        self.assertTrue(ready.exists(), "descendant did not observe its launcher exiting")
        if cancel:
            cancellation.set()
            worker.cancel()
        thread.join(4)
        self.assertFalse(thread.is_alive(), "exited-launcher cleanup exceeded its bounded budget")
        self.assertEqual(len(outcomes), 1)
        if cancel:
            self.assertIsInstance(outcomes[0], ModelError)
            self.assertEqual(outcomes[0].code, "cancelled")
        else:
            self.assertIsInstance(outcomes[0], subprocess.TimeoutExpired)
        self.assertTrue(stopped.exists(), "descendant survived cleanup after its launcher exited")
        self.assertIsNone(worker._process)

    @unittest.skipUnless(os.name == "posix", "process-group cancellation is a Unix contract")
    def test_timeout_stops_descendant_after_launcher_exits(self):
        self._check_exited_launcher_cleanup(cancel=False)

    @unittest.skipUnless(os.name == "posix", "process-group cancellation is a Unix contract")
    def test_cancellation_stops_descendant_after_launcher_exits(self):
        self._check_exited_launcher_cleanup(cancel=True)

    @unittest.skipUnless(os.name == "posix", "process-group cancellation is a Unix contract")
    def test_cancellation_terminates_child_process_group_and_reaps_children(self):
        ready = self.root / "public-process-ids.json"
        script = self.root / "fictional-child.py"
        script.write_text(
            "import json,os,signal,subprocess,sys,time\n"
            "from pathlib import Path\n"
            "sys.stdin.read()\n"
            "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(30)'])\n"
            "def shutdown(signum,frame):\n"
            "    try:\n"
            "        child.wait(timeout=1)\n"
            "    finally:\n"
            "        raise SystemExit(0)\n"
            "signal.signal(signal.SIGTERM,shutdown)\n"
            "Path(sys.argv[1]).write_text(json.dumps([os.getpid(),child.pid]))\n"
            "time.sleep(30)\n"
        )
        cancellation = threading.Event()
        worker = CodexMemoryExecutor(ModelProfile(), timeout=5)
        worker.set_cancellation(cancellation)
        outcomes = []

        def execute():
            try:
                worker._execute([sys.executable, str(script), str(ready)], "FICTIONAL_PRIVATE_TRANSPORT_MARKER")
            except Exception as error:
                outcomes.append(error)

        thread = threading.Thread(target=execute)
        thread.start()
        self.addCleanup(lambda: (cancellation.set(), worker.cancel(), thread.join(3)))
        deadline = time.monotonic() + 2
        while not ready.exists() and thread.is_alive() and time.monotonic() < deadline:
            threading.Event().wait(0.01)
        self.assertTrue(ready.exists(), "fictional process did not reach its cancellation point")
        parent_pid, child_pid = json.loads(ready.read_text())
        self.assertEqual(os.getpgid(parent_pid), parent_pid)
        self.assertEqual(os.getpgid(child_pid), parent_pid)
        cancellation.set()
        thread.join(3)
        self.assertFalse(thread.is_alive(), "cancellation did not complete within cleanup budget")
        self.assertEqual(len(outcomes), 1)
        self.assertIsInstance(outcomes[0], ModelError)
        self.assertEqual(outcomes[0].code, "cancelled")
        self.assertNotIn("FICTIONAL_PRIVATE_TRANSPORT_MARKER", str(outcomes[0]))
        self.assertIsNone(worker._process)
        for pid in (parent_pid, child_pid):
            with self.subTest(pid=pid), self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)


if __name__ == "__main__":
    unittest.main()
