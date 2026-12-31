# AYON Tasks

Tasks that create and update entities in [AYON](https://ayon.ynput.io). They need the `ayon_api` package (ayon-python-api) wherever they run.

AYON stores publishes in this order:

```
Folder (e.g. a shot)
└── Product         e.g. "plateOriginal"
    └── Version     e.g. v003
        └── Representation   e.g. "exr", "h264_mov"
```

| Task | What it does |
|---|---|
| AyonCreateProduct | Makes sure a product exists on a folder, creating it if needed. |
| AyonCreateVersion | Creates a version of a product. |
| AyonCreateRepresentation | Registers files (a file or image sequence) on a version. |
| AyonUpdateVersion | Changes a version's status, attributes or data. |
| AyonUploadReviewable | Uploads a review movie to a version. |

# Connecting to AYON

By default the tasks use the standard `AYON_SERVER_URL` and `AYON_API_KEY` environment variables. `ayon_api` reads them itself, so on machines where they are set (e.g. the render workers) nothing needs configuring.

The `ayon_server_url` and `ayon_api_key` TaskAttributes can be set instead, e.g. from replacements. They are written into the exported task, so an API key set this way ends up in the job's files. Prefer the environment variables where you can.

# Passing ids between tasks

The simplest way is to connect them. The ids are outputs of the create tasks, which are only known once they have run, and are passed on at runtime (See [task_io.md](../task_io.md)). This also passes on the right id when the product already exists:

```yaml
  create_version:
    task_type: AyonCreateVersion
    product_id: IO<create_product:product_id>
    ...
  register_exr:
    task_type: AyonCreateRepresentation
    version_id: IO<create_version:version_id>
    path: IO<render:destination>
```

One caveat: without a pre-made `version_id`, re-running AyonCreateVersion can't tell that its version already exists, so set one if the task may be re-run.

Alternatively, make the ids before the job is built and pass them in as replacements. AYON ids are 32 hex characters, and `ayon_api.utils.create_entity_id()` makes new ones.

* Versions and representations: pass a new `version_id` / `representation_id`, and use the same replacement in the later tasks.
* Products: a product is shared by every publish, so it may already exist. Look it up before building the job: pass its existing id as `product_id`, or a new id if it doesn't exist yet. Give the same `product_id` to AyonCreateProduct and AyonCreateVersion. AyonCreateProduct leaves an existing product alone, and prints a warning if its id doesn't match `product_id`.

The create tasks can be re-run safely. If the same entity already exists, AyonCreateProduct leaves it alone, AyonCreateVersion updates it with its task_id, author, status, attributes and data (like AyonUpdateVersion), and AyonCreateRepresentation updates its files, attributes and data. If a pre-generated id is already used by a *different* entity (e.g. another product name, or another version number), the task fails: that means an id was re-used by mistake.

# Example

```yaml
tasks:
  create_original_plate_product:
    task_type: AyonCreateProduct
    project_name: "{project[name]}"
    folder_id: "{folder[id]}"
    product_name: plateOriginal
    product_type: plate
    product_id: "{original_plate_product_id}"

  create_original_plate_version:
    task_type: AyonCreateVersion
    dependencies: [create_original_plate_product]
    project_name: "{project[name]}"
    product_id: "{original_plate_product_id}"
    version_number: "{version}"
    version_id: "{original_plate_version_id}"
    status: In progress

  register_original_plate:
    task_type: AyonCreateRepresentation
    dependencies: [copy_original_plate, create_original_plate_version]
    project_name: "{project[name]}"
    version_id: "{original_plate_version_id}"
    representation_name: exr
    path: "{original_plate_path}"
    start_frame: "{first_frame}"
    end_frame: "{last_frame}"

  original_plate_ready:
    task_type: AyonUpdateVersion
    dependencies: [register_original_plate]
    project_name: "{project[name]}"
    version_id: "{original_plate_version_id}"
    status: Pending review
```

# TaskAttributes

All AYON tasks:

* project_name (Required): The AYON project name.
* ayon_server_url: The server URL. Defaults to `AYON_SERVER_URL`.
* ayon_api_key: The API key. Defaults to `AYON_API_KEY`.

AyonCreateProduct:

* folder_id (Required), product_name (Required), product_type (Required)
* product_base_type: Needs an AYON server that supports product base types.
* product_id: The id to create the product with.
* attributes, data: Set when the product is created.

AyonCreateVersion:

* product_id (Required), version_number (Required)
* version_id: The id to create the version with. Recommended.
* task_id, author, status, attributes, data

AyonCreateRepresentation:

* version_id (Required), representation_name (Required)
* path (Required): A file, or an image sequence with a `####` or `%04d` token.
* start_frame, end_frame: Needed for image sequences.
* representation_id: The id to create the representation with.
* roots: Root paths by name, e.g. `{"work": "X:/"}`, used to store the paths rootless (`{root[work]}/...`). Defaults to the project's roots for this platform.
* attributes, data

AyonCreateRepresentation also sets what AYON's loaders need to find the files: the `template` attribute (the rootless path, with `{frame}` in place of a sequence's frame token) and `data["context"]` (project, hierarchy, folder, task, product, version, representation, ext and the first frame, read from AYON). Keys passed in `data["context"]` replace the filled ones.

AyonUpdateVersion:

* version_id (Required)
* status, attributes, data: At least one is needed.

AyonUploadReviewable:

* version_id (Required), path (Required)
* label: Shown in AYON.
