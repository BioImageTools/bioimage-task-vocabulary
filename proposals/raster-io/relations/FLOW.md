# Try a workflow before running it

From the repository root (or the extracted demo root), with Python 3.10+:

```sh
python3 -m venv .venv
. .venv/bin/activate
cd proposals/raster-io/relations
python -m pip install -r requirements.txt
python flow.py                    # short example, exit 0
python example.py                 # same idea from a shape and dtype
python -m unittest test_flow
python flow.py workflow.yaml --json  # exit 2 is intentional: evidence missing
```

No LinkML generation, image library, workflow engine or remote service is needed. Use the `relations` requirements, not the older prototype requirements one directory up. [quick.yaml](quick.yaml) uses the [synthetic dataset](../objects/example.yaml) and the [existing port contracts](contracts.yaml). It is a preflight, not image analysis.

```yaml
dataset: ../objects/example.yaml
frame: slide
steps:
  - id: nuclei
    profile: detect.instances
    inputs: {i1: stain}
  - id: features
    profile: measure.instances
    inputs: {i1: nuclei, i2: stain}
```

Paths are relative to the request. Each id names one new output, never an overwrite. Inputs are dataset names, selected source levels (`{name: stain, level: 1}`), or earlier step ids. Use topological order; forward references, cycles, unknown ports and duplicate ids are invalid. Omit optional ports. For `predict.pixel`, set `output_kind` explicitly to one of the alternatives in [the catalog](../operations.md). For a deliberate grid mismatch use level 1 for the measurement image while retaining level 0 for detection. That should exit 1 and prevent downstream inference on that branch.

## What propagates

The planner checks actual descriptor facts through the existing predicate evaluator. For future objects it uses only supported postconditions: output kind, grid lineage, frame membership, annotation targets, key declaration, dtype and axis removal. A grid lineage is a reference to a source level, **not** a copied image or dtype. A crop or rescale does not inherit its input grid. It does not fabricate missing origins. Without a shared placement the grid check is conservative. `verify_after_run` lists original guarantees to verify against actual outputs using [rules.py](README.md); some still need a payload reader or provenance provider. These obligations are not implicitly discharged. Static `conditional` can therefore mean only port acceptance for a profile without input clauses. Review prose requirements separately.

[workflow.yaml](workflow.yaml) demonstrates two **opt-in implementation refinements**, not universal BTV guarantees:

- `measure.instances` / `single_target`: the feature table declares a key and annotates only its input label element. The actual row keys still require uniqueness checks.
- `classify.objects` / `keep_annotations`: the implementation retains the key declaration, annotation bindings and target set unchanged. Preserving row IDs alone is insufficient. Omit this option unless the implementation actually makes that promise.

The planner records these assumptions on the step. Verify variants separately after execution, including absence of extra targets and unchanged bindings; the single-operation checker does not verify variant promises. With both selected, `paint.classes` on `nuclei` inherits the annotation link. Replacing `nuclei` **only on the final step** with `cells` fails even though both are instance labels. Ordinary references are partial evidence, not a closed target set. Actual key uniqueness and join completeness remain unknown.

## Calling from Python

See [example.py](example.py). `from flow import plan, raster, run_file` works from this directory. `raster(name, axes, shape, dtype)` builds an unplaced single-level element, defaulting to intensity; declare `kind` for other semantics. For an axis-aligned calibrated object supply frame, positive per-axis spacing and origin together. Use frame axes x,y[,z] in that order for this helper; the general descriptor supports arbitrary axis order and affine maps. Never infer semantics or physical units from dtype. `plan(dataset_dict, steps, frame=...)` or `run_file(path)` returns a JSON-compatible report.

| Exit | Meaning |
|---|---|
| 0 | Conditional on implementation promises; no evaluated input requirement remains unresolved. |
| 1 | Contradiction; affected descendants are blocked. Independent branches continue. |
| 2 | Unknown: unresolved input obligations are propagated in `pending` across steps. |
| 3 | Invalid workflow, file or descriptor. |

Check status before scheduling. `inferred` is conditional, not measured. Unsupported transfer, absent evidence and uninspected payload predicates never turn into a successful proof. The planner does not perform casts, registration, implicit resampling or scheduling.
