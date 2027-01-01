""" taskGraph Module for building a task graph and executing it as a job.

    Author: Jacob Clark
"""
from __future__ import print_function

from builtins import object
import collections
import copy
import fnmatch
import logging
import networkx
import os
import socket
import subprocess
import tempfile

from wolfkrow.core import utils
from wolfkrow.core.engine import deadline_command
from wolfkrow.core.engine.resolver import Resolver

logging.basicConfig(level=logging.WARNING)

# Results of remove_deadline_api_from_path, keyed by the original path value.
# The same PYTHONPATH is used for every job, so each folder is only checked once.
_cleaned_python_paths = {}

# Results of can_reach_web_service, keyed by (host name, port). A failed check
# can take as long as the timeout, so each Web Service is only checked once.
_web_service_reachable = {}


def can_reach_web_service(host_name, port, timeout):
    """Checks that a connection can be opened to the Deadline Web Service.

    The result is remembered, so later calls for the same host and port return
    straight away.

    Args:
        host_name (str): The Web Service host.
        port (int): The Web Service port.
        timeout (float): How many seconds to wait for the connection.

    Returns:
        bool: True if the connection was opened.
    """
    key = (host_name, port)
    if key not in _web_service_reachable:
        try:
            connection = socket.create_connection((host_name, int(port)), timeout=timeout)
            connection.close()
            _web_service_reachable[key] = True
        except (socket.error, socket.timeout, OSError) as error:
            logging.warning(
                "Couldn't connect to the Deadline Web Service at %s:%s: %s",
                host_name, port, error,
            )
            _web_service_reachable[key] = False
    return _web_service_reachable[key]


def remove_deadline_api_from_path(path_value):
    """Removes folders holding Deadline's standalone web-service API from a path.

    The standalone API (used to submit jobs) is a Python package called
    "Deadline", the same name as the module built into the Deadline Worker.
    If a job's PYTHONPATH includes the standalone API, the Worker imports it
    instead of its own module and the WolfkrowTask plugin fails with
    "cannot import name 'DeadlinePlugin' from 'Deadline.Plugins'".

    A folder is removed when it contains "Deadline/DeadlineConnect.py", which
    only exists in the standalone API.

    Args:
        path_value (str): A list of folders joined with os.pathsep, such as the
            value of PYTHONPATH.

    Returns:
        str: The same list without the standalone API folders.
    """
    if path_value in _cleaned_python_paths:
        return _cleaned_python_paths[path_value]

    kept_folders = []
    for folder in path_value.split(os.pathsep):
        if folder and os.path.isfile(os.path.join(folder, "Deadline", "DeadlineConnect.py")):
            logging.info("Leaving the Deadline web-service API out of the job's PYTHONPATH: %s", folder)
            continue
        kept_folders.append(folder)

    cleaned_value = os.pathsep.join(kept_folders)
    _cleaned_python_paths[path_value] = cleaned_value
    return cleaned_value


class TaskGraphException(Exception):
    """ Exception for generic TaskGraph errors
    """
    pass

class TaskGraphValidationException(TaskGraphException):
    """ Exception for TaskGraph validation errors
    """
    pass


