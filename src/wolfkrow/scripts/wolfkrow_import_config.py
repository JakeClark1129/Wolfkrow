#!/usr/bin/env python
"""
Creates a layered (context based) config from existing wolfkrow.yml files.

    wolfkrow_import_config /pipeline/wolfkrow_config \\
        --base /pipeline/studio/wolfkrow.yml \\
        --override SHOW=AVG /shows/AVG/wolfkrow.yml \\
        --override SHOW=AVG,SEQUENCE=RND /shows/AVG/RND/wolfkrow.yml

The existing files are only read. Overrides must be given in the order they
used to be loaded in. Each one is stored as only what it changes.

Afterwards, every imported context is resolved and compared to what the
original files resolve to, and the import fails if there is any difference.
"""
import argparse
import copy
import os
import shutil
import sys

import yaml

DEFAULT_SCHEMA = {
    "groups": [
        {"name": "Show", "layers": ["SHOW", "SEQUENCE", "SHOT"]},
        {"name": "App", "layers": ["APP", "STEP"]},
        {"name": "Override", "layers": ["OVERRIDE"]},
        {"name": "User", "layers": ["USER"]},
    ]
}


class ImportConfigException(Exception):
    pass


def _read(path):
    if not os.path.isfile(path):
        raise ImportConfigException("Config file not found: {}".format(path))
    with open(path, "r") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        raise ImportConfigException("Not a wolfkrow config: {}".format(path))
    return data


def _merge(config, path):
    """ Merges a file into the config exactly like a list of search paths does. """
    from wolfkrow.builder.workflow_builder import Loader
    config = copy.deepcopy(config)
    Loader._update_config(None, config, _read(path))
    return config


def import_config(root, base_files, overrides=(), schema_file=None):
    """ See the module documentation.

    Args:
        root (str): The directory to create the layered config in.
        base_files (list[str]): Files to combine into the base config.
        overrides (list): (context values dict, file path) tuples.
        schema_file (str): Schema to use, instead of the default.

    Returns:
        LayeredConfig: The new config.
    """
    from wolfkrow.config import LayeredConfig, Schema, naming

    if os.path.isdir(root) and os.listdir(root):
        raise ImportConfigException("'{}' is not empty. Choose a new directory.".format(root))

    # Everything is read and checked before anything is written.
    schema = Schema.from_file(schema_file) if schema_file else Schema.from_dict(DEFAULT_SCHEMA)
    base = {}
    for path in base_files:
        base = _merge(base, path)
    overrides = [(schema.context(values), path, _read(path)) for values, path in overrides]

    layered = LayeredConfig.create(root, schema, base)
    if schema_file:
        # Keeps the comments.
        shutil.copyfile(schema_file, os.path.join(root, naming.SCHEMA_FILE_NAME))
    if len(base_files) == 1:
        shutil.copyfile(base_files[0], layered.path_for(schema.base_context()))
    layered = LayeredConfig(root)

    expected = {layered.schema.base_context(): base}
    for context, path, _ in overrides:
        context = layered.schema.context(context.values())
        # What the context resolves to so far, with the file loaded on top.
        expected[context] = _merge(layered.resolve(context).config, path)
        layered.save(context, expected[context])

    for context, config in expected.items():
        if layered.resolve(context).config != config:
            raise ImportConfigException(
                "'{}' does not resolve to the same config as the original files. Were the "
                "overrides given in the order they are loaded in?".format(context.label()))
    return layered


def _parse_context(text):
    values = {}
    for item in text.split(","):
        key, separator, value = item.partition("=")
        if not separator or not key or not value:
            raise ImportConfigException("Expected KEY=VALUE[,KEY=VALUE], received '{}'".format(text))
        values[key] = value
    return values


def main(argv=None):
    parser = argparse.ArgumentParser(prog="wolfkrow_import_config", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("root", help="New directory to create the config in.")
    parser.add_argument("--base", action="append", required=True, metavar="FILE",
        help="Existing file for the base config. Can be repeated, in load order.")
    parser.add_argument("--override", action="append", nargs=2, default=[], metavar=("CONTEXT", "FILE"),
        help="Existing file for a context. Ex: --override SHOW=AVG /shows/AVG/wolfkrow.yml")
    parser.add_argument("--schema", help="A wolfkrow_schema.yml to use, instead of the default.")
    args = parser.parse_args(argv)

    from wolfkrow.config import LayeredConfigException, SchemaException
    try:
        overrides = [(_parse_context(context), path) for context, path in args.override]
        layered = import_config(args.root, args.base, overrides, args.schema)
    except (ImportConfigException, LayeredConfigException, SchemaException, yaml.YAMLError) as error:
        print("[ERROR] {}".format(error))
        return 1

    print("Created {}".format(layered.root))
    for context in layered.existing_contexts()[0]:
        print("    {}".format(os.path.basename(layered.path_for(context))))
    print("Checked: every context resolves to the same config as the original files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
