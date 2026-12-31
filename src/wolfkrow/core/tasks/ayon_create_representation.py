""" Module implementing the AyonCreateRepresentation task.
"""

import os
import platform

from wolfkrow.core.sequence_utils import expand_frames, find_frame_token
from wolfkrow.core.connections import IO, Types
from wolfkrow.core.tasks.task import TaskAttribute
from wolfkrow.core.tasks.ayon_task import AyonTask, make_rootless
from wolfkrow.core.tasks.task_exceptions import TaskException


class AyonCreateRepresentation(AyonTask):
    """ Registers files on an AYON version as a representation, e.g. "exr",
    "h264_mov" or "proxy_exr".

    The files must already exist, so make this task depend on the task that
    writes them. Paths under one of the project's roots are stored rootless
    (e.g. "{root[work]}/show/..."), so they work on every platform.

    The representation also gets the "template" attribute and the "context"
    data that AYON's loaders use to find the files, the same as AYON's own
    publishing writes. The context is filled from the version's product,
    folder and task in AYON. Values in data["context"] are kept, and replace
    the filled ones.

    If the representation already exists (e.g. the task is re-run), its files,
    attributes and data are updated instead.
    """

    version_id = TaskAttribute(
        io=IO.INPUT, types=Types.AYON_VERSION_ID,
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
        io=IO.INPUT, types=Types.FILE,
        default_value=None,
        required=True,
        configurable=True,
        attribute_type=str,
        description="The file, or image sequence with a #### or %04d frame token."
    )

    start_frame = TaskAttribute(
        io=IO.INPUT, types=Types.START_FRAME,
        default_value=None,
        required=False,
        configurable=True,
        attribute_type=int,
        description="The first frame. Needed for image sequences."
    )

    end_frame = TaskAttribute(
        io=IO.INPUT, types=Types.END_FRAME,
        default_value=None,
        required=False,
        configurable=True,
        attribute_type=int,
        description="The last frame. Needed for image sequences."
    )

    representation_id = TaskAttribute(
        io=IO.OUTPUT, types=Types.AYON_REPRESENTATION_ID,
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

    def get_template(self, rootless_path):
        """ Returns the path template AYON's loaders fill to find the files.

        It's the rootless path, with the frame token of an image sequence
        swapped for "{frame}", e.g.
        "{root[work]}/show/sh010/plate.%04d.exr" -> "{root[work]}/show/sh010/plate.{frame}.exr".

        Args:
            rootless_path (str): The rootless path.

        Returns:
            str: The template.
        """
        token, _padding = find_frame_token(rootless_path)
        if token and self.start_frame is not None:
            return rootless_path.replace(token, "{frame}", 1)
        return rootless_path

    def get_context(self):
        """ Returns the representation's context: the template data AYON's
        loaders use, e.g. to fill the template and to name the loaded node.

        Fills the same keys AYON's own publishing stores, from the version's
        product, folder and task.

        Returns:
            dict: The context.
        """
        version = self.ayon.get_version_by_id(self.project_name, self.version_id)
        product = self.ayon.get_product_by_id(self.project_name, version["productId"])
        folder = self.ayon.get_folder_by_id(self.project_name, product["folderId"])
        project = self.ayon.get_project(self.project_name)

        # The folder's parents, e.g. "sequences/sq010" for "/sequences/sq010/sh010".
        hierarchy = "/".join(folder["path"].strip("/").split("/")[:-1])

        extension = os.path.splitext(self.path)[1].lstrip(".")

        context = {
            "project": {"name": project["name"], "code": project["code"]},
            "hierarchy": hierarchy,
            "folder": {"name": folder["name"], "type": folder["folderType"]},
            "product": {"name": product["name"], "type": product["productType"]},
            "version": version["version"],
            "representation": self.representation_name,
            "ext": extension,
        }

        if version.get("taskId"):
            task = self.ayon.get_task_by_id(self.project_name, version["taskId"])
            context["task"] = {"name": task["name"], "type": task["taskType"]}

        # The first frame, padded like the files, e.g. "1001".
        token, padding = find_frame_token(self.path)
        if token and self.start_frame is not None:
            context["frame"] = str(self.start_frame).zfill(padding)

        # Values passed in data["context"] replace the filled ones.
        context.update((self.data or {}).get("context", {}))
        return context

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

        rootless_path = make_rootless(self.path, roots)
        attributes = dict(self.attributes or {})
        attributes.setdefault("path", rootless_path)
        attributes.setdefault("template", self.get_template(rootless_path))

        data = dict(self.data or {})
        data["context"] = self.get_context()

        if existing:
            # The same representation from an earlier run of this task: update
            # it with the current files, attributes and data.
            self.ayon.update_representation(
                self.project_name,
                existing["id"],
                files=files,
                attrib=attributes,
                data=data,
            )
            self.representation_id = existing["id"]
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
            data=data,
            representation_id=self.representation_id,
        )
        self.representation_id = representation_id
        print("Created representation '{}' with {} file(s) ({}).".format(
            self.representation_name, len(files), representation_id
        ))
        return 0
