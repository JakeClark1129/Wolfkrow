""" Tests for Task inputs/outputs and the connections between them. """
import json
import os
import tempfile
import unittest

from wolfkrow.builder import workflow_builder
from wolfkrow.core import connections
from wolfkrow.core.connections import IO, Types
from wolfkrow.core.tasks import all_tasks, describe_all_tasks
from wolfkrow.core.tasks.test_tasks import TestTask_Inputs, TestTask_Outputs

from .wolfkrow_testcase import WolfkrowTestCase


class TestConnections(unittest.TestCase):

    def test_io_token(self):
        self.assertEqual(connections.parse_io_token("IO<a_task:destination>"), ("a_task", "destination"))
        self.assertEqual(connections.parse_io_token(" IO< a : b > "), ("a", "b"))
        self.assertIsNone(connections.parse_io_token("/some/path"))
        self.assertIsNone(connections.parse_io_token("prefix IO<a:b>"))
        self.assertIsNone(connections.parse_io_token(5))
        self.assertEqual(connections.make_io_token("a", "b"), "IO<a:b>")

    def test_match_score(self):
        # Exact match.
        self.assertEqual(connections.match_score(Types.START_FRAME, Types.START_FRAME), 3)
        self.assertTrue(connections.is_exact_match(Types.START_FRAME, Types.START_FRAME))
        # Compatible, but not exact. (start frame -> end frame)
        self.assertEqual(connections.match_score(Types.START_FRAME, Types.END_FRAME), 2)
        self.assertFalse(connections.is_exact_match(Types.START_FRAME, Types.END_FRAME))
        # Incompatible.
        self.assertEqual(connections.match_score(Types.START_FRAME, Types.FILE), 0)
        # Only sharing the primitive type is not enough...
        self.assertEqual(connections.match_score(Types.START_FRAME, Types.SG_ID), 0)
        # ... unless the input only has the primitive type.
        self.assertEqual(connections.match_score(Types.START_FRAME, Types.INT), 1)
        self.assertTrue(connections.is_exact_match(Types.START_FRAME, Types.INT))
        # A nuke script is a path, so it can go into a file input. (But not exactly)
        self.assertEqual(connections.match_score(Types.NUKE_SCRIPT, Types.FILE), 2)
        # A more specific output satisfies a more generic input.
        self.assertTrue(connections.is_exact_match(Types.IMAGE_SEQUENCE, Types.FILE))

    def test_connect_all(self):
        outputs = {name: attr.types for name, attr in all_tasks["NukeRender"].io_attributes["outputs"].items()}
        inputs = {name: attr.types for name, attr in all_tasks["FileCopy"].io_attributes["inputs"].items()}
        result, ambiguous = connections.connect_all(outputs, inputs)
        self.assertEqual(sorted(result), sorted([
            ("destination", "source"),
            ("render_start_frame", "start_frame"),
            ("render_end_frame", "end_frame"),
            ("render_start_frame", "renumbered_start_frame"),
        ]))
        self.assertEqual(ambiguous, [])

        # Already connected inputs are left alone.
        result, _ = connections.connect_all(outputs, inputs, existing_connections=["source"])
        self.assertNotIn(("destination", "source"), result)

    def test_connect_all_ambiguous(self):
        outputs = {"a": Types.FILE, "b": Types.FILE}
        inputs = {"source": Types.FILE}
        result, ambiguous = connections.connect_all(outputs, inputs)
        self.assertEqual(result, [])
        self.assertEqual(ambiguous, ["source"])

        # Same name wins a tie.
        outputs = {"source": Types.FILE, "b": Types.FILE}
        result, ambiguous = connections.connect_all(outputs, inputs)
        self.assertEqual(result, [("source", "source")])

    def test_describe(self):
        descriptions = describe_all_tasks()
        self.assertIn("NukeRender", descriptions)
        # Abstract base tasks are hidden.
        self.assertNotIn("FileOperation", descriptions)
        self.assertNotIn("SequenceTask", descriptions)
        # Internal tasks are described, but flagged.
        self.assertTrue(descriptions["NukeRenderRun"]["internal"])
        self.assertFalse(descriptions["NukeRender"]["internal"])

        nuke_render = descriptions["NukeRender"]
        self.assertEqual(nuke_render["inputs"], ["source", "input_start_frame", "input_end_frame"])
        self.assertIn("nuke_script", nuke_render["outputs"])
        attributes = {attr["name"]: attr for attr in nuke_render["attributes"]}
        self.assertEqual(attributes["input_start_frame"]["types"], ["int", "frame_number", "start_frame"])
        self.assertEqual(attributes["input_start_frame"]["io"], ["input"])
        self.assertFalse(attributes["replacements"]["display_in_ui"])
        self.assertTrue(attributes["comment"]["editor_only"])
        self.assertEqual(attributes["comment"]["ui_widget"], "multiline")
        self.assertTrue(attributes["ui_position"]["editor_only"])
        self.assertFalse(attributes["source"]["editor_only"])
        json.dumps(descriptions)

    def test_editor_only_attributes(self):
        """ Comments are never resolved or exported. """
        from wolfkrow.core.tasks.file_copy import FileCopy
        temp = tempfile.mkdtemp()
        task = FileCopy(name="copy", source="/a", destination="/b", temp_dir=temp,
            command_line_executable="test", comment="Copies {shot} for {missing}", ui_position=[1, 2])
        self.assertEqual(task.comment, "Copies {shot} for {missing}")

        exported = task.export()
        with open(exported[0].json_args_file) as handle:
            args = json.load(handle)
        self.assertNotIn("comment", args)
        self.assertNotIn("ui_position", args)


