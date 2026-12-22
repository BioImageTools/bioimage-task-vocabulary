import unittest
from copy import deepcopy
from rules import check, load, HERE


class Tests(unittest.TestCase):
    def setUp(self):
        self.data = load(HERE.parent / 'objects/example.yaml')
        self.cells = self.data['elements'][1]['raster']['levels'][0]

    def detect(self):
        return check(self.data, 'detect.instances', {'i1': 'stain', 'i2': 'cells'}, 'slide')

    def test_mask(self):
        self.assertEqual(self.detect()['status'], 'pass')
        self.cells['placements'][0]['coefficients'][2] += 1
        self.assertEqual(self.detect()['status'], 'fail')
        del self.cells['placements']
        self.assertEqual(self.detect()['status'], 'unknown')
    def test_all_profiles(self):
        from rules import audit
        profiles = load(HERE.parent / 'operations.yaml')['profiles']
        self.assertEqual(set(audit()), {p['id'] for p in profiles})
        bad = load(HERE / 'contracts.yaml')
        bad['contracts'][0]['constraints'][0]['left'] = 'i99'
        with self.assertRaisesRegex(ValueError, 'port'):
            audit(bad)

    def test_output(self):
        report = check(self.data, 'detect.instances', {'i1':'stain','o1':'cells'}, 'slide', True)
        self.assertEqual(report['status'], 'pass')
        self.assertIn('skip', {x['status'] for x in report['checks']})
        self.cells['array']['axes'][0]['size'] += 1
        self.assertEqual(check(self.data, 'detect.instances', {'i1':'stain','o1':'cells'}, 'slide', True)['status'], 'fail')

    def test_annotation(self):
        report = check(self.data, 'paint.classes', {'i1':'cells','i2':'measurements'})
        self.assertEqual(report['status'], 'unknown')  # key existence not verified
        self.assertIn(('annotates','pass'), {(x['relation'], x['status']) for x in report['checks']})

    def test_projection(self):
        self.assertEqual(check(self.data, 'project.max-z', {'i1':'stain'})['status'], 'fail')

    def test_mismatch(self):
        self.assertEqual(check(self.data, 'detect.instances', {'i1':'spots','i2':'cells'})['status'], 'fail')
    def test_geometry(self):
        from rules import compare
        def result(predicate):
            return compare(self.data, predicate, 'stain', 'cells', 'slide')
        self.assertEqual(result('same_extent'), 'pass')
        self.assertEqual(result('changes_sampling'), 'fail')
        self.cells['placements'][0]['coefficients'][2] += 40
        self.assertEqual(result('overlaps'), 'fail')  # touching edges
        self.assertEqual(result('same_frame'), 'pass')
        self.assertEqual(result('contains_grid'), 'fail')
        self.cells['placements'][0]['coefficients'][1] = 1
        self.assertEqual(result('same_extent'), 'unknown')

    def test_levels(self):
        bindings = {'i1':'stain', 'o1':{'name':'stain','level':1}}
        self.assertEqual(check(self.data, 'rescale.image', bindings, 'slide', True)['status'], 'pass')
        del self.data['frames'][0]['units']
        self.assertEqual(check(self.data, 'rescale.image', bindings, 'slide', True)['status'], 'unknown')

    def test_projection_output(self):
        image = deepcopy(self.data['elements'][0])
        image['name'] = 'stack'
        image['raster']['levels'] = [image['raster']['levels'][0]]
        level = image['raster']['levels'][0]
        del level['placements']
        level['array']['axes'][0] = {'name':'z','size':2}
        output = deepcopy(image)
        output['name'] = 'projection'
        arr = output['raster']['levels'][0]['array']
        arr['axes'].pop(0)
        self.data['elements'].extend([image,output])
        def status():
            return check(self.data, 'project.max-z', {'i1':'stack','o1':'projection'},post=True)['status']
        self.assertEqual(status(), 'pass')
        arr['data_type'] = 'float32'
        self.assertEqual(status(), 'fail')

    def test_wrong_binding(self):
        with self.assertRaisesRegex(ValueError, 'required'):
            check(self.data, 'paint.classes', {'i1':'cells'})
        with self.assertRaisesRegex(ValueError, 'level'):
            check(self.data, 'score.qc', {'i1':{'name':'stain','level':-1}})

    def test_preflight_scope(self):
        report = check(self.data, 'export.exchange', {'i1':'cells'})
        self.assertEqual(report['scope'], 'ports_only')
        report = check(self.data, 'export.exchange', {'i1':'cells','o1':'manifest'},post=True)
        self.assertEqual(report['status'], 'unknown')
    def test_generic_axis(self):
        from rules import compare
        self.assertEqual(compare(self.data, 'removes_axis', 'cells', 'stain', axis='c'), 'pass')
        self.assertEqual(compare(self.data, 'removes_axis', 'cells', 'stain', axis='z'), 'fail')
        with self.assertRaisesRegex(ValueError, 'axis'):
            compare(self.data, 'removes_axis', 'cells', 'stain')

    def test_arity(self):
        bad = load(HERE / 'contracts.yaml')
        bad['contracts'][0]['constraints'][0]['right'] = 'i1'
        from rules import audit
        with self.assertRaisesRegex(ValueError, 'arity'):
            audit(bad)
    def test_each_contract_dispatches(self):
        from rules import FAMILY
        examples = {FAMILY[e['kind']]:e for e in self.data['elements']}
        for p in load(HERE.parent / 'operations.yaml')['profiles']:
            with self.subTest(profile=p['id']):
                data = deepcopy(self.data)
                bindings = {}
                for side in ('inputs','outputs'):
                    for i,port in enumerate(p[side],1):
                        key = side[0] + str(i)
                        kind = (port['accepts'] or ['type:Image'])[0]
                        obj = deepcopy(examples[FAMILY[kind]])
                        obj.update(name=key,kind=kind)
                        data['elements'].append(obj)
                        bindings[key] = key
                result = check(data, p['id'], bindings, 'slide', True)
                self.assertIn(result['status'], ('pass','fail','unknown'))
                self.assertNotIn('skip', {r['status'] for r in result['checks']})
