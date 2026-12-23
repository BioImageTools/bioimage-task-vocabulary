"""Forward-only symbolic preflight. No data processing or proof of runtime results."""
import json
import sys
from pathlib import Path

import jsonschema
import yaml

from rules import HERE, FAMILY, audit, evaluate, index, load, placement, require, resolve, validate


def raster(name, axes, shape, dtype, *, kind='type:Image-intensity', frame=None,
           spacing=None, origin=None):
    """Build a single-level object. If calibrated, frame order must be x,y[,z]."""
    require(len(axes) == len(shape) and len(set(axes)) == len(axes), 'axis count or duplicate')
    dims = [{'name': a, 'size': int(n)} for a,n in zip(axes,shape)]
    require(all(not isinstance(n, bool) and n == d['size'] and n > 0 for n,d in zip(shape,dims)),
            'expected positive integer sizes')
    level = {'array': {'axes': dims, 'data_type': str(dtype)}}
    if any(x is not None for x in (frame, spacing, origin)):
        order = [a for a in 'xyz' if a in axes]
        require(frame and spacing and origin and set(order) == set(spacing) == set(origin)
                and all(v > 0 for v in spacing.values()), 'specify frame, spacing and origin for every spatial axis')
        coeff = []
        for a in order:
            coeff.extend([spacing[a] if b == a else 0 for b in order] + [origin[a]])
        level['placements'] = [dict(frame=frame, input_axes=order, coefficients=coeff)]
    return dict(name=name, kind=kind, raster={'levels':[level]})


def accepts(kind, allowed):
    parent = 'type:' + FAMILY[kind]
    if not allowed or kind in allowed or parent in allowed:
        return 'pass'
    if kind == parent and any(FAMILY[a] == FAMILY[kind] for a in allowed):
        return 'unknown'
    return 'fail'


def observe(elements, binding, frame):
    element, obj = resolve(elements, binding)
    name = element['name']
    data = dict(name=name, kind=element['kind'], observed=(element, obj), pending=[])
    if frame and placement(obj, frame):
        data['frame'] = frame
    if 'raster' in element:
        level = binding.get('level', 0) if isinstance(binding, dict) else 0
        data.update(grid=f'{name}[{level}]', source=(element, obj),
                    axes=obj['array']['axes'], dtype=obj['array']['data_type'])
    if 'table' in element:
        table = element['table']
        data['keyed'] = bool(table['records'].get('primary_key'))
        data['targets'] = sorted({r['element'] for r in table.get('references', []) if r['element'] in elements})
    return data


def status_of(predicate, args, frame, data, axis):
    rel = predicate['name']
    if predicate['evidence'] != 'descriptor':
        return 'unknown'
    if all('observed' in a for a in args):
        return evaluate(predicate, args[0]['observed'], args[1]['observed'] if len(args)>1 else None,
                        frame, data, axis)
    if rel in ('max_z_input', 'has_z', 'planar'):
        fact = args[0]
        if 'axes' not in fact:
            return 'unknown'
        if rel == 'max_z_input' and 'dtype' not in fact:
            return 'unknown'
        # Only pass known array facts. No placement or pixel values are synthesized.
        view = ({'kind':fact['kind']}, {'array':{'axes':fact['axes'], 'data_type':fact.get('dtype')}})
        result = evaluate(predicate, view, None, frame, data, axis)
        return 'inferred' if result == 'pass' else result
    if rel == 'keyed' and args[0].get('keyed'):
        return 'inferred'
    if rel == 'annotates':
        table, target = args
        if target['name'] in table.get('targets', []):
            return 'inferred'
        return 'fail' if table.get('exclusive') else 'unknown'
    if rel == 'same_frame' and frame and all(a.get('frame') == frame for a in args):
        return 'inferred'
    if rel == 'same_grid' and all('source' in a for a in args):
        result = evaluate(predicate, args[0]['source'], args[1]['source'], frame, data, axis)
        return 'inferred' if result == 'pass' else result
    return 'unknown'


def transfer(facts, inputs, clause):
    rel = clause['relation']
    src = inputs.get(clause.get('right'), {})
    if rel == 'preserves_kind':
        facts['kind'] = src['kind']
    if rel == 'preserves_dtype' and 'dtype' in src:
        facts['dtype'] = src['dtype']
    if rel == 'removes_axis' and 'axes' in src:
        facts['axes'] = [d for d in src['axes'] if d['name'] != clause['axis']]
    if rel == 'annotates':
        facts['targets'] = [src['name']]
    if rel == 'keyed':
        facts['keyed'] = True
    if rel in ('same_frame','preserves_grid') and 'frame' in src:
        facts['frame'] = src['frame']
    if rel == 'preserves_grid':
        for key in ('grid', 'source'):
            if key in src:
                facts[key] = src[key]


