"""Validate metadata and predict the output descriptor, not the pixels."""
import json, math, sys
from pathlib import Path
import yaml, jsonschema
ROOT = Path(__file__).resolve().parent
SCHEMA = json.loads((ROOT/'raster.schema.json').read_text())
PORT = yaml.safe_load((ROOT/'max-z.yaml').read_text())

def check(d, port=PORT):
    try:
        jsonschema.validate(d, SCHEMA)
    except jsonschema.ValidationError as e:
        return 'invalid: ' + e.message, None
    axes = d['axes']
    names = [a['name'] for a in axes]
    if len(set(names)) != len(names) or not {'x','y'} <= set(names):
        return 'invalid: spatial axes or duplicates', None
    for a in axes:
        if 'scale' in a or 'unit' in a:
            if (a['name'] not in ('x','y','z') or 'unit' not in a or
                    not 0 < a.get('scale',0) < math.inf):
                return 'invalid: calibration', None
    if d['kind'].startswith('type:Label-') and not d['data_type'].startswith('uint'):
        return 'invalid: noninteger label', None
    p = port['input']
    if d['kind'] not in p['accepts']:
        return 'incompatible: kind', None
    if d['data_type'] not in p['data_types']:
        return 'incompatible: data_type', None
    if names != p['axis_order']:
        return 'incompatible: axis_order', None
    if any(a['size'] < p['min_size'].get(a['name'],1) for a in axes):
        return 'incompatible: size', None
    if p['require_calibration'] and any('scale' not in a for a in axes if a['name'] in ('x','y','z')):
        return 'unknown: calibration', None
    out = port['output']
    if out['preserve'] != ['kind','data_type','retained_axes'] or out['drop_axis'] != 'z':
        raise ValueError('Only max-z contract supported')
    return 'compatible', dict(d, axes=[a for a in axes if a['name'] != out['drop_axis']])

if __name__ == '__main__':
    status, result = check(yaml.safe_load(Path(sys.argv[1]).read_text()))
    print(json.dumps(dict(status=status, predicted_output=result), allow_nan=False))
    sys.exit(0 if result else 1)
