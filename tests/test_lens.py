import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

from sideeffectlens.cli import main
from sideeffectlens.model import effects, snapshot, compare_reports, LensError
from sideeffectlens.policy import load_policy, violations
from sideeffectlens.report import render, read_report
from sideeffectlens.runner import docker_args, run, fingerprint


class LensTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.fixture = self.root / "fixture"
        self.fixture.mkdir()
        (self.fixture / "input.txt").write_text("example")

    def tearDown(self):
        self.temp.cleanup()

    def test_snapshot_and_effects(self):
        before = snapshot(self.fixture)
        (self.fixture / "input.txt").write_text("changed")
        (self.fixture / "output.txt").write_text("new")
        self.assertEqual([(x["path"],x["effect"]) for x in effects(before,snapshot(self.fixture))],
                         [("input.txt","modified"),("output.txt","created")])

    def test_delete(self):
        before = snapshot(self.fixture)
        (self.fixture / "input.txt").unlink()
        self.assertEqual(effects(before,snapshot(self.fixture))[0]["effect"],"deleted")

    def test_mode_change(self):
        before = snapshot(self.fixture)
        (self.fixture / "input.txt").chmod(0o700)
        self.assertEqual(effects(before,snapshot(self.fixture))[0]["effect"],"modified")

    def test_directory(self):
        (self.fixture / "empty").mkdir()
        self.assertEqual(snapshot(self.fixture)["empty"]["kind"],"directory")

    def test_symlink_does_not_read_target(self):
        target = self.root / "private"
        target.write_text("never captured")
        (self.fixture / "link").symlink_to(target)
        item = snapshot(self.fixture)["link"]
        self.assertEqual(item["kind"],"symlink")
        self.assertNotIn(str(target), json.dumps(item))

    def test_limits(self):
        with self.assertRaises(LensError):
            snapshot(self.fixture,max_bytes=1)
        with self.assertRaises(LensError):
            snapshot(self.fixture,max_entries=0)

    def test_hash_determinism(self):
        self.assertEqual(fingerprint(snapshot(self.fixture)),fingerprint(snapshot(self.fixture)))

    def test_policy_default_allow(self):
        self.assertEqual(violations([{"path":"a","effect":"created"}],load_policy(None)),[])

    def test_policy_deny_precedence(self):
        rules={"default":"deny","rules":[{"action":"allow","path":"*","effects":["created"]},
                {"action":"deny","path":"a","effects":["created"]}]}
        self.assertEqual(violations([{"path":"a","effect":"created"}],rules)[0]["reason"],"explicit deny")

    def test_invalid_policy(self):
        p=self.root/"policy.json"
        p.write_text('{"default":"allow","rules":[{"action":"allow","path":"../x","effects":["created"]}]}')
        with self.assertRaises(LensError):
            load_policy(p)

    def test_bad_rule_effect(self):
        p=self.root/"policy.json"
        p.write_text('{"default":"allow","rules":[{"action":"allow","path":"x","effects":[{}]}]}')
        with self.assertRaises(LensError):
            load_policy(p)

    def sample(self, changes=None, code=0, fingerprint_value="fixture"):
        return {"schema":1,"type":"run","fixture_fingerprint":fingerprint_value,"status":"finished",
                "exit_code":code,"effects":changes or [],"violations":[],"image":"example"}

    def test_compare_same(self):
        self.assertFalse(compare_reports(self.sample(),self.sample())["regression"])

    def test_compare_new(self):
        c={"path":"a","effect":"created","before":None,"after":{"kind":"file"}}
        r=compare_reports(self.sample(),self.sample([c]))
        self.assertTrue(r["regression"])
        self.assertEqual(r["rows"][0]["status"],"new")

    def test_compare_missing_and_changed(self):
        a={"path":"a","effect":"created","before":None,"after":{"kind":"file"}}
        b={"path":"b","effect":"created","before":None,"after":{"kind":"file"}}
        updated={**a,"after":{"kind":"directory"}}
        r=compare_reports(self.sample([a,b]),self.sample([updated]))
        self.assertEqual([x["status"] for x in r["rows"]],["changed","missing"])

    def test_compare_exit_change(self):
        self.assertTrue(compare_reports(self.sample(),self.sample(code=1))["regression"])

    def test_compare_fixture_mismatch(self):
        with self.assertRaises(LensError):
            compare_reports(self.sample(),self.sample(fingerprint_value="other"))

    def test_html_escapes_paths(self):
        c={"path":"<script>alert(1)</script>","effect":"created","before":None,"after":{"kind":"file"}}
        result=render(self.sample([c]))
        self.assertIn("&lt;script&gt;",result)
        self.assertNotIn("<script>alert(1)</script>",result)
        self.assertIn("Content-Security-Policy",result)

    def test_html_comparison(self):
        self.assertIn("No regression",render(compare_reports(self.sample(),self.sample())))

    def test_invalid_report(self):
        p=self.root/"bad.json"
        p.write_text("[]")
        with self.assertRaises(LensError):
            read_report(p)

    @patch("sideeffectlens.runner.os.getgid",return_value=1000)
    @patch("sideeffectlens.runner.os.getuid",return_value=1000)
    def test_docker_restrictions(self,*_):
        args=docker_args("python:3.12-alpine",self.fixture,["python","-V"],"lens")
        for flag in ("--network=none","--read-only","--cap-drop=ALL","--pull=never","--security-opt=no-new-privileges=true"):
            self.assertIn(flag,args)
        self.assertEqual(args[-4:],["--entrypoint","python","python:3.12-alpine","-V"])

    def test_docker_image_option_injection(self):
        with self.assertRaises(LensError):
            docker_args("--privileged",self.fixture,["x"],"lens")

    @patch("sideeffectlens.runner.shutil.which",return_value=None)
    def test_missing_docker_fails_closed(self,_):
        with self.assertRaisesRegex(LensError,"no unsafe host"):
            run(self.fixture,"python:3.12-alpine",["x"],load_policy(None))

    @patch("sideeffectlens.runner.os.getgid",return_value=1000)
    @patch("sideeffectlens.runner.os.getuid",return_value=1000)
    @patch("sideeffectlens.runner.shutil.which",return_value="/mock/docker")
    @patch("sideeffectlens.runner.subprocess.run")
    def test_runner_isolation_and_policy(self, mock_run,*_):
        def fake(args,**kwargs):
            if args[1]=="run":
                mount=args[args.index("--mount")+1]
                work=Path(mount.split(",")[1].removeprefix("src="))
                (work/"input.txt").write_text("changed")
            return Mock(returncode=0)
        mock_run.side_effect=fake
        report=run(self.fixture,"python:3.12-alpine",["x"],{"default":"deny","rules":[]})
        self.assertEqual(report["violations"][0]["path"],"input.txt")
        self.assertEqual((self.fixture/"input.txt").read_text(),"example")
        self.assertEqual(mock_run.call_count,2)

    @patch("sideeffectlens.runner.os.getgid",return_value=1000)
    @patch("sideeffectlens.runner.os.getuid",return_value=1000)
    @patch("sideeffectlens.runner.shutil.which",return_value="/mock/docker")
    @patch("sideeffectlens.runner.subprocess.run")
    def test_timeout_cleanup(self,mock_run,*_):
        mock_run.side_effect=[subprocess.TimeoutExpired("docker",1),Mock(returncode=0)]
        report=run(self.fixture,"python:3.12-alpine",["x"],load_policy(None),1)
        self.assertEqual(report["status"],"timeout")
        self.assertEqual(mock_run.call_args.args[0][1:3],["rm","-f"])

    def test_cli_compare_exit_and_report(self):
        a=self.root/"a.json"; b=self.root/"b.json"; out=self.root/"out.json"; h=self.root/"out.html"
        a.write_text(json.dumps(self.sample()))
        b.write_text(json.dumps(self.sample(code=2)))
        self.assertEqual(main(["compare",str(a),str(b),"--out",str(out),"--html",str(h)]),1)
        self.assertTrue(json.loads(out.read_text())["regression"])
        self.assertTrue(h.is_file())

    def test_cli_rejects_inside_fixture(self):
        self.assertEqual(main(["run","--fixture",str(self.fixture),"--image","example","--out",
                              str(self.fixture/"out.json"),"--","echo"]),2)


if __name__=="__main__":
    unittest.main()
