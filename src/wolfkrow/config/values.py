""" Value sources for context layers.

Each layer of a schema can say where its valid values come from, so that tools
such as the Wolfkrow Editor can offer them in a drop-down:

    groups:
      - name: Show
        layers:
          - key: SHOW
            values:
              path: "$PROJECTS_ROOT/*"
              exclude: ["_*", ".*"]
          - key: SEQUENCE
            values:
              path: "$PROJECTS_ROOT/{SHOW}/sequences/*"
          - key: SHOT
            values:
              path: "$PROJECTS_ROOT/{SHOW}/sequences/{SEQUENCE}/*"
              match: "^[A-Z0-9]+_[0-9]+$"
            strict: true
      - name: App
        layers:
          - key: APP
            values: [Nuke, Maya, Houdini]
      - name: User
        layers:
          - key: USER
            values:
              python: "my_studio.wolfkrow_values:list_users"

Supported sources:

* A list: fixed values.
* path: A glob. The name of every matching directory is a value. `{KEY}` is
  replaced by the context's value for that layer key (From any group), and
  environment variables are expanded. If a `{KEY}` it needs is not selected,
  there are no values. Can also be a list of globs, to combine the folders from
  several places. (Ex: Both sequences and assets)
    * files: true      Include files as well as directories.
    * match: regex     Only values matching the regex.
    * exclude: [glob]  Skip names matching any of these patterns.
* python: "module:function". Called as function(layer_key, context_values) and
  must return a list of strings. This is the escape hatch for anything else,
  such as a production tracking database (ShotGrid, ftrack, ...).

Sources never raise. Anything that fails (A missing directory, a broken import)
logs a warning and produces no values, so a bad source never breaks a tool.

Layers with `strict: true` only accept values from their source (When it
produced any). Values which aren't valid context values (Ex: they contain a
reserved character) are skipped.
"""

import fnmatch
import glob
import importlib
import logging
import os
import re
import string


class _Template(string.Formatter):
    """ Formats {KEY} placeholders, tracking any that are missing. """

    def __init__(self):
        self.missing = []

    def get_value(self, key, args, kwargs):
        if key not in kwargs:
            self.missing.append(key)
            return "{" + str(key) + "}"
        return kwargs[key]


def _from_path(spec, context_values):
    paths = spec["path"]
    if isinstance(paths, str):
        paths = [paths]

    values = []
    for path in paths:
        values.extend(_from_glob(path, spec, context_values))
    return values


def _from_glob(path, spec, context_values):
    """ Returns the names matching a single glob of a path source. """
    template = _Template()
    pattern = template.format(path, **context_values)
    if template.missing:
        return []
    pattern = os.path.expanduser(os.path.expandvars(pattern))

    include_files = spec.get("files", False)
    match = re.compile(spec["match"]) if spec.get("match") else None
    exclude = spec.get("exclude") or []

    values = []
    for path in glob.glob(pattern):
        if not include_files and not os.path.isdir(path):
            continue
        name = os.path.basename(os.path.normpath(path))
        if match is not None and not match.search(name):
            continue
        if any(fnmatch.fnmatch(name, pattern) for pattern in exclude):
            continue
        values.append(name)
    return values


def _from_python(spec, layer_key, context_values):
    module_name, _, function_name = spec["python"].partition(":")
    if not function_name:
        raise ValueError("Expected 'module:function', received {!r}".format(spec["python"]))
    function = getattr(importlib.import_module(module_name), function_name)
    return list(function(layer_key, dict(context_values)) or [])


def source_values(spec, layer_key, context_values):
    """ Returns the values produced by a layer's value source.

    Args:
        spec (list | dict | None): The layer's `values` setting.
        layer_key (str): The key of the layer the values are for.
        context_values (dict): Layer key -> value of the context selected so
            far. (Ex: {"SHOW": "AVG", "APP": "Nuke"})

    Returns:
        list[str]: Valid context values, without duplicates, in source order.
    """
    from .schema import SchemaException, validate_value

    if not spec:
        return []

    try:
        if isinstance(spec, (list, tuple)):
            raw = list(spec)
        elif "path" in spec:
            raw = _from_path(spec, context_values)
        elif "python" in spec:
            raw = _from_python(spec, layer_key, context_values)
        else:
            logging.warning("Unknown value source for layer '%s': %r", layer_key, spec)
            return []
    except Exception as error:
        logging.warning("Value source for layer '%s' failed: %s", layer_key, error)
        return []

    values = []
    seen = set()
    for value in raw:
        value = "{}".format(value)
        if value in seen:
            continue
        try:
            validate_value(value)
        except SchemaException:
            logging.debug("Skipping invalid value %r for layer '%s'", value, layer_key)
            continue
        seen.add(value)
        values.append(value)
    return values
