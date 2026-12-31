""" Tests the behaviour documented in documentation/integrating_tools.md, using
Wolfkrow the way a publish tool does.
"""
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import wolfkrow
from wolfkrow.builder.workflow_builder import LoaderException
from wolfkrow.config import LayeredConfig, LayeredConfigException, Schema, SchemaException
from wolfkrow.core.engine.task_graph import TaskGraph, TaskGraphException

CONFIG = {
    "replacements": {"root": "/shows/$TEST_ITEM_SHOT"},
    "tasks": {
        "copy": {"task_type": "FileCopy", "source": "{input_path}", "destination": "{root}/{kind}"},
        "register": {"task_type": "FileCopy", "source": "IO<copy:destination>", "destination": "/base/{project[name]}/{kind}"},
        "direct": {"task_type": "FileCopy", "source": "/a", "destination": "/direct/$TEST_ITEM_SHOT"},
    },
    "workflows": {"publish": ["copy", "register"], "direct": ["direct"], "broken": ["register"]},
}


class _Jobs(object):
    """ Stands in for Deadline. Refuses jobs named in `refuse`. """
    def __init__(self, refuse=()):
        self.sent = {}
        self.dependencies = {}
        self.refuse = refuse

    def SubmitJob(self, job, plugin):
        if job["Name"] in self.refuse:
            return "Refused"
        with open(plugin["JsonArgsFile"]) as handle:
            self.sent[job["Name"]] = json.load(handle)
        self.dependencies[job["Name"]] = [name for name in job["JobDependencies"].split(",") if name]
        return {"_id": job["Name"], "Props": {"Name": job["Name"]}}


