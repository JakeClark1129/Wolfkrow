# Loader

The loader is wolfkrows main entry point. After initialization, it allows you to parse Workflows into TaskGraphs, which can then be combined with other TaskGraphs and executed. 

# Initialization

The loader has many optional initialization options.
* config_file_paths: The path to the wolfkrow.yml configuration files to use. This overrides the WOLFKROW_CONFIG_SEARCH_PATHS environment variable.
* config_root: The directory of a layered config, which is used instead of config_file_paths. Overrides the WOLFKROW_CONFIG_ROOT environment variable. (See [layered_config.md](layered_config.md))
* config_context: Dictionary of layer key -> value, selecting which overrides of the layered config apply. Ex: `{"SHOW": "AVG", "USER": "jacob"}`. Read from the environment variables named after the layers if it isn't given.
* replacements: The additional replacements to use to resolve the task definitions in the wolfkrow.yml files. (Allows the use of "{key_name}" style strings in the wolfkrow.yml file.)
* sgtk: Add a sgtk Configuration instance to add support for SGTK. (Allows the use of "SGTKTEMPLATE<template_name>" style strings in the woflkrow.yml file.)
* temp_dir: Override the systems default temp directory. Used for writing temporary files during export + execution.

# Usage:

There are a few way's to use the Loader. They all revolve around creating Tasks using the passed in values from initialization.

The following methods are the main methods:

* parse_workflow: This is the primary method which parses a single workflow definition, and returns a TaskGraph containing all the Tasks configured in the workflow.
* tasks_from_task_names_list: This is a secondary method which does a similar thing to the parse_workflow method, but it requires you to pass in the task names yourself rather than reading them from the configuration file.

The `context` and `config_files` properties say which context was used, and which files were applied.

To update a tool that already uses the Loader to layered configs, see [integrating_tools.md](integrating_tools.md).

# Example Usage:

```
replacements = {
    "show": "foo"
    "sequence": "bar"
    "shot": "bar_9999"
}

loader = Loader(
    replacements=replacements,
)
task_graph = loader.parse_workflow("workflow_name")
```
