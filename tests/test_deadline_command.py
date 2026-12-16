""" Tests submitting with deadlinecommand when the Deadline Web Service can't be reached.

A fake deadlinecommand (a Python script) records the job and plugin files it is
given and prints a job id, so no Deadline install is needed.
"""
import json
import os
import socket
import sys
import tempfile
import textwrap
import unittest

from wolfkrow.core.engine import deadline_command
from wolfkrow.core.engine import task_graph
from wolfkrow.core.tasks.test_tasks import TestTask_Successful

from .wolfkrow_testcase import WolfkrowTestCase

FAKE_DEADLINE_COMMAND = textwrap.dedent('''\
    #!{python}
    """Records the job and plugin files it is given, and prints a job id."""
    import io, json, os, sys
    log_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "submissions.json")
    submissions = json.load(open(log_path)) if os.path.exists(log_path) else []
    files = []
    for path in sys.argv[1:3]:
        with io.open(path, encoding="utf-8") as handle:
            files.append(dict(line.rstrip("\\n").split("=", 1) for line in handle if "=" in line))
    if files[0].get("Name") == "refuse_me":
        print("Error: the job was refused")
        sys.exit(1)
    submissions.append(files)
    json.dump(submissions, open(log_path, "w"))
    print("Result=Success")
    print("JobID=job{{}}".format(len(submissions)))
''')


def get_closed_port():
    """ Returns a local port nothing is listening on. """
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    listener.close()
    return port


