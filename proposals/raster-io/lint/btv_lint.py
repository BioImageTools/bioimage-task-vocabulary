"""BTV Lens: local, read-only static review of selected bioimage workflow patterns."""
import argparse
import ast
import html
import json
from pathlib import Path
import re
import sys
from collections import Counter
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Fact:
    label: int = 0
    source: str = ''
    shape: tuple = ()
    offset: tuple = ()
    dtype: str = ''


def literal(node, default=None):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, (ast.Tuple, ast.List)):
        return tuple(literal(i) for i in node.elts)
    return default


class Python:
    def __init__(self, result):
        self.out = result
        self.alias = {}
        self.facts = {}
        self.cell = None

    def name(self, node):
        if isinstance(node, ast.Name):
            return self.alias.get(node.id, '')
        if isinstance(node, ast.Attribute):
            return self.name(node.value) + '.' + node.attr
        return ''

    def block(self, statements):
        for s in statements:
            if isinstance(s, ast.Import):
                for m in s.names:
                    key = m.asname or m.name.split('.')[0]
                    self.alias[key] = m.name if m.asname else key
                    self.facts.pop(key, None)
            elif isinstance(s, ast.ImportFrom):
                for m in s.names:
                    key = m.asname or m.name
                    self.alias[key] = f'{s.module}.{m.name}'
                    self.facts.pop(key, None)
            elif isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef)):
                child = Python(self.out)
                child.alias = self.alias.copy()
                child.cell = self.cell
                for a in s.args.args + s.args.posonlyargs + s.args.kwonlyargs:
                    child.alias.pop(a.arg, None)
                child.block(s.body)
                self.alias.pop(s.name, None)
                self.facts.pop(s.name, None)
            elif isinstance(s, (ast.Assign, ast.AnnAssign)):
                value = self.expr(s.value)
                for target in (s.targets if isinstance(s, ast.Assign) else [s.target]):
                    if isinstance(target, ast.Name):
                        self.facts[target.id] = value
                        self.alias.pop(target.id, None)
                    elif isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name):
                        # Pixel edits keep geometry but may invalidate instance semantics.
                        name = target.value.id
                        if name in self.facts:
                            self.facts[name] = replace(self.facts[name], label=0)
                    else:
                        for node in ast.walk(target):
                            if isinstance(node, ast.Name):
                                self.facts.pop(node.id, None)
            elif isinstance(s, (ast.Expr, ast.Return)):
                self.expr(s.value)
            else:
                self.out['unmodeled'] += 1
                for n in ast.walk(s):
                    if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
                        self.facts.pop(n.id, None)
                        self.alias.pop(n.id, None)

    def expr(self, node):
        if isinstance(node, ast.Name):
            return self.facts.get(node.id, Fact())
        if isinstance(node, ast.Compare):
            left = self.expr(node.left)
            if len(node.comparators)==1 and isinstance(node.comparators[0], ast.Constant):
                return replace(left, label=0, dtype='bool')
            return Fact()
        if isinstance(node, ast.Subscript):
            img = self.expr(node.value)
            slices = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
            if img.source and not img.shape and not img.offset:
                if all(isinstance(s, ast.Slice) and s.step is None and
                       (s.lower is None or type(literal(s.lower)) is int) for s in slices):
                    return replace(img, offset=tuple(literal(s.lower, 0) for s in slices))
            if not img.shape or len(slices) > len(img.shape):
                return Fact(label=img.label)
            shape, offset = list(img.shape), list(img.offset)
            for i, s in enumerate(slices):
                if not isinstance(s, ast.Slice) or s.step is not None:
                    return Fact(label=img.label)
                if any(x is not None and type(literal(x)) is not int for x in (s.lower,s.upper)):
                    return Fact(label=img.label)
                start, end, _ = slice(literal(s.lower), literal(s.upper)).indices(shape[i])
                offset[i] += start
                shape[i] = max(0, end-start)
            return replace(img, offset=tuple(offset), shape=tuple(shape))
        if not isinstance(node, ast.Call):
            return Fact()
        name = self.name(node.func)
        args = [self.expr(a) for a in node.args]
        kw = {k.arg:self.expr(k.value) for k in node.keywords}
        raw = {k.arg:k.value for k in node.keywords}
        def arg(i, k):
            return args[i] if i < len(args) else kw.get(k, Fact())
        def opt(i, k, default):
            val = node.args[i] if i < len(node.args) else raw.get(k)
            if val is None:
                return '?' if None in raw else default
            return literal(val, '?')
        def flag(rule, level, relation, title, evidence, impact, fix):
            finding(self.out, node.lineno, rule, level, relation, title, evidence, impact, fix, self.cell)
        self.out['recognized'] += 1
        if name in ('tifffile.imread','skimage.io.imread','imageio.v3.imread','imageio.imread'):
            return Fact(source=f'{self.cell or 0}:{node.lineno}:{node.col_offset}')
        if name in ('numpy.zeros','numpy.ones','numpy.full','numpy.empty'):
            shape = opt(0, 'shape', ())
            if isinstance(shape, tuple) and all(type(d) is int and d >= 0 for d in shape):
                return Fact(source=f'{self.cell or 0}:{node.lineno}:{node.col_offset}',
                            shape=shape, offset=(0,)*len(shape))
            return Fact()
        if name.endswith('.astype') and isinstance(node.func, ast.Attribute):
            img = self.expr(node.func.value)
            dtype = node.args[0] if node.args else raw.get('dtype')
            if img.label and (literal(dtype) == 'uint8' or self.name(dtype) == 'numpy.uint8'):
                flag('BTV102', 'review', 'preserves_identity', 'Object IDs narrowed to 8 bits',
                     f'Label producer at line {img.label}; cast to uint8.',
                     'If IDs exceed 255, distinct objects may collide with each other or background.',
                     'Check min/max IDs before casting. Keep a sufficiently wide integer dtype for analysis.')
            return img
        if name in ('skimage.measure.regionprops','skimage.measure.regionprops_table'):
            labels, intensity = arg(0,'label_image'), arg(1,'intensity_image')
            if len(args)<2 and 'intensity_image' not in raw or opt(1,'intensity_image','?') is None:
                return Fact()
            n = len(labels.shape)
            if n in (2,3) and intensity.shape and (len(intensity.shape) not in (n,n+1)
                                                    or labels.shape != intensity.shape[:n]):
                flag('BTV201','conflict','measure.instances / same_grid','Incompatible measurement shapes',
                     f'Labels {labels.shape}; intensity {intensity.shape}.',
                     'The intensity grid does not match the label dimensions, even allowing a final channel axis.',
                     'Check axes, level and crop bounds. Align explicitly before measuring.')
            elif n in (2,3) and labels.source and labels.source == intensity.source:
                if labels.offset != intensity.offset[:n]:
                    flag('BTV202','conflict','measure.instances / same_grid','Equal shapes, different crop origins',
                         f'Labels start at {labels.offset}; intensity at {intensity.offset[:n]} on the same source.',
                         'Array indices correspond to different source pixels. Measurements can be wrong without an exception.',
                         'Use the same ROI for both inputs, or document and validate the intended registration shift.')
            elif labels.source and labels.source == intensity.source and labels.offset and intensity.offset and (
                    len(labels.offset) == len(intensity.offset) and labels.offset != intensity.offset):
                flag('BTV204','review','measure.instances / same_grid','Different slice starts on one input',
                     f'Requested starts {labels.offset} and {intensity.offset}; actual extent and axes unknown.',
                     'A shifted ROI can sample different pixels even if both arrays have the same shape.',
                     'Resolve axis order and slice bounds and check whether the shift is intentional.')
            else:
                flag('BTV203','unknown','measure.instances / same_grid','Grid correspondence not established',
                     f'{name.split(".")[-1]} uses an intensity image; its shared pixel mapping was not resolved.',
                     'Different origins, levels, frames or axis order can associate intensities with the wrong objects.',
                     'Check the selected planes, ordered spatial axes and index-to-world transforms. This is not a confirmed error.')
            return Fact()
        if name in ('skimage.measure.label','skimage.segmentation.watershed'):
            if name.endswith('.label') and opt(2, 'return_num', False) is not False:
                return Fact()
            return replace(arg(0, 'label_image' if name.endswith('.label') else 'image'),
                           label=node.lineno, dtype='integer')
        if name in ('skimage.transform.resize','skimage.transform.rescale'):
            img = arg(0, 'image')
            order = opt(2, 'order', None)
            aa = opt(7, 'anti_aliasing', None)
            if img.label and (order != 0 or aa not in (None, False)):
                uncertain = '?' in (order, aa)
                flag('BTV101', 'review' if uncertain else 'conflict', 'rescale.labels / preserves_identity',
                     'Object IDs treated as intensities',
                     f'Label producer at line {img.label}; {name.split(".")[-1]} order={order}, anti_aliasing={aa}.',
                     'Mixing neighbouring IDs can invent labels or merge objects. The new IDs may still look plausible.',
                     'Use order=0, anti_aliasing=False, preserve_range=True. Compare IDs before and after; small objects can disappear.')
            return Fact(label=img.label if order == 0 and aa in (None,False) else 0)
        self.out['recognized'] -= 1
        self.out['unmodeled'] += 1
        return Fact()


