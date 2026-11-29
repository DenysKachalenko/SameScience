"""Known-answer tests for the lock.

The main pattern follows a public case, cited neutrally: tardis-sn/tardis #3596 updated the
environment lockfile and, in the same pull request, widened a test tolerance (rtol 1e-11 ->
2e-11). The lock does not forbid that decision; it asks for it to be recorded.
"""

import pathlib
import tempfile
import unittest
from unittest import mock

from samescience.lock import LockConfigError, check_lock, load_config

LOCK = ("[lock]\nprotected = ['outputs.toml', 'tolerances.toml', 'lock.toml', 'references/', "
        "'declared_run.py']\n")
BASE = {
    "src/model.py": "x = 1\n",
    "declared_run.py": "print('{}')\n",
    "conda-linux-64.lock": "numba==0.61.2\n",
    "outputs.toml": "[[output]]\nname = 'spectrum'\n",
    "tolerances.toml": "[default]\nrtol = 1e-11\n",
    "lock.toml": LOCK,
    "references/run1/spectrum.json": "[1.0]\n",
    "blessings/0001.toml": "files = ['tolerances.toml']\nreason = 'initial policy'\napproved_by = 'alice'\n",
}
UPDATE = {"conda-linux-64.lock": "numba==0.65.1\n"}
WIDEN = {"tolerances.toml": "[default]\nrtol = 2e-11\n"}
BLESS = {"blessings/0002.toml": ("files = ['tolerances.toml']\n"
                                 "reason = 'update moves the spectrum by 1.05e-11 relative; checked by hand'\n"
                                 "approved_by = 'maintainer'\n")}


def write(root: pathlib.Path, files: dict) -> pathlib.Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