class TaskGraph(object):
    """ Provides an interface to build, and execute a series of tasks.
    """

    def __init__(self, name, replacements=None, temp_dir=None, settings_file=None, prefix=None):
        """ Initializes TaskGraph object.

            Args: 
                name (str): The name of the task graph. This is purely cosmetic and has no impact on task graph execution.
            
            Kwargs:
                replacements (dict): A dictionary of string replacements used by tasks.
                temp_dir (str): Temp directory to use as each tasks temp_dir.
                settings_file (str): Path to the settings file to use for wolfkrows settings.
        """

        self._graph = networkx.DiGraph()

        # Get the settings:
        settings_manager = utils.WolfkrowSettings(settings_file=settings_file)
        self._settings = settings_manager.settings
        self._tasks = {}
        self._prefix = prefix
        self.name = name
        self.replacements = replacements or {}
        self.temp_dir = temp_dir

        # Jobs that Deadline refused during the last execute_deadline call.
        # Maps each task's full name to the error Deadline returned.
        self.failed_deadline_jobs = {}

        # Groups whose members run as a single job. (See add_group)
        # group full name -> (TaskGroup, [member task names])
        self._groups = collections.OrderedDict()
        # Set by export_tasks: the full name of every exported task which runs
        # as part of a group's job -> the group's full name.
        self._group_of = {}

    def add_task(self, task, prefix=None):
        """ Adds a task to the task dictionary, and to the graph network.

        Also tracks dependencies between tasks. Note on dependencies:

        There are 2 modes of dependency tracking, inheritance based, and non-inheritance based.
        The difference comes into play when tasks have pre-fixes assigned (Typically
        when merging task graphs). 
        *Non-Inheritance*: When a task has a prefix, it will only have dependencies 
            from tasks with the same prefix. 
        *Inheritance*: Prefixes are no longer relevant in this mode (For dependencies). 
            Tasks will inherit dependencies from all tasks in the graph, which
            share the same name.

        This dependency inheritance is handled later during the export process. 
        For now we only track the dependencies based on the based on the name, and
        not the prefix + name combo.

            Args:
                task (Task): Task Object to add.

            Raises:
                TaskGraphException: Task Name in Graph is not Unique.
        """
        if prefix:
            # If this task already has a prefix, then we need to add the new 
            # prefix to the existing prefix.
            if task.name_prefix:
                task.name_prefix = prefix + "_" + task.name_prefix
            else:
                task.name_prefix = prefix

        if self._tasks.get(task.full_name) is None:
            self._tasks[task.full_name] = task
        else:
            raise TaskGraphException("Task Name is not Unique: %s." % task.full_name)

        # Add the task to the graph.
        self._graph.add_node(task.name)

        # Edges are added such that when the task graph is built it goes from 
        # "depended on task => dependent task". This results in the most 
        # depended on tasks being at the top of the tree when sorting topologically. 
        # which will result in the correct order of task execution
        # Connected inputs (IO<task:attribute>) imply a dependency on the 
        # upstream task.
        for upstream_task_name, _ in task.get_connections().values():
            if upstream_task_name != task.name and upstream_task_name not in task.dependencies:
                task.add_dependency(upstream_task_name)

        edges = []
        for dependency in task.dependencies:
            edges.append((dependency, task.name))

        # Add the edges to the graph.
        self._graph.add_edges_from(edges)

    def add_tasks(self, tasks, prefix=None):
        for task in tasks:
            self.add_task(task, prefix=prefix)

    def merge_task_graph(self, task_graph, prefix=None):
        self.add_tasks(task_graph._tasks.values(), prefix=prefix)
        for group_task, members in task_graph._groups.values():
            self.add_group(group_task, members, prefix=prefix)

    def add_group(self, group_task, member_names, prefix=None):
        """ Makes tasks already in the graph run one after another, as a single
        job named after the group. (A TaskGroup with single_job on. Groups with
        it off have no effect when running, so aren't added)

        Anything that depends on one of the members waits for the whole job,
        and the job waits for everything its members depend on.

            Args:
                group_task (TaskGroup): The group.
                member_names (list[str]): Names of the tasks in the group.
        """
        if prefix:
            group_task.name_prefix = prefix + "_" + group_task.name_prefix if group_task.name_prefix else prefix
        if group_task.full_name in self._groups or group_task.full_name in self._tasks:
            raise TaskGraphException("Task Name is not Unique: %s." % group_task.full_name)
        self._groups[group_task.full_name] = (group_task, list(member_names))

    def _group_members(self):
        """ Returns {member full name: group full name} for the tasks currently
        in the graph which run as part of a group's job.
        """
        group_of = {}
        for group_name, (group_task, members) in self._groups.items():
            for member in members:
                task = self._find_task(member, prefix=group_task.name_prefix)
                if task is not None:
                    group_of[task.full_name] = group_name
        return group_of

    def _job_order(self):
        """ Returns the names of the jobs to run, in dependency order. Each group
        running as a single job is ordered after everything its members depend
        on, and before everything that depends on its members.

        The graph's nodes are task names, which merged graphs share (Ex: "proxy"
        and "Grade_proxy"), so the tasks' own names stay in the order too. Tasks
        that run inside a group's job are skipped when their name comes up.

            Raises:
                TaskGraphValidationException: The dependencies form a loop. (Ex:
                    a task outside a group depends on one of its members, and
                    another member depends on that task)
        """
        job_of = {}
        for full_name, group_name in self._group_of.items():
            task = self._tasks.get(full_name)
            if task is not None:
                job_of[task.name] = self._groups[group_name][0].name

        jobs = self._graph.copy()
        for upstream, downstream in self._graph.edges:
            upstream, downstream = job_of.get(upstream, upstream), job_of.get(downstream, downstream)
            if upstream != downstream:
                jobs.add_edge(upstream, downstream)
        for group_task, _ in self._groups.values():
            jobs.add_node(group_task.name)
        try:
            return list(networkx.topological_sort(jobs))
        except networkx.NetworkXUnfeasible:
            raise TaskGraphValidationException(
                "The dependencies form a loop. If a group runs as a single job, a task outside it can't "
                "both depend on one of its tasks, and be depended on by another one.")

    def add_dependency(self, task, dependency):
        """ Adds an additional dependency to a task already in the task graph.
        """
        task.add_dependency(dependency)

        self._graph.add_edge(dependency, task.name)

    def validate_task_graph(self):
        """ Validates the current Task graph.

            Raises:
                TaskGraphValidationException: Invalid Task Graph
        """

        if not networkx.is_directed_acyclic_graph(self._graph):
            raise TaskGraphValidationException("Task Graph contains circular dependencies.")

    def export_tasks(self, export_type="Json", temp_dir=None, deadline=False):
        """ Exports each individual task to its standalone state for execution.

            Note: there is some weird logic here to handle tasks that expand into 
            other tasks. We need to come up with a cleaner solution. Perhaps we can 
            allow each task to store a copy of its own task graph only containing 
            all its dependents, and then each task can be responsible for exporting 
            its own dependents during execution?

            Kwargs:
                export_type (str): Must be "Json". (See Task.export)
                temp_dir (str): Path to use for temp files. Will default to the 
                    following values in order.
                    1) Value passed in to this argument
                    2) Value originally passed into the task graph.
                    3) Value pointed to by any of the temp dir environment 
                        variables as dictated by tempfile.mkdtemp()
                deadline (bool): Whether or not to submit
        """

        exported_tasks = {}
        group_of = self._group_members()
        group_exports = collections.OrderedDict((name, []) for name in self._groups)

        temp_dir = temp_dir or self.temp_dir
        if temp_dir is None:
            temp_dir = tempfile.mkdtemp()
        logging.info("TEMPDIR: " + temp_dir)

        # Export the tasks in dependency order, so that upstream tasks are 
        # exported (and validated) before the tasks connected to their outputs.
        for task in self._tasks_in_dependency_order():

            # Every task with outputs gets a unique outputs file in the temp dir
            # that it writes its output values to at runtime.
            if task.io_attributes["outputs"] and not task.outputs_file:
                task.outputs_file = task._get_script_path(
                    extension="outputs.json",
                    job_name=self.name,
                    temp_dir=temp_dir,
                )

            # Replace connection tokens with the upstream task's output values.
            self._resolve_connections(task)

            # Export scripts for task. Tasks in a group's job run on one
            # machine, so they are exported as they are for running locally.
            # (Ex: A sequence task is exported as one task per chunk)
            group_name = group_of.get(task.full_name)
            exported = task.export(
                export_type=export_type, 
                temp_dir=temp_dir, 
                job_name=self.name,
                deadline=deadline and group_name is None,
            )
            if group_name is not None:
                for exported_task in exported:
                    group_of[exported_task.task.full_name] = group_name
                    group_exports[group_name].append(exported_task)

            exported_task_names = [export.task.full_name for export in exported]

            # Tasks which aren't in the graph yet: sub-tasks, and the chunks of a 
            # sequence task. All of a sequence task's chunks are new (Including the
            # first), as they replace the original task.
            new_exports = [export for export in exported if export.task.full_name != task.full_name]

            if new_exports:
                for exported_task in new_exports:
                    self.add_task(exported_task.task, prefix=self._prefix)
                    # Update the new tasks to depend on the original task.
                    self.add_dependency(exported_task.task, task.name)

                # Search the task graph for tasks which depended on the original 
                # task, and update them to depend on the new tasks.
                for task2 in list(self._tasks.values()):
                    # Do not add a dependency to yourself.
                    if task2.name == task.name:
                        continue

                    # Do not add dependencies to tasks that we just added to the task graph.
                    if task2.full_name in exported_task_names:
                        continue

                    if task.name in task2.dependencies:
                        for exported_task in new_exports:
                            self.add_dependency(task2, exported_task.task.name)

            for exported_task in exported:
                # Add this task to the exported tasks
                exported_tasks[exported_task.task.full_name] = exported_task

        for group_name, exports in group_exports.items():
            exported_tasks[group_name] = self._export_group(group_name, exports, export_type, temp_dir, deadline)
        self._group_of = group_of

        return exported_tasks

    def _export_group(self, group_name, exports, export_type, temp_dir, deadline):
        """ Exports a group's job, which runs the exported commands of its
        members in dependency order. (exports is already in dependency order)
        """
        group_task = self._groups[group_name][0]
        member_names = set(export.task.name for export in exports)
        member_names.update(self._groups[group_name][1])

        commands = []
        for export in exports:
            commands.append([arg.strip('"') for arg in export.as_list()])
            if export.task.chunkable and export.start_frame is not None:
                logging.warning("Group '%s' runs as a single job, so '%s' runs its whole frame range "
                    "on one machine, instead of in chunks across the farm.", group_name, export.task.full_name)
            for dependency in export.task.dependencies:
                if dependency not in member_names and dependency not in group_task.dependencies:
                    group_task.add_dependency(dependency)
        group_task.commands = commands

        exported = group_task.export(export_type=export_type, temp_dir=temp_dir, job_name=self.name, deadline=deadline)
        return exported[0]

    def _tasks_in_dependency_order(self):
        """ Returns the tasks currently in the graph, sorted so that every task 
            comes after the tasks it depends on.
        """
        tasks = list(self._tasks.values())
        order = {}
        try:
            for index, task_name in enumerate(networkx.topological_sort(self._graph)):
                order[task_name] = index
        except networkx.NetworkXUnfeasible:
            raise TaskGraphValidationException("Task Graph contains circular dependencies.")

        return sorted(tasks, key=lambda task: order.get(task.name, -1))

    def _find_task(self, task_name, prefix=None):
        """ Finds a task in the graph by name, preferring one with the same prefix. """
        candidates = [task for task in self._tasks.values() if task.name == task_name]
        for task in candidates:
            if task.name_prefix == prefix:
                return task
        return candidates[0] if candidates else None

    def _resolve_connections(self, task):
        """ Replaces the IO<task:attribute> tokens on the task's inputs with the 
            current values of the upstream task's outputs. Also records where 
            each value came from so that the task can pick up the value the 
            upstream task actually produced at runtime. (See Task.load_runtime_inputs)

            Raises:
                TaskGraphException: The upstream task or attribute could not be found.
        """
        connections = task.get_connections()
        if not connections:
            return

        input_sources = dict(task.input_sources or {})
        for input_name, (upstream_name, output_name) in connections.items():
            upstream = self._find_task(upstream_name, prefix=task.name_prefix)
            if upstream is None:
                raise TaskGraphException(
                    "Input '%s' on Task '%s' is connected to Task '%s', which is "
                    "not part of the TaskGraph." % (input_name, task.full_name, upstream_name)
                )

            output_attribute = upstream.io_attributes["outputs"].get(output_name)
            if output_attribute is None:
                raise TaskGraphException(
                    "Input '%s' on Task '%s' is connected to '%s', which is not "
                    "an output of Task '%s'." % (input_name, task.full_name, output_name, upstream_name)
                )

            value = getattr(upstream, output_name)
            input_attribute = task.task_attributes[input_name]
            if value is None:
                # Not known until runtime. Fall back to the default for now.
                logging.info("Output '%s' of Task '%s' is not known at export time. "
                    "Input '%s' of Task '%s' will receive it at runtime." % (
                        output_name, upstream.full_name, input_name, task.full_name))
                input_attribute.data[task] = None
            else:
                setattr(task, input_name, value)

            # The frame range of a chunkable task is split up when it is exported,
            # and each chunk is given its own part of it. It can't be replaced at
            # runtime, or every chunk would process the full range.
            if value is not None and task.chunkable and input_name in ("start_frame", "end_frame"):
                input_sources.pop(input_name, None)
                continue

            input_sources[input_name] = {
                "task": upstream.full_name,
                "attribute": output_name,
                "outputs_file": upstream.outputs_file,
            }

        task.input_sources = input_sources

    def execute_local(
        self, 
        temp_dir=None,
        export_type="Json",
    ):

        exported_tasks = self.export_tasks(export_type=export_type, temp_dir=temp_dir)

        results = {}
        for task_name in self._job_order():
            task_export = exported_tasks.get(task_name)
            if task_export is None:
                logging.debug("Skipping Task '%s' because it was added as a "
                    "dependency, but was never added to the TaskGraph." % task_name)
                continue
            if task_export.task.full_name in self._group_of:
                # Runs as part of its group's job.
                continue

            ready = True
            for dependencyName in task_export.task.dependencies:
                #TODO: Add dependency inheritance support + corrected logic around task name prefixes
                # If the dependency has no entry, it means it was never actually added it to the task graph.
                if results.get(dependencyName) is False:
                    ready = False
                    break

            if not ready:
                logging.warning("This task's dependencies failed to execute. Skipping task: '%s'" % task_export.task.full_name)
                continue

            args = task_export.as_list()
            # Some arguments are getting quotes around them. Remove them here.
            for i in range(len(args)):
                args[i] = args[i].strip('"')

            print("\n")
            print("=" * 80)
            print("Executing Task: %s" % task_export.task.full_name)
            print("Command: %s" % " ".join(args))
            print("=" * 80)
            print("")

            process = subprocess.Popen(
                args,
                shell=False,
            )
            process.communicate()

            if process.returncode == 0:
                logging.info("Task '%s' Successfully completed" % task_export.task.full_name)
                results[task_export.task.full_name] = True
            else:
                logging.error("Task '%s' Failed. Will skip all dependant tasks." % task_export.task.full_name)
                results[task_export.task.full_name] = False

            # The tasks in a group's job succeed or fail with it.
            for member, group_name in self._group_of.items():
                if group_name == task_export.task.full_name:
                    results[member] = results[task_export.task.full_name]

        #TODO: Cleanup the tempdir from exported_tasks.
        print("=" * 80)
        print("Results: ")
        for task_name, result in list(results.items()):
            result_str = "Success" if result else "Failed"
            print("    {:<50} - {}".format(task_name, result_str))
        print("=" * 80)

        return results

    def _get_additional_job_attrs(self, replacements=None, sgtk=None, task_type=None):
        """ Reads the settings file to get the default Group, Limits, and Pool 
            for each deadline job, and then also does a lookup to see if there
            is any overrides defined for the task_type requested.

            Args:
                task_type (str): Name of the type of task. Ex: NukeRender
            
            Returns:
                Dict: Dictionary containing Group, Limits, and Pool. Intended for 
                    use when submitting a Task to Deadline.
        """
        # FIXME: there is no "resolver" key in the settings file. This lives in 
        #   the wolfkrow.yaml file, so we should be getting this value from there. 
        #   And while were at it, make sure to also grab the new swap paths value.
        # Get the search paths settings for the resolver prefix logic.
        resolver_search_paths = self._settings.get("resolver", {}).get("search_paths", [])

        resolver = Resolver(replacements, resolver_search_paths, sgtk=sgtk)

        job_attrs = {
            "Group": self._settings["deadline"].get("default_group"),
            "Limits": self._settings["deadline"].get("default_limits"),
            "LimitGroups": self._settings["deadline"].get("default_limit_groups"),
            "Pool": self._settings["deadline"].get("default_pool"),
        }

        # Iterate over and add the attributes from the extra job attributes setting.
        job_attributes_setting = self._settings["deadline"].get("extra_job_attributes", {})
        for attr_key, attr_value in list(job_attributes_setting.items()):
            # replace replacements in the attr value:
            attr_value_replaced = resolver.resolve(attr_value)
            job_attrs[attr_key] = attr_value_replaced

        # Now look up any task_type specific overrides
        overrides = self._settings["deadline"].get("task_overrides", {})
        task_overrides = overrides.get(task_type)
        if task_overrides:
            if "group" in task_overrides:
                job_attrs["Group"] = task_overrides["group"]
            if "limits" in task_overrides:
                job_attrs["Limits"] = task_overrides["limits"]
            if "pool" in task_overrides:
                job_attrs["Pool"] = task_overrides["pool"]
            if "limit_groups" in task_overrides:
                job_attrs["LimitGroups"] = task_overrides["limit_groups"]

        return job_attrs 

    def _connect_to_deadline(self):
        """ Connects to the Deadline Web Service from the "deadline" settings.

        If a connection to the Web Service can't be opened (e.g. it times out),
        jobs are submitted with deadlinecommand instead, which uses this
        machine's own connection to the Deadline repository.

        Settings:
            host_name (str): The Web Service host.
            port (int): The Web Service port.
            use_tls (bool): Connect with HTTPS. Defaults to False.
            ca_cert (str): The CA certificate file to verify the Web Service's
                HTTPS certificate with. Environment variables are expanded.
                Optional.
            connect_timeout (float): How many seconds to wait for the Web
                Service before using deadlinecommand. Defaults to 10.
            deadline_command (str): The deadlinecommand executable. Environment
                variables are expanded. Defaults to deadlinecommand in
                DEADLINE_PATH, or on PATH.

        When the WOLFKROW_DEADLINE_USERNAME environment variable is set, the
        Web Service connection logs in with it and WOLFKROW_DEADLINE_PASSWORD.

        Returns:
            Deadline.DeadlineConnect.DeadlineCon or
            deadline_command.DeadlineCommandConnection: The connection.
        """
        deadline_settings = self._settings["deadline"]

        timeout = deadline_settings.get("connect_timeout") or 10
        if not can_reach_web_service(deadline_settings["host_name"], deadline_settings["port"], timeout):
            executable = deadline_command.find_deadline_command(deadline_settings.get("deadline_command"))
            print("Couldn't connect to the Deadline Web Service, so submitting with: {}".format(executable))
            return deadline_command.DeadlineCommandConnection(executable)

        import Deadline.DeadlineConnect as Connect

        use_tls = deadline_settings.get("use_tls", False)
        ca_cert = os.path.expandvars(deadline_settings.get("ca_cert") or "") or None

        if use_tls:
            deadline = Connect.DeadlineCon(
                deadline_settings["host_name"],
                deadline_settings["port"],
                useTls=True,
                caCert=ca_cert,
            )
        else:
            deadline = Connect.DeadlineCon(
                deadline_settings["host_name"],
                deadline_settings["port"],
            )

        username = os.environ.get("WOLFKROW_DEADLINE_USERNAME")
        if username:
            deadline.EnableAuthentication(True)
            deadline.SetAuthenticationCredentials(
                username,
                os.environ.get("WOLFKROW_DEADLINE_PASSWORD", ""),
            )

        return deadline

    def execute_deadline(
        self, 
        batch_name=None, 
        inherit_environment=True, 
        environment=None,
        additional_job_attributes=None,
        temp_dir=None,
        export_type="Json",
        dependency_inheritance=True,
    ):
        """ Executes a task graph on deadline. 

            Kwargs:
                batch_name (str): The batch name of the job on deadline.
                inherit_environment (bool): Passes the current environment on to 
                    the deadline job if true.
                environment (dict): The environment to submit the job with. 
                    (If inherit environment is true, then the 2 environments are 
                    merged and this one take priority)
                temp_dir (str): Temp directory to use as each tasks temp_dir.
                export_type (str): The export format for tasks to use.
                dependency_inheritance (bool): Whether or not to inherit dependencies 
                    from tasks with a different prefix. Typically only relevant when
                    Tasks from multiple TaskGraphs are merged into a single TaskGraph.

            Returns:
                dict: The submitted Deadline jobs, keyed by each task's full name.
                    Jobs Deadline refused are not included. They are recorded in
                    self.failed_deadline_jobs instead.
        """

        self.failed_deadline_jobs = {}

        # Initialize the environment as an empty dict if nothing was passed in.
        if environment is None:
            environment = {}

        deadline = self._connect_to_deadline()

        def submit_task_to_deadline(task_export, deadline, dependencies, batch_name=None, frames=None):
            dependencies_str = ",".join(dependencies)
            batch_name = batch_name or task_export.task.full_name

            # Initialize the base job_attrs for a CommandLine Deadline Job.
            job_attrs = {
                "Name": task_export.task.full_name,
                "BatchName": batch_name,
                "Plugin": "WolfkrowTask",
                "JobDependencies": dependencies_str,
            }

            # Add the additional job attributes from the configuration file.
            additional_job_attrs = self._get_additional_job_attrs(
                replacements=task.task.replacements,
                sgtk=task.task.sgtk,
                task_type=task.task.__class__.__name__
            )
            job_attrs.update(additional_job_attrs)

            # Finally add the additional job attributes passed in, which may be required
            # to run on the local deadline set up.
            # Add these attributes after those from the configuration file,
            # as they may override existing attributes from the file.
            if additional_job_attributes:
                job_attrs.update(additional_job_attributes)

            # If the task has a start_frame, end_frame, and chunk_size, then add these attributes to the deadline job.
            if (hasattr(task.task, "chunkable") and task.task.chunkable is True and
                hasattr(task.task, "start_frame") and task.task.start_frame is not None and
                hasattr(task.task, "end_frame") and task.task.end_frame is not None
            ):
                job_attrs['Frames'] = "{}-{}".format(task.task.start_frame, task.task.end_frame)
                chunk_size = getattr(task.task, "chunk_size", 32) # Default to 32 if no chunk size is set.

                job_attrs['ChunkSize'] = chunk_size

                # Override chunk size to the total frame count if it is 0 or None
                if chunk_size is None or chunk_size == 0:
                    job_attrs['ChunkSize'] = task.task.end_frame - task.task.start_frame + 1

            environment_dict = {}
            if inherit_environment:
                # First we apply the filters from our settings.
                inclusion_filters = self._settings.get("deadline", {}).get("environment_inclusion_filters", [])
                exclusion_filters = self._settings.get("deadline", {}).get("environment_exclusion_filters", [])
                inclusion_list = self._settings.get("deadline", {}).get("environment_inclusion_list", [])
                exclusion_list = self._settings.get("deadline", {}).get("environment_exclusion_list", [])

                # Build the initial list of included keys. Includes all by default.
                filtered_environment_keys = []
                if inclusion_filters:
                    for inclusion_filter in inclusion_filters:
                        filtered = fnmatch.filter(os.environ.keys(), inclusion_filter)
                        filtered_environment_keys.extend(filtered)
                else:
                    filtered_environment_keys = os.environ.keys()

                # Now remove stuff which matches the exclusion filters
                excluded = set()
                if exclusion_filters:
                    for exclusion_filter in exclusion_filters:
                        filtered = fnmatch.filter(filtered_environment_keys, exclusion_filter)
                        excluded.update(filtered)

                # Also remove stuff which is explicitly excluded
                if exclusion_list:
                    excluded.update(exclusion_list)

                # Now add stuff which is explicitly included
                if inclusion_list:
                    filtered_environment_keys.extend(inclusion_list)

                # Now finally build the environment:
                environment_dict = { key: os.environ[key] for key in filtered_environment_keys if key not in excluded and key in os.environ }


            environment_dict.update(environment)

            # The Deadline web-service API must not reach the farm, or the Worker
            # imports it instead of its own "Deadline" module.
            if "PYTHONPATH" in environment_dict:
                environment_dict["PYTHONPATH"] = remove_deadline_api_from_path(environment_dict["PYTHONPATH"])

            # Add Environment variables.
            var_index = 0
            for key, value in list(environment_dict.items()):
                job_attrs['EnvironmentKeyValue%s' % var_index] = "%s=%s" % (key, value)
                var_index += 1

            # Only wolfkrow_run_task understands "--task_name", and it always gets a
            # JSON args file. Tasks without one (CommandLine) run another program
            # directly, which would be given an argument it doesn't know.
            task_name = task.task.__class__.__name__ if task_export.json_args_file else ""

            plugin_attrs = {
                "TaskName": task_name,
                "Executable": task_export.executable,
                "ExecutableArgs": " ".join(task_export.executable_args),
                "JsonArgsFile": task.json_args_file,
                "StartFrame": task_export.start_frame,
                "EndFrame": task_export.end_frame,
                "AdditionalArgs": " ".join(task_export.additional_args),
            }

            job = deadline.Jobs.SubmitJob(job_attrs, plugin_attrs)
            if isinstance(job, str):
                print("Failed to submit job. {}".format(job))
                self.failed_deadline_jobs[task_export.task.full_name] = job
                return None
            else:
                print("Job: {:<55} - {}".format(job.get("Props").get("Name"), job["_id"]))
                return job


        exported_tasks = self.export_tasks(
            export_type=export_type, 
            temp_dir=temp_dir, 
            deadline=True,
        )
        deadline_jobs = {}

        for task_name in self._job_order():
            tasks = []
            # The task graph does not deal with prefixes, so we need to get all
            # task exports which have this task_name (without prefix).
            # We will correct the task dependencies later depending on whether or
            # not inheritance is enabled.
            for task_export in exported_tasks.values():
                # Tasks in a group's job are submitted as part of it.
                if task_export.task.name == task_name and task_export.task.full_name not in self._group_of:
                    tasks.append(task_export)

            if len(tasks) == 0:
                logging.debug("Skipping Task '%s' because it was added as a dependency, but was never added to the TaskGraph." % task_name)
                continue

            for task in tasks:
                job_dependencies = []
                def add_dependency(dependency_name):
                    # If the dependency has no deadline_id, it means it was never actually added it to the task graph.
                    dependency = exported_tasks.get(dependency_name)
                    if dependency and dependency.deadline_id is not None and dependency.deadline_id not in job_dependencies:
                        job_dependencies.append(dependency.deadline_id)

                for dependency_name in task.task.dependencies:
                    if dependency_inheritance:
                        # If dependency inheritance is turned on, then we must look
                        # at all the exported tasks to see if the tasks name matches
                        # our dependency. This is for when multiple task graphs have
                        # been merged into a single task graph. There may be cases
                        # where we want tasks in our original task graph to depend on
                        # tasks in the merged task graph.
                        # Ex: A Plate Publish TaskGraph is merged with a Grade Publish,
                        #   TaskGraph and we want the plate quicktime generation to 
                        #   depend on the grade publish.
                        for exported_task_name in exported_tasks:
                            exported_task = exported_tasks[exported_task_name]
                            if exported_task.task.name == dependency_name:
                                add_dependency(exported_task_name)
                    else:
                        # If dependency inheritance is turned off, then we only want 
                        # tasks to depend on tasks with the same prefix as themselves.
                        # This will be useful in cases where multiple TaskGraphs of 
                        # the same workflow have been merged. In these cases we want
                        # the tasks to ignore the tasks from the other merged TaskGraphs.
                        # Ex: A Plate Publish task Graph is merged with another Plate
                        #   Publish task graph. In this case, we want the plate quicktime
                        #   generation to depend on its own plate generation task, but no
                        #   other plate generation tasks.
                        dependency_name = task.task.name_prefix + "_" + dependency_name
                        add_dependency(dependency_name)

                # If there are any external dependency ID's, add them to the job_dependencies list as well.
                if task.task.external_dependencies:
                    external_dependencies = task.task.external_dependencies.split(",")
                    job_dependencies.extend(external_dependencies)

                deadline_job = submit_task_to_deadline(
                    task, 
                    deadline, 
                    job_dependencies, 
                    batch_name=batch_name
                )
                if deadline_job:
                    deadline_jobs[task.task.full_name] = deadline_job
                    task.deadline_id = deadline_job["_id"]
                    # Tasks which depend on a task in a group's job wait for the job.
                    for member, group_name in self._group_of.items():
                        if group_name == task.task.full_name and member in exported_tasks:
                            exported_tasks[member].deadline_id = deadline_job["_id"]

        return deadline_jobs

    def execute_legacy(self):
        """ Executes the task graph.

            Note: Executes tasks in Topological order based on their dependencies. 
                This means the order of execution may vary for tasks not dependent 
                on one another.

            Note: This is a simple implementation of execute which results in asynchronous
                task execution on a single machine. Ideally there would be an implementation
                that will export each task, then dispatch the tasks to a render 
                farm for synchronous task execution where possible.

            Note: Marked as legacy because it naively assumes all tasks are capable 
                of being run in the same environment. Some tasks will require unique 
                execution environments. Such as a nuke render task might require 
                nuke to be importable. (Therefore needs to be run with "nuke -t ..."
                instead of "python ...")
        """

        self.validate_task_graph()
        
        results = {}
        taskExecutionOrder = networkx.topological_sort(self._graph)
        for task_name in taskExecutionOrder:
            task = self._tasks.get(task_name)
            # Due to how we handle dependencies it is possible that we have tasks in our task graph that never actually existed.
            if task is None:
                logging.debug("Skipping Task '%s' because it was added as a dependency, but was never added to the TaskGraph." % task_name)
                continue
            
            logging.info("Running task: %s" % task_name)

            #Determine if this task's dependencies have successfully completed. Otherwise skip it
            ready = True
            for dependencyName in task.dependencies:
                # If the dependency has no entry, it means it was never actually added it to the task graph.
                if results.get(dependencyName) is False:
                    ready = False
                    break
            
            if not ready:
                logging.warning("This task's dependencies failed to execute. Skipping task: '%s'" % task.full_name)
                continue

            #Run the task
            result = task()
            results[task.full_name] = result
            if result is False:
                logging.error("Task '%s' Failed. Will skip all dependant tasks." % task.full_name)
            else:
                logging.info("Task '%s' Successfully completed" % task.full_name)

