""" Module implementing the AyonCreateVersion task.
"""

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
    AyonCreateRepresentation, know which version to add to. If a version with
    that id already exists (e.g. the task is re-run), nothing is changed.
    """

    version_number = TaskAttribute(
        default_value=None,
        required=True,
        configurable=True,
        attribute_type=int,
        description="The version number, e.g. 3."
    )

    version_id = TaskAttribute(
        default_value=None,
        required=False,
        configurable=True,
        attribute_type=str,
        description="The id to create the version with (32 hex characters). Recommended, so "
            "later tasks can find the version."
    )

    product_id = TaskAttribute(
        default_value=None,
        required=True,
        configurable=True,
        attribute_type=str,
        description="The id of the product to add the version to."
    )

    task_id = TaskAttribute(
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
            # The same version from an earlier run of this task is fine.
            if existing["productId"] == self.product_id and existing["version"] == self.version_number:
                print("Version {} already exists. Nothing to do.".format(self.version_id))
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
        print("Created version {} ({}).".format(self.version_number, version_id))
        return 0
