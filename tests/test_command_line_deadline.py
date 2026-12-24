"""Tests what the CommandLine task sends to Deadline, without a Deadline server."""

import shutil
import tempfile
import unittest
from unittest import mock

from wolfkrow.core.engine import task_graph
from wolfkrow.core.tasks.command_line import CommandLine
from wolfkrow.core.tasks.file_copy import FileCopy


class TestCommandLineDeadline(unittest.TestCase):
    """Checks the Deadline plugin info submitted for a task."""

    def setUp(self):
        """Makes a temporary folder for the exported args files."""
        self.temp_dir = tempfile.mkdtemp()

    def tearDown(self):
        """Deletes the temporary folder."""
        shutil.rmtree(self.temp_dir)

    def submit(self, task):
        """Submits a task to a stand-in for Deadline.

        Args:
            task (Task): The task to submit.

        Returns:
            tuple: The job attributes and the plugin attributes, as dictionaries.
        """
        deadline = mock.Mock()
        deadline.Jobs.SubmitJob.return_value = {"_id": "1", "Props": {"Name": task.name}}

        graph = task_graph.TaskGraph("test")
        graph.add_task(task)
        with mock.patch.object(graph, "_connect_to_deadline", return_value=deadline):
            graph.execute_deadline(temp_dir=self.temp_dir, inherit_environment=False)

        return deadline.Jobs.SubmitJob.call_args[0]

    def test_command_line_has_no_task_name(self):
        """The command must not be given Wolfkrow's own "--task_name" argument."""
        task = CommandLine(
            name="convert",
            script="oiiotool",
            args=["--frames", "{start_frame}-{end_frame}", "in.#.exr", "-o", "out.#.exr"],
            replacements={"start_frame": 1001, "end_frame": 1020},
        )

        job_attrs, plugin_attrs = self.submit(task)

        self.assertEqual(plugin_attrs["TaskName"], "")
        self.assertEqual(plugin_attrs["Executable"], "oiiotool")
        self.assertEqual(
            plugin_attrs["ExecutableArgs"], "--frames 1001-1020 in.#.exr -o out.#.exr"
        )
        self.assertNotIn("Frames", job_attrs)

    def test_other_tasks_keep_task_name(self):
        """Tasks run by wolfkrow_run_task still say which task to run."""
        task = FileCopy(
            name="copy",
            source="a.exr",
            destination="b.exr",
            command_line_executable="python",
            replacements={},
        )

        _, plugin_attrs = self.submit(task)

        self.assertEqual(plugin_attrs["TaskName"], "FileCopy")
        self.assertTrue(plugin_attrs["JsonArgsFile"])


if __name__ == "__main__":
    unittest.main()
