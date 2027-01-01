import logging
import traceback
import math
import os
import shutil
import stat

import unittest

logging.basicConfig(level=logging.DEBUG)

from wolfkrow.core.tasks import task, sequence_task, task_exceptions
from wolfkrow.core.engine import task_graph
from wolfkrow.core.tasks.test_tasks import *

from .wolfkrow_testcase import WolfkrowTestCase

class TestSequenceTask(WolfkrowTestCase):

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

    def test_taskSequenceExport_chunks(self):
        """ Without Deadline, a SequenceTask is exported as one task per chunk.
        """
        t1 = TestSequence(name="Task1", start_frame=10, end_frame=25, dependencies=[], replacements={},
            command_line_executable="test", temp_dir="./test_temp")

        exported = t1.export(export_type="Json", job_name="Test")

        expected_export_count = int(math.ceil(float(t1.end_frame - t1.start_frame + 1) / t1.chunk_size))
        self.assertEqual(len(exported), expected_export_count)
        self.assertEqual(exported[0].start_frame, 10)
        self.assertEqual(exported[-1].end_frame, 25)

    def test_taskSequenceExport_deadline(self):
        """ With Deadline, a SequenceTask is exported once. Deadline splits it
        into chunks.
        """
        t1 = TestSequence(name="Task1", start_frame=10, end_frame=25, dependencies=[], replacements={},
            command_line_executable="test", temp_dir="./test_temp")

        exported = t1.export(export_type="Json", job_name="Test", deadline=True)
        self.assertEqual(len(exported), 1)

if __name__ == "__main__":
    unittest.main()
