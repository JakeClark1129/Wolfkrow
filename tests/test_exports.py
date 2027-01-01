import logging
import traceback
import os
import shutil
import stat

logging.basicConfig(level=logging.DEBUG)

from wolfkrow.core.tasks import task, sequence_task, task_exceptions
from wolfkrow.core.engine import task_graph
from wolfkrow.core.tasks.test_tasks import *
from wolfkrow.core.tasks.nuke_render import NukeRender


import unittest

from .wolfkrow_testcase import WolfkrowTestCase

class TestTaskExport(WolfkrowTestCase):

    def setUp(self):
        if not os.path.exists("./test_temp"):
            os.makedirs("./test_temp")

    def tearDown(self):
        def on_rm_error( func, path, exc_info):
            # path contains the path of the file that couldn't be removed
            # let's just assume that it's read-only and unlink it.
            # NOTE: This code is only needed on Windows. Does this cause issues on Linux?
            os.chmod( path, stat.S_IWRITE )
            os.unlink( path )

        # Clean up the temp dir if it exists.
        if os.path.exists("./test_temp"):
            shutil.rmtree("./test_temp", onerror=on_rm_error)

    def test_Json_export_subtasks(self):
        """ Tests the export method for a Task which contains subtasks.
        """
        t1 = NukeRender(name="Task1", start_frame=10, end_frame=25, dependencies=[], replacements={}, command_line_executable="test", temp_dir="./test_temp")

        exported = t1.export(export_type="Json")
        self.assertGreater(len(exported), 1)
        for exported_task in exported:
            self.assertTrue(os.path.isfile(exported_task.json_args_file))

    def test_removed_export_types(self):
        """ The BashScript and PythonScript export types were removed. """
        t1 = TestTask_Successful(name="Task1", command_line_executable="test", temp_dir="./test_temp")
        for export_type in ("BashScript", "PythonScript"):
            with self.assertRaises(task_exceptions.TaskException):
                t1.export(export_type=export_type)

if __name__ == "__main__":
    unittest.main()
