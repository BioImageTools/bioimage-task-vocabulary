# Relationships and constraints for BTV ports

[Predicate definitions and per-profile constraints](contracts.yaml) · [LinkML schema](schema.yaml) · [Object model](../objects/README.md) · [Port catalog](../operations.md)

A **relation** defines a truth condition, ordered operand domains and an evidence source. A **constraint** applies that predicate to actual ports. `require` is an input precondition. `ensure` is a postcondition on supplied outputs, not a prediction. All applicable clauses must hold. These implementation profiles refine, but do not replace, the prose catalog. They are neither universal restrictions on an operation nor assertions about any particular tool.

```yaml
profile: detect.instances
constraints:
  - {phase: require, relation: same_grid, left: i1, right: i2}
  - {phase: ensure, relation: preserves_grid, left: o1, right: i1}
```

The identifiers `i1`, `i2`, `o1` are one-based ports in [operations.yaml](../operations.yaml), not positions in a list of supplied objects. This preserves roles and optionality without duplicating the signatures. Bind by dataset-local name or `{name: stain, level: 0}`. Default level is zero. Stage preflight with just inputs; set `post: true` to supply outputs and repeat both phases. Missing required bindings are invalid, whereas an omitted optional port skips only clauses that use it. An absent output is never treated as a successful guarantee.

## How to interpret results

- `pass` means the evaluated clauses held. `scope: ports_only` means only the declared BTV types were checked; no further clause was applicable. This does **not** certify executability. The same applies to undeclared scientific requirements, parameters, t/c selections and file bindings.
- `fail` is a known contradiction. `unknown` means more evidence is needed. `fail` takes precedence over `unknown`, which takes precedence over `pass`. Never silently convert unknown to pass. `skip` is per clause only. CLI exit codes are 0 pass, 1 fail, 2 unknown, 3 invalid request or descriptor.
- `descriptor` predicates inspect metadata. `payload` and `provenance` predicates are reviewable obligations that always return unknown here. The checker does not read pixel data, inspect a run log, or accept a caller-supplied success assertion. For `paint.classes`, seeing a reference to cells is not proof that every required key resolves.
- `same_frame` requires placements into the **requested** named target in a single dataset. Missing placements give unknown. As in [SpatialData 1.0](https://spatialdata-spec.scverse.org/data-model/1.0/data-model.html#coordinate-systems-and-transformations), sharing a frame alone establishes neither overlap nor biological correspondence. `same_grid` compares ordered spatial samples and placements, not channel or time alignment. `preserves_grid` is its directional postcondition.
- Extents use pixel support from index −0.5 to size −0.5. `contains_grid` means footprint containment, not sample alignment. `same_extent` and `overlaps` are also available through `compare()` but not imposed on every operation. Rotation, shear, missing placement and rank-deficient maps give unknown for footprint and spacing comparisons. Axis permutations and flips are supported. `changes_sampling` requires a frame with one common physical unit. Comparisons are exact: no tolerance or reprojection. `removes_axis` checks retained dimensions, not pixel values or calibration.
- `derived_from` follows [PROV-O wasDerivedFrom](https://www.w3.org/TR/prov-o/#wasDerivedFrom). `references` is a narrower scoped instance case of [Dublin Core references](https://www.dublincore.org/specifications/dublin-core/dcmi-terms/#http://purl.org/dc/terms/references). `annotates` requires a declared annotation binding; in this descriptor version all explicit table references already require that binding, so both tests use the same evidence. `overlaps` includes containment, unlike [GeoSPARQL sfOverlaps](https://docs.ogc.org/is/22-047r1/22-047r1.html). No exact ontology equivalences are claimed.

## Reproduce

Run from this directory in the repository root requirements environment. The LinkML and catalog checks are complementary. The CLI assumes the bundled, reviewed catalog; validate any catalog edits first.

```sh
linkml validate -s schema.yaml -C Catalog contracts.yaml
python rules.py                       # audit coverage, phase, arity, domains, axis and port references
python -m unittest test_rules
python rules.py detect.yaml           # selected output grid passes; no mask supplied
python rules.py paint.yaml            # expected exit 2: join still unknown
```

Both requests use the synthetic [descriptor example](../objects/example.yaml); they are not measurements or completed task runs. The dispatch smoke test exercises each profile with synthetic descriptors, not every alternative or scientific policy. Only the listed clauses are evaluated. In particular, a projected array with the correct dimensions is not proof that the requested reduction was performed.
