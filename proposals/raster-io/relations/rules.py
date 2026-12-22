"""Evaluate selected BTV contract clauses against a single validated dataset."""
import json
from pathlib import Path
import sys

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from objects.validate import FAMILY, grid_match, index, require, validate


def load(path):
    return yaml.safe_load(path.read_text())


def truth(value):
    return 'pass' if value else 'fail'


DOMAINS = {'raster': {'Image','Label'}, 'table': {'Table'}, 'graph': {'Graph'},
           'records': {'PointCloud','Vector','Table'}, 'files': {'Files'},
           'spatial': {'Image','Label','PointCloud','Vector','Mesh'}, 'any': set(FAMILY.values())}


def audit(doc=None):
    if doc is None:
        doc = load(HERE / 'contracts.yaml')
    catalog = index(load(HERE.parent / 'operations.yaml')['profiles'], 'id')
    contracts = index(doc['contracts'], 'profile')
    relations = index(doc['relations'])
    require(contracts.keys() == catalog.keys(), 'profile coverage')
    for name, contract in contracts.items():
        ports = {side[0] + str(n): port for side in ('inputs', 'outputs')
                 for n, port in enumerate(catalog[name][side], 1)}
        require(contract['constraints'], 'empty contract')
        for clause in contract['constraints']:
            rule = relations[clause['relation']]
            validate_axis(rule['name'], clause.get('axis'))
            operands = [clause[k] for k in ('left','right') if k in clause]
            require(len(operands) == len(rule['domains']), 'arity')
            for port, domain in zip(operands, rule['domains']):
                require(port in ports, 'unknown port ' + port)
                kinds = {FAMILY[k] for k in ports[port]['accepts']} or DOMAINS['any']
                require(kinds <= DOMAINS[domain], 'domain mismatch: ' + name)
            require(clause['phase'] in ('require','ensure') and
                    (clause['phase'] == 'ensure') == any(k.startswith('o') for k in operands), 'phase')
    return contracts


def spatial(obj):
    for key in ('points','shapes','mesh'):
        if key in obj:
            return obj[key]
    return obj


def placement(obj, frame):
    return index(spatial(obj).get('placements', []), 'frame').get(frame)


def geometry(obj, frame):
    """Axis-aligned support intervals in frame order, with step lengths."""
    m = placement(obj, frame)
    if not m:
        return None
    axes = m['input_axes']
    c = m['coefficients']
    width = len(axes)+1
    if len(c) != width * len(axes):
        return None
    dims = index(obj['array']['axes'])
    steps, intervals = {}, []
    for offset in range(0, len(c), width):
        row = c[offset:offset+width]
        nonzero = [(axis, value) for axis, value in zip(axes, row) if value]
        if len(nonzero) != 1:
            return None
        axis, step = nonzero[0]
        if axis in steps:
            return None
        steps[axis] = abs(step)
        intervals.append(sorted(row[-1]+step*i for i in (-0.5, dims[axis]['size']-0.5)))
    return steps, intervals


def validate_axis(name, axis):
    if name == 'removes_axis':
        require(axis in ('t','c','z','y','x'), 'missing or invalid axis')
    else:
        require(axis is None, 'unexpected axis')


def evaluate(rule, a, b, frame, data, axis=None):
    validate_axis(rule['name'], axis)
    if rule['evidence'] != 'descriptor':
        return 'unknown'
    rel = rule['name']
    element, left = a
    target, right = b if b else (None, None)
    if rel in ('same_grid', 'preserves_grid'):
        result = grid_match(left, right, frame)
        return {'same': 'pass', 'different': 'fail', 'unknown': 'unknown'}[result]
    if rel == 'same_frame':
        return 'pass' if placement(left, frame) and placement(right, frame) else 'unknown'
    if rel in ('same_extent','overlaps','contains_grid','changes_sampling'):
        first, second = geometry(left, frame), geometry(right, frame)
        if not first or not second:
            return 'unknown'
        if rel == 'changes_sampling':
            units = index(data['frames'])[frame].get('units', [])
            if len(set(units)) != 1 or first[0].keys() != second[0].keys():
                return 'unknown'
            return truth(first[0] != second[0])
        if rel == 'same_extent':
            return truth(first[1] == second[1])
        pairs = zip(first[1], second[1])
        if rel == 'overlaps':
            return truth(all(max(x,u) < min(y,v) for (x,y),(u,v) in pairs))
        return truth(all(x <= u and v <= y for (x,y),(u,v) in pairs))
    if rel == 'keyed':
        return 'pass' if spatial(left).get('table', spatial(left))['records'].get('primary_key') else 'unknown'
    if rel in ('annotates','references'):
        table = left['table']
        if not table.get('annotation'):
            return 'unknown'
        return 'pass' if any(ref['element'] == target['name'] for ref in table.get('references', [])) else 'unknown'
    if rel == 'preserves_kind':
        if any(e['kind'] == 'type:' + FAMILY[e['kind']] for e in (element,target)):
            return 'unknown'
        return truth(element['kind'] == target['kind'])
    arr = left['array']
    dims = index(arr['axes'])
    if rel == 'preserves_dtype':
        return truth(arr['data_type'] == right['array']['data_type'])
    if rel == 'removes_axis':
        before = right['array']['axes']
        return truth(axis in index(before) and arr['axes'] == [x for x in before if x['name'] != axis])
    if rel in ('has_z','planar'):
        return truth(('z' in dims) == (rel == 'has_z'))
    if rel == 'max_z_input':
        spec = load(HERE.parent / 'max-z.yaml')['input']
        if list(dims) != spec['axis_order'] or arr['data_type'] not in spec['data_types'] or any(
                dims[k]['size'] < n for k,n in spec['min_size'].items()):
            return 'fail'
        return 'unknown' if element['kind'] == 'type:Image' else truth(element['kind'] in spec['accepts'])
    raise ValueError('unsupported predicate: ' + rel)