def plan(data, steps, frame=None):
    warnings = validate(data)
    require(frame is None or frame in index(data.get('frames', [])), 'unknown frame')
    elements = index(data['elements'])
    profiles = index(load(HERE.parent / 'operations.yaml')['profiles'], 'id')
    doc = load(HERE / 'contracts.yaml')
    contracts = audit(doc)
    predicates = index(doc['relations'])
    require(isinstance(steps, list) and steps, 'expected non-empty steps')
    outputs, reports = {}, []
    for step in steps:
        require(isinstance(step, dict) and set(step) <= {'id','profile','inputs','output_kind','variant'}, 'step fields')
        name, profile, bindings = step['id'], step['profile'], step['inputs']
        require(isinstance(name, str) and name.strip() and name not in outputs and name not in elements,
                'duplicate or empty output name')
        require(profile in profiles, 'unknown profile: ' + str(profile))
        spec = profiles[profile]
        variant = step.get('variant')
        require(variant is None or (profile, variant) in {
            ('measure.instances','single_target'), ('classify.objects','keep_annotations')},
            'unsupported implementation variant')
        ports = {f'i{i}': p for i,p in enumerate(spec['inputs'], 1)}
        require(isinstance(bindings, dict) and bindings.keys() <= ports.keys(), 'unknown port')
        choices = spec['outputs'][0]['accepts']
        kind = step.get('output_kind', choices[0] if len(choices)==1 else None)
        require(kind in choices, 'select output_kind from ' + str(choices))
        checks, inputs, pending = {}, {}, []
        for port, definition in ports.items():
            if port not in bindings:
                require(definition.get('optional'), 'missing required port ' + port)
                continue
            ref = bindings[port]
            if isinstance(ref, str) and ref in outputs:
                fact = outputs[ref]
            else:
                fact = observe(elements, ref, frame)
            inputs[port] = fact
            pending.extend(fact['pending'])
            checks[f'accepts({port})'] = accepts(fact['kind'], definition['accepts'])
        blocked = any(f.get('blocked') for f in inputs.values())
        clauses = contracts[profile]['constraints']
        if not blocked and 'fail' not in checks.values():
            for c in clauses:
                if c['phase'] != 'require':
                    continue
                keys = [c[k] for k in ('left','right') if k in c]
                rel = c['relation']
                label = f"{rel}({','.join(keys)})"
                checks[label] = (status_of(predicates[rel], [inputs[k] for k in keys], frame, data, c.get('axis'))
                                 if all(k in inputs for k in keys) else 'skip')
        pending.extend(name + ': ' + k for k,v in checks.items() if v == 'unknown')
        pending = sorted(set(pending))
        state = ('blocked' if blocked else 'fail' if 'fail' in checks.values() else
                 'unknown' if pending else 'conditional')
        facts = dict(name=name, kind=kind, pending=pending, blocked=state in ('fail','blocked'))
        ensures = [c for c in clauses if c['phase'] == 'ensure']
        if not facts['blocked']:
            for clause in ensures:
                transfer(facts, inputs, clause)
            if variant == 'single_target':
                facts.update(keyed=True, exclusive=True)
            elif variant == 'keep_annotations':
                for key in ('keyed', 'targets', 'exclusive'):
                    if key in inputs['i1']:
                        facts[key] = inputs['i1'][key]
        outputs[name] = facts
        public = {k:v for k,v in facts.items() if k not in ('source','blocked','pending')}
        reports.append(dict(id=name, profile=profile, variant=variant, inputs=bindings, status=state, checks=checks, pending=pending,
                            output=None if facts['blocked'] else public, verify_after_run=ensures))
    states = {r['status'] for r in reports}
    return dict(status='fail' if 'fail' in states else 'unknown' if 'unknown' in states else 'conditional',
                steps=reports, warnings=warnings)


def run_file(path):
    path = Path(path)
    request = load(path)
    require(isinstance(request, dict) and set(request) <= {'dataset','frame','steps'}, 'workflow fields')
    return plan(load(path.parent / request['dataset']), request['steps'], request.get('frame'))


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workflow', type=Path, nargs='?', default=HERE / 'quick.yaml')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args()
    try:
        report = run_file(args.workflow)
    except (ValueError, KeyError, TypeError, OSError, yaml.YAMLError, jsonschema.ValidationError) as exc:
        print(json.dumps(dict(status='invalid', error=str(exc))))
        sys.exit(3)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for row in report['steps']:
            print(row['id'], row['profile'], row['status'], sep='  ')
            for k,v in row['checks'].items():
                if v not in ('skip','pass'):
                    print('  ', k, v)
            if row['output']:
                print('  ', json.dumps(row['output']))
        print('Plan:', report['status'], '(not a runtime validation)')
        for warning in report['warnings']:
            print('Warning:', warning)
    sys.exit({'conditional':0,'fail':1,'unknown':2}[report['status']])
