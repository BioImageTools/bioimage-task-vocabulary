# RFC: refine a BTV port without inventing a new Image ontology

**[Quick start: run a workflow preflight](relations/FLOW.md)** · [YAML workflow](relations/workflow.yaml) · [Python example](relations/example.py)

Proposal, not an upstream change. Baseline: [object types](https://github.com/BioImageTools/bioimage-task-vocabulary/blob/183433ffab5e584060f8c53fd6b9730e97180c8b/vocabulary/object_types.yaml#L13-L34), [Port](https://github.com/BioImageTools/bioimage-task-vocabulary/blob/183433ffab5e584060f8c53fd6b9730e97180c8b/schema/bioimage_task_vocabulary.yaml#L94-L96), [project](https://github.com/BioImageTools/bioimage-task-vocabulary/blob/183433ffab5e584060f8c53fd6b9730e97180c8b/vocabulary/operations.yaml#L70-L79).

## Inspect an existing workflow

[BTV Lens](lint/README.md) reviews selected Python, notebook, IJ1 macro and CellProfiler patterns without running the workflow or requiring annotations. Try the paired synthetic examples to see why a matching shape alone is insufficient.

## Relationships and constraints

[Predicate semantics and checker](relations/README.md) · [Profile constraints](relations/contracts.yaml) · [Example request](relations/detect.yaml). These executable metadata checks complement the prose requirements below. Payload and provenance obligations remain unknown without external evidence.

## Shared data objects

[Shared LinkML descriptors and SpatialData crosswalk](objects/README.md) · [Example dataset](objects/example.yaml) · [Port field definitions](objects/fields.yaml). This draft extends the single-level experiment below without replacing the canonical BTV kinds.

## Operation catalog

[Browse the proposed I/O contracts](operations.md) or inspect the [machine-readable profiles](operations.yaml). Each named profile refines one signature from [the vocabulary](../../vocabulary/operations.yaml). This includes non-raster objects. The original signatures remain authoritative; no new ontology IDs are asserted.

- `inputs` and `outputs` mirror ordered BTV ports. A missing role means subject. An empty `accepts` means any kind; several entries mean alternatives, not simultaneous inputs. Optional ports impose no requirements when absent unless a selected feature needs them.
- `fields` identify information that a binding needs to resolve, not a new file format. Metadata can be derived from the payload, a manifest or the workflow context. For alternatives use the corresponding logical quantity (e.g. `geometry_id` can come from a point ID). `parameters` are implementation choices, not extra data ports. For max-Z the axis and reduction are fixed.
- `axes` carries ordered names and extents; `frame` identifies a coordinate system. Grid equality also needs the index-to-world mapping, units and common extent. Missing evidence means unknown, not aligned. `id_scope` specifies where IDs are unique; joins include that context. Output fields may live in a provenance sidecar rather than additional BTV ports.
- `requires` and `guarantees` are scientific review statements, not executable expressions. The catalog checker verifies coverage and port structure, not scientific correctness. Only [max-Z](max-z.yaml) has an executable descriptor check. The narrow raster schema below does not validate arbitrary catalog objects.

From this directory run `python catalog.py` to rebuild the table or `python catalog.py --check` to detect drift, then `python -m unittest test_catalog`. These commands need PyYAML and the repository checkout. Review any upstream signature change rather than copying it blindly.

## Raster prototype

**Decision:** keep `accepts` and `role` for discovery. Add an optional reference to an implementation contract on a concrete task port, not a mandatory new subtype for each layout. An unannotated port remains discoverable but does not guarantee executable compatibility. Keep RDF concept mappings separate from validation rules.

## Reuse assessment

- Use SIO:001429 (tensor) for the abstract N-dimensional array, not SIO:001433 (matrix, rank two). SIO:000081 describes a projection onto a 2D surface; review the current close match for volumes. Do not assert an equivalence between a metadata record and an array.[6]
- BALD already expresses `bald:Array` with ordered `bald:shape` in RDF. Use that pattern for array resources if exporting RDF. Preserve order using a list or explicit dimension indices, not repeated unordered predicates.[9]
- Searching for array also returns assay instruments and a very general orderly arrangement. Allotrope raster image AFR_0002694 refers to square pixels. Neither is a good exact definition for the proposed N-D profile.[8][7]
- Allotrope Data Cube provides a useful separation of logical and physical representation, but its HDF5 mapping is not needed for this example.[5]
- LinkML ArrayExpression is useful for constraints on actual array values. This example instead validates small metadata records without loading the payload.[1]
- Use BioImage.IO axis sizes and references as precedent for implementation contracts. The YAML here is a BTV experiment, not BioImage.IO syntax.[2]
- A Zarr v3 adapter should read shape and data_type; an NGFF 0.5 adapter should resolve the selected multiscales dataset, match ordered axes and dimension_names and compose applicable transforms before reporting effective calibration.[4][3]

## Proposed semantics

Array: an ordered shape of finite extents and one element type; each valid index tuple maps to one value. No axes need to be spatial. A regular raster view binds each dimension to an axis, with unique x and y, optional z, c and t. In this example the name fixes the axis type. Shape and rank are derived from ordered axes, never separately asserted. All sizes must be positive in this profile, not in the general array definition. A scene, well, pyramid and file are not one array each by definition.

An Image view has intensity or probability semantics here; a Label view encodes class or instance identifiers. Both may use exactly the same array layout. Require a trusted semantic declaration from producer or curator. Do not infer semantics from dtype or filename. Probability ranges, label identity and pixel contents are not verified. This prototype intentionally supports only the subtype, dtype and unit subsets listed in raster.yaml. Missing calibration is unknown, not unit spacing. Distinguish presence of a z axis from multiple sampled planes. Nonuniform grids and richer transforms require a different profile.

## Example and verification

Run in a fresh environment (tested with Python 3.9):

```sh
python -m pip install -r requirements.txt
linkml generate json-schema raster.yaml > raster.schema.json
linkml validate -s raster.yaml -C RasterDescriptor stack.yaml
python test.py
python check.py stack.yaml
```

LinkML convert adds `@type: RasterDescriptor` to JSON. Remove that envelope field after checking its value before using the strict JSON Schema. All descriptor fields round-trip unchanged.

`stack.yaml` is an illustrative fixture, not measured data. `max-z.yaml` specializes only the Image branch of op:project. The input is a single ZYX stack with at least two planes; output drops z and preserves the remaining metadata. These are implementation choices. An axis permutation needs an explicit adapter; a projection is not an axis permutation. `check.py` checks one descriptor against this trusted, fixed contract, not arbitrary contract files. It emits predicted metadata only. The generated JSON Schema alone is insufficient: run the semantic checks as well. Only compatible returns zero. `unknown` means additional evidence is required. A production adapter should distinguish out-of-profile from malformed upstream data.

## Integration boundary

For Nextflow, pair the payload locator with the descriptor, check it before scheduling expensive computation, and verify actual outputs against predictions. For Fractal, resolve the image group and selected level before checking the same descriptor. Keep format, access mode and resource locator in a separate binding. Neither integration is implemented here. For pixelwise Image + Label measurement require matching coordinate frames, units, extents and index-to-world transforms after normalization. Equal shape and spacing alone do not establish alignment. This demo has no origin or frame, so cannot certify such a match.

For upstream review: consider rewording type:Image to cover probabilities, add a versioned profile reference to implementation metadata, and test real adapters before standardizing the contract DSL. Do not modify generated Turtle or Markdown by hand.

## Sources

[1] https://linkml.io/linkml/schemas/arrays.html
[2] https://raw.githubusercontent.com/bioimage-io/spec-bioimage-io/gh-pages/user_docs/model_descr_latest.md
[3] https://ngff.openmicroscopy.org/0.5
[4] https://zarr-specs.readthedocs.io/en/latest/v3/core/index.html
[5] https://docs.allotrope.org/ADF%20Data%20Cube%20API.html
[6] https://raw.githubusercontent.com/MaastrichtU-IDS/semanticscience/eb7e30b424749c0492685ac6c0604663bf2f07f6/ontology/sio.owl
[7] https://www.ebi.ac.uk/ols4/api/search?type=class&exact=true&rows=50&q=raster%20image
[8] https://www.ebi.ac.uk/ols4/api/search?type=class&exact=true&rows=50&q=array
[9] https://raw.githubusercontent.com/binary-array-ld/bald/ca59666abe7c139efbc6e6e502adaccdf0352ebd/lib/bald/tests/integration/TTL/array_reference.ttl
