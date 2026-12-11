import os
import shutil
import tempfile
import unittest

from wolfkrow.core.engine import task_graph


class TestRemoveDeadlineApiFromPath(unittest.TestCase):
    """Tests for task_graph.remove_deadline_api_from_path."""

    def setUp(self):
        """Makes one folder holding a fake Deadline web-service API and one without."""
        self.temp_dir = tempfile.mkdtemp()

        self.api_folder = os.path.join(self.temp_dir, "deadline_api", "python")
        os.makedirs(os.path.join(self.api_folder, "Deadline"))
        with open(os.path.join(self.api_folder, "Deadline", "DeadlineConnect.py"), "w") as handle:
            handle.write("")

        self.other_folder = os.path.join(self.temp_dir, "other", "python")
        os.makedirs(self.other_folder)

        task_graph._cleaned_python_paths.clear()

    def tearDown(self):
        """Deletes the temporary folders."""
        shutil.rmtree(self.temp_dir)

    def test_removes_api_folder(self):
        """The API folder is removed and the other folders keep their order."""
        missing_folder = os.path.join(self.temp_dir, "does_not_exist")
        path_value = os.pathsep.join([self.other_folder, self.api_folder, missing_folder])

        cleaned = task_graph.remove_deadline_api_from_path(path_value)

        self.assertEqual(cleaned, os.pathsep.join([self.other_folder, missing_folder]))

    def test_path_without_api_is_unchanged(self):
        """A path without the API comes back exactly the same."""
        path_value = os.pathsep.join([self.other_folder, "", self.other_folder])

        self.assertEqual(task_graph.remove_deadline_api_from_path(path_value), path_value)


if __name__ == "__main__":
    unittest.main()
