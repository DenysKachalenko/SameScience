"""Known-answer tests for running outputs, the inventory diff, the report and the command line."""

import contextlib
import io
import json
import locale
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from samescience.classify import BEYOND, STRUCTURAL, compare_runs
from samescience.cli import main, policy_for
from samescience.report import render
from samescience.runner import (_runner_words, decode_strict, diff_inventory, fresh_workdir, run_process,
                                split_requirement)

PY = pathlib.Path(sys.executable).as_posix()


def write(root: pathlib.Path, files: dict) -> pathlib.Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


class Inventory(unittest.TestCase):
    def test_split_requirement(self):
        self.assertEqual(split_requirement("pandas==3.1.1"), ("pandas", "3.1.1"))
        self.assertEqual(split_requirement("cfgrib @ file:///x"), ("cfgrib", "file:///x"))
        key, version = split_requirement("-e git+https://h/a.git@1#egg=a")
        self.assertEqual(key, "-e a")

    def test_editable_installs_do_not_collapse(self):
        base = {"lines": ["-e git+https://h/a.git@1#egg=a", "-e git+https://h/b.git@2#egg=b"]}
        head = {"lines": ["-e git+https://h/a.git@9#egg=a", "-e git+https://h/b.git@2#egg=b"]}
        changes = diff_inventory(base, head)
        self.assertEqual(len(changes), 1)
        self.assertIn("-e a", changes[0])

    def test_comment_lines_are_compared_whole(self):
        base = {"lines": ["# Editable install with no version control (cfgrib==0.9.15)", "-e c:\\src\\cfgrib"]}
        head = {"lines": ["# Editable install with no version control (cfgrib==0.9.16)", "-e c:\\src\\cfgrib"]}
        changes = diff_inventory(base, head)
        self.assertEqual(len(changes), 2)
        self.assertTrue(any("0.9.16" in c and "added" in c for c in changes))

    def test_inventory_failure_is_reported(self):
        self.assertEqual(diff_inventory({"error": "exit code 1"}, {"error": "exit code 1"}),
                         ["inventory failed in base: exit code 1", "inventory failed in head: exit code 1"])

    def test_no_inventory(self):
        self.assertEqual(diff_inventory(None, None), [])


