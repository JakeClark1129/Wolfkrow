from __future__ import print_function
import os
import unittest

from wolfkrow.core import sequence_utils
from wolfkrow.core.tasks import ayon_task
from wolfkrow.core.tasks.ayon_create_product import AyonCreateProduct
from wolfkrow.core.tasks.ayon_create_representation import AyonCreateRepresentation
from wolfkrow.core.tasks.ayon_create_version import AyonCreateVersion
from wolfkrow.core.tasks.ayon_update_version import AyonUpdateVersion
from wolfkrow.core.tasks.ayon_upload_reviewable import AyonUploadReviewable
from wolfkrow.core.tasks.task_exceptions import TaskException, TaskValidationException

from .wolfkrow_testcase import WolfkrowTestCase


class FakeAyon(object):
    """ Stands in for an ayon_api connection. Records the calls made to it.
    """

    def __init__(self):
        self.products = {}
        self.versions = {}
        self.representations = {}
        self.reviewables = []
        self.calls = []

    def get_product_by_name(self, project_name, product_name, folder_id):
        for product in self.products.values():
            if product["name"] == product_name and product["folderId"] == folder_id:
                return product
        return None

    def get_product_by_id(self, project_name, product_id):
        return self.products.get(product_id)

    def create_product(self, project_name, name, product_type, folder_id, **kwargs):
        product_id = kwargs.get("product_id") or "p{}".format(len(self.products) + 1)
        self.products[product_id] = {"id": product_id, "name": name, "folderId": folder_id,
                                     "productType": product_type}
        self.calls.append(("create_product", name, kwargs))
        return product_id

    def get_project(self, project_name):
        return {"name": project_name, "code": "TST"}

    def get_folder_by_id(self, project_name, folder_id):
        return {"id": folder_id, "name": "sh010", "folderType": "Shot",
                "path": "/sequences/sq010/sh010"}

    def get_task_by_id(self, project_name, task_id):
        return {"id": task_id, "name": "comp", "taskType": "Compositing"}

    def get_version_by_id(self, project_name, version_id):
        return self.versions.get(version_id)

    def create_version(self, project_name, version, product_id, **kwargs):
        version_id = kwargs.get("version_id") or "v{}".format(len(self.versions) + 1)
        self.versions[version_id] = {"id": version_id, "version": version, "productId": product_id}
        self.calls.append(("create_version", version, product_id, kwargs))
        return version_id

    def update_version(self, project_name, version_id, **kwargs):
        self.calls.append(("update_version", version_id, kwargs))

    def update_representation(self, project_name, representation_id, **kwargs):
        self.calls.append(("update_representation", representation_id, kwargs))

    def get_representation_by_id(self, project_name, representation_id):
        return self.representations.get(representation_id)

    def get_representation_by_name(self, project_name, representation_name, version_id):
        for representation in self.representations.values():
            same_name = representation["name"].lower() == representation_name.lower()
            if same_name and representation["versionId"] == version_id:
                return representation
        return None

    def create_representation(self, project_name, name, version_id, **kwargs):
        representation_id = kwargs.get("representation_id") or "r1"
        self.representations[representation_id] = {
            "id": representation_id, "name": name, "versionId": version_id
        }
        self.calls.append(("create_representation", name, version_id, kwargs))
        return representation_id


    def get_version_reviewables(self, project_name, version_id):
        return {"id": version_id, "reviewables": [
            reviewable for reviewable in self.reviewables if reviewable["versionId"] == version_id
        ]}

    def delete_activity(self, project_name, activity_id):
        self.reviewables = [r for r in self.reviewables if r["activityId"] != activity_id]
        self.calls.append(("delete_activity", activity_id))

    def upload_reviewable(self, project_name, version_id, filepath, label=None):
        activity_id = "a{}".format(len(self.calls) + 1)
        self.reviewables.append({"activityId": activity_id, "versionId": version_id,
                                 "filename": os.path.basename(filepath), "label": label})
        self.calls.append(("upload_reviewable", version_id, os.path.basename(filepath)))


def make_task(task_class, fake, **kwargs):
    """ Creates a task that uses the fake connection.
    """
    task = task_class(project_name="test_project", **kwargs)
    task._ayon = fake
    return task


