""" Submits Deadline jobs with deadlinecommand.

Used when the Deadline Web Service can't be reached, e.g. from farm machines on
a network the Web Service doesn't accept connections from. deadlinecommand is
installed with the Deadline Client and uses the machine's own connection to the
Deadline repository, so it doesn't need the Web Service, or a login for it.

DeadlineCommandConnection has the same interface as the Web Service's
Deadline.DeadlineConnect.DeadlineCon for submitting jobs
(connection.Jobs.SubmitJob), so TaskGraph.execute_deadline can use either.
"""
import io
import logging
import os
import subprocess
import tempfile

# Stops a console window opening for each job on Windows.
CREATE_NO_WINDOW = 0x08000000


def find_deadline_command(setting=None):
    """ Returns the deadlinecommand executable to run.

    Looks, in order, at:
        1. The "deadline_command" setting, with environment variables expanded.
        2. deadlinecommand in DEADLINE_PATH, which Deadline's installer sets.
        3. deadlinecommand on PATH.

    Args:
        setting (str): The "deadline_command" setting. Optional.

    Returns:
        str: The executable.
    """
    if setting:
        return os.path.expandvars(setting)

    deadline_path = os.environ.get("DEADLINE_PATH")
    if deadline_path:
        return os.path.join(deadline_path, "deadlinecommand")

    return "deadlinecommand"


def write_info_file(info):
    """ Writes a Deadline job or plugin info file, as "Key=Value" lines.

    Lists are written comma separated, e.g. LimitGroups. None is written as an
    empty value, as the Web Service does, so the key still exists: the
    WolfkrowTask plugin reads keys such as StartFrame even when they are empty.

    Args:
        info (dict): The job or plugin info.

    Returns:
        str: The path of the file. The caller deletes it.
    """
    handle, path = tempfile.mkstemp(prefix="wolfkrow_", suffix=".job")
    os.close(handle)

    with io.open(path, "w", encoding="utf-8") as info_file:
        for key, value in info.items():
            if value is None:
                value = ""
            elif isinstance(value, (list, tuple)):
                value = ",".join(str(item) for item in value)
            info_file.write(u"{}={}\n".format(key, value))

    return path


class DeadlineCommandJobs(object):
    """ Submits jobs with deadlinecommand, like DeadlineCon's Jobs.
    """

    def __init__(self, executable):
        """ Initializes DeadlineCommandJobs.

        Args:
            executable (str): The deadlinecommand executable.
        """
        self.executable = executable

    def SubmitJob(self, job_info, plugin_info):
        """ Submits a job, like DeadlineCon's Jobs.SubmitJob.

        Args:
            job_info (dict): The job info, e.g. {"Name": ..., "Plugin": ...}.
            plugin_info (dict): The plugin info.

        Returns:
            dict or str: The job, as {"_id": <job id>, "Props": {"Name": <name>}},
                or an error message if the job wasn't submitted.
        """
        job_file = write_info_file(job_info)
        plugin_file = write_info_file(plugin_info)

        creation_flags = CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            process = subprocess.Popen(
                [self.executable, job_file, plugin_file],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                creationflags=creation_flags,
            )
            output = process.communicate()[0]
        except OSError as error:
            return "Couldn't run deadlinecommand ({}): {}".format(self.executable, error)
        finally:
            os.remove(job_file)
            os.remove(plugin_file)

        if isinstance(output, bytes):
            output = output.decode("utf-8", "replace")

        for line in output.splitlines():
            line = line.strip()
            if line.startswith("JobID="):
                job_id = line[len("JobID="):]
                return {"_id": job_id, "Props": {"Name": job_info.get("Name", "")}}

        logging.debug("deadlinecommand output:\n%s", output)
        return "deadlinecommand didn't submit the job:\n{}".format(output.strip())


class DeadlineCommandConnection(object):
    """ Submits jobs with deadlinecommand, in place of the Web Service's DeadlineCon.

    Only Jobs.SubmitJob is supported, which is all TaskGraph.execute_deadline uses.
    """

    def __init__(self, executable):
        """ Initializes DeadlineCommandConnection.

        Args:
            executable (str): The deadlinecommand executable, see find_deadline_command.
        """
        self.executable = executable
        self.Jobs = DeadlineCommandJobs(executable)
