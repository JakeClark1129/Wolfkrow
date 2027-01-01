""" Module implementing a group of tasks.
"""

import logging
import subprocess

from .task import Task, TaskAttribute


class TaskGroup(Task):
    """ A group of tasks. See wolfkrow/builder/groups.py for how groups are
    configured.

    A group only becomes a Task (And a job) when `single_job` is on. Its
    members are then exported as usual, and this task runs each member's
    exported command in turn, on one machine. It stops at the first member
    that fails.
    """

    # Groups are created in the Wolfkrow Editor by grouping nodes, not from the
    # list of task types.
    internal = True

    tasks = TaskAttribute(
        default_value=[],
        configurable=True,
        attribute_type=list,
        display_in_ui=False,
        serialize=False,
        description="Names of the tasks in this group."
    )

    single_job = TaskAttribute(
        default_value=False,
        configurable=True,
        attribute_type=bool,
        serialize=False,
        description="Run the tasks in this group one after another, as a single job named after the "
            "group. Sequence tasks (Ex: renders) then run their whole frame range on one machine, "
            "instead of being split into chunks across the farm."
    )

    inputs = TaskAttribute(
        default_value={},
        configurable=True,
        attribute_type=dict,
        display_in_ui=False,
        serialize=False,
        auto_resolve=False,
        description="The group's promoted inputs. name -> a connection (IO<task:attribute>) or a value. "
            "Tasks in the group read them with IO<group:name>."
    )

    outputs = TaskAttribute(
        default_value={},
        configurable=True,
        attribute_type=dict,
        display_in_ui=False,
        serialize=False,
        auto_resolve=False,
        description="The group's promoted outputs. name -> IO<task:attribute> of a task in the group. "
            "Tasks outside the group read them with IO<group:name>."
    )

    commands = TaskAttribute(
        default_value=[],
        configurable=False,
        attribute_type=list,
        display_in_ui=False,
        auto_resolve=False,
        description="The exported command of each task in the group, in the order they run. "
            "Set when the group is exported."
    )

    def setup(self):
        pass

    def run(self):
        """ Returns an exit code: 0 if every member succeeded, otherwise 1. """
        for command in self.commands:
            print("=" * 80)
            print("Running: {}".format(" ".join(command)))
            print("=" * 80)
            process = subprocess.Popen(command, shell=False)
            process.communicate()
            if process.returncode != 0:
                logging.error("Group '%s': command failed with exit code %s. Skipping the rest of the group.",
                    self.full_name, process.returncode)
                return 1
        return 0