class TestAyonHelpers(unittest.TestCase):

    def test_expand_frames(self):
        self.assertEqual(sequence_utils.expand_frames("/a/b.exr"), ["/a/b.exr"])
        self.assertEqual(
            sequence_utils.expand_frames("/a/b.####.exr", 9, 10),
            ["/a/b.0009.exr", "/a/b.0010.exr"]
        )
        self.assertEqual(sequence_utils.expand_frames("/a/b.%03d.exr", 1, 1), ["/a/b.001.exr"])
        with self.assertRaises(TaskException):
            sequence_utils.expand_frames("/a/b.####.exr")

    def test_frame_path(self):
        self.assertEqual(sequence_utils.frame_path("/a/b.%04d.exr", 12), "/a/b.0012.exr")
        self.assertEqual(sequence_utils.frame_path("/a/b.%d.exr", 12), "/a/b.12.exr")
        self.assertEqual(sequence_utils.frame_path("/a/b.##.exr", 7), "/a/b.07.exr")
        self.assertEqual(sequence_utils.frame_path("/a/b.exr", 7), "/a/b.exr")
        self.assertTrue(sequence_utils.is_sequence("/a/b.%04d.exr"))
        self.assertFalse(sequence_utils.is_sequence("/a/b.exr"))

    def test_make_rootless(self):
        roots = {"work": "X:/"}
        self.assertEqual(ayon_task.make_rootless("X:\\show\\a.exr", roots), "{root[work]}/show/a.exr")
        self.assertEqual(ayon_task.make_rootless("x:/show/a.exr", roots), "{root[work]}/show/a.exr")
        self.assertEqual(ayon_task.make_rootless("C:/temp/a.exr", roots), "C:/temp/a.exr")

    def test_connection_needs_server(self):
        old = {key: os.environ.pop(key, None) for key in ("AYON_SERVER_URL", "AYON_API_KEY")}
        try:
            task = AyonUpdateVersion(project_name="p", version_id="v", status="Done")
            with self.assertRaises(TaskException):
                task.ayon
            task = AyonUpdateVersion(project_name="p", version_id="v", status="Done",
                                     ayon_api_key="key")
            with self.assertRaises(TaskException):
                task.ayon
        finally:
            for key, value in old.items():
                if value is not None:
                    os.environ[key] = value


