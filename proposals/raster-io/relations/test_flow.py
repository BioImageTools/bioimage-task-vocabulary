import unittest
from copy import deepcopy
from flow import plan, HERE, load


class FlowTest(unittest.TestCase):
    def setUp(self):
        self.data = load(HERE.parent / 'objects/example.yaml')
        self.steps = [
            dict(id='nuclei', profile='detect.instances', inputs={'i1':'stain'}),
            dict(id='features', profile='measure.instances', inputs={'i1':'nuclei','i2':'stain'}),
        ]

    def run_plan(self):
        return plan(self.data, self.steps, frame='slide')

    def test_grid_chain(self):
        report = self.run_plan()
        self.assertEqual(report['status'], 'conditional')
        self.assertEqual(report['steps'][1]['checks']['same_grid(i1,i2)'], 'inferred')
        self.steps[1]['inputs']['i2'] = {'name':'stain', 'level':1}
        self.assertEqual(self.run_plan()['status'], 'fail')

    def chain(self):
        self.steps[1]['variant'] = 'single_target'
        self.steps.extend([
            dict(id='calls',profile='classify.objects',inputs={'i1':'features'}, variant='keep_annotations'),
            dict(id='painted',profile='paint.classes',inputs={'i1':'nuclei','i2':'calls'})])

    def test_identity(self):
        self.chain()
        result = self.run_plan()
        paint = result['steps'][-1]
        self.assertEqual(paint['checks']['annotates(i2,i1)'], 'inferred')
        self.assertEqual(paint['checks']['resolved_join(i2,i1)'], 'unknown')
        self.assertIn('calls: unique_keys(i1)', paint['pending'])
        self.assertEqual(result['status'], 'unknown')
        self.steps[-1]['inputs']['i1'] = 'cells'
        self.assertEqual(self.run_plan()['status'], 'fail')

    def test_identity_alone_does_not_transfer(self):
        self.chain()
        del self.steps[2]['variant']
        self.assertEqual(self.run_plan()['steps'][-1]['checks']['annotates(i2,i1)'], 'unknown')

    def test_independent_branch(self):
        self.chain()
        self.steps[0]['inputs']['i1'] = 'spots'
        self.steps.append(dict(id='other',profile='detect.instances',inputs={'i1':'stain'}))
        self.assertEqual([r['status'] for r in self.run_plan()['steps']],
                         ['fail','blocked','blocked','blocked','conditional'])

    def test_projection(self):
        from flow import raster
        self.data['elements'].append(raster('zstack', 'zyx', [4,32,64], 'uint16'))
        self.steps = [dict(id='mip', profile='project.max-z', inputs={'i1':'zstack'}),
                      dict(id='second', profile='project.max-z', inputs={'i1':'mip'})]
        report = self.run_plan()
        out = report['steps'][0]['output']
        self.assertEqual([x['name'] for x in out['axes']], ['y','x'])
        self.assertEqual(out['dtype'], 'uint16')
        self.assertNotIn('grid', out)
        self.assertEqual(report['steps'][1]['status'], 'fail')

    def test_calibration(self):
        from flow import raster
        self.data['elements'].append(raster('alt','yx',[64,80],'uint16',frame='slide',
                                              spacing={'x':0.5,'y':0.5},origin={'x':10,'y':20}))
        self.steps[1]['inputs']['i2'] = 'alt'
        self.assertEqual(self.run_plan()['status'],'conditional')
        self.data['elements'][-1]['raster']['levels'][0].pop('placements')
        self.assertEqual(self.run_plan()['status'],'unknown')

    def test_ambiguous(self):
        self.steps = [dict(id='prediction',profile='predict.pixel',inputs={'i1':'stain'})]
        with self.assertRaisesRegex(ValueError, 'output_kind'):
            self.run_plan()
        self.steps[0]['output_kind'] = 'type:Label-class_map'
        self.assertEqual(self.run_plan()['steps'][0]['output']['kind'], 'type:Label-class_map')

    def test_bad_names(self):
        self.steps[0]['id'] = 'cells'
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            self.run_plan()
        self.steps.reverse()
        with self.assertRaisesRegex(ValueError, 'binding'):
            self.run_plan()

    def test_frame_propagates(self):
        self.steps = [dict(id='hits', profile='detect.spots',inputs={'i1':'stain'}),
                      dict(id='counts',profile='assign.points',inputs={'i1':'hits','i2':'cells'})]
        self.assertEqual(self.run_plan()['steps'][1]['checks']['same_frame(i1,i2)'], 'inferred')

    def test_cli(self):
        from flow import run_file
        self.assertEqual(run_file(HERE/'workflow.yaml')['status'], 'unknown')
        self.assertEqual(run_file(HERE/'quick.yaml')['status'], 'conditional')
