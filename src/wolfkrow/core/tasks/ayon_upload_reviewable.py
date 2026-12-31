""" Module implementing the AyonUploadReviewable task.
"""

import os

from wolfkrow.core.connections import IO, Types
from wolfkrow.core.tasks.task import TaskAttribute
from wolfkrow.core.tasks.ayon_task import AyonTask
from wolfkrow.core.tasks.task_exceptions import TaskException


class AyonUploadReviewable(AyonTask):
    """ Uploads a review movie to an AYON version, so it can be played in
    AYON's review. Replaces the ShotgunUploadMedia task.
    """

    version_id = TaskAttribute(
        io=IO.INPUT, types=Types.AYON_VERSION_ID,
        default_value=None,
        required=True,
        configurable=True,
        attribute_type=str,
        description="The id of the version to upload the movie to."
    )

    path = TaskAttribute(
        io=IO.INPUT, types=Types.FILE,
        default_value=None,
        required=True,
        configurable=True,
        attribute_type=str,
        description="The movie to upload, e.g. an h264 mov or mp4."
    )

    label = TaskAttribute(
        default_value=None,
        required=False,
        configurable=True,
        attribute_type=str,
        description="A label for the reviewable, shown in AYON. Optional."
    )

    def __init__(self, **kwargs):
        """ Initialize the AyonUploadReviewable Object.
        """
        super(AyonUploadReviewable, self).__init__(**kwargs)

    def run(self):
        """ Uploads the movie.

        Returns:
            int: 0 on success.

        Raises:
            TaskException: If the movie doesn't exist.
        """
        if not os.path.isfile(self.path):
            raise TaskException("File not found: {}".format(self.path))

        self.ayon.upload_reviewable(
            self.project_name,
            self.version_id,
            self.path,
            label=self.label,
        )
        print("Uploaded reviewable {} to version {}.".format(self.path, self.version_id))
        return 0
