""" Module implementing the AyonCreateRepresentation task.
"""

import os
import platform

from wolfkrow.core.sequence_utils import expand_frames
from wolfkrow.core.tasks.task import TaskAttribute
from wolfkrow.core.tasks.ayon_task import AyonTask, make_rootless
from wolfkrow.core.tasks.task_exceptions import TaskException


class AyonCreateRepresentation(AyonTask):
    """ Registers files on an AYON version as a representation, e.g. "exr",
    "h264_mov" or "proxy_exr".

    The files must already exist, so make this task depend on the task that
    writes them. Paths under one of the project's roots are stored rootless
    (e.g. "{root[work]}/show/..."), so they work on every platform.

    If the representation already exists (e.g. the task is re-run), its files,
    attributes and data are updated instead.
    """

    version_id = TaskAttribute(
        default_value=None,
        required=True,
        configurable=True,
        attribute_type=str,
        description="The id of the version to add the representation to."
    )

    representation_name = TaskAttribute(
        default_value=None,
        required=True,
        configurable=True,
        attribute_type=str,
        description="The representation name, e.g. 'exr' or 'h264_mov'."
    )

    path = TaskAttribute(
        default_value=None,
        required=True,
        configurable=True,
        attribute_type=str,
        description="The file, or image sequence with a #### or %04d frame token."
    )

    start_frame = TaskAttribute(
        default_value=None,
        required=False,
        configurable=True,
        attribute_type=int,
        description="The first frame. Needed for image sequences."
    )

    end_frame = TaskAttribute(
        default_value=None,
        required=False,
        configurable=True,
        attribute_type=int,
        description="The last frame. Needed for image sequences."
    )

    representation_id = TaskAttribute(
        default_value=None,
        required=False,
        configurable=True,
        attribute_type=str,
        description="The id to create the representation with (32 hex characters). Optional."
    )

    roots = TaskAttribute(
        default_value={},
        required=False,
        configurable=True,
        attribute_type=dict,
        description="Root paths by root name, e.g. {'work': 'X:/'}, used to make the paths "
            "rootless. Defaults to the project's roots for this platform."
    )

    attributes = TaskAttribute(
        default_value={},
        required=False,
        configurable=True,
        attribute_type=dict,
        description="Representation attributes."
    )

    data = TaskAttribute(
        default_value={},
        required=False,
        configurable=True,
        attribute_type=dict,
        description="Representation data, e.g. {'context': {...}} for AYON's template data."
    )

    def __init__(self, **kwargs):
        """ Initialize the AyonCreateRepresentation Object.
        """
        super(AyonCreateRepresentation, self).__init__(**kwargs)

    def get_roots(self):
        """ Returns the root paths used to make the paths rootless.

        Returns:
            dict: Root paths by root name.
        """
        if self.roots:
            return self.roots
        # AYON names platforms "windows", "linux" and "darwin", the same as
        # platform.system().lower().
        return self.ayon.get_project_roots_by_platform(
            self.project_name, platform.system().lower()
        )

    def get_files(self, roots):
        """ Returns AYON's file entries for the representation's files.

        Args:
            roots (dict): Root paths by root name.

        Returns:
            list of dict: One entry per file.

        Raises:
            TaskException: If a file doesn't exist.
        """
        from ayon_api.utils import create_entity_id

        files = []
        for file_path in expand_frames(self.path, self.start_frame, self.end_frame):
            if not os.path.isfile(file_path):
                raise TaskException("File not found: {}".format(file_path))

            size = os.path.getsize(file_path)
            name = os.path.basename(file_path)
            files.append({
                "id": create_entity_id(),
                "name": name,
                "path": make_rootless(file_path, roots),
                "size": size,
                # The same quick hash AYON's own publishing uses: name, modified
                # time and size.
                "hash": "{}|{}|{}".format(name, int(os.path.getmtime(file_path)), size),
                "hash_type": "op3",
            })
        return files

    def run(self):
        """ Creates the representation, or updates it if it already exists.

        Returns:
            int: 0 on success.

        Raises:
            TaskException: If representation_id is already used by a different
                representation.
        """
        if self.representation_id:
            existing = self.ayon.get_representation_by_id(
                self.project_name, self.representation_id
            )
        else:
            # Without an id, look for a representation with this name on the
            # version, e.g. from an earlier run of this task. AYON only allows
            # one representation per name on a version.
            existing = self.ayon.get_representation_by_name(
                self.project_name, self.representation_name, self.version_id
            )

        if existing:
            same_representation = (
                existing["versionId"] == self.version_id
                and existing["name"].lower() == self.representation_name.lower()
            )
            # The id belongs to a different representation. That's either a
            # bug that re-used an id, or a (very unlikely) id collision.
            if not same_representation:
                raise TaskException(
                    "Can't create representation '{}': its id {} is already used by "
                    "another representation.".format(
                        self.representation_name, self.representation_id
                    )
                )

        roots = self.get_roots()
        files = self.get_files(roots)

        attributes = dict(self.attributes or {})
        attributes.setdefault("path", make_rootless(self.path, roots))

        if existing:
            # The same representation from an earlier run of this task: update
            # it with the current files, attributes and data.
            self.ayon.update_representation(
                self.project_name,
                existing["id"],
                files=files,
                attrib=attributes,
                data=self.data or None,
            )
            print("Updated representation '{}' with {} file(s) ({}).".format(
                self.representation_name, len(files), existing["id"]
            ))
            return 0

        representation_id = self.ayon.create_representation(
            self.project_name,
            self.representation_name,
            self.version_id,
            files=files,
            attrib=attributes,
            data=self.data or None,
            representation_id=self.representation_id,
        )
        print("Created representation '{}' with {} file(s) ({}).".format(
            self.representation_name, len(files), representation_id
        ))
        return 0
