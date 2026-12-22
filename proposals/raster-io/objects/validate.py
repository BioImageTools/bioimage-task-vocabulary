"""Validate a descriptor, not the backing pixels, geometries or rows."""
import json
import math
from pathlib import Path
import sys

import jsonschema
import yaml

HERE = Path(__file__).resolve().parent
SCHEMA = json.loads((HERE / 'objects.schema.json').read_text())
VALIDATOR = jsonschema.validators.validator_for(SCHEMA)(SCHEMA)
KINDS = yaml.safe_load((HERE.parents[2] / 'vocabulary/object_types.yaml').read_text())
FAMILY = {item['id']: root['id'].split(':')[1] for root in KINDS['object_types']
          for item in [root] + root.get('subtypes', [])}
REP = dict(Image='raster', Label='raster', PointCloud='points', Vector='shapes',
           Table='table', Graph='graph', Mesh='mesh', Files='files')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def index(rows, key='name'):
    result = {row[key]: row for row in rows}
    require(len(result) == len(rows), f'duplicate {key}')
    return result


def records(data):
    columns = index(data['columns'])
    keys = data.get('primary_key', [])
    require(len(keys) == len(set(keys)) and all(
        k in columns and not columns[k].get('nullable') for k in keys), 'invalid primary key')
    return {k: c['data_type'] for k, c in columns.items()}


def placements(obj, axes, frames):
    for name, mapping in index(obj.get('placements', []), 'frame').items():
        require(name in frames, 'unknown frame')
        src = mapping['input_axes']
        require(set(src) == set(axes) and len(src) == len(axes), 'placement axes')
        coeff = mapping['coefficients']
        require(len(coeff) == (len(src)+1)*len(frames[name]['axes']) and
                all(math.isfinite(x) for x in coeff), 'affine coefficients')


def raster(obj, family, frames):
    previous = None
    for level in obj['levels']:
        a = level['array']
        dtype = a['data_type']
        dims = {k: v['size'] for k, v in index(a['axes']).items()}
        require({'x','y'} <= dims.keys() <= set('tczyx') and all(dims.values()), 'raster axes')
        require(dtype != 'string' and (family == 'Label' or dtype != 'bool'), 'pixel type')
        if family == 'Label':
            require('c' not in dims and 'channel_names' not in obj and
                    dtype.startswith(('int','uint','bool')), 'label type or channel')
            if 'background' in obj:
                bits = 1 if dtype == 'bool' else int(dtype.removeprefix('u').removeprefix('int'))
                limit = 2 ** (bits - int(dtype.startswith('int')))
                require((-limit if dtype.startswith('int') else 0) <= obj['background'] < limit,
                        'background out of range')
        else:
            require('background' not in obj and ('channel_names' not in obj or
                    len(obj['channel_names']) == dims.get('c', 1)), 'image channels or background')
        if previous:
            old, old_type = previous
            require(list(old) == list(dims) and old_type == dtype and all(
                (dims[k] == old[k] if k in 'ct' else dims[k] <= old[k]) for k in dims), 'pyramid')
        previous = dims, dtype
        placements(level, dims.keys() & set('xyz'), frames)


def grid_match(a, b, frame):
    """Exact direct spatial indexing within one validated dataset, at selected levels."""
    def signature(level):
        m = index(level.get('placements', []), 'frame').get(frame)
        if m is None:
            return None
        axes = [(d['name'], d['size']) for d in level['array']['axes'] if d['name'] in ('x','y','z')]
        names = m['input_axes']
        width = len(names) + 1
        c = m['coefficients']
        return axes, [c[i+j] for i in range(0, len(c), width)
                      for j in [names.index(k) for k, _ in axes] + [width-1]]
    left, right = signature(a), signature(b)
    return 'unknown' if None in (left, right) else ('same' if left == right else 'different')


def validate(data):
    VALIDATOR.validate(data)

    def check_presence(value):
        require(value is not None, 'omit unknown attributes rather than using null')
        if isinstance(value, (list, dict)):
            for child in value.values() if isinstance(value, dict) else value:
                check_presence(child)
    check_presence(data)
    frames = index(data.get('frames', []))
    for frame in frames.values():
        axes = frame['axes']
        require(set(axes) in ({'x','y'}, set('xyz')) and len(axes) == len(set(axes)) and
                len(frame.get('units', axes)) == len(axes), 'frame axes or units')
    elements = index(data['elements'])
    warnings = []
    for e in elements.values():
        family = FAMILY.get(e['kind'])
        require(family in REP and set(e) == {'kind','name',REP[family]}, 'kind/representation mismatch')
        obj = e[REP[family]]
        if family == 'Files':
            require(obj, 'empty file set')
        elif family in ('Image','Label'):
            raster(obj, family, frames)
        elif family in ('PointCloud','Vector'):
            cols = records(obj['records'])
            key = obj['instance_column']
            require(key in cols, 'missing instance column')
            axes = obj.get('coordinates', ['x','y'])
            if family == 'PointCloud':
                require(set(axes) in ({'x','y'}, set('xyz')) and len(set(axes)) == len(axes)
                        and all(cols.get(k, '').startswith(('float','int','uint')) for k in axes),
                        'point coordinates')
            else:
                require(obj['records'].get('primary_key') == [key], 'shape identity')
            placements(obj, axes, frames)
        elif family == 'Table':
            cols = records(obj['records'])
            ann = obj.get('annotation')
            require(ann or not obj.get('references'), 'references without annotation')
            if ann:
                region, inst = ann['region_key'], ann['instance_key']
                require(region != inst and cols.get(region) == 'string' and inst in cols, 'annotation columns')
            seen = set()
            for ref in obj.get('references', []):
                pair = ref['element'], ref['instance']
                require(pair not in seen, 'duplicate instance reference')
                seen.add(pair)
                target = elements.get(pair[0])
                if not target:
                    warnings.append(f'unresolved element: {pair[0]}')
                    continue
                require(target['kind'] in ('type:Label-instance','type:Vector','type:PointCloud'),
                        'not an instance target')
                if 'points' in target:
                    pts = target['points']
                    require(pts['records'].get('primary_key') == [pts['instance_column']], 'nonunique point key')
                if 'raster' in target:
                    require(str(int(pair[1])) == pair[1] and int(pair[1]) != target['raster'].get('background'),
                            'invalid label reference')
        elif family == 'Mesh':
            for key, names, types in [('vertices',['vertex','xyz'],('float',)),
                                      ('faces',['face','corner'],('uint','int'))]:
                arr = obj[key]
                require(list(index(arr['axes'])) == names and arr['axes'][1]['size'] == 3
                        and arr['data_type'].startswith(types), 'mesh layout')
            placements(obj, 'xyz', frames)
        elif family == 'Graph':
            nodes, edges = records(obj['nodes']), records(obj['edges'])
            keys = obj['nodes'].get('primary_key', [])
            require(len(keys) == 1 and obj['source'] != obj['target'] and
                    edges.get(obj['source']) == edges.get(obj['target']) == nodes[keys[0]], 'graph endpoints')
    return warnings


if __name__ == '__main__':
    for warning in validate(yaml.safe_load(Path(sys.argv[1]).read_text())):
        print('Warning:', warning)
    print('Descriptor valid; payload not inspected')