class TestToolIntegration(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.mkdtemp()
        self.root = os.path.join(self.temp, "config")
        environment = mock.patch.dict(os.environ, {"WOLFKROW_DEFAULT_COMMAND_LINE_EXECUTABLE": "x"})
        environment.start()
        self.addCleanup(environment.stop)
        self.addCleanup(shutil.rmtree, self.temp)

        self.layered = LayeredConfig.create(self.root, Schema.from_dict({"groups": [
            {"name": "Show", "layers": ["SHOW", "SEQUENCE", "SHOT"]},
            {"name": "User", "layers": ["USER"]},
        ]}), CONFIG)
        context = self.layered.schema.context(SHOW="AVG", SEQUENCE="sq010", SHOT="sh020")
        config = self.layered.resolve(context).config
        config["tasks"]["register"]["destination"] = "/override/{kind}"
        self.layered.save(context, config)

    def _loader(self, shot, kind="plate"):
        os.environ["TEST_ITEM_SHOT"] = shot
        return wolfkrow.Loader(
            config_root=self.root,
            config_context={"SHOW": "AVG", "SEQUENCE": "sq010", "SHOT": shot, "USER": "someone.new"},
            replacements={"input_path": "/in/{}_{}".format(shot, kind), "kind": kind, "project": {"name": "AVG"}},
            temp_dir=self.temp,
        )

    def _submit(self, task_graph, **kwargs):
        jobs = _Jobs(**kwargs)
        with mock.patch.object(TaskGraph, "_connect_to_deadline", return_value=mock.Mock(Jobs=jobs)):
            return jobs, task_graph.execute_deadline(batch_name="test")

    def test_merged_items(self):
        """ A parent without a prefix, with a child merged into it, for two shots. """
        graphs = []
        for shot in ("sh010", "sh020"):
            parent = self._loader(shot).parse_workflow("publish")
            parent.merge_task_graph(self._loader(shot, "grade").parse_workflow("publish"), prefix="Grade")
            graphs.append(parent)

        for shot, task_graph, registered in (
            ("sh010", graphs[0], "/base/AVG/"), ("sh020", graphs[1], "/override/"),
        ):
            jobs, returned = self._submit(task_graph)
            self.assertEqual(set(returned), {"copy", "register", "Grade_copy", "Grade_register"})
            for prefix, kind in (("", "plate"), ("Grade_", "grade")):
                self.assertEqual(jobs.sent[prefix + "copy"]["source"], "/in/{}_{}".format(shot, kind))
                self.assertEqual(jobs.sent[prefix + "register"]["source"], "/shows/{}/{}".format(shot, kind))
                self.assertEqual(jobs.sent[prefix + "register"]["destination"], registered + kind)
                self.assertIn(prefix + "copy", jobs.dependencies[prefix + "register"])

    def test_child_uses_parent_task(self):
        """ A child without the connected task uses the one from the parent. """
        parent = self._loader("sh010").parse_workflow("publish")
        parent.merge_task_graph(self._loader("sh010", "grade").parse_workflow("broken"), prefix="Grade")
        jobs, _ = self._submit(parent)
        self.assertEqual(jobs.sent["Grade_register"]["source"], "/shows/sh010/plate")

    def test_duplicate_prefix(self):
        parent = self._loader("sh010").parse_workflow("publish")
        parent.merge_task_graph(self._loader("sh010").parse_workflow("publish"), prefix="Grade")
        with self.assertRaises(TaskGraphException):
            parent.merge_task_graph(self._loader("sh010").parse_workflow("publish"), prefix="Grade")

    def test_environment_set_again_before_submitting(self):
        graphs = [(shot, self._loader(shot).parse_workflow("direct")) for shot in ("sh010", "sh020")]
        for shot, task_graph in graphs:
            os.environ["TEST_ITEM_SHOT"] = shot
            jobs, _ = self._submit(task_graph)
            self.assertEqual(jobs.sent["direct"]["destination"], "/direct/" + shot)

    def test_failed_jobs(self):
        task_graph = self._loader("sh010").parse_workflow("publish")
        _, returned = self._submit(task_graph, refuse=["copy"])
        self.assertNotIn("copy", returned)
        self.assertEqual(task_graph.failed_deadline_jobs["copy"], "Refused")

    def test_context_and_files(self):
        loader = self._loader("sh020")
        self.assertEqual(loader.context.label(), "Show: AVG / sq010 / sh020 + User: someone.new")
        self.assertEqual([os.path.basename(path) for path in loader.config_files], [
            "base.wolfkrow.yml", "Show=AVG,sq010,sh020.wolfkrow.yml"])
        self.assertEqual(len(self._loader("sh010").config_files), 1)

    def test_errors(self):
        for context in ({"project": "AVG"}, {"SHOW": "AVG", "SHOT": "sh010"}, {"SHOW": 10}, {"SHOW": "a/b"}):
            with self.assertRaises(SchemaException, msg=context):
                wolfkrow.Loader(config_root=self.root, config_context=context)
        with self.assertRaises(LayeredConfigException):
            wolfkrow.Loader(config_root=self.temp, config_context={})
        with self.assertRaises(LoaderException):
            self._loader("sh010").parse_workflow("missing")
        with self.assertRaises(TaskGraphException):
            self._submit(self._loader("sh010").parse_workflow("broken"))
        # Nothing selected, rather than an error.
        loader = wolfkrow.Loader(config_root=self.root, config_context={"SHOW": None, "USER": ""})
        self.assertTrue(loader.context.is_base)

    def test_config_file_paths_ignore_layered_config(self):
        path = os.path.join(self.temp, "legacy.yml")
        with open(path, "w") as handle:
            handle.write("tasks: {}\nworkflows: {old: [a]}\n")
        with mock.patch.dict(os.environ, {"WOLFKROW_CONFIG_ROOT": self.root}):
            loader = wolfkrow.Loader(config_file_paths=[path])
            self.assertEqual(list(loader.config["workflows"]), ["old"])
            self.assertEqual(loader.config_files, [path])
            self.assertIsNone(loader.context)


if __name__ == "__main__":
    unittest.main()