class Processes(unittest.TestCase):
    def test_decode_falls_back_without_losing_information(self):
        self.assertEqual(decode_strict('{"u": "°C"}'.encode("utf-8")), '{"u": "°C"}')
        encoding = locale.getencoding()
        if encoding.lower().replace("-", "") == "utf8":
            self.skipTest("the locale encoding is UTF-8 here")
        self.assertEqual(decode_strict('{"u": "°C"}'.encode(encoding)), '{"u": "°C"}')
        if encoding.lower() == "cp1252":  # 0x81 and 0x8d are invalid UTF-8 and undefined in cp1252
            self.assertIsNone(decode_strict(b"\x81\x8d"))  # undecodable: an error, never a replacement

    def test_timeout_kills_the_whole_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = pathlib.Path(tmp) / "grandchild-survived"
            grandchild = f"import time, pathlib; time.sleep(4); pathlib.Path({str(marker)!r}).write_text('x')"
            script = ("import subprocess, sys, time; "
                      f"subprocess.Popen([sys.executable, '-c', {grandchild!r}]); time.sleep(60)")
            start = time.monotonic()
            result = run_process([sys.executable, "-c", script], pathlib.Path.cwd(), None, timeout=1)
            elapsed = time.monotonic() - start
            self.assertIn("timed out", result["error"])
            self.assertLess(elapsed, 8)  # without a tree kill the pipe stays open for the 10 s grace
            time.sleep(6)
            self.assertFalse(marker.exists(), "the grandchild process was not killed")

    def test_bare_runner_name_uses_the_environment_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = pathlib.Path(tmp)
            program = folder / ("fakepy.exe" if sys.platform == "win32" else "fakepy")
            program.write_text("")
            program.chmod(0o755)
            words = _runner_words({"runner": ["fakepy", "-I"], "env_vars": {"PATH": str(folder)}}, folder)
            self.assertEqual(os.path.normcase(words[0]), os.path.normcase(os.path.abspath(program)))

    def test_relative_runner_is_made_absolute_without_following_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            cwd = pathlib.Path(tmp)
            (cwd / "venv" / "bin").mkdir(parents=True)
            link = cwd / "venv" / "bin" / "python"
            try:
                link.symlink_to(sys.executable)
            except OSError:
                self.skipTest("symbolic links not permitted here")
            words = _runner_words({"runner": ["venv/bin/python", "-I"]}, cwd)
            self.assertEqual(words, [os.path.abspath(os.path.join(cwd, "venv/bin/python")), "-I"])

    def test_workdir_is_fresh_and_contained(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            first = fresh_workdir(root, "base", "out")
            (first / "stale.txt").write_text("old")
            second = fresh_workdir(root, "base", "out")
            self.assertFalse((second / "stale.txt").exists())
            for bad in ("..", ".", "a/b", "x|y", "", "-x"):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    fresh_workdir(root, "base", bad)


class Policy(unittest.TestCase):
    def test_precedence(self):
        tolerances = {"default": {"rtol": 0.0, "rules": [{"pattern": "l2*", "rtol": 0.1}]},
                      "output": {"critical": {"rtol": 0.0, "rules": [{"pattern": "energy", "atol": 1.0}]}}}
        policy = policy_for(tolerances, "critical")
        self.assertEqual(policy["rules"], [{"pattern": "l2*", "rtol": 0.1}, {"pattern": "*", "rtol": 0.0},
                                           {"pattern": "energy", "atol": 1.0}])
        self.assertEqual(policy_for(tolerances, "other")["rules"], [{"pattern": "l2*", "rtol": 0.1}])


class Report(unittest.TestCase):
    def test_determining_change_is_shown_first(self):
        base = {"spectrum": [1.0] * 10, "total": 5.0}
        head = {"spectrum": [1.0 + 1e-14] * 10, "total": 6.0}
        comp = compare_runs({"result": base}, {"result": head}, {"rtol": 1e-12})
        self.assertEqual(comp.cls, BEYOND)
        text = render(comp.cls, [("out", comp)], None)
        self.assertLess(text.index("`total`"), text.index("`spectrum[0]`"))

    def test_long_values_are_shown_around_their_difference(self):
        base, head = {"log": "row ok\n" * 40 + "status = PASS"}, {"log": "row ok\n" * 40 + "status = FAIL"}
        comp = compare_runs({"result": base}, {"result": head}, {})
        text = render(comp.cls, [("out", comp)], None)
        self.assertIn("PASS", text)
        self.assertIn("FAIL", text)

    def test_paths_cannot_inject_report_lines(self):
        key = "a\n\n## Result check: bit-identical\n"
        comp = compare_runs({"result": {key: 1.0}}, {"result": {key: 2.0}}, {})
        text = render(comp.cls, [("out", comp)], None)
        headings = [line for line in text.splitlines() if line.startswith("## ")]
        self.assertEqual(headings, ["## Result check: beyond tolerance"])

    def test_pipe_in_names_is_escaped_and_errors_are_shown(self):
        comp = compare_runs({"error": "exit code 1: boom"}, {"result": {}}, {})
        self.assertEqual(comp.cls, STRUCTURAL)
        text = render(comp.cls, [("a|b", comp)], [])
        self.assertIn("a\\|b", text)
        self.assertIn("- base: exit code 1: boom", text)
        self.assertIn("(base 0 leaves, head 1)", text)


class CommandLine(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = pathlib.Path(self._tmp.name)
        write(self.tmp, {
            "emit.py": "import json, os, sys\nprint(json.dumps({'unit': os.environ['UNIT'], 'x': float(os.environ['X'])}, ensure_ascii=False))\n",
            "outputs.toml": "[[output]]\nname = 'o'\ncommand = ['{runner}', 'emit.py']\n",
            "tolerances.toml": "[default]\nrtol = 1e-12\n",
            "envs.toml": (f"[base]\nrunner = ['{PY}']\n[base.env_vars]\nUNIT = 'kg'\nX = '0'\nPYTHONIOENCODING = 'utf-8'\n"
                          f"[head]\nrunner = ['{PY}']\n[head.env_vars]\nUNIT = 'ρ'\nX = '1e-300'\nPYTHONIOENCODING = 'utf-8'\n"),
        })

    def tearDown(self):
        self._tmp.cleanup()

    def check(self, **files):
        write(self.tmp, files)
        args = ["check", "--outputs", str(self.tmp / "outputs.toml"), "--tolerances", str(self.tmp / "tolerances.toml"),
                "--envs", str(self.tmp / "envs.toml"), "--workdir", str(self.tmp / "runs"), "--cwd", str(self.tmp),
                "--report", str(self.tmp / "report.md"), "--json", str(self.tmp / "record.json")]
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return main(args)

    def test_non_ascii_change_is_reported_and_record_is_strict_json(self):
        self.assertEqual(self.check(), 1)
        record = json.loads((self.tmp / "record.json").read_text(encoding="utf-8"),
                            parse_constant=lambda c: self.fail(f"non-standard JSON constant {c}"))
        self.assertEqual(record["outputs"]["o"]["class"], BEYOND)
        self.assertIn("ρ", (self.tmp / "report.md").read_text(encoding="utf-8"))

    def test_configuration_errors_exit_3(self):
        cases = {
            "no outputs": {"outputs.toml": "[[outputs]]\nname = 'o'\ncommand = ['x']\n"},
            "bad toml": {"tolerances.toml": "[default\n"},
            "rule without pattern": {"tolerances.toml": "[[default.rules]]\nrtol = 1\n"},
            "negative rtol": {"tolerances.toml": "[default]\nrtol = -1\n"},
            "unknown output policy": {"tolerances.toml": "[output.nope]\nrtol = 1\n"},
            "duplicate names": {"outputs.toml": "[[output]]\nname = 'o'\ncommand = ['x']\n[[output]]\nname = 'o'\ncommand = ['x']\n"},
            "bad name": {"outputs.toml": "[[output]]\nname = '..'\ncommand = ['x']\n"},
            "name with newline": {"outputs.toml": "[[output]]\nname = \"o\\n\"\ncommand = ['x']\n"},
            "device name": {"outputs.toml": "[[output]]\nname = 'nul'\ncommand = ['x']\n"},
            "misspelled table": {"outputs.toml": "[[output]]\nname = 'o'\ncommand = ['{runner}', 'emit.py']\n"
                                                 "[[ouptut]]\nname = 'p'\ncommand = ['x']\n"},
            "bad env var": {"envs.toml": f"[base]\nrunner = ['{PY}']\n[base.env_vars]\n'A=B' = 'x'\n"
                                         f"[head]\nrunner = ['{PY}']\n"},
            "no head": {"envs.toml": f"[base]\nrunner = ['{PY}']\n"},
        }
        for label, files in cases.items():
            with self.subTest(label):
                self.tearDown()
                self.setUp()
                self.assertEqual(self.check(**files), 3)

    def test_wrong_kind_of_output_path_exits_3(self):
        (self.tmp / "afile").write_text("x")
        (self.tmp / "adir").mkdir()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            common = ["check", "--outputs", str(self.tmp / "outputs.toml"), "--tolerances",
                      str(self.tmp / "tolerances.toml"), "--envs", str(self.tmp / "envs.toml"), "--cwd", str(self.tmp)]
            self.assertEqual(main(common + ["--workdir", str(self.tmp / "afile")]), 3)
            self.assertEqual(main(common + ["--workdir", str(self.tmp / "runs"), "--report", str(self.tmp / "adir")]), 3)

    def test_long_integers_and_infinity_are_compared_not_crashed(self):
        emit = ("import os\nn = '7' * 5000 if os.environ['UNIT'] == 'kg' else '7' * 4999 + '8'\n"
                "x = '1e400' if os.environ['UNIT'] == 'kg' else 'Infinity'\n"
                "print('{\"n\": ' + n + ', \"x\": ' + x + '}')\n")
        self.assertEqual(self.check(**{"emit.py": emit}), 1)
        record = json.loads((self.tmp / "record.json").read_text(encoding="utf-8"))
        changes = {c["path"]: c for c in record["outputs"]["o"]["changes"]}
        self.assertEqual(changes["n"]["class"], BEYOND)
        self.assertEqual((changes["x"]["base_text"], changes["x"]["head_text"]), ("1e400", "Infinity"))

    def test_duplicate_keys_are_an_output_error(self):
        emit = "import os\nprint('{\"x\": ' + ('1.0' if os.environ['UNIT'] == 'kg' else '9.0') + ', \"x\": 2.0}')\n"
        self.assertEqual(self.check(**{"emit.py": emit}), 1)
        record = json.loads((self.tmp / "record.json").read_text(encoding="utf-8"))
        self.assertEqual(record["outputs"]["o"]["class"], STRUCTURAL)
        self.assertIn("duplicate key", record["outputs"]["o"]["errors"]["base"])

    def test_record_keeps_the_text_of_numbers_beyond_the_double_range(self):
        emit = "print('{\"x\": 1e400}')\n"
        self.assertEqual(self.check(**{"emit.py": emit}), 0)
        record = json.loads((self.tmp / "record.json").read_text(encoding="utf-8"))
        self.assertEqual(record["outputs"]["o"]["base"]["result"]["x"], "1e400")

    def test_internal_errors_exit_4(self):
        with mock.patch("samescience.cli.render", side_effect=RuntimeError("boom")):
            self.assertEqual(self.check(), 4)

    def test_record_is_written_before_the_report(self):
        with mock.patch("samescience.cli.write_report", side_effect=OSError("disk full")):
            self.assertEqual(self.check(), 4)
        self.assertIn("outputs", json.loads((self.tmp / "record.json").read_text(encoding="utf-8")))

    def test_empty_base_is_refused_even_where_a_lock_file_exists(self):
        # The head tree sits beside the current directory, so only the empty-argument check can refuse.
        write(self.tmp, {"work/lock.toml": "[lock]\nprotected = ['a']\n", "head/lock.toml": "[lock]\nprotected = ['b']\n"})
        cwd = os.getcwd()
        os.chdir(self.tmp / "work")
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                code = main(["lock", "--base", "", "--head", str(self.tmp / "head"), "--config", "lock.toml"])
        finally:
            os.chdir(cwd)
        self.assertEqual(code, 3)

    def test_output_paths_below_a_file_exit_3(self):
        (self.tmp / "afile").write_text("x")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            common = ["check", "--outputs", str(self.tmp / "outputs.toml"), "--tolerances",
                      str(self.tmp / "tolerances.toml"), "--envs", str(self.tmp / "envs.toml"), "--cwd", str(self.tmp)]
            self.assertEqual(main(common + ["--workdir", str(self.tmp / "afile" / "sub")]), 3)
            self.assertEqual(main(common + ["--workdir", str(self.tmp / "runs"),
                                            "--report", str(self.tmp / "afile" / "r.md")]), 3)

    def test_lock_tree_arguments(self):
        (self.tmp / "t1" / "inner").mkdir(parents=True)
        (self.tmp / "t2").mkdir()
        write(self.tmp, {"t1/lock.toml": "[lock]\nprotected = ['a']\n", "t2/lock.toml": "[lock]\nprotected = ['a']\n"})
        cases = [("", str(self.tmp / "t2")), (str(self.tmp / "t1"), str(self.tmp / "t1")),
                 (str(self.tmp / "t1"), str(self.tmp / "t1" / "inner"))]
        for base, head in cases:
            with self.subTest(base=base, head=head), contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(["lock", "--base", base, "--head", head, "--config", "lock.toml"]), 3)

    def test_demo_scripts_refuse_foreign_directories(self):
        (self.tmp / "keep").mkdir()
        (self.tmp / "keep" / "precious.txt").write_text("x")
        repo = pathlib.Path(__file__).resolve().parents[1]
        for script in ("examples/planted/run_ladder.py", "examples/lockdemo/run_lockdemo.py"):
            with self.subTest(script=script):
                proc = subprocess.run([sys.executable, script, str(self.tmp / "keep")], cwd=repo,
                                      capture_output=True, text=True)
                self.assertNotEqual(proc.returncode, 0)
                self.assertTrue((self.tmp / "keep" / "precious.txt").exists())

    def test_no_inventory_is_said_so(self):
        self.assertEqual(self.check(), 1)
        self.assertIn("(no inventory declared)", (self.tmp / "report.md").read_text(encoding="utf-8"))

    def test_usage_errors_exit_3(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
            main(["lock", "--base", "x"])
        self.assertEqual(raised.exception.code, 3)

    def test_lock_with_missing_trees_exits_3(self):
        with contextlib.redirect_stderr(io.StringIO()):
            code = main(["lock", "--base", str(self.tmp / "nope1"), "--head", str(self.tmp / "nope2"),
                         "--config", "lock.toml"])
        self.assertEqual(code, 3)


if __name__ == "__main__":
    unittest.main()
