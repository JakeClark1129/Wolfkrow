import unittest

from wolfkrow.core.engine.resolver import Resolver


class TestOptionalGroups(unittest.TestCase):
    """Tests for square brackets in Resolver.resolve."""

    def setUp(self):
        """Makes a resolver with one replacement."""
        self.resolver = Resolver({"shot": "sh010"})

    def test_optional_group_with_value(self):
        """An optional group is kept, without its brackets, when its replacement exists."""
        self.assertEqual(self.resolver.resolve("plate[_{shot}]"), "plate_sh010")

    def test_optional_group_without_value(self):
        """An optional group is removed when its replacement is missing."""
        self.assertEqual(self.resolver.resolve("plate[_{missing}]"), "plate")

    def test_nuke_tcl_is_left_alone(self):
        """With parse_optional_groups=False, TCL brackets stay as they are."""
        value = "[frame]/[value wolfkrow_read.last]"
        self.assertEqual(self.resolver.resolve(value, parse_optional_groups=False), value)

    def test_nuke_tcl_with_replacement(self):
        """Replacements are still filled in next to TCL brackets."""
        value = "{shot} [frame] [value {missing}.first]"
        self.assertEqual(
            self.resolver.resolve(value, parse_optional_groups=False),
            "sh010 [frame] [value {missing}.first]",
        )

    def test_parse_optional_groups_off_in_dicts(self):
        """parse_optional_groups=False also applies inside dicts and lists."""
        value = {"label": ["[frame] {shot}"]}
        self.assertEqual(
            self.resolver.resolve(value, parse_optional_groups=False),
            {"label": ["[frame] sh010"]},
        )


if __name__ == "__main__":
    unittest.main()
