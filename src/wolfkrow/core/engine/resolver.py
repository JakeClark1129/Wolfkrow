from builtins import str
from builtins import range
from builtins import object
from collections import deque
from past.builtins import basestring

import copy
import datetime
import os
import platform
import re
import string

from string import Formatter

sg_type_conversion_map = {
    "number": int,
    "float": float,
    "entity": dict,
}


__schema_cache__ = {}

class WolfkrowFormatter(Formatter):
    def __init__(self, remove_unresolved_optionals=False, parse_optional_groups=True):
        """
        Args:
            parse_optional_groups (bool): Read "[...]" as an optional group,
                e.g. "plate[_{shot}]". When False, square brackets are plain text,
                e.g. Nuke TCL like "[frame]". Defaults to True.
            remove_unresolved_optionals (bool): Only used when
                parse_optional_groups is True. Removes an optional group when a
                replacement inside it is missing. When False, the group is kept with
                the missing "{name}" left in. Defaults to False.
        """
        super().__init__()
        self.remove_unresolved_optionals = remove_unresolved_optionals
        self.parse_optional_groups = parse_optional_groups

    def _vformat(self, format_string, args, kwargs, used_args, recursion_depth, auto_arg_index=0):
        """
            Overwrite the _vformat method of the Formatter class to allow for optional
            {} style replacements. If the replacement is not found in the replacements
            then it will simply be kept as is.
        """
        if recursion_depth < 0:
            raise ValueError('Max string recursion exceeded')
        group_stack = deque()
        current_group = []
        valid_group = True
        for literal_text, field_name, format_spec, conversion in \
                self.parse(format_string):

            # Without optional groups, square brackets are plain text.
            if not self.parse_optional_groups:
                if literal_text:
                    current_group.append(literal_text)
                literal_text = ""

            # Split the literal text on the ] character, and add the left to the current group, and the right to the result.
            if literal_text and "]" in literal_text:

                if not group_stack:
                    raise ValueError(f'Unmatched \']\' in format string "{format_string}"')

                values = literal_text.split("]")

                for value in values[:-1]:
                    current_group.append(value)
                    previous_group = current_group
                    previous_valid_group = valid_group

                    # Pop the previous group from the stack, and add the current group to it.
                    current_group, valid_group = group_stack.pop()

                    # If the previous group was valid, then add it to the current group.
                    if previous_valid_group:
                        current_group.extend(previous_group)

                    # we leave the last value after the last ] in the current 
                    # group, and continue processing the rest of the format string.
                    # This is because "]]_foo/[_" is a possible string.
                    # And we should never have "]_foo/[_]" because there should 
                    # always be a replacement within the optional brackets
                    literal_text = values[-1]

            # Split the literal text on the [ character, and add the left to the result, and the right to a new group.
            if literal_text and "[" in literal_text:

                values = literal_text.split("[")

                for value in values[:-1]:
                    # Add the current group, to the group stack.
                    current_group.append(value)
                    group_stack.append((current_group, valid_group))

                    # Initialize the new group
                    current_group = []
                    valid_group = True

                current_group.append(values[-1])


            # output the literal text
            elif literal_text:
                current_group.append(literal_text)

            # if there's a field, output it
            if field_name is not None:
                # this is some markup, find the object and do
                #  the formatting

                # handle arg indexing when empty field_names are given.
                if field_name == '':
                    if auto_arg_index is False:
                        raise ValueError('cannot switch from manual field '
                                         'specification to automatic field '
                                         'numbering')
                    field_name = str(auto_arg_index)
                    auto_arg_index += 1
                elif field_name.isdigit():
                    if auto_arg_index:
                        raise ValueError('cannot switch from manual field '
                                         'specification to automatic field '
                                         'numbering')
                    # disable auto arg incrementing, if it gets
                    # used later on, then an exception will be raised
                    auto_arg_index = False

                # given the field_name, find the object it references
                #  and the argument it came from

                # WOLFKROW CUSTOMIZATION: If the field_name is not found in the 
                # kwargs or args, then just return the original string
                try:
                    obj, arg_used = self.get_field(field_name, args, kwargs)
                except (KeyError, IndexError):
                    obj = "{" + field_name
                    if format_spec:
                        obj += ":" + format_spec
                    
                    if conversion:
                        obj += conversion

                    obj += "}"
                    current_group.append(obj)
                    # valid_group triggers the removal of fields within an optional 
                    # group. If we don't want to resolve optional fields, then we 
                    # can never set the valid_group to False, and so we will always
                    # keep the optional fields in the string.
                    if self.remove_unresolved_optionals:
                        valid_group = False
                    continue
                # WOLFKROW CUSTOMIZATION END

                used_args.add(arg_used)

                # do any conversion on the resulting object
                obj = self.convert_field(obj, conversion)

                # expand the format spec, if needed
                format_spec, auto_arg_index = self._vformat(
                    format_spec, args, kwargs,
                    used_args, recursion_depth-1,
                    auto_arg_index=auto_arg_index)

                # format the object and append to the result
                current_group.append(self.format_field(obj, format_spec))

        # Ensure there is nothing left in the group stack, otherwise we have an unmatched [ character.
        if group_stack:
            raise ValueError(f'Unmatched \'[\' in format string "{format_string}"')

        return ''.join(current_group), auto_arg_index

