from builtins import str
import logging
import os
import unittest

logging.basicConfig(level=logging.DEBUG)

from wolfkrow.core.tasks.test_tasks import *
from wolfkrow import Loader
from wolfkrow.core.tasks.task_exceptions import TaskException

from .wolfkrow_testcase import WolfkrowTestCase

class TestGroupTask(WolfkrowTestCase):

    def test_GroupTask_export_fails_clearly(self):
        """ TaskGroup is being redesigned. Until then, exporting one must fail
        with a clear message.
        """
        config_path = self.get_test_config_file("test_group_task.wolfkrow.yaml")
        loader = Loader(
            config_file_paths=[config_path]
        )
        task_graph = loader.parse_workflow("Group_Test")

        with self.assertRaises(TaskException) as context:
            task_graph.export_tasks("Json")
        self.assertIn("redesigned", str(context.exception))

if __name__ == "__main__":
    unittest.main()
