""" Tests for importing existing configs into a layered config. """
import os
import shutil
import tempfile
import unittest

import yaml

from wolfkrow.builder.workflow_builder import Loader
from wolfkrow.scripts.wolfkrow_import_config import ImportConfigException, import_config, main

STUDIO = """\
# A comment
tasks:
  render: {task_type: NukeRender, file_type: exr, scripts: [slate.nk, burnin.nk], chunk_size: 5}
  copy: {task_type: FileCopy, source: /a}
workflows:
  daily: [copy, render]
"""
# Legacy files replace whole tasks: chunk_size is NOT inherited.
SHOW = "tasks:\n  render: {task_type: NukeRender, file_type: mov, scripts: [slate.nk]}\n"
SEQUENCE = "tasks:\n  extra: {task_type: FileCopy}\nworkflows:\n  daily: [copy, render, extra]\n"


class TestImportConfig(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.mkdtemp()
        self.root = os.path.join(self.temp, "config")
        self.files = {}
        for name, text in (("studio", STUDIO), ("show", SHOW), ("sequence", SEQUENCE)):
            self.files[name] = os.path.join(self.temp, name + ".yml")
            with open(self.files[name], "w") as handle:
                handle.write(text)

    def tearDown(self):
        shutil.rmtree(self.temp)

    def test_matches_legacy_loader(self):
        layered = import_config(self.root, [self.files["studio"]], [
            ({"SHOW": "AVG"}, self.files["show"]),
            ({"SHOW": "AVG", "SEQUENCE": "RND"}, self.files["sequence"]),
        ])
        for values, names in (
            ({}, ["studio"]),
            ({"SHOW": "AVG"}, ["studio", "show"]),
            ({"SHOW": "AVG", "SEQUENCE": "RND"}, ["studio", "show", "sequence"]),
        ):
            legacy = Loader(config_file_paths=[self.files[name] for name in names]).config
            new = Loader(config_root=self.root, config_context=values).config
            self.assertEqual(new, legacy)
        self.assertNotIn("chunk_size", new["tasks"]["render"])

        # Only what changed is stored.
        with open(layered.path_for(layered.schema.context(SHOW="AVG"))) as handle:
            self.assertNotIn("copy", yaml.safe_load(handle)["tasks"])
        # Comments in the base file are kept.
        with open(layered.path_for(layered.schema.base_context())) as handle:
            self.assertEqual(handle.read(), STUDIO)

    def test_refuses_existing_directory(self):
        os.makedirs(self.root)
        open(os.path.join(self.root, "something"), "w").close()
        with self.assertRaises(ImportConfigException):
            import_config(self.root, [self.files["studio"]])

    def test_errors_write_nothing(self):
        self.assertEqual(main([self.root, "--base", self.files["studio"], "--override", "SHOT=X", self.files["show"]]), 1)
        self.assertEqual(main([self.root, "--base", self.files["studio"], "--override", "SHOW=A", "/missing.yml"]), 1)
        self.assertFalse(os.path.exists(self.root))


if __name__ == "__main__":
    unittest.main()
