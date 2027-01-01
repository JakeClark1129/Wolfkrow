""" Runs the smoke test against a stand-in for Deadline, which runs the jobs the
same way as the WolfkrowTask plugin. The local mode needs an install.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from wolfkrow.core.engine.task_graph import TaskGraph
from wolfkrow.scripts import wolfkrow_smoke_test


class _Jobs(object):
    def __init__(self):
        self.count = 0

    def SubmitJob(self, job, plugin):
        first, last, size = 0, 0, 1
        if job.get("Frames"):
            first, last = [int(frame) for frame in job["Frames"].split("-")]
            size = int(job["ChunkSize"])
        for start in range(first, last + 1, size):
            command = [sys.executable, "-m", "wolfkrow.scripts.wolfkrow_run_task"]
            if job.get("Frames"):
                command += ["--start_frame", str(start), "--end_frame", str(min(start + size - 1, last))]
            command += ["--task_name", plugin["TaskName"], "--json_args_file", plugin["JsonArgsFile"]]
            subprocess.check_call(command, stdout=subprocess.DEVNULL)
        self.count += 1
        return {"_id": str(self.count), "Props": {"Name": job["Name"]}}


class TestSmokeTest(unittest.TestCase):

    def test_deadline(self):
        temp = tempfile.mkdtemp()
        connection = mock.Mock(Jobs=_Jobs())
        try:
            with mock.patch.dict(os.environ, {"WOLFKROW_DEFAULT_COMMAND_LINE_EXECUTABLE": "wolfkrow_run_task"}), \
                    mock.patch.object(TaskGraph, "_connect_to_deadline", return_value=connection):
                self.assertEqual(wolfkrow_smoke_test.main([temp, "--deadline", "--timeout", "1"]), 0)
            # 5 tasks, the group (Its 2 tasks run inside its job), and its report.
            self.assertEqual(connection.Jobs.count, 7)
        finally:
            shutil.rmtree(temp)


if __name__ == "__main__":
    unittest.main()
