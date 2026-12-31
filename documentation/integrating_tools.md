# Updating a tool to use layered configs

How to update a tool that already creates and submits Wolfkrow jobs (Ex: a
publisher) so that it uses the configs made in the Wolfkrow Editor. Written to be
followed without any other knowledge of the change.

## Background

A tool used to pass `Loader` a list of wolfkrow.yml files. Later files replaced
whole tasks of earlier files.

A layered config is a single directory instead. It has a base config, plus
override files for *contexts*, such as a shot, a user, or a user on a shot. The tool
says which context it is working in, and `Loader` works out which files apply. See
[layered_config.md](layered_config.md) for the details.

**Both ways work.** A tool that passes `config_file_paths` behaves exactly as it did
before, and ignores layered configs, including every change made in the editor.

## The change

Only the `Loader` call has to change:

```python
# Before
loader = wolfkrow.Loader(
    config_file_paths=WOLFKROW_SEARCH_PATHS,
    replacements=item_replacements,
)

# After
loader = wolfkrow.Loader(
    config_root=config_root,
    config_context=get_wolfkrow_context(item),
    replacements=item_replacements,
)
```

`parse_workflow`, `merge_task_graph`, `execute_deadline` and `execute_local` are used
the same way as before. Don't pass `config_file_paths` as well.

### Keep the old path while testing

Choose based on `WOLFKROW_CONFIG_ROOT`, so that the change can be released without
affecting anyone who doesn't have it set:

```python
config_root = os.environ.get("WOLFKROW_CONFIG_ROOT")
if config_root:
    config_args = {
        "config_root": config_root,
        "config_context": get_wolfkrow_context(item),
    }
else:
    config_args = {"config_file_paths": WOLFKROW_SEARCH_PATHS}

loader = wolfkrow.Loader(replacements=item_replacements, **config_args)
```

## Building the context

`config_context` is a flat dictionary of layer key to value. The valid keys are
defined by the studio, in `wolfkrow_schema.yml` in the config root. **Read that file
first. Don't assume the keys used in this document.** For this schema:

```yaml
groups:
  - name: Show
    layers: [SHOW, SEQUENCE, SHOT]
  - name: App
    layers: [APP, STEP]
  - name: User
    layers: [USER]
```

a function for a tool whose items know their project and folder path could be:

```python
def get_wolfkrow_context(item):
    """ Returns the Wolfkrow context of an item, for picking config overrides. """
    # Ex: "/sequences/sq010/sh010". Adapt this to the studio's folder structure.
    folders = item.folder_path.strip("/").split("/")
    context = {
        "SHOW": item.project_name,
        "STEP": item.task_type,
        "APP": "Publisher",
        "USER": item.author,
    }
    if folders[0] == "sequences" and len(folders) == 3:
        context["SEQUENCE"], context["SHOT"] = folders[1:]
    return context
```

Rules:

* **Always pass `config_context`.** If it is left out, the context is read from
  environment variables named after the layer keys. `USER` is set by most operating
  systems, so a user's overrides could apply by accident. For no context, pass `{}`.
* **It is not the replacements dictionary.** A key that isn't in the schema raises a
  `SchemaException`. Pick the values out one by one.
* **Values must be strings.** `"010"`, not `10`.
* **A layer needs every layer before it in its group.** With the schema above, `SHOT`
  without `SEQUENCE` raises a `SchemaException`. Leave out layers that don't apply.
  `None` and `""` count as left out.
* **Values can't contain** `= , + / \ : * ? " < > |`, start or end with a space or a `.`.
  Pass a folder's name, not its path.
* **Values must be spelled the way they are in the editor,** including upper and lower
  case. A value without any overrides is valid, so a misspelled one is *not* an error.
  The overrides just don't apply. See "Checking the result".
* **One `Loader` per context.** Items in different contexts each need their own.

### Replacements don't change

Keep passing every replacement the tool passes now. Context values don't become
replacements: a `{shot}` in the config still needs a `shot` replacement. As before, a
replacement defined in the config wins over one with the same name from the tool.

## Merging task graphs

Merging works with connected tasks (`IO<task:attribute>`), with or without prefixes:

```python
parent_graph = parent_loader.parse_workflow(parent_workflow)
child_graph = child_loader.parse_workflow(child_workflow)
parent_graph.merge_task_graph(child_graph, prefix="Grade")
```