def finding(out, line, rule, severity, relation, title, evidence, impact, fix, cell=None):
    out['findings'].append(dict(line=line, cell=cell, rule=rule, severity=severity,
                                relation=relation, title=title, evidence=evidence, impact=impact, fix=fix))


# Tokenize literal IJ1 commands only; quoted text and comments are not commands.
IJ = re.compile(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:[^"\\]|\\.)*"|'
                r'\brun\s*\(\s*"([^"\n]+)"\s*(?:,\s*"([^"\n]*)"\s*)?\)|'
                r'\b([A-Za-z_]\w*)\s*\(')


def macro(out, text):
    out['notes'].append('Literal IJ1 commands in source order. Window identity, branches and run-time settings are not proven.')
    converted = None
    line, pos = 1, 0
    for m in IJ.finditer(text):
        line += text.count('\n', pos, m.start())
        pos = m.start()
        command, options, call = m.groups()
        if call:
            converted = None
            out['unmodeled'] += 1
            continue
        if not command:
            continue
        if command == '8-bit':
            converted = line
        elif command in ('Measure','Analyze Particles...','Multi Measure'):
            if converted:
                finding(out, line, 'BTV301','review','measure.instances / data_type',
                        'Measurement follows conversion to 8-bit',
                        f'8-bit at line {converted}, then {command}. Active image identity is assumed.',
                        'On higher-depth data, quantization or display-range scaling can change intensities and thresholds.',
                        'Keep a full-depth measurement image. Convert a duplicate for display and check redirection settings.')
        elif command == 'Set Scale...':
            if 'global' in (options or '').split():
                finding(out, line, 'BTV302','review','Frame.units / Placement',
                        'Global spatial calibration requested', 'Set Scale uses the global option.',
                        'Other images may have different pixel sizes; a single scale can bias lengths and areas.',
                        'Check calibration per acquisition. Use global only when all affected images share the same sampling.')
        elif command == 'Z Project...':
            converted = None
            if 'Max Intensity' in (options or ''):
                finding(out, line, 'BTV303','unknown','project.max-z / removes_axis',
                        'Confirm what the stack represents', 'Maximum-intensity Z projection requested.',
                        'A plain stack can encode time or channels instead of depth. This check cannot see the active axes.',
                        'Inspect C/Z/T dimensions and confirm an intensity stack with multiple Z planes before projecting.')
        else:
            converted = None
            out['unmodeled'] += 1
            continue
        out['recognized'] += 1


def pipeline(out, text):
    if not text.lstrip().startswith('CellProfiler Pipeline:'):
        raise ValueError('expected CellProfiler pipeline header')
    modules = []
    for n, line in enumerate(text.splitlines(), 1):
        m = re.match(r'^(\w+):\[module_num:(\d+)',line)
        if m:
            modules.append((m[1], m[2], '|enabled:False' not in line, {}, n))
        elif modules and line.startswith(' ') and ':' in line:
            k,v = line.strip().split(':',1)
            modules[-1][3][k] = (v.strip(),n)
    if not modules:
        raise ValueError('no readable CellProfiler module headers')
    for name, number, enabled, settings, start in modules:
        if not enabled:
            continue
        if name == 'NamesAndTypes':
            mode,n = settings.get('Image set matching method',('',start))
            count = settings.get('Assignments count',('',start))[0]
            assignment = settings.get('Assign a name to',('',start))[0]
            if not count.isdecimal() or not mode:
                out['notes'].append(f'Module {number}: matching settings not resolved.')
                continue
            if mode == 'Order' and int(count)>1 and assignment == 'Images matching rules':
                finding(out,n,'BTV401','review','measure.instances / input correspondence',
                        'Channels paired by file order',
                        f'NamesAndTypes #{number}: {count} assignment rules; matching by Order.',
                        'A missing or misnamed file can shift pairings or truncate sets. Equal shapes cannot detect a wrong well.',
                        'Check one-to-one correspondence by plate, well, site and time; inspect unmatched files before processing.')
        elif name == 'MeasureObjectIntensity':
            images,n = settings.get('Select images to measure',('',start))
            objects = settings.get('Select objects to measure',('',start))[0]
            if images and objects:
                finding(out,n,'BTV402','unknown','measure.instances / same_grid',
                        'Check object and intensity alignment',
                        f'{name} #{number}: {len(images.split(","))} image selection(s), {len(objects.split(","))} object set(s).',
                        'Settings identify inputs, not their physical alignment. A channel shift can bias per-object intensities.',
                        'Verify registration and overlay outlines on each intensity channel for representative fields.')
            else:
                out['notes'].append(f'Module {number}: unsupported measurement settings.')
                continue
        else:
            out['unmodeled'] += 1
            continue
        out['recognized'] += 1


def scan(filename, text):
    path = Path(filename)
    result = dict(file=path.name, recognized=0, unmodeled=0, findings=[], notes=[])
    if path.suffix.lower() == '.py':
        Python(result).block(ast.parse(text).body)
    elif path.suffix.lower() == '.ipynb':
        analyzer = Python(result)
        result['notes'].append('Code cells in document order; real execution order may differ.')
        for i, cell in enumerate(json.loads(text)['cells'], 1):
            if cell.get('cell_type') != 'code':
                continue
            analyzer.cell = i
            try:
                analyzer.block(ast.parse(''.join(cell['source'])).body)
            except SyntaxError:
                result['notes'].append(f'Cell {i} skipped: not plain Python. State reset.')
                analyzer = Python(result)
    elif path.suffix.lower() == '.ijm':
        macro(result, text)
    elif path.suffix.lower() == '.cppipe':
        pipeline(result, text)
    else:
        raise ValueError('unsupported format')
    return result


def location(f):
    return (f"cell {f['cell']}, " if f['cell'] else '') + f"line {f['line']}"


def report(results):
    esc = html.escape
    counts = Counter(f['severity'] for r in results for f in r['findings'])
    head = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>BTV Lens · Workflow review</title><style>
*{box-sizing:border-box}body{background:#f8f8f4;color:#162e33;margin:0;font:16px/1.5 'Avenir Next',Helvetica,Arial,sans-serif}
main{max-width:880px;margin:auto;padding:32px 5%}header,b,small,code{font:600 12px/1.5 'SF Mono',Menlo,monospace}
header{color:#176255;letter-spacing:.12em}h1{font:400 clamp(30px,5vw,45px) Georgia;margin:10px 0}p{margin:5px 0 14px}
section{border-top:1px solid #8c9d9c;padding:18px 0;margin-top:24px}h2{font-size:19px;margin:0;overflow-wrap:anywhere}
small{color:#506367;font-weight:400}article{padding:18px 0 4px;border-top:1px solid #dae0db;margin-top:14px;break-inside:avoid}
b{display:inline-block;padding:3px 8px;margin:0 8px 4px 0;background:#e2e9ed;color:#2a4e60;text-transform:uppercase}
.conflict{background:#fbe1d9;color:#982d1b}.review{background:#f9eac9;color:#6e4707}h3{margin:8px 0 4px;font-size:18px}
strong{color:#166251}code{color:#405b5a;overflow-wrap:anywhere}footer{font-size:14px;color:#52686b;border-top:1px solid;padding-top:14px}
</style><main><header>BTV LENS &nbsp; / &nbsp; STATIC ANALYSIS</header><h1>Workflow review</h1>"""
    parts = [head, f'<p>{len(results)} files · Source inspection only. No workflow was executed.</p>']
    for level in ('conflict','review','unknown','invalid'):
        if counts[level]:
            parts.append(f'<b class="{level}">{counts[level]} {level}</b>')
    for r in results:
        parts.append(f'<section><h2>{esc(r["file"])}</h2><small>{r["recognized"]} recognized constructs · '
                     f'{r["unmodeled"]} unmodeled constructs</small>')
        for f in r['findings']:
            level = esc(f['severity'])
            parts.append(f'<article><b class="{level}">{level}</b><code>{esc(f["rule"])} · {location(f)} · '
                         f'{esc(f["relation"])}</code><h3>{esc(f["title"])}</h3><p>{esc(f["evidence"])}</p>'
                         f'<p>{esc(f["impact"])}</p><p><strong>Check next · </strong>{esc(f["fix"])}</p></article>')
        if not r['findings']:
            parts.append('<p>No rule fired in the recognized subset. This is not a validation.</p>')
        for note in r['notes']:
            parts.append('<p><small>'+esc(note)+'</small></p>')
        parts.append('</section>')
    parts.append('<footer>Conflict = inconsistent with a modeled contract under the stated assumptions. '
                 'Review = plausible risk. Unknown = missing evidence. Invalid = could not inspect. '
                 'Counts describe syntax, not analysis coverage. Inspect unmodeled steps separately.</footer></main></html>')
    return ''.join(parts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('files', type=Path, nargs='+')
    parser.add_argument('--html',type=Path,help='Create a new offline HTML report')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--strict',action='store_true',help='Also fail on review or unknown findings')
    args = parser.parse_args()
    results = []
    for path in args.files:
        try:
            if path.suffix.lower() not in ('.py','.ipynb','.ijm','.cppipe'):
                raise ValueError('unsupported file format')
            if not path.is_file() or path.stat().st_size > 16000000:
                raise ValueError('expected a regular file up to 16 MB')
            result = scan(path.name, path.read_text(encoding='utf-8-sig'))
        except (SyntaxError, ValueError, TypeError, KeyError, AttributeError, OSError, RecursionError) as error:
            result = dict(file=path.name, recognized=0, unmodeled=0, findings=[], notes=[])
            finding(result,getattr(error,'lineno',1) or 1,'BTV000','invalid','input','Not inspected',
                    type(error).__name__, 'No conclusion about this file.',
                    'Check file type, encoding, size and syntax. Supported: .py .ipynb .ijm .cppipe.')
        results.append(result)
    if args.html:
        try:
            with args.html.open('x',encoding='utf8') as stream:
                stream.write(report(results))
        except OSError as exc:
            parser.error(str(exc))
    if args.json:
        print(json.dumps(results,indent=2))
    else:
        for r in results:
            print(f"{r['file']!r}: {r['recognized']} recognized, {r['unmodeled']} unmodeled")
            for f in r['findings']:
                print(f"  {location(f)} {f['rule']} {f['severity']}: {f['title']}\n    {f['evidence']}\n    {f['impact']}\n    {f['fix']}")
            for note in r['notes']:
                print('  ',note)
        print('Static subset only; no findings does not establish validity.')
    levels = {f['severity'] for r in results for f in r['findings']}
    if 'invalid' in levels or any(not r['recognized'] for r in results):
        return 2
    return int('conflict' in levels or (args.strict and bool(levels)))


if __name__ == '__main__':
    sys.exit(main())
