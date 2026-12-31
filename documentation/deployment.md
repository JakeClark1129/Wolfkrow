# Deploying alongside an existing install

Every job stores which executable runs its tasks, taken from the environment it
was submitted from. So a second version of Wolfkrow can be tested on the same
farm, while everyone else keeps using the current one.

## 1. Install to a new location

Python 3.9 or newer. Use a location that workstations and farm machines can all
reach, with one install per operating system. Don't upgrade the current install.

```bash
python3 -m venv /shared/wolfkrow_test/venv
/shared/wolfkrow_test/venv/bin/pip install "git+https://github.com/JakeClark1129/Wolfkrow@<branch or tag>"
/shared/wolfkrow_test/venv/bin/pip install "git+https://github.com/JakeClark1129/wolfkrow-editor@<branch or tag>"
```

A virtual environment needs the Python it was made with at the same path on every
machine. If that isn't the case, deploy it the way your studio deploys its other
Python packages.

The editor is only needed on the workstations of people who edit configs.

## 2. Set up the environment

Only for the people taking part in the test:

| Variable | Value |
| --- | --- |
| `WOLFKROW_DEFAULT_COMMAND_LINE_EXECUTABLE` | The new `wolfkrow_run_task`. This is what makes the farm use the new version. |
| `WOLFKROW_CONFIG_ROOT` | The new config directory. (See step 4) |
| `WOLFKROW_SETTINGS_FILE` | Your current settings file. |
| `SHOW`, `SHOT`, `USER`, ... | One per layer in the schema, if your tools don't pass a context. |

Check these too:

* **`task_attribute_defaults`** in your config. If NukeRender has its own
  `command_line_executable`, that wrapper must also run the new version.
* **`PYTHONPATH`** is sent along with jobs, and wins over the installed packages.
  Make sure it doesn't contain the current version of Wolfkrow.
* The **WolfkrowTask Deadline plugin** is shared by both versions.

## 3. Run the smoke test

It needs no Nuke, ShotGrid or AYON, and only writes to a new folder in the
directory it is given.

```bash
wolfkrow_smoke_test /shared/temp
wolfkrow_smoke_test /shared/temp --deadline
```

Don't continue until every line says PASS.

## 4. Import your current config

The original files are only read. Give the overrides in the order they are
currently loaded in:

```bash
wolfkrow_import_config /shared/wolfkrow_test/config \
    --base /studio/wolfkrow.yml \
    --override SHOW=AVG /shows/AVG/wolfkrow.yml
```

It checks that every imported context resolves to the same config as the
original files. Pass `--schema` to use your own groups and layers. (See
[layered_config.md](layered_config.md))

Saving the base config from the editor removes its comments. Keep the directory
in git, so nothing is lost.

## 5. Use it from your tools

`Loader()` uses `WOLFKROW_CONFIG_ROOT` when it isn't given any
`config_file_paths`. **A tool which passes `config_file_paths` ignores it**, and so
ignores everything done in the editor. Tools handling several shots at once should
pass the context of each:

```python
loader = Loader(
    config_root="/shared/wolfkrow_test/config",
    config_context={"SHOW": "AVG", "SEQUENCE": "RND", "SHOT": "RND_999"},
    replacements=replacements,
)
```

## Going back

Unset the variables from step 2. Nothing else was changed. Jobs which are already
submitted finish on the version they were submitted with, so keep the test install
until they are done.