class TestAyonTasks(WolfkrowTestCase):

    def test_create_product_and_version(self):
        fake = FakeAyon()

        product_task = make_task(AyonCreateProduct, fake, folder_id="f1",
                                 product_name="plateOriginal", product_type="plate",
                                 product_id="e" * 32)
        self.assertEqual(product_task.run(), 0)
        # Running again leaves the existing product alone.
        self.assertEqual(product_task.run(), 0)
        self.assertEqual(len(fake.products), 1)

        version_task = make_task(AyonCreateVersion, fake, product_id="e" * 32,
                                 version_number=3, version_id="a" * 32,
                                 status="In progress")
        version_task.validate()
        self.assertEqual(version_task.run(), 0)
        self.assertEqual(fake.versions["a" * 32]["productId"], "e" * 32)
        # Running again updates the existing version instead of creating one.
        self.assertEqual(version_task.run(), 0)
        self.assertEqual(len(fake.versions), 1)
        call, version_id, kwargs = fake.calls[-1]
        self.assertEqual((call, version_id), ("update_version", "a" * 32))
        self.assertEqual(kwargs["status"], "In progress")
        self.assertNotIn("task_id", kwargs)

    def test_reused_ids_are_errors(self):
        fake = FakeAyon()
        make_task(AyonCreateProduct, fake, folder_id="f1", product_name="plate",
                  product_type="plate", product_id="b" * 32).run()

        # A new product name with an id that's already taken.
        task = make_task(AyonCreateProduct, fake, folder_id="f1", product_name="plateOriginal",
                         product_type="plate", product_id="b" * 32)
        with self.assertRaises(TaskException):
            task.run()

        make_task(AyonCreateVersion, fake, product_id="b" * 32, version_number=1,
                  version_id="c" * 32).run()

        # A different version number with an id that's already taken.
        task = make_task(AyonCreateVersion, fake, product_id="b" * 32, version_number=2,
                         version_id="c" * 32)
        with self.assertRaises(TaskException):
            task.run()

        fake.create_representation("p", "exr", "c" * 32, representation_id="d" * 32)

        # A different representation name with an id that's already taken.
        task = make_task(AyonCreateRepresentation, fake, version_id="c" * 32,
                         representation_name="mov", path="/a.mov",
                         representation_id="d" * 32, roots={})
        with self.assertRaises(TaskException):
            task.run()

    def test_create_version_needs_product(self):
        task = make_task(AyonCreateVersion, FakeAyon(), version_number=1)
        with self.assertRaises(TaskValidationException):
            task.validate()

    def make_fake_with_version(self):
        """ Returns a fake connection with product "p1" and version "v1" on it.
        """
        fake = FakeAyon()
        fake.create_product("p", "plate_el13", "plate", "f1", product_id="p1")
        fake.create_version("p", 2, "p1", version_id="v1")
        return fake

    def test_create_representation(self):
        sequence = self.get_test_data_file(os.path.join("sequences", "test.%03d.tst"))
        fake = self.make_fake_with_version()
        task = make_task(AyonCreateRepresentation, fake, version_id="v1",
                         representation_name="original_exr", path=sequence,
                         start_frame=4, end_frame=6,
                         roots={"work": os.path.dirname(sequence)})
        self.assertEqual(task.run(), 0)

        _call, name, version_id, kwargs = fake.calls[-1]
        self.assertEqual(name, "original_exr")
        self.assertEqual(len(kwargs["files"]), 3)
        self.assertEqual(kwargs["files"][0]["path"], "{root[work]}/test.004.tst")
        self.assertEqual(kwargs["attrib"]["path"], "{root[work]}/test.%03d.tst")

        # What AYON's loaders need to find the files.
        self.assertEqual(kwargs["attrib"]["template"], "{root[work]}/test.{frame}.tst")
        context = kwargs["data"]["context"]
        self.assertEqual(context["frame"], "004")
        self.assertEqual(context["ext"], "tst")
        self.assertEqual(context["representation"], "original_exr")
        self.assertEqual(context["version"], 2)
        self.assertEqual(context["product"], {"name": "plate_el13", "type": "plate"})
        self.assertEqual(context["folder"], {"name": "sh010", "type": "Shot"})
        self.assertEqual(context["hierarchy"], "sequences/sq010")
        self.assertEqual(context["project"], {"name": "test_project", "code": "TST"})
        self.assertNotIn("task", context)

        # Running again, still without a representation_id, finds the
        # representation by name and updates its files.
        self.assertEqual(task.run(), 0)
        call, representation_id, kwargs = fake.calls[-1]
        self.assertEqual((call, representation_id), ("update_representation", "r1"))
        self.assertEqual(len(kwargs["files"]), 3)
        self.assertEqual(len(fake.representations), 1)

    def test_create_representation_single_file_context(self):
        sequence = self.get_test_data_file(os.path.join("sequences", "test.%03d.tst"))
        single_file = sequence.replace("%03d", "004")
        fake = self.make_fake_with_version()
        fake.versions["v1"]["taskId"] = "t1"
        task = make_task(AyonCreateRepresentation, fake, version_id="v1",
                         representation_name="tst", path=single_file,
                         roots={"work": os.path.dirname(single_file)},
                         data={"context": {"output": "main"}})
        self.assertEqual(task.run(), 0)

        _call, _name, _version_id, kwargs = fake.calls[-1]
        # A single file has no frame.
        self.assertEqual(kwargs["attrib"]["template"], "{root[work]}/test.004.tst")
        context = kwargs["data"]["context"]
        self.assertNotIn("frame", context)
        self.assertEqual(context["task"], {"name": "comp", "type": "Compositing"})
        # Values passed in data["context"] are kept.
        self.assertEqual(context["output"], "main")

    def test_create_representation_missing_file(self):
        task = make_task(AyonCreateRepresentation, FakeAyon(), version_id="v1",
                         representation_name="exr", path="/does/not/exist.exr",
                         roots={"work": "/does"})
        with self.assertRaises(TaskException):
            task.run()

    def test_update_version(self):
        fake = FakeAyon()
        task = make_task(AyonUpdateVersion, fake, version_id="v1", status="Pending review")
        task.validate()
        self.assertEqual(task.run(), 0)
        self.assertEqual(fake.calls[-1][2]["status"], "Pending review")

        with self.assertRaises(TaskValidationException):
            make_task(AyonUpdateVersion, fake, version_id="v1").validate()

    def make_movie(self, name):
        path = os.path.join("./test_temp", name)
        with open(path, "w") as movie:
            movie.write("movie")
        return path

    def test_upload_reviewable_replaces_same_name(self):
        fake = FakeAyon()
        fake.reviewables = [
            {"activityId": "old", "versionId": "v1", "filename": "sh010_comp_v003.mov", "label": None},
            {"activityId": "other", "versionId": "v1", "filename": "sh010_comp_v003_clean.mov", "label": None},
            {"activityId": "elsewhere", "versionId": "v2", "filename": "sh010_comp_v003.mov", "label": None},
        ]
        path = self.make_movie("sh010_comp_v003.mov")
        task = make_task(AyonUploadReviewable, fake, version_id="v1", path=path)
        self.assertEqual(task.run(), 0)

        # The old one is deleted before the new one is uploaded.
        self.assertEqual([call[0] for call in fake.calls], ["delete_activity", "upload_reviewable"])
        self.assertEqual(fake.calls[0][1], "old")
        names = sorted((r["versionId"], r["filename"]) for r in fake.reviewables)
        self.assertEqual(names, [
            ("v1", "sh010_comp_v003.mov"),
            ("v1", "sh010_comp_v003_clean.mov"),
            ("v2", "sh010_comp_v003.mov"),
        ])

    def test_upload_reviewable_first_upload(self):
        fake = FakeAyon()
        path = self.make_movie("sh010_comp_v003.mov")
        task = make_task(AyonUploadReviewable, fake, version_id="v1", path=path)
        self.assertEqual(task.run(), 0)
        self.assertEqual([call[0] for call in fake.calls], ["upload_reviewable"])


if __name__ == "__main__":
    unittest.main()
