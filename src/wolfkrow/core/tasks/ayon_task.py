""" Module implementing the AyonTask base Task.

All the AYON tasks inherit from AyonTask, which handles the connection to the
AYON server.
"""

import os
import platform
import re

from wolfkrow.core.tasks.task import Task, TaskAttribute
from wolfkrow.core.tasks.task_exceptions import TaskException, TaskValidationException


class AyonTask(Task):
    """ Base Task for all tasks that talk to AYON.

    Connecting:
        By default the standard AYON environment variables are used:
        AYON_SERVER_URL and AYON_API_KEY. ayon_api reads these itself when it
        creates its connection, so nothing needs configuring when they are set
        (e.g. on the render workers).

        The ayon_server_url and ayon_api_key TaskAttributes can be set instead,
        e.g. from replacements. When set, they are used in place of the
        environment variables.

        NOTE: TaskAttributes are written into the exported task, so an API key
            set here ends up in the job's files. Prefer the environment
            variables on the workers where you can.
    """

    ayon_server_url = TaskAttribute(
        default_value=None,
        required=False,
        configurable=False,
        attribute_type=str,
        description="The AYON server URL. Defaults to the AYON_SERVER_URL environment variable."
    )

    ayon_api_key = TaskAttribute(
        default_value=None,
        required=False,
        configurable=False,
        attribute_type=str,
        description="The AYON API key to log in with. Defaults to the AYON_API_KEY environment "
            "variable. (Written into the exported task, so prefer the environment variable.)"
    )

    project_name = TaskAttribute(
        default_value=None,
        required=True,
        configurable=True,
        attribute_type=str,
        description="The name of the AYON project."
    )

    def __init__(self, **kwargs):
        """ Initialize the AyonTask Object.
        """
        super(AyonTask, self).__init__(**kwargs)
        self._ayon = None

    def validate(self):
        """ Checks that every required TaskAttribute has a value.

        Raises:
            TaskValidationException: A required TaskAttribute is missing.
        """
        for attr_name, attr in list(self.task_attributes.items()):
            if attr.required is True and getattr(self, attr_name) is None:
                raise TaskValidationException("Required argument {arg} not supplied.".format(
                    arg=attr_name
                ))

    def setup(self):
        pass

    @property
    def ayon(self):
        """ The connection to the AYON server, created the first time it's used.

        Returns:
            ayon_api.ServerAPI: The connection.

        Raises:
            TaskException: If there is no server URL or API key to connect with.
        """
        if self._ayon is not None:
            return self._ayon

        # Imported here, so Wolfkrow still loads on machines without ayon_api.
        import ayon_api

        if self.ayon_server_url or self.ayon_api_key:
            # Use the TaskAttributes, falling back to the environment variables
            # for whichever one isn't set.
            server_url = self.ayon_server_url or os.environ.get("AYON_SERVER_URL")
            api_key = self.ayon_api_key or os.environ.get("AYON_API_KEY")
            if not server_url or not api_key:
                raise TaskException(
                    "Can't connect to AYON: both a server URL and an API key are needed."
                )
            self._ayon = ayon_api.ServerAPI(server_url, token=api_key)
        else:
            # ayon_api connects with the AYON_SERVER_URL and AYON_API_KEY
            # environment variables automatically.
            if not os.environ.get("AYON_SERVER_URL"):
                raise TaskException(
                    "Can't connect to AYON: set AYON_SERVER_URL and AYON_API_KEY, or the "
                    "ayon_server_url and ayon_api_key TaskAttributes."
                )
            self._ayon = ayon_api.get_server_api_connection()

        return self._ayon


def expand_frames(path, start_frame=None, end_frame=None):
    """ Returns the file paths of a single file or an image sequence.

    Sequences are written with "####" or "%04d" style frame tokens.

    Args:
        path (str): The path, e.g. "/plates/sh010.####.exr".
        start_frame (int): The first frame of a sequence.
        end_frame (int): The last frame of a sequence.

    Returns:
        list of str: One path per frame, or just the path if it isn't a sequence.

    Raises:
        TaskException: If the path is a sequence but the frame range is missing.
    """
    printf_match = re.search(r"%0?(\d*)d", path)
    hash_match = re.search(r"#+", path)
    if not printf_match and not hash_match:
        return [path]

    if start_frame is None or end_frame is None:
        raise TaskException(
            "'{}' is an image sequence, so start_frame and end_frame are needed.".format(path)
        )

    if printf_match:
        padding = int(printf_match.group(1) or 1)
        token = printf_match.group(0)
    else:
        padding = len(hash_match.group(0))
        token = hash_match.group(0)

    paths = []
    for frame in range(start_frame, end_frame + 1):
        paths.append(path.replace(token, str(frame).zfill(padding), 1))
    return paths


def make_rootless(path, roots):
    """ Swaps the start of a path for its AYON root, e.g. "X:/show/a.exr" ->
    "{root[work]}/show/a.exr".

    AYON stores paths this way so they work on every platform.

    Args:
        path (str): The path.
        roots (dict): Root paths by root name, e.g. {"work": "X:/"}.

    Returns:
        str: The rootless path, or the path unchanged if it isn't under a root.
    """
    path = path.replace("\\", "/")
    for root_name, root_path in roots.items():
        root_path = root_path.replace("\\", "/").rstrip("/")
        if root_path and path.lower().startswith(root_path.lower() + "/"):
            return "{root[" + root_name + "]}" + path[len(root_path):]
    return path


def current_platform_name():
    """ Returns this computer's platform, named the way AYON names them.

    Returns:
        str: "windows", "linux" or "darwin".
    """
    return platform.system().lower()
