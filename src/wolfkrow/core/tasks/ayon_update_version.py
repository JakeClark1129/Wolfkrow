""" Module implementing the AyonUpdateVersion task.
"""

from wolfkrow.core.connections import IO, Types
from wolfkrow.core.tasks.task import TaskAttribute
from wolfkrow.core.tasks.ayon_task import AyonTask
from wolfkrow.core.tasks.task_exceptions import TaskValidationException


class AyonUpdateVersion(AyonTask):
    """ Updates an AYON version, e.g. sets its status to "Pending review" when
    the publish's farm jobs are done.
    """

    version_id = TaskAttribute(
        io=IO.INPUT, types=Types.AYON_VERSION_ID,
        default_value=None,
        required=True,
        configurable=True,
        attribute_type=str,
        description="The id of the version to update."
    )

    status = TaskAttribute(
        default_value=None,
        required=False,
        configurable=True,
        attribute_type=str,
        description="The new status. Must be one of the project's statuses."
    )

    attributes = TaskAttribute(
        default_value={},
        required=False,
        configurable=True,
        attribute_type=dict,
        description="Version attributes to change. Attributes not listed are left as they are."
    )

    data = TaskAttribute(
        default_value={},
        required=False,
        configurable=True,
        attribute_type=dict,
        description="Version data to set."
    )

    def __init__(self, **kwargs):
        """ Initialize the AyonUpdateVersion Object.
        """
        super(AyonUpdateVersion, self).__init__(**kwargs)

    def validate(self):
        """ Checks the required TaskAttributes, and that there is something to change.

        Raises:
            TaskValidationException: If something needed is missing.
        """
        super(AyonUpdateVersion, self).validate()
        if not self.status and not self.attributes and not self.data:
            raise TaskValidationException("Nothing to update: set status, attributes or data.")

    def run(self):
        """ Updates the version.

        Returns:
            int: 0 on success.
        """
        self.ayon.update_version(
            self.project_name,
            self.version_id,
            status=self.status,
            attrib=self.attributes or None,
            data=self.data or None,
        )
        print("Updated version {}.".format(self.version_id))
        return 0
