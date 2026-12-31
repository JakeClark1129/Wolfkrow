""" Module implementing the AyonCreateVersion task.
"""

from wolfkrow.core.connections import IO, Types
from wolfkrow.core.tasks.task import TaskAttribute
from wolfkrow.core.tasks.ayon_task import AyonTask
from wolfkrow.core.tasks.task_exceptions import TaskException


class AyonCreateVersion(AyonTask):
    """ Creates a version of an AYON product, e.g. v003 of "plateOriginal".

    The product is given by product_id. When an AyonCreateProduct task in the
    same job makes the product, pass it the same product_id. If the product
    already exists, pass its existing id to both tasks.

    Pass a version_id made before the job is built (e.g. with
    ayon_api.utils.create_entity_id()) so later tasks, such as
    AyonCreateRepresentation, know which version to add to. If the version
    already exists (e.g. the task is re-run), it is updated with this task's
    task_id, author, status, attributes and data instead, like
    AyonUpdateVersion.
    """

    version_number = TaskAttribute(
        default_value=None,
        required=True,
        configurable=True,
        attribute_type=int,
        description="The version number, e.g. 3."
    )

    version_id = TaskAttribute(
        io=IO.OUTPUT, types=Types.AYON_VERSION_ID,
        default_value=None,
        required=False,
        configurable=True,
        attribute_type=str,
        description="The id to create the version with (32 hex characters). Recommended, so "
            "later tasks can find the version."
    )

    product_id = TaskAttribute(
        io=IO.INPUT, types=Types.AYON_PRODUCT_ID,
        default_value=None,
        required=True,
        configurable=True,
        attribute_type=str,
        description="The id of the product to add the version to."
    )

    task_id = TaskAttribute(
        io=IO.INPUT, types=Types.AYON_TASK_ID,
        default_value=None,
        required=False,
        configurable=True,
        attribute_type=str,
        description="The id of the AYON task the version was made in. Optional."
    )

    author = TaskAttribute(
        default_value=None,
        required=False,
        configurable=True,
        attribute_type=str,
        description="The AYON user name of the version's author. Optional."
    )

    status = TaskAttribute(
        default_value=None,
        required=False,
        configurable=True,
        attribute_type=str,
        description="The version's status, e.g. 'In progress'. Must be one of the project's statuses."
    )

    attributes = TaskAttribute(
        default_value={},
        required=False,
        configurable=True,
        attribute_type=dict,
        description="Version attributes, e.g. frameStart, frameEnd, resolutionWidth."
    )

    data = TaskAttribute(
        default_value={},
        required=False,
        configurable=True,
        attribute_type=dict,
        description="Version data."
    )

    def __init__(self, **kwargs):
        """ Initialize the AyonCreateVersion Object.
        """
        super(AyonCreateVersion, self).__init__(**kwargs)

    def update_existing_version(self):
        """ Sets this task's values on the version, which already exists.

        Only values that are set are changed, so a re-run doesn't clear
        anything on the version.
        """
        kwargs = {
            "author": self.author,
            "status": self.status,
            "attrib": self.attributes or None,
            "data": self.data or None,
        }
        # ayon_api clears the task when task_id is None, so only pass it when set.
        if self.task_id:
            kwargs["task_id"] = self.task_id

        self.ayon.update_version(self.project_name, self.version_id, **kwargs)
        print("Version {} already exists. Updated it.".format(self.version_id))

    def run(self):
        """ Creates the version, unless it already exists.

        Returns:
            int: 0 on success.

        Raises:
            TaskException: If version_id is already used by a different version.
        """
        existing = None
        if self.version_id:
            existing = self.ayon.get_version_by_id(self.project_name, self.version_id)

        if existing:
            # The same version from an earlier run of this task: update it.
            if existing["productId"] == self.product_id and existing["version"] == self.version_number:
                self.update_existing_version()
                return 0

            # Otherwise the id belongs to a different version. That's either a
            # bug that re-used an id, or a (very unlikely) id collision.
            raise TaskException(
                "Can't create version {}: its id {} is already used by another "
                "version.".format(self.version_number, self.version_id)
            )

        version_id = self.ayon.create_version(
            self.project_name,
            self.version_number,
            self.product_id,
            task_id=self.task_id,
            author=self.author,
            attrib=self.attributes or None,
            data=self.data or None,
            status=self.status,
            version_id=self.version_id,
        )
        self.version_id = version_id
        print("Created version {} ({}).".format(self.version_number, version_id))
        return 0