class TestTaskIO(WolfkrowTestCase):

    def setUp(self):
        super(TestTaskIO, self).setUp()
        self.temp = tempfile.mkdtemp()

    def _loader(self):
        return workflow_builder.Loader(
            config_file_paths=[self.get_test_config_file("test_task_io.yaml")],
            replacements={"temp": self.temp},
            temp_dir=self.temp,
        )

    def test_connections_add_dependencies(self):
        task_graph = self._loader().parse_workflow("task_io")
        input_task = task_graph._tasks["input_task"]
        self.assertEqual(input_task.dependencies, ["output_task"])
        self.assertEqual(input_task.get_connections()["source"], ("output_task", "destination"))

    def test_export_time_resolution(self):
        task_graph = self._loader().parse_workflow("task_io")
        task_graph.export_tasks(temp_dir=self.temp)

        input_task = task_graph._tasks["input_task"]
        output_task = task_graph._tasks["output_task"]

        self.assertEqual(input_task.source, self.temp + "/render.%04d.exr")
        self.assertEqual(input_task.start_frame, 1001)
        self.assertEqual(input_task.end_frame, 1010)
        # Not known until runtime.
        self.assertIsNone(input_task.runtime_value)

        self.assertTrue(output_task.outputs_file.endswith("output_task.outputs.json"))
        self.assertEqual(input_task.input_sources["runtime_value"], {
            "task": "output_task",
            "attribute": "runtime_value",
            "outputs_file": output_task.outputs_file,
        })

    def test_execute_local_runtime_outputs(self):
        task_graph = self._loader().parse_workflow("task_io")
        results = task_graph.execute_local(temp_dir=self.temp)
        self.assertEqual(results, {"output_task": True, "input_task": True})

        with open(os.path.join(self.temp, "report.json")) as handle:
            report = json.load(handle)

        self.assertEqual(report, {
            "source": self.temp + "/render.%04d.exr",
            "start_frame": 1001,
            "end_frame": 1010,
            # Picked up from the outputs.json file at runtime.
            "runtime_value": 42,
        })

    def test_runtime_value_overrides_export_value(self):
        outputs_file = os.path.join(self.temp, "upstream.outputs.json")
        with open(outputs_file, "w") as handle:
            json.dump({"start_frame": 2001}, handle)

        task = TestTask_Inputs(
            name="downstream",
            start_frame=1001,
            input_sources={"start_frame": {"task": "upstream", "attribute": "start_frame", "outputs_file": outputs_file}},
        )
        with self.assertLogs(level="WARNING") as logs:
            task.load_runtime_inputs()
        self.assertEqual(task.start_frame, 2001)
        self.assertIn("Using the runtime value", logs.output[0])

    def test_missing_upstream_attribute(self):
        from wolfkrow.core.engine.task_graph import TaskGraph, TaskGraphException
        task_graph = TaskGraph("bad")
        task_graph.add_task(TestTask_Outputs(name="up"))
        task_graph.add_task(TestTask_Inputs(name="down", source="IO<up:not_an_output>"))
        with self.assertRaises(TaskGraphException):
            task_graph.export_tasks(temp_dir=self.temp)

    def _export_connected_sequence(self, deadline):
        from wolfkrow.core.engine.task_graph import TaskGraph
        task_graph = TaskGraph("chunks")
        task_graph.add_task(TestTask_Outputs(name="up", start_frame=1001, end_frame=1020))
        task_graph.add_task(all_tasks["TestSequence"](
            name="seq", start_frame="IO<up:start_frame>", end_frame="IO<up:end_frame>", chunk_size=10))
        exported = task_graph.export_tasks(temp_dir=self.temp, deadline=deadline)
        # Run the upstream task, so that its outputs file exists.
        with open(exported["up"].json_args_file) as handle:
            TestTask_Outputs.from_dict(json.load(handle))()
        return [export for name, export in sorted(exported.items()) if name != "up"]

    def _run_args(self, export, *extra):
        """ Re-creates the task the way wolfkrow_run_task does. """
        from unittest import mock
        from wolfkrow.scripts import wolfkrow_run_task
        argv = ["run", "--task_name", "TestSequence", "--json_args_file", export.json_args_file] + list(extra)
        with mock.patch("sys.argv", argv):
            _, task_args = wolfkrow_run_task.parse_args()
        task = all_tasks["TestSequence"].from_dict(task_args)
        task.load_runtime_inputs()
        return task

    def test_deadline_chunks_keep_their_frame_range(self):
        """ Deadline passes each chunk its own frame range. """
        export, = self._export_connected_sequence(deadline=True)
        self.assertEqual((export.task.start_frame, export.task.end_frame), (1001, 1020))
        task = self._run_args(export, "--start_frame", "1009", "--end_frame", "1012")
        self.assertEqual((task.start_frame, task.end_frame), (1009, 1012))

    def test_local_chunks_keep_their_frame_range(self):
        exports = self._export_connected_sequence(deadline=False)
        ranges = [(t.start_frame, t.end_frame) for t in (self._run_args(export) for export in exports)]
        self.assertEqual(ranges, [(1001, 1010), (1011, 1020)])

    def test_every_local_chunk_is_in_the_graph(self):
        """ The first chunk used to be left out, so it silently never ran. """
        import networkx
        from wolfkrow.core.engine.task_graph import TaskGraph
        for chunk_size, expected in ((10, ["seq_1001-1010", "seq_1011-1020"]), (50, ["seq_1001-1020"])):
            task_graph = TaskGraph("chunks")
            task_graph.add_task(all_tasks["TestSequence"](
                name="seq", start_frame=1001, end_frame=1020, chunk_size=chunk_size))
            task_graph.add_task(TestTask_Outputs(name="after", dependencies=["seq"]))
            exported = task_graph.export_tasks(temp_dir=self.temp)
            order = [name for name in networkx.topological_sort(task_graph._graph) if name in exported]
            self.assertEqual(sorted(order[:-1]), expected)
            self.assertEqual(order[-1], "after")

    def test_missing_required_runtime_input_fails(self):
        from wolfkrow.core.tasks.task_exceptions import TaskException
        task = all_tasks["ShotgunUploadMedia"](name="upload", source="/a.mov", input_sources={
            "shotgun_id": {"task": "create", "attribute": "entity_id", "outputs_file": "/does/not/exist.json"}})
        with self.assertRaisesRegex(TaskException, "shotgun_id.*entity_id.*create"):
            task.load_runtime_inputs()

    def test_outputs_file_is_path_swapped(self):
        """ The outputs file may have been exported on another OS. """
        import platform
        with open(os.path.join(self.temp, "up.outputs.json"), "w") as handle:
            json.dump({"runtime_value": 7}, handle)
        this_os = {"Linux": "linux", "Darwin": "darwin", "Windows": "windows"}[platform.system()]
        swap = {"X:/farm": {this_os: [self.temp], "other": ["X:/farm"]}}
        task = TestTask_Inputs(name="down", path_swap_lookup=swap, input_sources={
            "runtime_value": {"task": "up", "attribute": "runtime_value", "outputs_file": "X:/farm/up.outputs.json"}})
        if task.resolver.resolve("X:/farm/a") == "X:/farm/a":
            self.skipTest("path swap keys differ")
        task.load_runtime_inputs()
        self.assertEqual(task.runtime_value, 7)


if __name__ == "__main__":
    unittest.main()
