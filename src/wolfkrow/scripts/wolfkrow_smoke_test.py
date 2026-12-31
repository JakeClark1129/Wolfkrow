#!/usr/bin/env python
"""
Checks that an install of Wolfkrow works, by running a small workflow.

    wolfkrow_smoke_test /shared/temp/dir              # On this machine
    wolfkrow_smoke_test /shared/temp/dir --deadline   # On the farm

The directory must be visible to every machine involved. A new folder is
created in it, and nothing outside of that folder is touched. No Nuke, ShotGrid
or AYON is needed.
"""
import argparse
import copy
import json
import os
import re
import sys
import tempfile
import time

FIRST, LAST, CHUNK = 1001, 1020, 5


def _create_workflow(root):
    from wolfkrow.config import LayeredConfig, Schema

    for folder in ("source", "copied", "base", "override", "chunks", "temp"):
        os.makedirs(os.path.join(root, folder))
    for frame in range(FIRST, LAST + 1):
        with open(os.path.join(root, "source", "frame.{}.txt".format(frame)), "w") as handle:
            handle.write(str(frame))

    root = root.replace("\\", "/")
    schema = Schema.from_dict({"groups": [{"name": "Show", "layers": ["SHOW"]}]})
    layered = LayeredConfig.create(os.path.join(root, "config"), schema, {
        "tasks": {
            "smoke_copy": {
                "task_type": "FileCopy",
                "source": root + "/source/frame.%04d.txt",
                "destination": root + "/copied/frame.%04d.txt",
                "start_frame": "{first}",
                "end_frame": "{last}",
            },
            "smoke_copy_again": {
                "task_type": "FileCopy",
                "source": "IO<smoke_copy:destination>",
                "destination": root + "/base/frame.%04d.txt",
                "start_frame": "IO<smoke_copy:output_start_frame>",
                "end_frame": "IO<smoke_copy:output_end_frame>",
            },
            "smoke_chunks": {
                "task_type": "TestTask_Chunks",
                "start_frame": "IO<smoke_copy:output_start_frame>",
                "end_frame": "IO<smoke_copy:output_end_frame>",
                "chunk_size": CHUNK,
                "chunks_dir": root + "/chunks",
            },
            "smoke_runtime_output": {
                "task_type": "TestTask_Outputs",
                "runtime_value_result": 42,
                "dependencies": ["smoke_copy_again", "smoke_chunks"],
            },
            "smoke_report": {
                "task_type": "TestTask_Inputs",
                "runtime_value": "IO<smoke_runtime_output:runtime_value>",
                "report_file": root + "/report.json",
            },
        },
        "workflows": {"smoke_test": [
            "smoke_copy", "smoke_copy_again", "smoke_chunks", "smoke_runtime_output", "smoke_report"]},
    })
    context = schema.context(SHOW="SMOKE")
    config = copy.deepcopy(layered.resolve(context).config)
    config["tasks"]["smoke_copy_again"]["destination"] = root + "/override/frame.%04d.txt"
    layered.save(context, config)

    loader = layered.create_loader(context, replacements={"first": FIRST, "last": LAST}, temp_dir=root + "/temp")
    return loader.parse_workflow("smoke_test")


def _check(root):
    """ Returns a list of (description, passed) tuples. """
    def frames(folder):
        return len(os.listdir(os.path.join(root, folder)))

    chunks = sorted(
        tuple(int(number) for number in re.findall(r"\d+", name)) for name in os.listdir(os.path.join(root, "chunks")))
    expected_chunks = [(start, min(start + CHUNK - 1, LAST)) for start in range(FIRST, LAST + 1, CHUNK)]

    runtime_value = None
    report = os.path.join(root, "report.json")
    if os.path.isfile(report):
        with open(report) as handle:
            runtime_value = json.load(handle).get("runtime_value")

    count = LAST - FIRST + 1
    return [
        ("Tasks run ({} files copied)".format(count), frames("copied") == count),
        ("Connected values reach the next task", frames("override") + frames("base") == count),
        ("Context overrides are used", frames("override") == count and frames("base") == 0),
        ("Every chunk only gets its own frames", chunks == expected_chunks),
        ("Values only known at runtime are passed on", runtime_value == 42),
    ]


def main(argv=None):
    parser = argparse.ArgumentParser(prog="wolfkrow_smoke_test", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("directory", help="Directory to work in. Must be visible to the farm.")
    parser.add_argument("--deadline", action="store_true", help="Run on Deadline, instead of this machine.")
    parser.add_argument("--timeout", type=float, default=900, help="Seconds to wait for Deadline. Default: 900")
    args = parser.parse_args(argv)

    import wolfkrow
    print("Wolfkrow: {}".format(os.path.dirname(wolfkrow.__file__)))
    print("Task executable: {}".format(os.environ.get("WOLFKROW_DEFAULT_COMMAND_LINE_EXECUTABLE")))
    if not os.path.isdir(args.directory):
        print("[ERROR] Directory not found: {}".format(args.directory))
        return 1

    root = tempfile.mkdtemp(prefix="wolfkrow_smoke_test_", dir=os.path.abspath(args.directory))
    # mkdtemp only gives the current user access, but the farm may run as another.
    os.chmod(root, 0o777)
    old_umask = os.umask(0)
    try:
        task_graph = _create_workflow(root)
        if args.deadline:
            task_graph.execute_deadline(batch_name="Wolfkrow Smoke Test")
        else:
            task_graph.execute_local()
    finally:
        os.umask(old_umask)

    if args.deadline:
        if task_graph.failed_deadline_jobs:
            print("[ERROR] Deadline refused jobs: {}".format(task_graph.failed_deadline_jobs))
            return 1
        print("Waiting up to {:.0f}s for the farm. (Ctrl+C to stop waiting)".format(args.timeout))
        end = time.time() + args.timeout
        while time.time() < end and not all(passed for _, passed in _check(root)):
            time.sleep(3)

    print("\nResults: {}".format(root))
    results = _check(root)
    for description, passed in results:
        print("    [{}] {}".format("PASS" if passed else "FAIL", description))
    return 0 if all(passed for _, passed in results) else 1


if __name__ == "__main__":
    sys.exit(main())
