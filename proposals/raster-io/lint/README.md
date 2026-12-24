# BTV Lens · static workflow review

Find places where a workflow can run but violate a scientific assumption. No BTV annotations required. One standalone script, Python 3.9+, standard library only. It parses source text locally; it does not import, evaluate or launch the inspected program or open its image data. Run from a trusted installation. Use isolation for untrusted inputs: parsers are not a sandbox. Reports contain filenames and inferred facts; review before sharing.

## Try it

From this directory:

```sh
python3 -I btv_lint.py examples/risky.py examples/corrected.py --html review.html
# exit 1 is expected: two conflicts in risky.py
python3 -I btv_lint.py examples/corrected.py --json
python3 -m unittest test_lint
```

Pass one or more files, e.g. `python3 -I btv_lint.py analysis.py experiment.ipynb segmentation.ijm plate.cppipe --html findings.html`. Choose a new HTML filename; existing reports are not overwritten. JSON goes to stdout. The HTML is standalone, with no scripts or remote assets. Export IJ1 macro text as `.ijm`. UTF-8, up to 16 MB per file. `.ilp`, Fiji plugins, executable binaries and arbitrary workflow formats are **not** supported. Never infer software correctness from a quiet report.

* **conflict**: recognized code/settings contradict a modeled contract if executed with the inferred semantics. Not proof the path ran, a result was wrong or the underlying library has a bug.
* **review**: a specific risk depends on the data or user intent. **unknown**: the text cannot establish the required evidence. **invalid**: the file could not be inspected.
* Exit 1 for conflicts (`--strict` includes review and unknown); exit 2 for unreadable, unsupported or zero-recognition files, taking precedence. Otherwise exit 0 means only that the configured gate did not fire. Recognized/unmodeled counts are syntax events, not a denominator or complete coverage. No code excerpts or notebook outputs are included.

## Demonstrate a silent failure

Only for reproducing the bundled synthetic Python examples, in a separate environment:

```sh
python -m pip install scikit-image==0.26.0 numpy==2.5.5
python examples/risky.py
python examples/corrected.py
```

Executed on Python 3.14 with those pins. Both ran. The tiny synthetic image has an object of intensity 100 against zero background. Labels from columns 0:6 measured on columns 1:7 gave **50.0**; matching the crop gave **100.0**. Equal shape does not prove `same_grid`. In a separate label example, first-order interpolation produced fractional values including 0.25 and 2.25. Nearest neighbour without smoothing retained the original ID set in this example; it cannot guarantee small objects survive arbitrary downsampling. `pairing.cppipe` and `calibration.ijm` are **illustrative fragments for parsing**, not complete executable workflows.

## Rule boundaries

These are targeted static approximations of [the port catalog](../operations.md) and [BTV predicates](../relations/contracts.yaml), not an execution of the entire contract checker. They require no upstream schema changes. `BTV###` codes are diagnostic IDs local to this proposal, not ontology terms.

| ID | Trigger | Why inspect it |
|---|---|---|
| BTV101 | Known scikit-image labels enter resize/rescale with non-nearest interpolation, smoothing or dynamic settings | `rescale.labels`: IDs are categorical. See [order selection](https://github.com/scikit-image/scikit-image/blob/ee0a7a3ebd9ac8c2602f40e55bc015a3c8a81ae8/src/skimage/_shared/utils.py#L961-L985) and [resampling](https://github.com/scikit-image/scikit-image/blob/ee0a7a3ebd9ac8c2602f40e55bc015a3c8a81ae8/src/skimage/transform/_warps.py#L179-L225). |
| BTV102 | Label cast to uint8 | Verify ID range. Different IDs can become identical. |
| BTV201 / 202 | Literal measurement shapes disagree / matching shapes start at different offsets | `measure.instances`: [shape check](https://github.com/scikit-image/scikit-image/blob/ee0a7a3ebd9ac8c2602f40e55bc015a3c8a81ae8/src/skimage/measure/_regionprops.py#L335-L345) allows a trailing channel, but does not know physical origins. |
| BTV203 / 204 | Grid not established / divergent slice starts on a read image | Confirm axis order, registration and actual crop bounds. |
| BTV301 | Measurement or particle analysis after 8-bit conversion | Check [quantization and scaling](https://github.com/imagej/ImageJ/blob/a376e43fad41a7337f7f01433c9673ed376b40e6/ij/process/TypeConverter.java#L49-L72) and the actual measurement window. |
| BTV302 / 303 | Global calibration / maximum Z projection | Check that calibration applies to all images and that [maximum projection](https://github.com/imagej/ImageJ/blob/a376e43fad41a7337f7f01433c9673ed376b40e6/ij/plugin/ZProjector.java#L534-L543) is over the intended axis. |
| BTV401 | NamesAndTypes matches multiple assignments by order | [Pairing by path order](https://github.com/CellProfiler/CellProfiler/blob/f4f7a37159ba22f52ce7347253445c92a6a8814e/src/subpackages/core/cellprofiler_core/modules/namesandtypes.py#L396-L405) needs matching file lists; verify plate/well/site/time. |
| BTV402 | MeasureObjectIntensity with named selections | Inspect registration evidence; static names alone cannot prove `same_grid`. |

## Read-only checks on public workflows

These are inspections, not accusations. No upstream workflow was executed or redistributed. Snapshots tested:

- [CellProfiler ExampleHuman](https://github.com/CellProfiler/examples/blob/4972b59e670a4ae96c3d453803c92eeff378d054/ExampleHuman/ExampleHuman.cppipe#L35): BTV401 line 35 and BTV402 line 189. Order matching may be correct for the supplied dataset.
- [ImageJ MeasureStack](https://github.com/imagej/ImageJ/blob/a376e43fad41a7337f7f01433c9673ed376b40e6/macros/MeasureStack.txt#L15), saved as `.ijm`: seven recognized literal calls, no finding. This does not establish macro correctness.
- [scikit-image regionprops tutorial](https://github.com/scikit-image/scikit-image/blob/ee0a7a3ebd9ac8c2602f40e55bc015a3c8a81ae8/doc/examples/segmentation/plot_regionprops.py#L103): BTV203 line 103. A useful **coverage limitation**: a human can trace the mask through morphology; the scanner cannot. Do not identify this as an error.

## Scope and failure modes

Python uses AST alias tracking and limited straight-line assignments, literal shapes, basic slices, scalar comparisons, `label`, `watershed`, `resize`, `rescale`, `astype`, `regionprops` and `regionprops_table`. Notebook code is read in document order; magics can skip a cell and reset state. It is not a control-flow interpreter: indirect calls, mutation, dynamic parameters, array views, imports, shadowing, loops and custom functions can produce misses or false alarms. Label intent can change. No channel identity, sample identity, pixel calibration or runtime shape is assumed from a filename. IJ1 uses conservative literal-command patterns, not a full macro parser or window tracker. CellProfiler covers selected English serialized settings and disabled modules, not pipeline execution or file inventories. Verify results against actual data and software versions before changing an analysis.
