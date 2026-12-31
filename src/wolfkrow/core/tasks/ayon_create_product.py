""" Module implementing the AyonCreateProduct task.
"""

from wolfkrow.core.connections import IO, Types
from wolfkrow.core.tasks.task import TaskAttribute
from wolfkrow.core.tasks.ayon_task import AyonTask
from wolfkrow.core.tasks.task_exceptions import TaskException


class AyonCreateProduct(AyonTask):
    """ Makes sure an AYON product exists, creating it if needed.

    A product is the named stream of publishes, e.g. "plateOriginal". If a
    product with this name already exists on the folder (e.g. from an earlier
    publish), nothing is changed. In that case pass the existing product's id
    as product_id, here and to the AyonCreateVersion task.
    """

    folder_id = TaskAttribute(
        io=IO.INPUT, types=Types.AYON_FOLDER_ID,
        default_value=None,
        required=True,
        configurable=True,
        attribute_type=str,
        description="The id of the AYON folder (e.g. the shot) the product is on."
    )

    product_name = TaskAttribute(
        default_value=None,
        required=True,
        configurable=True,
        attribute_type=str,
        description="The product name, e.g. 'plateOriginal'."
    )

    product_type = TaskAttribute(
        default_value=None,
        required=True,
        configurable=True,
        attribute_type=str,
        description="The product type, e.g. 'plate'."
    )

    product_base_type = TaskAttribute(
        default_value=None,
        required=False,
        configurable=True,
        attribute_type=str,
        description="The product base type, e.g. 'render'. Needs an AYON server that supports it."
    )

    product_id = TaskAttribute(
        io=IO.OUTPUT, types=Types.AYON_PRODUCT_ID,
        default_value=None,
        required=False,
        configurable=True,
        attribute_type=str,
        description="The id to create the product with (32 hex characters). Optional. "
            "After running, this is the id of the product that was created or found."
    )

    attributes = TaskAttribute(
        default_value={},
        required=False,
        configurable=True,
        attribute_type=dict,
        description="Product attributes to set when it's created."
    )

    data = TaskAttribute(
        default_value={},
        required=False,
        configurable=True,
        attribute_type=dict,
        description="Product data to set when it's created."
    )

    def __init__(self, **kwargs):
        """ Initialize the AyonCreateProduct Object.
        """
        super(AyonCreateProduct, self).__init__(**kwargs)

    def run(self):
        """ Creates the product, unless it already exists.

        Returns:
            int: 0 on success.

        Raises:
            TaskException: If product_id is already used by a different product.
        """
        existing = self.ayon.get_product_by_name(
            self.project_name, self.product_name, self.folder_id
        )
        if existing:
            print("Product '{}' already exists ({}). Nothing to do.".format(
                self.product_name, existing["id"]
            ))
            if self.product_id and self.product_id != existing["id"]:
                # Later tasks given product_id won't find this product.
                print("Warning: product_id {} doesn't match the existing product's "
                      "id {}.".format(self.product_id, existing["id"]))
            # Tasks connected to the product_id output receive the actual id.
            self.product_id = existing["id"]
            return 0

        # No product has this name on the folder, so if the id is already
        # taken it belongs to a different product. That's either a bug that
        # re-used an id, or a (very unlikely) id collision.
        if self.product_id and self.ayon.get_product_by_id(self.project_name, self.product_id):
            raise TaskException(
                "Can't create product '{}': its id {} is already used by another "
                "product.".format(self.product_name, self.product_id)
            )

        kwargs = {
            "attrib": self.attributes or None,
            "data": self.data or None,
            "product_id": self.product_id,
        }
        if self.product_base_type:
            kwargs["product_base_type"] = self.product_base_type

        product_id = self.ayon.create_product(
            self.project_name,
            self.product_name,
            self.product_type,
            self.folder_id,
            **kwargs
        )
        self.product_id = product_id
        print("Created product '{}' ({}).".format(self.product_name, product_id))
        return 0