@unittest.skipIf(os.name == "nt", "The fake deadlinecommand is a Python script, which needs a POSIX shebang.")
class TestDeadlineCommand(WolfkrowTestCase):

    def setUp(self):
        super(TestDeadlineCommand, self).setUp()
        task_graph._web_service_reachable.clear()

        self.fake_dir = tempfile.mkdtemp()
        self.fake_command = os.path.join(self.fake_dir, "deadlinecommand")
        with open(self.fake_command, "w") as handle:
            handle.write(FAKE_DEADLINE_COMMAND.format(python=sys.executable))
        os.chmod(self.fake_command, 0o755)
        self.log_path = os.path.join(self.fake_dir, "submissions.json")

    def get_submissions(self):
        with open(self.log_path) as handle:
            return json.load(handle)

    def write_settings(self, port, deadline_command_setting):
        """ Writes a settings file for a Web Service on localhost:port. """
        settings_path = os.path.join(self.fake_dir, "settings.yaml")
        with open(settings_path, "w") as handle:
            handle.write(textwrap.dedent('''\
                deadline:
                  host_name: 127.0.0.1
                  port: {port}
                  connect_timeout: 2
                  deadline_command: "{command}"
                  environment_inclusion_filters:
                    - WOLFKROW*
            ''').format(port=port, command=deadline_command_setting))
        return settings_path

    def test_find_deadline_command(self):
        os.environ["FAKE_DEADLINE_BIN"] = "/opt/deadline/bin"
        self.assertEqual(
            deadline_command.find_deadline_command("$FAKE_DEADLINE_BIN/deadlinecommand"),
            "/opt/deadline/bin/deadlinecommand",
        )

        old_deadline_path = os.environ.pop("DEADLINE_PATH", None)
        try:
            self.assertEqual(deadline_command.find_deadline_command(""), "deadlinecommand")
            os.environ["DEADLINE_PATH"] = "/deadline"
            self.assertEqual(
                deadline_command.find_deadline_command(None),
                os.path.join("/deadline", "deadlinecommand"),
            )
        finally:
            os.environ.pop("DEADLINE_PATH", None)
            if old_deadline_path is not None:
                os.environ["DEADLINE_PATH"] = old_deadline_path

    def test_submit_job(self):
        connection = deadline_command.DeadlineCommandConnection(self.fake_command)
        job = connection.Jobs.SubmitJob(
            {"Name": "copy", "LimitGroups": ["nuke", "licence"]},
            {"TaskName": "FileCopy", "StartFrame": None, "EndFrame": None},
        )
        self.assertEqual(job, {"_id": "job1", "Props": {"Name": "copy"}})

        job_info, plugin_info = self.get_submissions()[0]
        self.assertEqual(job_info, {"Name": "copy", "LimitGroups": "nuke,licence"})
        # None is written as an empty value, so the plugin can still read the key.
        self.assertEqual(plugin_info, {"TaskName": "FileCopy", "StartFrame": "", "EndFrame": ""})

    def test_submit_job_refused(self):
        connection = deadline_command.DeadlineCommandConnection(self.fake_command)
        result = connection.Jobs.SubmitJob({"Name": "refuse_me"}, {})
        self.assertIsInstance(result, str)
        self.assertIn("the job was refused", result)

    def test_missing_deadline_command(self):
        connection = deadline_command.DeadlineCommandConnection(os.path.join(self.fake_dir, "missing"))
        result = connection.Jobs.SubmitJob({"Name": "copy"}, {})
        self.assertIsInstance(result, str)
        self.assertIn("Couldn't run deadlinecommand", result)

    def test_can_reach_web_service(self):
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        open_port = listener.getsockname()[1]
        try:
            self.assertTrue(task_graph.can_reach_web_service("127.0.0.1", open_port, 2))
        finally:
            listener.close()

        closed_port = get_closed_port()
        self.assertFalse(task_graph.can_reach_web_service("127.0.0.1", closed_port, 2))
        # The result is remembered.
        self.assertIn(("127.0.0.1", closed_port), task_graph._web_service_reachable)

    def test_falls_back_to_deadline_command(self):
        settings_path = self.write_settings(get_closed_port(), self.fake_command)
        graph = task_graph.TaskGraph("fallback", settings_file=settings_path)

        connection = graph._connect_to_deadline()
        self.assertIsInstance(connection, deadline_command.DeadlineCommandConnection)
        self.assertEqual(connection.executable, self.fake_command)

    def test_execute_deadline_with_deadline_command(self):
        settings_path = self.write_settings(get_closed_port(), self.fake_command)
        graph = task_graph.TaskGraph("fallback", settings_file=settings_path)
        graph.add_task(TestTask_Successful(name="Task1", dependencies=[], replacements={}))
        graph.add_task(TestTask_Successful(name="Task2", dependencies=["Task1"], replacements={}))
        graph.add_task(TestTask_Successful(
            name="Task3", dependencies=["Task2"], replacements={}, external_dependencies="render1",
        ))

        jobs = graph.execute_deadline(batch_name="sh010 publish", temp_dir="./test_temp")

        self.assertEqual(graph.failed_deadline_jobs, {})
        self.assertEqual(sorted(job["_id"] for job in jobs.values()), ["job1", "job2", "job3"])

        submitted = {job_info["Name"]: job_info for job_info, plugin_info in self.get_submissions()}
        self.assertEqual(submitted["Task1"]["JobDependencies"], "")
        self.assertEqual(submitted["Task2"]["JobDependencies"], jobs["Task1"]["_id"])
        self.assertEqual(
            submitted["Task3"]["JobDependencies"], "{},render1".format(jobs["Task2"]["_id"])
        )
        for job_info in submitted.values():
            self.assertEqual(job_info["BatchName"], "sh010 publish")
            self.assertEqual(job_info["Plugin"], "WolfkrowTask")

        # The WolfkrowTask plugin reads every one of these keys, even when empty.
        plugin_keys = ["TaskName", "Executable", "ExecutableArgs", "JsonArgsFile",
                       "StartFrame", "EndFrame", "AdditionalArgs"]
        for job_info, plugin_info in self.get_submissions():
            for key in plugin_keys:
                self.assertIn(key, plugin_info, "{} is missing from {}".format(key, job_info["Name"]))


if __name__ == "__main__":
    unittest.main()
