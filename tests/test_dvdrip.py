"""Runs dvdrip against stand-ins for makemkvcon, ffprobe and eject. No disc needed."""
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

DVDRIP = Path(__file__).resolve().parent.parent / "dvdrip"
MAKEMKV = r'''#!/bin/bash
if [[ "$*" == *" info "* ]]; then
  [ -z "$NO_DISC" ] || { echo 'MSG:5010,0,0,"Failed to open disc","Failed to open disc"'; exit 1; }
  echo 'CINFO:2,0,"My \"Film\": One"'
  echo 'TINFO:0,9,0,"0:20:00"'; echo 'TINFO:0,11,0,"1000"'
  echo 'TINFO:1,9,0,"1:30:00"'; echo 'TINFO:1,11,0,"2000"'
  echo 'SINFO:1,1,1,6202,"Audio"'; echo 'SINFO:1,1,4,0,"English"'
else
  echo 'PRGV:10,32768,65536'
  [ -n "$RIP_FAILS" ] || echo data > "${@: -1}/title.mkv"
fi
'''
FFPROBE = '''#!/bin/bash
if [[ "$*" == *json* ]]; then
  none='{"streams": []}'
  echo "${STREAMS:-$none}"
else
  echo "${LENGTH:-5400}"
fi
'''


class DvdRipTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name, "home")  # keeps tests away from the real settings
        self.bin, self.out = Path(tmp.name, "bin"), Path(tmp.name, "out")
        self.bin.mkdir()
        self.fake("makemkvcon", MAKEMKV)
        self.fake("ffprobe", FFPROBE)
        self.fake("eject", "#!/bin/bash\n")

    def fake(self, name, text):
        path = self.bin / name
        path.write_text(text)
        path.chmod(0o755)

    def run_cli(self, *args, stdin="", **env):
        return subprocess.run([sys.executable, DVDRIP, *args], input=stdin, text=True, capture_output=True,
                              env={**os.environ, "HOME": str(self.home), "PATH": f"{self.bin}:{os.environ['PATH']}", **env})

    def rip(self, *args, **kw):
        return self.run_cli("rip", "--out", str(self.out), *args, **kw)

    def files(self):
        return sorted(p.name for p in self.out.rglob("*") if p.is_file())

    def test_scan_lists_titles(self):
        r = self.run_cli("scan")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('My "Film": One', r.stdout)
        self.assertIn("1:30:00", r.stdout)
        self.assertIn("English", r.stdout)

    def test_default_is_longest_title(self):
        r = self.rip(stdin="\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.files(), ["My _Film__ One.mkv"])

    def test_several_titles(self):
        r = self.rip("--name", "Show", "--title", "0", LENGTH="1200")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.files(), ["Show.mkv"])
        r = self.rip("--name", "Both", stdin="all\n")
        self.assertIn("may be incomplete", r.stderr)  # title 0 is 20 minutes, not 90

    def test_never_overwrites(self):
        self.rip("--name", "Film", "--title", "1")
        r = self.rip("--name", "Film", "--title", "1")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("already exists", r.stderr)

    def test_failures_leave_no_file(self):
        for env in ({"RIP_FAILS": "1"}, {"LENGTH": "60"}, {"NO_DISC": "1"}):
            with self.subTest(env):
                r = self.rip("--title", "1", **env)
                self.assertNotEqual(r.returncode, 0)
                self.assertNotIn("Traceback", r.stderr)
                self.assertEqual(self.files(), [])

    def set_ntfy(self, url):
        path = self.home / ".config" / "dvdrip" / "ntfy-url"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(url + "\n")

    def test_notifies_on_success_and_failure(self):
        received = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                received.append(self.rfile.read(int(self.headers["Content-Length"])).decode())
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.set_ntfy(f"http://127.0.0.1:{server.server_port}/topic")
        self.rip("--name", "Amélie", "--title", "1")
        self.rip("--name", "Bad", "--title", "1", RIP_FAILS="1")
        self.assertEqual(received[0], "Finished: Amélie")
        self.assertTrue(received[1].startswith("Failed: Bad. MakeMKV did not finish"), received)

    def test_failed_notification_does_not_fail_rip(self):
        self.set_ntfy("http://127.0.0.1:1/topic")
        r = self.rip("--name", "Film", "--title", "1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("could not send", r.stderr)
        self.assertEqual(self.files(), ["Film.mkv"])

    def test_subtitle_problem_keeps_the_rip(self):
        r = self.rip("--name", "Film", "--title", "1", STREAMS="nonsense")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("subtitles are unchanged", r.stderr)
        self.assertEqual(self.files(), ["Film.mkv"])

    def test_subs_leaves_the_file_alone_on_failure(self):
        self.out.mkdir()
        film = self.out / "Film.mkv"
        film.write_text("original")
        r = self.run_cli("subs", str(film), STREAMS="nonsense")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("was not changed", r.stderr)
        self.assertEqual((film.read_text(), self.files()), ("original", ["Film.mkv"]))

    def test_unknown_title(self):
        self.assertIn("No such title", self.rip("--title", "9").stderr)


if __name__ == "__main__":
    unittest.main()
