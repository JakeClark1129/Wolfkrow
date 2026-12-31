""" Tests for context layer value sources. """
import os
import shutil
import sys
import tempfile
import types
import unittest

from wolfkrow.config import LayeredConfig, Schema, merge
from wolfkrow.config.values import source_values


class TestValueSources(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.shows = os.path.join(self.root, "shows")
        for path in [
            "AVG/sequences/RND/RND_010",
            "AVG/sequences/RND/RND_020",
            "AVG/sequences/RND/_old",
            "AVG/sequences/ABC/ABC_010",
            "XMEN/sequences/TST/TST_010",
            "_template/sequences",
            "bad,name",
        ]:
            os.makedirs(os.path.join(self.shows, path))
        open(os.path.join(self.shows, "README.txt"), "w").close()
        os.environ["WOLFKROW_TEST_SHOWS"] = self.shows

    def tearDown(self):
        shutil.rmtree(self.root)

    def test_static_list(self):
        self.assertEqual(source_values(["Nuke", "Maya", "Nuke"], "APP", {}), ["Nuke", "Maya"])

    def test_path(self):
        spec = {"path": "$WOLFKROW_TEST_SHOWS/*", "exclude": ["_*"]}
        # Files and invalid values ("bad,name") are skipped.
        self.assertEqual(sorted(source_values(spec, "SHOW", {})), ["AVG", "XMEN"])

    def test_path_uses_context(self):
        spec = {"path": "$WOLFKROW_TEST_SHOWS/{SHOW}/sequences/{SEQUENCE}/*", "match": "^[A-Z]+_[0-9]+$"}
        values = source_values(spec, "SHOT", {"SHOW": "AVG", "SEQUENCE": "RND"})
        self.assertEqual(sorted(values), ["RND_010", "RND_020"])
        # Not enough of the context is selected yet.
        self.assertEqual(source_values(spec, "SHOT", {"SHOW": "AVG"}), [])

    def test_several_paths(self):
        """ Ex: One layer for both sequences and assets. """
        os.makedirs(os.path.join(self.shows, "AVG/assets/props/robot"))
        os.makedirs(os.path.join(self.shows, "AVG/assets/_old"))
        spec = {
            "path": ["$WOLFKROW_TEST_SHOWS/{SHOW}/sequences/*", "$WOLFKROW_TEST_SHOWS/{SHOW}/assets/*"],
            "exclude": ["_*"],
        }
        self.assertEqual(sorted(source_values(spec, "FOLDER", {"SHOW": "AVG"})), ["ABC", "RND", "props"])
        # A show without assets.
        self.assertEqual(source_values(spec, "FOLDER", {"SHOW": "XMEN"}), ["TST"])
        self.assertEqual(source_values(spec, "FOLDER", {}), [])

    def test_python(self):
        module = types.ModuleType("wolfkrow_test_values")
        module.list_users = lambda layer_key, context: ["jacob", "tom", layer_key]
        sys.modules["wolfkrow_test_values"] = module
        try:
            self.assertEqual(
                source_values({"python": "wolfkrow_test_values:list_users"}, "USER", {}),
                ["jacob", "tom", "USER"],
            )
        finally:
            del sys.modules["wolfkrow_test_values"]

    def test_failures_produce_no_values(self):
        with self.assertLogs(level="WARNING"):
            self.assertEqual(source_values({"python": "does_not_exist:nothing"}, "USER", {}), [])
        self.assertEqual(source_values({"path": "/does/not/exist/*"}, "SHOW", {}), [])

    def test_suggested_values(self):
        schema = Schema.from_dict({"groups": [
            {"name": "Show", "layers": [
                {"key": "SHOW", "values": {"path": "$WOLFKROW_TEST_SHOWS/*", "exclude": ["_*"]}},
                {"key": "SEQUENCE", "values": {"path": "$WOLFKROW_TEST_SHOWS/{SHOW}/sequences/*"}},
                {"key": "SHOT", "values": {"path": "$WOLFKROW_TEST_SHOWS/{SHOW}/sequences/{SEQUENCE}/*",
                    "exclude": ["_*"]}, "strict": True},
            ]},
            {"name": "User", "layers": ["USER"]},
        ]})
        layered = LayeredConfig.create(os.path.join(self.root, "config"), schema, {"tasks": {}})

        # An override that exists for a user, and for a show that isn't on disk.
        for values in ({"USER": "Jacob.Clark"}, {"SHOW": "OLDSHOW"}):
            context = schema.context(values)
            layered.save(context, {"tasks": {"a": {"task_type": "FileCopy"}}})

        base = schema.base_context()
        users = layered.suggested_values(base, "User", 0)
        self.assertEqual([(s.value, s.has_config, s.from_source) for s in users], [("Jacob.Clark", True, False)])

        shows = layered.suggested_values(base, "Show", 0)
        self.assertEqual([(s.value, s.has_config, s.from_source) for s in shows], [
            ("AVG", False, True),
            ("OLDSHOW", True, False),
            ("XMEN", False, True),
        ])

        context = schema.context(SHOW="AVG", SEQUENCE="RND")
        shots = [s.value for s in layered.suggested_values(context, "Show", 2)]
        self.assertEqual(shots, ["RND_010", "RND_020"])

        # The source for a layer ignores the deeper layers of its own group.
        sequences = [s.value for s in layered.suggested_values(context, "Show", 1)]
        self.assertEqual(sequences, ["ABC", "RND"])

        # Strict layers only accept values from their source.
        self.assertTrue(layered.is_allowed_value(context, "Show", 2, "RND_010"))
        self.assertFalse(layered.is_allowed_value(context, "Show", 2, "RND_999"))
        self.assertTrue(layered.is_allowed_value(context, "User", 0, "anyone"))

    def test_override_status_depends_on_selection(self):
        """ Values are marked by whether an override exists for exactly the
        current selection, not just anywhere.
        """
        schema = Schema.from_dict({"groups": [
            {"name": "Show", "layers": ["SHOW", "SEQUENCE", "SHOT"]},
            {"name": "User", "layers": ["USER"]},
        ]})
        layered = LayeredConfig.create(os.path.join(self.root, "config"), schema, {"tasks": {}})
        for values in (
            {"SHOW": "AVG", "SEQUENCE": "RND", "SHOT": "RND_010", "USER": "jacob"},
            {"USER": "tom"},
        ):
            layered.save(schema.context(values), {"tasks": {"a": {"task_type": "FileCopy"}}})

        def status(group, depth, **values):
            suggestions = layered.suggested_values(schema.context(values), group, depth)
            return {s.value: s.status for s in suggestions}

        shot = dict(SHOW="AVG", SEQUENCE="RND", SHOT="RND_010")
        self.assertEqual(status("User", 0, **shot), {"jacob": "exact", "tom": "elsewhere"})
        self.assertEqual(status("User", 0, SHOW="AVG"), {"jacob": "inside", "tom": "elsewhere"})
        self.assertEqual(status("User", 0, SHOW="AVG", SEQUENCE="RND", SHOT="RND_020"),
            {"jacob": "elsewhere", "tom": "elsewhere"})
        self.assertEqual(status("User", 0), {"jacob": "inside", "tom": "exact"})

        # The shot has no override of its own, only one combined with a user.
        self.assertEqual(status("Show", 2, SHOW="AVG", SEQUENCE="RND"), {"RND_010": "inside"})
        self.assertEqual(status("Show", 2, SHOW="AVG", SEQUENCE="RND", USER="jacob"), {"RND_010": "exact"})

    def test_changed_paths(self):
        patch = {"tasks": {
            "a": {"x": {"$original": 1, "$updated": 2}, "y": 3},
            "b": {"$updated": {"task_type": "FileCopy"}},
            "c": {"$original": {}, "$removed": True},
        }}
        self.assertEqual(merge.changed_paths(patch), [
            (("tasks", "a", "x"), "changed"),
            (("tasks", "a", "y"), "changed"),
            (("tasks", "b"), "added"),
            (("tasks", "c"), "removed"),
        ])

    def test_schema_round_trip(self):
        data = {"groups": [{"name": "App", "layers": [
            {"key": "APP", "label": "App", "values": ["Nuke"], "strict": True}]}]}
        schema = Schema.from_dict(data)
        self.assertEqual(Schema.from_dict(schema.to_dict()).group("App").layers[0].values, ["Nuke"])
        self.assertTrue(Schema.from_dict(schema.to_dict()).group("App").layers[0].strict)


if __name__ == "__main__":
    unittest.main()