def resolve(elements, binding):
    if isinstance(binding, str):
        binding = {'name': binding}
    require(isinstance(binding, dict) and set(binding) <= {'name','level'} and
            binding.get('name') in elements, 'invalid element binding')
    element = elements[binding['name']]
    level = binding.get('level', 0)
    obj = element
    if 'raster' in element:
        levels = element['raster']['levels']
        require(type(level) is int and 0 <= level < len(levels), 'invalid level')
        obj = levels[level]
    else:
        require('level' not in binding, 'level on non-raster')
    return element, obj


def compare(data, relation, left, right=None, frame=None, axis=None):
    """Apply a single predicate to elements of one dataset."""
    validate(data)
    elements = index(data['elements'])
    rule = index(load(HERE / 'contracts.yaml')['relations'])[relation]
    args = [resolve(elements, left)]
    if right is not None:
        args.append(resolve(elements, right))
    require(len(args) == len(rule['domains']), 'arity')
    for (element, _), domain in zip(args, rule['domains']):
        require(FAMILY[element['kind']] in DOMAINS[domain], 'domain mismatch')
    return evaluate(rule, args[0], args[1] if len(args) == 2 else None, frame, data, axis)


def check(data, profile, bindings, frame=None, post=False):
    warnings = validate(data)
    elements = index(data['elements'])
    profiles = index(load(HERE.parent / 'operations.yaml')['profiles'], 'id')
    p = profiles[profile]
    ports = {side[0] + str(n): port for side in ('inputs', 'outputs')
             for n, port in enumerate(p[side], 1) if post or side == 'inputs'}
    require(bindings.keys() <= ports.keys(), 'unknown port')
    selected = {}
    results = []
    for key, port in ports.items():
        if key not in bindings:
            require(port.get('optional'), 'missing required port ' + key)
            continue
        element, obj = resolve(elements, bindings[key])
        selected[key] = (element, obj)
        kind = element['kind']
        accepts = port['accepts']
        status = 'pass'
        if accepts and kind not in accepts and 'type:' + FAMILY[kind] not in accepts:
            status = 'unknown' if kind == 'type:' + FAMILY[kind] and any(
                FAMILY[a] == FAMILY[kind] for a in accepts) else 'fail'
        results.append({'relation': 'accepts', 'left': key, 'status': status})
    doc = load(HERE / 'contracts.yaml')
    contract = audit(doc)[profile]
    predicates = index(doc['relations'])
    invalid = {r['left'] for r in results if r['status'] == 'fail'}
    for clause in contract['constraints']:
        if clause['phase'] == 'ensure' and not post:
            continue
        a, b = clause['left'], clause.get('right')
        if a not in selected or (b and b not in selected):
            status = 'skip'
        else:
            status = ('unknown' if invalid.intersection((a,b)) else
                      evaluate(predicates[clause['relation']], selected[a], selected.get(b), frame, data, clause.get('axis')))
        results.append(dict(clause, status=status))
    states = {item['status'] for item in results}
    scope = 'clauses' if any('phase' in r and r['status'] != 'skip' for r in results) else 'ports_only'
    return {'scope': scope, 'status': 'fail' if 'fail' in states else 'unknown' if 'unknown' in states else 'pass',
            'checks': results, 'warnings': warnings}


if __name__ == '__main__':
    import argparse
    from collections import Counter
    import jsonschema

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('request', nargs='?', type=Path, help='YAML request; omit to audit catalog')
    args = parser.parse_args()
    try:
        doc = load(HERE / 'contracts.yaml')
        counts = Counter(r['evidence'] for r in doc['relations'])
        contracts = audit(doc)
        if args.request is None:
            clauses = [rule for c in contracts.values() for rule in c['constraints']]
            print(len(contracts), 'profiles;', len(clauses), 'constraints;', dict(counts))
        else:
            request = load(args.request)
            data = load(args.request.parent / request.pop('dataset'))
            require(type(request.get('post', False)) is bool, 'post must be boolean')
            report = check(data, **request)
            print(json.dumps(report, indent=2))
            sys.exit({'pass': 0, 'fail': 1, 'unknown': 2}[report['status']])
    except (KeyError, ValueError, TypeError, OSError, yaml.YAMLError, jsonschema.ValidationError) as err:
        print(json.dumps({'status': 'invalid', 'error': str(err)}))
        sys.exit(3)
