""" Module implementing a group of tasks.
"""

from .task import Task, TaskAttribute
from .task_exceptions import TaskException


class TaskGroup(Task):
    """ A group of tasks which run together, as one job.

    NOTE: Not usable at the moment. Groups only worked with the BashScript and
        PythonScript export types, which were removed. They are being redesigned
        to work with the Json export, and with the Wolfkrow Editor.
    """

    # Hidden from the Wolfkrow Editor until groups work again.
    internal = True

    task_names = TaskAttribute(
        default_value=[],
        configurable=True,
        attribute_type=list,
        description="list of Task names from the wolfkrow.yaml files to run "
            "together, in the order that they are specified here."
    )

    def export(self, export_type="Json", temp_dir=None, job_name=None, deadline=False):
        raise TaskException(
            "Task '{}': TaskGroup can't be exported at the moment. Groups are being "
            "redesigned. List the tasks in the workflow directly instead.".format(self.name))
