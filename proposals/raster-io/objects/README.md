# Shared data objects for BTV operation ports

**Draft descriptor profile, not a storage format.** Start with [the example](example.yaml), [LinkML](objects.yaml), [JSON Schema](objects.schema.json) or [the port field crosswalk](fields.yaml). Keep `type:Image`, `type:Label` and the other semantic IDs in [BTV](../../../vocabulary/object_types.yaml). The descriptor is a statement about a payload, not the payload itself. One binding supplies the actual locator, reader, dataset scope and selection. No data library is required to validate these records.

## Design and reuse

SpatialData’s older design document explicitly defers to the separate specifications.[3] We follow abstract model 1.0 rather than Python container classes. Storage format 0.4 describes serialization separately, including the annotation column bindings `region_key` and `instance_key`.[1][2] The correspondence below is **not** an equivalence or a claim of round-trip support.

| BTV structure | Operational meaning and boundary |
|---|---|
| `Dataset → Element` | Names are unique across kinds within one dataset. For cross-dataset joins qualify the dataset first. A descriptor can contain just one element. |
| `Axis → Tensor` | A homogeneous array maps each valid index tuple to a scalar. Shape is the ordered list of sizes, rank its length. Use `SIO:001429` for the array concept, not the descriptor.[4] This profile describes positive rank, allows zero-length record dimensions and does not equate numeric vectors with outlines. |
| `Raster → Level → Tensor` | A pyramid is one element. Select one level before matching. Images encode measurements or derived values; labels encode discrete identifiers or codes. Dtype cannot distinguish them. SpatialData images use c plus spatial axes; labels have no c and zero background with nonzero IDs consistent across levels.[1] BTV allows implicit grayscale, time and other background conventions. Add c explicitly for export, split time with provenance and never assume class/skeleton codes are instances. |
| `Frame ← Placement` | Each level or geometry owns intrinsic coordinates. A placement maps them to a named target, at most once per target. SpatialData requires a placement for spatial elements; BTV permits none to mean unknown, not identity. A transform declaration does not resample.[1] This profile normalizes to affine rows, not arbitrary warps. |
| `Records → Column` | Named scalar fields and an optional composite row key follow the tabular key model.[5] A row key is distinct from a spatial reference. This is not a schema for all AnnData layers. |
| `Table → Annotation → InstanceRef` | Region and instance columns together identify a referenced object. Within one annotation table the pair must be unique; missing targets may remain after subsetting.[1] The checker warns on missing elements, without reading rows. Require a resolved join to paint or filter; many-to-many links belong in a relation table, not an annotation. |
| `Points`, `Shapes` | Point coordinates are typed columns; an assigned cell ID is not a point ID. Point IDs can repeat until used as annotation targets. Shapes have unique IDs. SpatialData shapes are 2D circles or polygons/multipolygons, not lines.[1] BTV permits lines; circles need explicit conversion for an outline-only consumer. Positive radii and valid rings require payload checks. |
| `Mesh`, `Graph`, `Artifact` | Local profiles beyond the five SpatialData families.[1] Triangle connectivity borrows the face-to-node indexing idea from UGRID; graphs use the node-link pattern with explicit endpoints and direction.[6][8] Neither implies serialization compliance. Files pair a locator with a declared media type. |

## What a workflow can establish

`grid_match(image_level, label_level, 'slide')` compares direct spatial indexing within one validated dataset. It ignores channel and time selection, normalizes affine input column order by name and compares spatial axis order, sizes and coefficients exactly. `same` is not proof of biological correspondence. `different` may require a transpose or resampling; `unknown` needs evidence. Select compatible time, channel and object scope separately. No automatic interpolation or tolerance is implied.

The example maps `(x,y)` to `(0.5x+10, 0.5y+20)` in micrometers at level zero. Its coarse level has a different center offset. `cells:7` and `outlines:7` are distinct keys, even if the shapes were derived from labels. The physical units are **fixture assertions**, not inferred from SpatialData: model 1.0 has no physical units and stores may use placeholders.[1] Unknown physical scale must block physical measurements, not pixel-space work.

The [operation catalog](../operations.md) uses logical fields. `fields.yaml` anchors every field in a class or attribute; these are not executable extraction paths. Task context still supplies selection, parameters, units, scope and provenance. The earlier [max-Z example](../max-z.yaml) is a flat single-level view, not this dataset schema. Convert only when the chosen placement can be represented without silent loss; a per-axis scale alone cannot encode a translation or rotation.

## Reproduce

From this directory use a clean environment with the repository root requirements (LinkML 1.12.1), not the older flat example environment:

```sh
python -m pip install -r ../../../requirements.txt
linkml generate json-schema objects.yaml > objects.schema.json
linkml validate -s objects.yaml -C Dataset example.yaml
python validate.py example.yaml
python -m unittest test_objects
```

LinkML checks shape of the descriptor. Always run `validate.py` as well for BTV kind/representation dispatch, named dimensions, pyramid consistency, affine sizes, keys, annotation scope and graph/mesh layouts. Omit unknown fields rather than writing null. Naming lint warns about lowercase x/y/z; keep these spellings for interoperability. Actual pixel ranges, transform correctness, row uniqueness, ID membership, topology, file access and live SpatialData conversion are not tested. `references` is optional evidence, not an enumeration of all table rows. These are proposed profiles, not executable checks for every operation.

## Sources

[1] https://spatialdata-spec.scverse.org/data-model/1.0/data-model.html
[2] https://spatialdata-spec.scverse.org/data-model/1.0/storage-format/0.4/storage-format.html
[3] https://spatialdata.scverse.org/en/stable/design_doc.html
[4] https://raw.githubusercontent.com/MaastrichtU-IDS/semanticscience/eb7e30b424749c0492685ac6c0604663bf2f07f6/ontology/sio.owl
[5] https://www.w3.org/TR/tabular-data-model
[6] https://ugrid-conventions.github.io/ugrid-conventions
[8] https://networkx.org/documentation/stable/reference/readwrite/generated/networkx.readwrite.json_graph.node_link_data.html
