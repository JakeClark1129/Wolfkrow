""" Tests for task groups. (See wolfkrow/builder/groups.py) """
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from wolfkrow.builder import groups, workflow_builder
from wolfkrow.core.engine.task_graph import TaskGraph, TaskGraphValidationException

from .test_tool_integration import _Jobs
from .wolfkrow_testcase import WolfkrowTestCase


class TestGroupConfigs(unittest.TestCase):
    """ Resolving groups in configs, without building any tasks. """

    def setUp(self):
        self.tasks = {
            "a": {"task_type": "FileCopy", "destination": "/a"},
            "g": {"task_type": "TaskGroup", "tasks": ["b"], "inputs": {"src": "IO<a:destination>", "empty": None},
                "outputs": {"out": "IO<b:destination>"}},
            "b": {"task_type": "FileCopy", "source": "IO<g:src>", "start_frame": "IO<g:empty>"},
            "c": {"task_type": "FileCopy", "source": "IO<g:out>", "dependencies": ["g"]},
        }

    def test_expand_workflow(self):
        names, group_names = groups.expand_workflow(self.tasks, ["a", "g", "c", "b"])
        self.assertEqual(names, ["a", "b", "c"])
        self.assertEqual(group_names, ["g"])

    def test_links_resolve_to_real_tasks(self):
        resolved = groups.resolve_task_configs(self.tasks, ["a", "b", "c"])
        self.assertEqual(resolved["b"]["source"], "IO<a:destination>")
        # A link to an input without a value leaves the attribute at its default.
        self.assertNotIn("start_frame", resolved["b"])
        self.assertEqual(resolved["c"]["source"], "IO<b:destination>")
        self.assertEqual(resolved["c"]["dependencies"], ["b"])
        # The original config is left alone.
        self.assertEqual(self.tasks["c"]["source"], "IO<g:out>")

    def test_unknown_name(self):
        self.tasks["c"]["source"] = "IO<g:missing>"
        with self.assertRaises(groups.GroupException):
            groups.resolve_task_configs(self.tasks, ["c"])

    def test_link_loop(self):
        self.tasks["g"]["inputs"]["src"] = "IO<g:src>"
        with self.assertRaises(groups.GroupException):
            groups.resolve_task_configs(self.tasks, ["b"])

    def test_task_in_two_groups(self):
        self.tasks["g2"] = {"task_type": "TaskGroup", "tasks": ["b"]}
        with self.assertRaises(groups.GroupException):
            groups.resolve_task_configs(self.tasks, ["b"])

    def test_nested_groups_not_supported_yet(self):
        self.tasks["outer"] = {"task_type": "TaskGroup", "tasks": ["g"]}
        with self.assertRaises(groups.GroupException):
            groups.expand_workflow(self.tasks, ["outer"])


