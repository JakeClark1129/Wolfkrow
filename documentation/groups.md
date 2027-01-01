# Task groups

A group collects tasks together. In the Wolfkrow Editor it's a node you can
enter, which keeps large workflows readable. For example, one group for the
plate copy, the DWAA proxies and the quicktime, and another for every AYON
task.

```yaml
tasks:
  media:
    task_type: TaskGroup
    tasks: [copy_plate, dwaa_proxy, quicktime]
    single_job: false
    inputs:
      source: IO<ingest:destination>         # Promoted input, fed from outside.
    outputs:
      dwaa_path: IO<dwaa_proxy:destination>  # Promoted output.

  dwaa_proxy:
    task_type: NukeRender
    source: IO<media:source>                 # Reads the group's input.

  register_dwaa:
    task_type: AyonCreateRepresentation
    path: IO<media:dwaa_path>                # Reads the group's output.

workflows:
  plate: [media, register_dwaa]              # A group in a workflow adds its members.
```

## Members

- The members stay ordinary entries in `tasks`. They are inherited and
  overridden exactly like every other task, so a context can change one value
  on one member, or move a task in or out of a group by changing `tasks`.
- A task can only be in one group.
- Nested groups (A group inside a group) aren't supported yet.

## Promoted inputs and outputs

- `outputs` maps a name to `IO<member:output>`. Tasks anywhere read it with
  `IO<group:name>`.
- `inputs` maps a name to a connection from outside the group, or to a plain
  value. Members read it with `IO<group:name>`, like the knobs of a Nuke group.
  An input without a value leaves the member's attribute at its default.
- The Loader replaces every `IO<group:name>` with what it stands for before the
  tasks are created, so the rest of Wolfkrow only sees ordinary connections.

## Dependencies

- A dependency on a group is a dependency on each of its members.
- A group's own `dependencies` apply to each of its members.

## Running as a single job

- `single_job: false` (The default): the group only organises the Editor. It has
  no effect at all when running. Every member is its own job, as if the group
  didn't exist.
- `single_job: true`: the members run one after another, in dependency order,
  as one job named after the group. The job stops at the first member that
  fails.
  - The job waits for everything its members depend on. Anything depending on
    one of its members waits for the whole job.
  - Sequence tasks (Ex: a render) run their whole frame range on that one
    machine, instead of in chunks across the farm. A warning is logged.
  - A task outside the group can't both depend on one member, and be depended
    on by another. That is reported as a loop.
  - Values only known at runtime still pass between members, and out of the
    group, as usual.