class Resolver(object):

    RESOLVER_TOKEN = "#resolver"
    SGTK_TEMPLATE_REGEX = "(SGTKTEMPLATE<)(.*?)(>)"
    DATETIME_REGEX = "(DATE<)(.*?)(>)"

    # We want to store the current time once, so that all date tokens are using the exact same time
    TIME = datetime.datetime.now()

    def __init__(self, 
        replacements, 
        search_paths=None, 
        path_swap_lookup=None, 
        sgtk=None, 
        sg=None, 
        resolver_token=RESOLVER_TOKEN
    ):
        """_summary_

        Args:
            replacements (dict): Dictionary of values to use as the replacements.

        Kwargs:
            search_paths (list): List of paths to use in place of the RESOLVER_TOKEN.
            path_swap_lookup (dict): Lookup dictionary for swapping paths between 
                different operating systems. Allows for different operating 
                systems to be used from submission to execution of a task.
            sgtk: Optional Shotgun toolkit instance to allow the use of templates.
        """
        self.path_swap_lookup = path_swap_lookup or {}
        self.sgtk = sgtk
        self.sg = sg
        self.resolver_token = resolver_token

        # Store a reference to the original replacements dict, so any updates are 
        # automatically updated here as well.
        self._replacements = replacements

        if not replacements:
            self._replacements = {}

        # We need to perform the os path swap before resolving the replacements 
        # because otherwise the prefix resolve will always fail because they won't
        # be searching for the correct paths.
        self.search_paths = [] 
        for search_path in search_paths or []:
            self.search_paths.append(self._os_path_swap(search_path))

        # TODO: We get lots of resolvers defined, and so we need to resolve all the
        #   same replacements many times... We should try to optimize this because 
        #   wolfkrow is noticeably slower than it should be.
        self.resolved_replacements = self.resolve_replacements(self._replacements)

    def refresh_replacements(self, replacements=None):
        """ Refreshes the replacements dict. This is useful if you want to update 
            the replacements dict and then refresh the resolved replacements.

            Should be called by the Task whenever it's replacements are updated.

        Kwargs:
            replacements (dict): *Optional* New dictionary of replacements to 
                use in place of the current replacements.
        """

        if replacements:
            self._replacements = replacements

        self.resolved_replacements = self.resolve_replacements(self._replacements)

    def resolve_replacements(self, replacements):
        """ Iterates through the replacements dict and resolves any replacements 
            that are within other replacements.

            NOTE: This is not a recursive function, so there is no risk of an infinite 
                replacements loop. eg: foo = "{bar}", bar = "{foo}". 
                If such a case exists, you will not get an error, the looped 
                replacement will simply not be resolved. The final unreplaced 
                replacement will change depending on the order that the replacements 
                are iterated through.
        """

        # First we copy the replacements so that we can modify them without affecting the original.
        replacements = copy.deepcopy(replacements)

        # For each replacement, we iterate through all other replacements and resolve it.
        for replacement in replacements:
            # Get the current replacement
            single_replacement = {replacement: replacements[replacement]}

            # Now iterate through all the other replacements and resolve it.
            for replacement_b in replacements:
                replacements[replacement_b] = self.resolve(
                    replacements[replacement_b], 
                    replacements=single_replacement,
                    remove_unresolved_optionals=False,
                )

        return replacements

    def resolve(self, value, replacements=None, remove_unresolved_optionals=True, parse_optional_groups=True):
        """
        Recurses into dicts + lists searching for {replacement_name} or
        @resolver tokens, replacing them with the corresponding value found in
        the replacements dict or path found on disk.

        NOTE: This function recursively iterates through a dictionary or list.
        Dictionaries or lists containing themselves will cause infinite
        recursion.

        Args:
            value (str, dict or list): An instance to do replacements for.
            replacements (dict): The replacements to use for replacing instead of the replacements assigned on this object.
            parse_optional_groups (bool): Read "[...]" as an optional group,
                e.g. "plate[_{shot}]". When False, square brackets are plain text,
                e.g. Nuke TCL like "[frame]". Defaults to True.
            remove_unresolved_optionals (bool): Only used when
                parse_optional_groups is True. Removes an optional group when a
                replacement inside it is missing. When False, the group is kept with
                the missing "{name}" left in. Defaults to True.
        """
        replaced_value = copy.copy(value)

        if isinstance(value, dict):
            for key, dict_value in list(value.items()):
                replaced_value[key] = self.resolve(
                    dict_value,
                    replacements=replacements,
                    remove_unresolved_optionals=remove_unresolved_optionals,
                    parse_optional_groups=parse_optional_groups,
                )

        elif isinstance(value, list):
            for index, list_value in list(enumerate(value)):
                replaced_value[index] = self.resolve(
                    list_value,
                    replacements=replacements,
                    remove_unresolved_optionals=remove_unresolved_optionals,
                    parse_optional_groups=parse_optional_groups,
                )

        elif isinstance(value, basestring):
            replaced_value = self._replace_replacements(
                value, 
                replacements=replacements, 
                remove_unresolved_optionals=remove_unresolved_optionals,
                parse_optional_groups=parse_optional_groups,
            )
            replaced_value = self._resolve_prefix(replaced_value, replacements=replacements)
            replaced_value = self._os_path_swap(replaced_value)

        return replaced_value

    def _resolve_prefix(self, path, replacements=None):
        """
        
        NOTE: This is called from the resolve method which will pass in ALL values 
            found in the wolfkrow task graph. Most of these will not be paths, 
            but this function is intended to only work for paths. The intention
            is that the user only adds the resolver token to a path value. Otherwise,
            this function will do nothing because it checks for paths on disk.

        Args:
            path (str): The path to try and call the resolver on.
            replacements (dict):  Dictionary of values to use as the replacements.
            resolver_token (str, optional): The token to search for at the start 
                of path. Defaults to the RESOLVER_TOKEN attribute.

        Returns:
            str: The resolved path.
        """
        # The resolver only resolves prefix values that start with the token.
        if not path.startswith(self.resolver_token):
            return path

        # Strip the resolver token from the path. Also strip the leading slash if present.
        path_postfix = path[len(self.resolver_token):]
        if path_postfix.startswith(os.path.sep) or path_postfix.startswith(os.path.altsep):
            path_postfix = path_postfix[1:]

        searched_paths = []
        for search_path in self.search_paths:
            resolved_path = os.path.join(search_path, path_postfix)

            # It's possible that the search_path variable has some replacements 
            # which have not been resolved yet, so we need to resolve the path 
            # again now.
            search_path = self._replace_replacements(resolved_path, replacements=replacements)

            searched_paths.append(search_path)
            # See if we resolved to a path that exists.
            if os.path.exists(search_path):
                return search_path

        # No valid path was found. Return the original path, and print a warning.
        print("Warning: Could not resolve path '{}'".format(path))
        print("Searched paths:")
        for searched_path in searched_paths:
            print("    {}".format(searched_path))

        return path

    def _replace_replacements(self, value, replacements=None, remove_unresolved_optionals=True, parse_optional_groups=True):
        """ Replaces {replacement_name} tokens with the corresponding value found
        in the replacements dict.

        NOTE: This method is used in a couple cases. One case is when resolving
            replacements within other replacements. In this case, we won't have
            all the replacements available yet, so we don't want to resolve optional
            replacements, becuase that will remove them from the string, so they
            arent still there later once we actually have all the replacements.

        
        Args:
            value (str): The string containing replacement tokens.

        Kwargs:
            replacements (dict, optional): A dictionary of replacement values. 
                If not provided, defaults to this resolvers replacements.
            parse_optional_groups (bool, optional): Read "[...]" as an optional group,
                e.g. "plate[_{shot}]". When False, square brackets are plain text,
                e.g. Nuke TCL like "[frame]". Defaults to True.
            remove_unresolved_optionals (bool, optional): Only used when
                parse_optional_groups is True. Removes an optional group when a
                replacement inside it is missing. When False, the group is kept with
                the missing "{name}" left in. Defaults to True.
        """
        # First, expand environment variables.
        # Doing this first allows us to set environment variables inside of a replacement
        # name which will allow for some neat use cases. Such as setting the name of the
        # replacement you want to use in the environment. IE: {$MY_REPLACEMENT_NAME_FROM_ENV}
        value = os.path.expandvars(value)

        # Next, replace any date tokens.
        date_regexp = self.DATETIME_REGEX
        matches = re.findall(date_regexp, value)
        for match in matches:
            date_format = match[1]
            sub = "DATE<{}>".format(date_format)
            try:
                date_value = self.TIME.strftime(date_format)
            except ValueError:
                print("Error: Could not format date with format: {}".format(date_format))
                print("See pythons's dattime documentation for valid date formats.")
                date_value = sub
            value = value.replace(sub, date_value)

        replacements = replacements or self.resolved_replacements

        # If there are no replacements passed in, then there is nothing left to do.
        # This is useful in cases where we don't have replacements, but still want to 
        # do environment variable  or date expansion.
        if replacements is None:
            return value

        # Replace the replacements following the regular string format syntax ("{name}").
        # Note: Replacing these replacements first, allows you to use a replacement 
        # in the name of a SGTK template.
        try:
            formatter = WolfkrowFormatter(
                remove_unresolved_optionals=remove_unresolved_optionals,
                parse_optional_groups=parse_optional_groups,
            )
            value = formatter.vformat(value, (), replacements)
        except:
            print("Replacements: {}".format(replacements))
            print("Error: Could not replace replacements in value: {}".format(value))

            raise

        # Check for SGTK templates defined in the config.
        regexp = self.SGTK_TEMPLATE_REGEX
        replace_str = "SGTKTEMPLATE<{}>"
        matches = re.findall(regexp, value)
        for match in matches:
            template_name = match[1]
            template_value = self._get_sgtk_template_value(template_name)
            if template_value:
                sub = replace_str.format(match[1])
                value = value.replace(sub, template_value)

        # Finally replace any extra environment variables which were added from the 
        # values of replaced replacements.
        value = os.path.expandvars(value)

        return value

    def _get_sgtk_template_value(self, template_name, replacements=None):
        """ Will attempt to find the given template name in the sgtk instace, and 
            then use the replacements dict as the fields to get the substituted
            template.
        """

        replacements = replacements or self.resolved_replacements

        if self.sgtk is None:
            # TODO: ERROR: Workflow builder initialized without sgtk instance, 
            # BUT sgtk templates found in workflow.
            return None

        template = self.sgtk.templates.get(template_name)
        if template is None:
            return None

        # Ensure that the replacements dict contains all the fields required for the template.
        missing_fields = template.missing_keys(replacements)
        if len(missing_fields) > 0:
            return None

        # Attempt to convert the fields to the correct type before calling 
        # apply_fields for the template.
        corrected_fields = {}

        for field in template.keys:
            if field in replacements:
                corrected_fields[field] = template.keys[field].value_from_str(str(replacements[field]))

        value = template.apply_fields(corrected_fields)
        return value

    def _os_path_swap(self, value):
        """ Perform path swapping based on the swap_paths dict. 

        This is helpful for running wolfkrow on different operating systems. There
        will occasionally be cases where you run wolfkrow on one operating system,
        but then execute the tasks on another operating system.

        The swap_paths dict allows you to specify paths for multiple operating
        systems and automatically swap between them based on he current operating
        system.

        NOTE: This just performs a blind string substitution. Meaning if any 
            swap paths accidentally appear in a string, they will be swapped 
            regardless of whether or not they are paths.

        Args:
            value (str): The value to swap the paths in.
        """

        if not self.path_swap_lookup:
            return value

        system = platform.system().lower()
        for swap_path in self.path_swap_lookup:
            # We use the first path in the list of paths for the current OS.
            # This is important so that the user can configure a consistent 
            # default which paths get mapped to.
            current_os_path_options = self.path_swap_lookup[swap_path][system]

            # Only perform the swap if the root path is not already a valid path 
            # for this OS
            if swap_path not in current_os_path_options and swap_path in value:
                default_os_path = current_os_path_options[0]
                value = value.replace(swap_path, default_os_path)

        return value

    def process_sg_fields(self, entity_type, fields):
        """ Process SG fields to ensure they are in the correct format for the shotgun api.

            Args:
                fields (dict): The fields to process

            Returns:
                dict: The processed fields
        """

        processed_fields = {}

        for field in fields:
            field_value = self._process_sg_field(entity_type, field, fields[field])
            processed_fields[field] = field_value

        return processed_fields

    def process_sg_filters(self, entity_type, filters):
        """ Process SG filters to ensure they are in the correct format for the shotgun api.

            Args:
                filters (list): The filters to process

            Returns:
                list: The processed filters
        """

        processed_filters = copy.copy(filters)

        self._process_sg_filters(entity_type, processed_filters)

        return processed_filters

    def _process_sg_filters(self, entity_type, filters):

        # Check if were using complex filters, which have a different format. If so, we process those differently.
        if isinstance(filters, dict):
            nested_filters = filters.get("filters")
            if not nested_filters:
                raise ValueError("Filters must be a list, or complex filter dict. See SG filter-syntax documentation for more details.")
            self._process_sg_filters(entity_type, nested_filters)
            return

        for filter in filters:
            # Complex filters can be nested, into a list of filters
            if isinstance(filter, dict):
                self._process_sg_filters(entity_type, filter)
            elif isinstance(filter, list):
                if len(filter) != 3:
                    raise ValueError("Filter lists must have exactly 3 elements. See SG filter-syntax documentation for more details.")
                
                key, operator, value = filter
                # If the key is using field drilling, then we need to extract the entity type from the key.
                # Ex: field_name.Type.sub_field_name
                # We need to extract the drilled entity type to retireve the correct schema, and then the sub field name to determine the correct data type for the value.
                if "." in key:
                    type, field = key.split(".")[-2:]
                else:
                    type = entity_type
                    field = key
    
                value = self._process_sg_field(type, field, value)
                filter[2] = value

    def _process_sg_field(self, entity_type, field, field_value):
        """ Process a single SG field to ensure it is in the correct format for the shotgun api.

            Args:
                field (str): The name of the field to process

        """

        from wolfkrow.core.tasks.task import TaskAttribute

        # If we can't resolve the schema, then there is no processing to do
        entity_schema = self._get_schema(entity_type)
        if not entity_schema:
            print("Warning: Could not resolve schema for entity type: {}".format(entity_type))
            return field_value

        sg_schema_type = entity_schema.get(field, {}).get("data_type", {}).get("value")
        python_schema_type = sg_type_conversion_map.get(sg_schema_type)

        # If our field is not the same type that the SG Scheme expects, then let's convert it.
        if python_schema_type and not isinstance(field_value, python_schema_type):
            field_value = TaskAttribute.convert_to_type(field_value, python_schema_type)

        # For Entities we check for the ID field and convert it to an int.
        if sg_schema_type == "entity" and isinstance(field_value, dict):
            field_value = field_value.copy() # Copy the dict so we don't modify the original

            id = field_value.get("id")
            if id:
                try:
                    field_value["id"] = int(id)
                except ValueError:
                    print("Warning: Could not convert ID to int: {}".format(id))

        elif sg_schema_type == "url" and isinstance(field_value, dict):
            field_value = field_value.copy() # Copy the dict so we don't modify the original

            # SG has a bug on Windows where backslashes MUST be used for the 
            # drive letter, or it doubles up on the drive letter.
            # Autodesk internal Ticket number to reference to follow up on this issue:
            #   SG-4373
            windows_path_regex = "[a-zA-Z]:/"
            for key in field_value:
                if key == "local_path" or key == "local_path_windows":
                    if re.match(windows_path_regex, field_value[key]):
                        print("Warning: Detected Windows Drive Letter path in field '{}'. ".format(field))
                        print("    Converting slashes to backslashes.")
                        print("    This is required due to a bug in Shotgun")
                        field_value[key] = field_value[key].replace("/", "\\")

        return field_value

    def _get_schema(self, entity_type):
        """ Gets the schema for a given entity type, and caches it for future use.

            Args:
                entity_type (str): The entity type to get the schema for.
            Returns:
                dict: The schema for the given entity type.
        """
        global __schema_cache__
        if entity_type in __schema_cache__:
            return __schema_cache__[entity_type]

        if self.sg:
            schema = self.sg.schema_field_read(entity_type)
            __schema_cache__[entity_type] = schema
            return schema

        return None
