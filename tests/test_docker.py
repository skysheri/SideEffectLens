"""Opt-in tests requiring a local Docker daemon and pre-pulled image."""
import os
import tempfile
import unittest
from pathlib import Path
from sideeffectlens.runner import run
from sideeffectlens.policy import load_policy


@unittest.skipUnless(os.getenv("LENS_DOCKER_TEST") == "1", "Docker integration is opt-in")
class DockerIntegration(unittest.TestCase):
    def test_actual_container_with_isolation(self):
        with tempfile.TemporaryDirectory() as temp:
            fixture=Path(temp)/"fixture"
            fixture.mkdir()
            (fixture/"input.txt").write_text("original")
            command=["python","-c","from pathlib import Path; import os; assert not Path('/var/run/docker.sock').exists(); assert not os.access('/etc',os.W_OK); Path('input.txt').write_text('changed'); Path('output.txt').write_text('new')"]
            report=run(fixture,"python:3.12-alpine",command,load_policy(None))
            self.assertEqual(report["exit_code"],0)
            self.assertEqual([(x["path"],x["effect"]) for x in report["effects"]],
                             [("input.txt","modified"),("output.txt","created")])
            self.assertEqual((fixture/"input.txt").read_text(),"original")

    def test_readonly_root_and_network(self):
        with tempfile.TemporaryDirectory() as temp:
            fixture=Path(temp)/"fixture"
            fixture.mkdir()
            command=["python","-c","import socket; from pathlib import Path; assert len(socket.if_nameindex()) == 1; assert Path('/proc/self/status').exists(); Path('result').write_text('ok')"]
            report=run(fixture,"python:3.12-alpine",command,load_policy(None))
            self.assertEqual(report["exit_code"],0)
            self.assertEqual(report["effects"][0]["path"],"result")
