""" Module implementing the AyonCreateProduct task.
"""

from wolfkrow.core.tasks.task import TaskAttribute
from wolfkrow.core.tasks.ayon_task import AyonTask


class AyonCreateProduct(AyonTask):
    """ Makes sure an AYON product exists, creating it if needed.

    A product is the named stream of publishes, e.g. "plateOriginal". If a
    product with this name already exists on the folder (e.g. from an earlier
    publish), nothing is changed. So later tasks should find the product by
    folder and product name, unless the product_id is known to be new.
    """

    folder_id = TaskAttribute(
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
        default_value=None,
        required=False,
        configurable=True,
        attribute_type=str,
        description="The id to create the product with (32 hex characters). Optional."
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
        """
        existing = self.ayon.get_product_by_name(
            self.project_name, self.product_name, self.folder_id
        )
        if existing:
            print("Product '{}' already exists ({}). Nothing to do.".format(
                self.product_name, existing["id"]
            ))
            return 0

        if self.product_id and self.ayon.get_product_by_id(self.project_name, self.product_id):
            print("Product {} already exists. Nothing to do.".format(self.product_id))
            return 0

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
        print("Created product '{}' ({}).".format(self.product_name, product_id))
        return 0
