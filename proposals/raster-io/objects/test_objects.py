import unittest

import jsonschema
import yaml

from validate import HERE, FAMILY, REP, SCHEMA, grid_match, validate


class TestObjects(unittest.TestCase):
    def setUp(self):
        self.data = yaml.safe_load((HERE / 'example.yaml').read_text())
        self.e = {item['name']: item for item in self.data['elements']}
        self.image = self.e['stain']['raster']['levels'][0]
        self.label = self.e['cells']['raster']['levels'][0]
        self.refs = self.e['measurements']['table']['references']

    def invalid(self, reason):
        with self.assertRaisesRegex(ValueError, reason):
            validate(self.data)

    def test_coverage(self):
        self.assertEqual(validate(self.data), [])
        self.assertEqual({FAMILY[e['kind']] for e in self.e.values()}, set(REP))
        self.assertEqual(set(FAMILY.values()), set(REP))
        fields = yaml.safe_load((HERE / 'fields.yaml').read_text())
        profiles = yaml.safe_load((HERE.parent / 'operations.yaml').read_text())['profiles']
        self.assertEqual(set(fields), {f for p in profiles for port in p['inputs'] + p['outputs']
                                       for f in port['fields']})
        for info in fields.values():
            cls, _, prop = info['anchor'].partition('.')
            self.assertIn(cls, SCHEMA['$defs'])
            if prop:
                self.assertIn(prop, SCHEMA['$defs'][cls]['properties'])

    def test_grid(self):
        self.assertEqual(grid_match(self.image, self.label, 'slide'), 'same')
        self.label['placements'][0]['coefficients'][2] += 1
        self.assertEqual(grid_match(self.image, self.label, 'slide'), 'different')
        del self.label['placements']
        self.assertEqual(grid_match(self.image, self.label, 'slide'), 'unknown')

    def test_named_axes(self):
        self.label['placements'][0].update(input_axes=['y','x'], coefficients=[0,0.5,10,0.5,0,20])
        self.assertEqual(grid_match(self.image, self.label, 'slide'), 'same')

    def test_duplicate_element(self):
        self.e['tracks']['name'] = 'cells'
        self.invalid('duplicate name')

    def test_wrong_representation(self):
        self.e['spots']['kind'] = 'type:Mesh'
        self.invalid('kind/representation')

    def test_wrong_dtype(self):
        self.label['array']['data_type'] = 'float32'
        self.invalid('label type')

    def test_missing_dimension(self):
        del self.label['array']['axes'][0]['size']
        with self.assertRaises(jsonschema.ValidationError):
            validate(self.data)

    def test_bad_pyramid(self):
        self.e['stain']['raster']['levels'][1]['array']['axes'][1]['size'] = 100
        self.invalid('pyramid')

    def test_duplicate_placement(self):
        self.label['placements'] *= 2
        self.invalid('duplicate frame')

    def test_bad_matrix(self):
        self.label['placements'][0]['coefficients'].pop()
        self.invalid('affine')

    def test_scoped_reference(self):
        self.refs[1]['element'] = 'cells'
        self.invalid('duplicate instance')

    def test_background(self):
        self.refs[0]['instance'] = '0'
        self.invalid('invalid label')

    def test_dangling(self):
        self.refs[0]['element'] = 'missing'
        self.assertEqual(validate(self.data), ['unresolved element: missing'])

    def test_point_annotation(self):
        self.refs[0]['element'] = 'spots'
        del self.e['spots']['points']['records']['primary_key']
        self.invalid('nonunique point')

    def test_mesh(self):
        self.e['surface']['mesh']['faces']['data_type'] = 'float64'
        self.invalid('mesh layout')

    def test_edge(self):
        self.e['tracks']['graph']['source'] = 'missing'
        self.invalid('graph endpoints')

    def test_files(self):
        self.e['manifest']['files'] = []
        self.invalid('empty file')