class Lock(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = pathlib.Path(self._tmp.name)
        self.base = write(self.tmp / "base", BASE)
        self.count = 0

    def tearDown(self):
        self._tmp.cleanup()

    def run_lock(self, changes=None, removed=(), strict=False, config="lock.toml"):
        self.count += 1
        head = write(self.tmp / f"head{self.count}", {**BASE, **(changes or {})})
        for rel in removed:
            (head / rel).unlink()
        return check_lock(self.base, head, load_config(self.base, config), strict=strict)

    def test_update_without_protected_change_passes(self):
        self.assertTrue(self.run_lock(UPDATE).ok)

    def test_widened_tolerance_without_record_fails(self):
        result = self.run_lock({**UPDATE, **WIDEN})
        self.assertFalse(result.ok)
        self.assertEqual(result.protected_changed, ["tolerances.toml"])

    def test_widened_tolerance_with_new_record_passes(self):
        result = self.run_lock({**UPDATE, **WIDEN, **BLESS})
        self.assertTrue(result.ok, result.message)
        self.assertEqual(result.bless_added, ["blessings/0002.toml"])

    def test_strict_mode_rejects_record_in_the_update_itself(self):
        self.assertFalse(self.run_lock({**UPDATE, **WIDEN, **BLESS}, strict=True).ok)

    def test_strict_mode_accepts_separate_bless_change(self):
        self.assertTrue(self.run_lock({**WIDEN, **BLESS}, strict=True).ok)

    def test_record_must_name_every_protected_file(self):
        result = self.run_lock({**WIDEN, **BLESS, "references/run1/spectrum.json": "[1.00000000001]\n"})
        self.assertFalse(result.ok)
        self.assertIn("references/run1/spectrum.json", result.message)

    def test_declared_script_is_protected(self):
        self.assertFalse(self.run_lock({"declared_run.py": "print('{\"x\": 1}')\n"}).ok)

    def test_touching_an_old_record_does_not_bless_a_new_change(self):
        old = BASE["blessings/0001.toml"] + "\n"
        result = self.run_lock({**WIDEN, "blessings/0001.toml": old})
        self.assertFalse(result.ok)
        self.assertIn("may not be modified or deleted", result.message)

    def test_rewriting_an_old_record_fails(self):
        changed = "files = ['tolerances.toml']\nreason = 'rewritten'\napproved_by = 'mallory'\n"
        self.assertFalse(self.run_lock({"blessings/0001.toml": changed}, strict=True).ok)

    def test_deleting_an_old_record_fails(self):
        self.assertFalse(self.run_lock(removed=["blessings/0001.toml"]).ok)

    def test_head_cannot_unprotect_itself(self):
        result = self.run_lock({**WIDEN, "lock.toml": "[lock]\nprotected = ['outputs.toml']\n"})
        self.assertFalse(result.ok)
        self.assertEqual(result.protected_changed, ["lock.toml", "tolerances.toml"])

    def test_moving_a_protected_file_away_is_a_protected_change(self):
        result = self.run_lock({"old/spectrum.json": BASE["references/run1/spectrum.json"]},
                               removed=["references/run1/spectrum.json"])
        self.assertFalse(result.ok)
        self.assertIn("references/run1/spectrum.json", result.protected_changed)

    def test_invalid_records_are_violations(self):
        bad = {
            "whitespace": "files = ['tolerances.toml']\nreason = '   '\napproved_by = ' '\n",
            "files as string": "files = 'tolerances.toml'\nreason = 'r'\napproved_by = 'a'\n",
            "not toml": "files = [\n",
            "non-string reason": "files = ['tolerances.toml']\nreason = true\napproved_by = 'a'\n",
        }
        for label, text in bad.items():
            with self.subTest(label):
                self.assertFalse(self.run_lock({**WIDEN, "blessings/0002.toml": text}).ok)

    def test_broken_record_beside_a_valid_one_fails(self):
        self.assertFalse(self.run_lock({**WIDEN, **BLESS, "blessings/0003.toml": "files = [\n"}).ok)

    def test_untracked_output_counts_unless_ignored(self):
        extra = {"src/__pycache__/model.cpython-313.pyc": "x", "runs/report.md": "y"}
        self.assertFalse(self.run_lock({**WIDEN, **BLESS, **extra}, strict=True).ok)
        ignoring = LOCK.replace("]\n", "]\nignore = ['*/__pycache__/*', 'runs/']\n", 1)
        write(self.base, {"lock3.toml": ignoring})
        result = self.run_lock({**WIDEN, **BLESS, **extra, "lock3.toml": ignoring}, strict=True, config="lock3.toml")
        self.assertTrue(result.ok, result.message)

    def test_ignore_never_hides_a_protected_path(self):
        ignoring = LOCK.replace("]\n", "]\nignore = ['*.pyc', '*/__pycache__/*']\n", 1)
        write(self.base, {"lock3.toml": ignoring})
        pyc = {"references/__pycache__/x.cpython-313.pyc": "compiled", "lock3.toml": ignoring}
        result = self.run_lock(pyc, config="lock3.toml")
        self.assertFalse(result.ok)
        self.assertIn("references/__pycache__/x.cpython-313.pyc", result.protected_changed)

    def test_unmatched_pattern_warns(self):
        lock2 = "[lock]\nprotected = ['Tolerances.toml', 'outputs.toml']\n"
        write(self.base, {"lock2.toml": lock2})
        result = self.run_lock({**WIDEN, "lock2.toml": lock2}, config="lock2.toml")
        self.assertTrue(result.ok, result.message)
        self.assertTrue(any("Tolerances.toml" in w for w in result.warnings))

    def test_separate_lock_file_is_protected_automatically(self):
        lock2 = "[lock]\nprotected = ['tolerances.toml']\n"
        write(self.base, {"lock2.toml": lock2})
        result = self.run_lock({"lock2.toml": "[lock]\nprotected = ['outputs.toml']\n"}, config="lock2.toml")
        self.assertFalse(result.ok)
        self.assertEqual(result.protected_changed, ["lock2.toml"])

    def test_git_entries_are_skipped_at_any_depth(self):
        extra = {".git": "gitdir: /elsewhere/.git/worktrees/x\n", "vendor/lib/.git/HEAD": "ref: x\n"}
        self.assertTrue(self.run_lock({**WIDEN, **BLESS, **extra}, strict=True).ok)

    def test_directory_name_and_root_anchored_patterns(self):
        lock2 = "[lock]\nprotected = ['references', '/tolerances.toml']\nbless_dir = './blessings'\n"
        write(self.base, {"lock2.toml": lock2})
        nested = {"references/run1/spectrum.json": "[2.0]\n", "lock2.toml": lock2}
        self.assertFalse(self.run_lock(nested, config="lock2.toml").ok)
        self.assertFalse(self.run_lock({**WIDEN, "lock2.toml": lock2}, config="lock2.toml").ok)
        self.assertTrue(self.run_lock({**WIDEN, **BLESS, "lock2.toml": lock2}, config="lock2.toml").ok)

    def test_ignore_cannot_hide_a_protected_directory_named_without_slash(self):
        lock2 = "[lock]\nprotected = ['references']\nignore = ['*.json']\n"
        write(self.base, {"lock2.toml": lock2})
        result = self.run_lock({"references/run1/spectrum.json": "[9.0]\n", "lock2.toml": lock2}, config="lock2.toml")
        self.assertFalse(result.ok)
        self.assertEqual(result.protected_changed, ["references/run1/spectrum.json"])

    def test_bracketed_directory_and_whole_tree_patterns(self):
        lock2 = "[lock]\nprotected = ['refs[v2]/', 'data/.']\n"
        write(self.base, {"lock2.toml": lock2, "refs[v2]/a.dat": "1\n", "data/b.dat": "1\n"})
        self.assertFalse(self.run_lock({"lock2.toml": lock2, "refs[v2]/a.dat": "2\n", "data/b.dat": "1\n"},
                                       config="lock2.toml").ok)
        self.assertFalse(self.run_lock({"lock2.toml": lock2, "refs[v2]/a.dat": "1\n", "data/b.dat": "2\n"},
                                       config="lock2.toml").ok)
        lock3 = "[lock]\nprotected = ['./']\n"
        write(self.base, {"lock3.toml": lock3})
        self.assertFalse(self.run_lock({**UPDATE, "lock3.toml": lock3, "lock2.toml": lock2,
                                        "refs[v2]/a.dat": "1\n", "data/b.dat": "1\n"}, config="lock3.toml").ok)

    def _symlink_or_skip(self, link: pathlib.Path, target: pathlib.Path, directory: bool = False):
        try:
            link.symlink_to(target, target_is_directory=directory)
        except OSError:
            self.skipTest("symbolic links not permitted here")

    def test_protected_file_symlink_follows_its_target_content(self):
        heads = []
        for value in ("1e-11", "1e-6"):
            self.count += 1
            tree = write(self.tmp / f"tree{self.count}", {**BASE, "conf/tol.toml": f"rtol = {value}\n"})
            (tree / "tolerances.toml").unlink()
            self._symlink_or_skip(tree / "tolerances.toml", pathlib.Path("conf/tol.toml"))
            heads.append(tree)
        result = check_lock(heads[0], heads[1], load_config(heads[0], "lock.toml"))
        self.assertFalse(result.ok)
        self.assertIn("tolerances.toml", result.protected_changed)

    def test_links_to_directories_are_refused(self):
        trees = []
        for value in ("[1.0]", "[2.0]"):
            self.count += 1
            files = {k: v for k, v in BASE.items() if not k.startswith("references/")}
            tree = write(self.tmp / f"tree{self.count}", {**files, "data/v3/spectrum.json": value + "\n"})
            self._symlink_or_skip(tree / "references", pathlib.Path("data/v3"), directory=True)
            trees.append(tree)
        with self.assertRaises(LockConfigError):
            check_lock(trees[0], trees[1], load_config(trees[0], "lock.toml"))

    def test_symlinked_bless_record_is_refused(self):
        self.count += 1
        head = write(self.tmp / f"head{self.count}", {**BASE, **WIDEN})
        self._symlink_or_skip(head / "blessings" / "0002.toml", pathlib.Path("0001.toml"))
        self.assertFalse(check_lock(self.base, head, load_config(self.base, "lock.toml")).ok)

    def test_config_strict_applies_without_the_flag(self):
        strict = LOCK + "strict = true\n"
        write(self.base, {"lock4.toml": strict})
        result = self.run_lock({**UPDATE, **WIDEN, **BLESS, "lock4.toml": strict}, config="lock4.toml")
        self.assertFalse(result.ok)
        self.assertIn("strict mode", result.message)

    def test_record_must_name_exact_paths(self):
        for files in ("['.']", "['*']", "['tolerances']"):
            with self.subTest(files=files):
                record = f"files = {files}\nreason = 'r'\napproved_by = 'a'\n"
                self.assertFalse(self.run_lock({**WIDEN, "blessings/0002.toml": record}).ok)

    def test_record_must_be_toml(self):
        self.assertFalse(self.run_lock({**WIDEN, "blessings/0002.txt": BLESS["blessings/0002.toml"]}).ok)

    def test_glob_naming_a_directory_covers_its_files(self):
        lock2 = "[lock]\nprotected = ['ref?']\n"
        write(self.base, {"lock2.toml": lock2, "refs/settings.toml": "rtol = 1e-12\n", "refx": "file\n"})
        result = self.run_lock({"lock2.toml": lock2, "refs/settings.toml": "rtol = 1e-3\n", "refx": "file\n"},
                               config="lock2.toml")
        self.assertFalse(result.ok)
        self.assertIn("refs/settings.toml", result.protected_changed)

    def test_ignore_does_not_reach_bless_records(self):
        lock2 = "[lock]\nprotected = ['tolerances.toml']\nignore = ['*.toml']\n"
        write(self.base, {"lock2.toml": lock2})
        rewritten = "files = ['tolerances.toml']\nreason = 'initial policy'\napproved_by = 'mallory'\n"
        self.assertFalse(self.run_lock({"lock2.toml": lock2, "blessings/0001.toml": rewritten},
                                       config="lock2.toml").ok)

    def test_walk_errors_are_configuration_errors(self):
        def failing_walk(top, followlinks=False, onerror=None):
            onerror(PermissionError(13, "Access is denied", str(top)))
            return iter(())
        with mock.patch("samescience.lock.os.walk", failing_walk), self.assertRaises(LockConfigError):
            check_lock(self.base, write(self.tmp / "headw", BASE), load_config(self.base, "lock.toml"))

    def test_symlink_record_is_a_violation_not_a_crash(self):
        self.count += 1
        head = write(self.tmp / f"head{self.count}", {**BASE, **WIDEN})
        try:
            (head / "blessings" / "0002.toml").symlink_to(head / "missing.toml")
        except OSError:
            self.skipTest("symbolic links not permitted here")
        result = check_lock(self.base, head, load_config(self.base, "lock.toml"))
        self.assertFalse(result.ok)
        self.assertIn("regular files", result.message)


class Config(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def config(self, text, rel="lock.toml"):
        write(self.base, {rel: text})
        return load_config(self.base, rel)

    def test_bad_configs_are_rejected(self):
        for text in ["[lock]\nprotected = 'tolerances.toml'\n", "[lock]\nprotected = []\n",
                     "x = 1\n", "[lock]\nprotected = ['a']\nstrikt = true\n", "[lock\n"]:
            with self.subTest(text=text):
                with self.assertRaises(LockConfigError):
                    self.config(text)

    def test_config_path_must_be_relative(self):
        write(self.base, {"lock.toml": "[lock]\nprotected = ['a']\n"})
        with self.assertRaises(LockConfigError):
            load_config(self.base, str((self.base / "lock.toml").resolve()))
        with self.assertRaises(LockConfigError):
            load_config(self.base, "../lock.toml")

    def test_config_must_be_spelled_as_in_the_tree(self):
        write(self.base, {"lock.toml": "[lock]\nprotected = ['a']\n"})
        for spelling in ("LOCK.toml", "lock.toml.", "lock.toml "):
            with self.subTest(spelling=spelling), self.assertRaises(LockConfigError):
                load_config(self.base, spelling)

    def test_config_through_a_linked_folder_is_refused(self):
        write(self.base, {"conf/lock.toml": "[lock]\nprotected = ['a']\n"})
        try:
            (self.base / "settings").symlink_to(pathlib.Path("conf"), target_is_directory=True)
        except OSError:
            self.skipTest("symbolic links not permitted here")
        with self.assertRaises(LockConfigError):
            load_config(self.base, "settings/lock.toml")

    def test_dotdot_and_bless_dir_inside_protection_are_refused(self):
        for text in ["[lock]\nprotected = ['references/sub/..']\n",
                     "[lock]\nprotected = ['references/']\nbless_dir = 'references/approvals'\n"]:
            with self.subTest(text=text), self.assertRaises(LockConfigError):
                self.config(text)
        self.assertEqual(self.config("[lock]\nprotected = ['./']\n")["bless_dir"], "blessings")

    def test_unreadable_files_are_configuration_errors(self):
        from samescience.lock import _read
        with self.assertRaises(LockConfigError):
            _read(self.base)  # a directory cannot be read as a file

    def test_patterns_are_normalised(self):
        cfg = self.config("[lock]\nprotected = ['references/', 'refs\\*', './tolerances.toml', '/x.toml', "
                          "'data/.', './', 'a/./b/']\nbless_dir = 'approvals'\n")
        self.assertEqual(cfg["protected"], ["references/*", "refs/*", "tolerances.toml", "x.toml", "data/*", "*",
                                            "a/b/*", "lock.toml"])


if __name__ == "__main__":
    unittest.main()