* A connected task gets its values from the task with the same prefix as itself. If
  there isn't one, it uses a task of that name from the rest of the merged graph.
* Parent and children can have different contexts, as each has its own `Loader`.
* Each child of the same parent needs a different prefix, or `merge_task_graph` raises a
  `TaskGraphException` for the duplicate task names.
* A connection makes a task depend on the task it's connected to. `dependency_inheritance`
  (On by default) applies to these like any other dependency: the task waits for the tasks
  of that name in *every* merged graph.
* The `prefix` argument of `parse_workflow` has no effect. Use the one on
  `merge_task_graph`.

## Environment variables that change between items

This isn't new, but check for it in any tool that sets environment variables for each
item, builds all the task graphs, and then submits them.

Environment variables in a config's `replacements` are filled in when the graph is
built. Ones used **directly in a task's attributes** are only filled in when it is
exported, by `execute_deadline` or `execute_local`. By then they have the values of the
last item, so other items can end up writing to the wrong place:

```yaml
replacements:
  publish_root: /shows/$SHOT/publish      # Safe
tasks:
  copy:
    destination: /shows/$SHOT/publish/a.exr  # Uses the last item's $SHOT
    # Instead: "{publish_root}/a.exr"
```

If items with different contexts can be submitted together, set the environment
variables of each graph's item again right before submitting it:

```python
for item, task_graph in task_graphs:
    set_context_env_vars(item.context)
    task_graph.execute_deadline(...)
```

## Submitting

```python
jobs = task_graph.execute_deadline(batch_name=batch_name)
if task_graph.failed_deadline_jobs:
    # Task full name -> the error Deadline returned. Show these to the user.
    ...
```

Since version 1.12, the returned dictionary is keyed by each task's *full* name, which
includes the prefix. (Ex: `Grade_copy`) Before, it was the name without the prefix, so
update anything that looks jobs up by name.

## Errors

| Exception | Meaning |
| --- | --- |
| `wolfkrow.config.SchemaException` | The context doesn't fit the schema: an unknown key, a missing parent layer, or an invalid value. |
| `wolfkrow.config.LayeredConfigException` | The config root has no `wolfkrow_schema.yml`, or a config file is invalid. |
| `wolfkrow.builder.workflow_builder.LoaderException` | The workflow doesn't exist in this context, or has no tasks. An override can remove a workflow. |
| `wolfkrow.core.engine.task_graph.TaskGraphException` | On submit: a task is connected to a task or output that isn't in the graph. Usually an override removed it. |

Don't catch these and fall back to `config_file_paths`. It would submit jobs that
silently ignore the overrides.

## Checking the result

Log which context and files were used for each item. It is the quickest way to find out
why an override didn't apply:

```python
logger.info("Wolfkrow context: %s", loader.context.label())
for path in loader.config_files:
    logger.info("    %s", path)
```

`config_files` lists the files that were applied, in order. If an expected override is
missing, compare its file name to the context: it is named after the context it's for.
(Ex: `Show=AVG,sq010,sh010+User=jacob.wolfkrow.yml`)

Before switching over, check that nothing changes when there are no overrides. Create
the layered config with `wolfkrow_import_config` (See [deployment.md](deployment.md)),
then for a few real items:

```python
old = wolfkrow.Loader(config_file_paths=WOLFKROW_SEARCH_PATHS, replacements=dict(item_replacements))
new = wolfkrow.Loader(
    config_root=config_root,
    config_context=get_wolfkrow_context(item),
    replacements=dict(item_replacements),
)
assert new.config == old.config
```

## Checklist

1. Read `wolfkrow_schema.yml`, and find where the tool has a value for each layer.
2. Write the function that builds the context. Test it for every kind of item the tool
   handles (Ex: shots, assets, items without a shot), and check their spelling against
   existing override files.
3. Change every `Loader(...)` call in the tool. Search for `config_file_paths`.
4. Log the context and `config_files`.
5. If the tool changes environment variables between items, check the section above.
6. If the tool uses the result of `execute_deadline`, check that it expects full names,
   and that it reports `failed_deadline_jobs`.
7. Compare the old and new configs for a few real items.
8. Make an override for a test shot in the editor, publish to that shot, and check that
   it applies there, and doesn't on another shot.
