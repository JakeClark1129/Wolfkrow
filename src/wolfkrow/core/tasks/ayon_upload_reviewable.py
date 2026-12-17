""" Module implementing the AyonUploadReviewable task.
"""

import os

from wolfkrow.core.tasks.task import TaskAttribute
from wolfkrow.core.tasks.ayon_task import AyonTask
from wolfkrow.core.tasks.task_exceptions import TaskException


class AyonUploadReviewable(AyonTask):
    """ Uploads a review movie to an AYON version, so it can be played in
    AYON's review. Replaces the ShotgunUploadMedia task.

    A reviewable already on the version with the same file name (e.g. from an
    earlier run of the same publish) is replaced: it is deleted before the new
    one is uploaded. Reviewables with other names are kept.
    """

    version_id = TaskAttribute(
        default_value=None,
        required=True,
        configurable=True,
        attribute_type=str,
        description="The id of the version to upload the movie to."
    )

    path = TaskAttribute(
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

        # Delete the old reviewable before uploading, rather than after. The
        # ShotGrid sync sends a version's first reviewable when one is
        # uploaded, and it could otherwise still find the old one first.
        file_name = os.path.basename(self.path)
        for reviewable in self.get_reviewables_named(file_name):
            self.ayon.delete_activity(self.project_name, reviewable["activityId"])
            print("Deleted the old reviewable {} from version {}.".format(file_name, self.version_id))

        self.ayon.upload_reviewable(
            self.project_name,
            self.version_id,
            self.path,
            label=self.label,
        )
        print("Uploaded reviewable {} to version {}.".format(self.path, self.version_id))
        return 0

    def get_reviewables_named(self, file_name):
        """ Returns the version's reviewables with a file name.

        Args:
            file_name (str): The file name, e.g. "sh010_comp_v003.mov".

        Returns:
            list of dict: The reviewables, as AYON returns them.
        """
        version = self.ayon.get_version_reviewables(self.project_name, self.version_id)
        return [
            reviewable for reviewable in version.get("reviewables") or []
            if reviewable.get("filename") == file_name
        ]
