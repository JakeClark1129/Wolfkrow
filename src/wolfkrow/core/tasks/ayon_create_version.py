""" Module implementing the AyonCreateVersion task.
"""

from wolfkrow.core.tasks.task import TaskAttribute
from wolfkrow.core.tasks.ayon_task import AyonTask
from wolfkrow.core.tasks.task_exceptions import TaskException, TaskValidationException


class AyonCreateVersion(AyonTask):
    """ Creates a version of an AYON product, e.g. v003 of "plateOriginal".

    The product is found by product_id, or by folder_id and product_name.
    Use folder_id and product_name when an AyonCreateProduct task in the same
    job makes the product, because the product may already exist with another
    id.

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
        required=False,
        configurable=True,
        attribute_type=str,
        description="The id of the product. Or use folder_id and product_name."
    )

    folder_id = TaskAttribute(
        default_value=None,
        required=False,
        configurable=True,
        attribute_type=str,
        description="The id of the product's folder. Used with product_name to find the product."
    )

    product_name = TaskAttribute(
        default_value=None,
        required=False,
        configurable=True,
        attribute_type=str,
        description="The product name. Used with folder_id to find the product."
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

    def validate(self):
        """ Checks the required TaskAttributes, and that the product can be found.

        Raises:
            TaskValidationException: If something needed is missing.
        """
        super(AyonCreateVersion, self).validate()
        if not self.product_id and not (self.folder_id and self.product_name):
            raise TaskValidationException(
                "Either product_id, or folder_id and product_name, must be supplied."
            )

    def get_product_id(self):
        """ Returns the id of the product to add the version to.

        Returns:
            str: The product id.

        Raises:
            TaskException: If the product can't be found by name.
        """
        if self.product_id:
            return self.product_id

        product = self.ayon.get_product_by_name(
            self.project_name, self.product_name, self.folder_id
        )
        if not product:
            raise TaskException("Product '{}' not found on folder {}.".format(
                self.product_name, self.folder_id
            ))
        return product["id"]

    def run(self):
        """ Creates the version, unless it already exists.

        Returns:
            int: 0 on success.

        Raises:
            TaskException: If version_id is already used by a different version.
        """
        product_id = self.get_product_id()

        existing = None
        if self.version_id:
            existing = self.ayon.get_version_by_id(self.project_name, self.version_id)

        if existing:
            # The same version from an earlier run of this task is fine.
            if existing["productId"] == product_id and existing["version"] == self.version_number:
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
            product_id,
            task_id=self.task_id,
            author=self.author,
            attrib=self.attributes or None,
            data=self.data or None,
            status=self.status,
            version_id=self.version_id,
        )
        print("Created version {} ({}).".format(self.version_number, version_id))
        return 0