class TestGroups(WolfkrowTestCase):

    def setUp(self):
        super(TestGroups, self).setUp()
        self.temp = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.temp, "chunks"))

    def tearDown(self):
        super(TestGroups, self).tearDown()
        shutil.rmtree(self.temp, ignore_errors=True)

    def _graph(self, single_job=False, **task_changes):
        loader = workflow_builder.Loader(
            config_file_paths=[self.get_test_config_file("test_groups.yaml")],
            replacements={"temp": self.temp},
            temp_dir=self.temp,
        )
        loader.config["tasks"]["media"]["single_job"] = single_job
        for name, changes in task_changes.items():
            loader.config["tasks"][name].update(changes)
        return loader.parse_workflow("plate")

    def _report(self, name):
        with open(os.path.join(self.temp, name)) as handle:
            return json.load(handle)

    def test_cosmetic_group(self):
        """ Without single_job, a group only adds its members. """
        graph = self._graph()
        self.assertEqual(sorted(graph._tasks), ["check", "chunks", "ingest", "notify", "proxy", "upload"])
        self.assertEqual(graph._groups, {})

        self.assertEqual(graph._tasks["upload"].get_connections()["source"], ("proxy", "destination"))
        self.assertEqual(graph._tasks["check"].get_connections()["source"], ("ingest", "destination"))
        # Dependencies on the group, and the group's own.
        self.assertEqual(sorted(graph._tasks["notify"].dependencies), ["check", "chunks", "proxy"])
        self.assertIn("ingest", graph._tasks["chunks"].dependencies)

        results = graph.execute_local(temp_dir=self.temp)
        self.assertTrue(all(results.values()), results)
        self.assertEqual(self._report("check.json")["end_frame"], 1010)
        self.assertEqual(self._report("upload.json")["runtime_value"], 42)

    def test_single_job_local(self):
        graph = self._graph(single_job=True)
        results = graph.execute_local(temp_dir=self.temp)
        self.assertTrue(results["media"])
        self.assertTrue(results["notify"])
        # Every member ran inside the group's job, including each chunk.
        self.assertEqual(sorted(os.listdir(os.path.join(self.temp, "chunks"))),
            ["1-8.txt", "17-20.txt", "9-16.txt"])
        self.assertEqual(self._report("check.json")["start_frame"], 1001)
        # A value produced at runtime inside the group reaches a task outside it.
        self.assertEqual(self._report("upload.json")["runtime_value"], 42)

    def test_single_job_failure_stops_the_group(self):
        graph = self._graph(single_job=True, check={"task_type": "TestTask_Failed_Run"})
        results = graph.execute_local(temp_dir=self.temp)
        self.assertFalse(results["media"])
        # Tasks depending on any member wait for the whole group, so they don't run.
        self.assertNotIn("upload", results)
        self.assertFalse(os.path.exists(os.path.join(self.temp, "upload.json")))

    def test_single_job_deadline(self):
        graph = self._graph(single_job=True)
        jobs = _Jobs()
        with mock.patch.object(TaskGraph, "_connect_to_deadline", return_value=mock.Mock(Jobs=jobs)):
            graph.execute_deadline(batch_name="test", temp_dir=self.temp, inherit_environment=False)

        self.assertEqual(sorted(jobs.sent), ["ingest", "media", "notify", "upload"])
        self.assertEqual(jobs.dependencies["media"], ["ingest"])
        self.assertEqual(jobs.dependencies["upload"], ["media"])
        self.assertEqual(jobs.dependencies["notify"], ["media"])
        # proxy, 3 chunks, check. In dependency order.
        commands = jobs.sent["media"]["commands"]
        self.assertEqual(len(commands), 5)
        self.assertIn("TestTask_Outputs", commands[0])

    def test_single_job_in_merged_graph(self):
        """ Tools such as CookBook merge graphs under a prefix. The group's job
        is prefixed like every other job.
        """
        parent = self._graph()
        parent.merge_task_graph(self._graph(single_job=True), prefix="Grade")
        jobs = _Jobs()
        with mock.patch.object(TaskGraph, "_connect_to_deadline", return_value=mock.Mock(Jobs=jobs)):
            parent.execute_deadline(batch_name="test", temp_dir=self.temp, inherit_environment=False)

        self.assertIn("Grade_media", jobs.sent)
        self.assertNotIn("Grade_proxy", jobs.sent)
        # The parent's own group isn't a single job, so its members are jobs.
        self.assertIn("proxy", jobs.sent)
        self.assertIn("Grade_media", jobs.dependencies["Grade_upload"])

    def test_single_job_dependency_loop(self):
        """ A task outside a single job group can't sit between two of its members. """
        from wolfkrow.core.tasks.test_tasks import TestTask_Successful
        graph = self._graph(single_job=True, check={"dependencies": ["outside"]})
        graph.add_task(TestTask_Successful(name="outside", dependencies=["proxy"]))
        with self.assertRaises(TaskGraphValidationException):
            graph.execute_local(temp_dir=self.temp)


if __name__ == "__main__":
    unittest.main()
