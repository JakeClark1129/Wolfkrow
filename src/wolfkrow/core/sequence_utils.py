""" Helpers for working with image sequence paths.

Sequences are written with a frame token in the file name, either "%04d" style
(printf) or "####" style (one # per digit), e.g. "/plates/sh010.%04d.exr".
"""

import re

from wolfkrow.core.tasks.task_exceptions import TaskException

# Matches "%d", "%4d" and "%04d" style frame tokens.
PRINTF_TOKEN_REGEX = r"%0?(\d*)d"

# Matches "####" style frame tokens.
HASH_TOKEN_REGEX = r"#+"


def find_frame_token(path):
    """ Finds the frame token in a path.

    Args:
        path (str): The path, e.g. "/plates/sh010.####.exr".

    Returns:
        tuple: (token, padding), e.g. ("####", 4), or (None, None) if the path
            has no frame token.
    """
    printf_match = re.search(PRINTF_TOKEN_REGEX, path)
    if printf_match:
        padding = int(printf_match.group(1) or 1)
        return printf_match.group(0), padding

    hash_match = re.search(HASH_TOKEN_REGEX, path)
    if hash_match:
        return hash_match.group(0), len(hash_match.group(0))

    return None, None


def is_sequence(path):
    """ Returns whether a path has a frame token.

    Args:
        path (str): The path.

    Returns:
        bool: True if the path is an image sequence.
    """
    token, _ = find_frame_token(path)
    return token is not None


def frame_path(path, frame):
    """ Returns the path of one frame of a sequence.

    Args:
        path (str): The sequence path, e.g. "/plates/sh010.%04d.exr".
        frame (int): The frame number.

    Returns:
        str: The frame's path, e.g. "/plates/sh010.0012.exr", or the path
            unchanged if it isn't a sequence.
    """
    token, padding = find_frame_token(path)
    if token is None:
        return path
    return path.replace(token, str(frame).zfill(padding), 1)


def expand_frames(path, start_frame=None, end_frame=None):
    """ Returns the file paths of a single file or an image sequence.

    Args:
        path (str): The path, e.g. "/plates/sh010.####.exr".
        start_frame (int): The first frame of a sequence.
        end_frame (int): The last frame of a sequence.

    Returns:
        list of str: One path per frame, or just the path if it isn't a sequence.

    Raises:
        TaskException: If the path is a sequence but the frame range is missing.
    """
    if not is_sequence(path):
        return [path]

    if start_frame is None or end_frame is None:
        raise TaskException(
            "'{}' is an image sequence, so start_frame and end_frame are needed.".format(path)
        )

    paths = []
    for frame in range(start_frame, end_frame + 1):
        paths.append(frame_path(path, frame))
    return paths
