""" Task groups in wolfkrow configs.

A group is a task of type TaskGroup, which lists other tasks (Its members).
The members stay ordinary entries in the config's `tasks`, so they are
inherited and overridden exactly like every other task:

    tasks:
      media:
        task_type: TaskGroup
        tasks: [copy_plate, dwaa_proxy, quicktime]
        single_job: false
        inputs:
          source: IO<ingest:destination>     # Promoted input, fed from outside.
        outputs:
          dwaa_path: IO<dwaa_proxy:destination>   # Promoted output.

      dwaa_proxy:
        task_type: NukeRender
        source: IO<media:source>             # Reads the group's input.

      register_dwaa:
        task_type: AyonCreateRepresentation
        path: IO<media:dwaa_path>            # Reads the group's output.

    workflows:
      plate: [media, register_dwaa]          # A group in a workflow adds its members.

- A group's inputs can also hold plain values, not only connections. Members
  read them with IO<group:name>, like the knobs of a Nuke group.
- A dependency on a group is a dependency on each of its members, and a
  group's own dependencies apply to each of its members.
- With `single_job: false` (The default), a group only organises tasks in the
  Wolfkrow Editor, and has no effect when running. With `single_job: true`,
  its members run one after another as a single job, named after the group.
  (See TaskGraph.add_group)

Group links are resolved here, before any task is created, so the rest of
Wolfkrow only ever sees ordinary IO<task:attribute> connections.

TODO: Nested groups (A group listing another group) aren't supported yet.
"""

import copy

from ..core.connections import parse_io_token

GROUP_TASK_TYPE = "TaskGroup"

# Longest chain of group links followed before giving up. (Catches loops)
_MAX_LINK_DEPTH = 32


class GroupException(Exception):
    pass


def is_group(task_config):
    return isinstance(task_config, dict) and task_config.get("task_type") == GROUP_TASK_TYPE


def group_members(tasks_config, group_name):
    """ Returns the member task names of a group, checking that they exist. """
    group = tasks_config[group_name]
    members = group.get("tasks") or []
    if not isinstance(members, list):
        raise GroupException("The 'tasks' of group '{}' must be a list.".format(group_name))
    for member in members:
        if is_group(tasks_config.get(member)):
            raise GroupException(
                "Group '{}' contains group '{}'. Nested groups aren't supported yet.".format(group_name, member))
    return list(members)


def expand_workflow(tasks_config, task_names):
    """ Replaces the groups in a workflow's list of tasks with their members.

    Returns:
        tuple(list[str], list[str]): The task names, and the names of the groups
            that were expanded. Both in order, without duplicates.
    """
    names = []
    groups = []
    for name in task_names:
        if is_group(tasks_config.get(name)):
            if name not in groups:
                groups.append(name)
            members = group_members(tasks_config, name)
        else:
            members = [name]
        for member in members:
            if member not in names:
                names.append(member)
    return names, groups


def resolve_link(tasks_config, value, _depth=0):
    """ Follows IO<group:name> links to the value they stand for.

    A link to a promoted output becomes the connection to the member's output.
    A link to a promoted input becomes whatever the input holds: a connection
    from outside the group, or a plain value. Any other value is returned as it
    is.

    Raises:
        GroupException: The group has no input or output of that name, or the
            links form a loop.
    """
    token = parse_io_token(value)
    if token is None or not is_group(tasks_config.get(token[0])):
        return value
    if _depth > _MAX_LINK_DEPTH:
        raise GroupException("The group links starting at '{}' form a loop.".format(value))

    group_name, name = token
    group = tasks_config[group_name]
    outputs = group.get("outputs") or {}
    inputs = group.get("inputs") or {}
    if name in outputs:
        return resolve_link(tasks_config, outputs[name], _depth + 1)
    if name in inputs:
        return resolve_link(tasks_config, inputs[name], _depth + 1)
    raise GroupException("Group '{}' has no input or output named '{}'.".format(group_name, name))


def _expand_dependencies(tasks_config, dependencies):
    expanded = []
    for dependency in dependencies or []:
        names = group_members(tasks_config, dependency) if is_group(tasks_config.get(dependency)) else [dependency]
        for name in names:
            if name not in expanded:
                expanded.append(name)
    return expanded


def resolve_task_configs(tasks_config, task_names):
    """ Returns copies of the tasks' configs, with every group link resolved.

    - Values linking to a group's input or output (IO<group:name>) are replaced
      with what they stand for. A link to an input with no value is removed, so
      the attribute keeps its default.
    - Dependencies on a group are replaced with its members, and each member
      also gets its group's own dependencies.

    Args:
        tasks_config (dict): The config's `tasks`.
        task_names (list[str]): The tasks to resolve. (Groups already expanded)

    Returns:
        dict: task name -> resolved task config.
    """
    group_of = {}
    for name, task_config in tasks_config.items():
        if is_group(task_config):
            for member in group_members(tasks_config, name):
                if group_of.get(member, name) != name:
                    raise GroupException("Task '{}' is in two groups: '{}' and '{}'.".format(
                        member, group_of[member], name))
                group_of[member] = name

    resolved = {}
    for name in task_names:
        task_config = tasks_config.get(name)
        if not isinstance(task_config, dict):
            continue
        task_config = copy.deepcopy(task_config)
        for key, value in list(task_config.items()):
            if key in ("task_type", "dependencies"):
                continue
            new_value = resolve_link(tasks_config, value)
            if new_value is None:
                del task_config[key]
            else:
                task_config[key] = new_value

        dependencies = list(task_config.get("dependencies") or [])
        group = group_of.get(name)
        if group is not None:
            dependencies += [d for d in (tasks_config[group].get("dependencies") or []) if d not in dependencies]
        dependencies = [d for d in _expand_dependencies(tasks_config, dependencies) if d != name]
        if dependencies or "dependencies" in task_config:
            task_config["dependencies"] = dependencies
        resolved[name] = task_config
    return resolved
