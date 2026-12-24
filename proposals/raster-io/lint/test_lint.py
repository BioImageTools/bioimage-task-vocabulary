import json
import unittest
from btv_lint import scan


class Tests(unittest.TestCase):
    def ids(self, src, name='test.py'):
        return [f['rule'] for f in scan(name, src)['findings']]

    def test_label_resize(self):
        src = "from skimage.measure import label as seg\nimport skimage.transform as tr\na=seg(mask)\ny=tr.resize(a,(6,8),order=1)"
        hit = scan('x.py', src)['findings'][0]
        self.assertEqual((hit['rule'],hit['line'],hit['severity']),('BTV101',4,'conflict'))
        self.assertEqual(self.ids(src.replace('order=1','order=0, preserve_range=True, anti_aliasing=False')), [])
        self.assertEqual(self.ids(src.replace('a=seg(mask)','a=raw')), [])

    def test_measure(self):
        src = ("import numpy as np\nfrom skimage.measure import label, regionprops\n"
               "im=np.zeros((12, 14))\na=label(im[:10,:10])\nregionprops(a, intensity_image=im[1:11,:10])")
        self.assertEqual(self.ids(src), ['BTV202'])
        self.assertEqual(self.ids(src.replace('1:11','0:10')), [])
        self.assertEqual(self.ids(src.replace('1:11','0:9')), ['BTV201'])
        self.assertEqual(self.ids(src.replace('im[1:11,:10]', 'other')), ['BTV203'])

    def test_reassignment(self):
        self.assertFalse(self.ids('from skimage.measure import label\nfrom skimage.transform import resize\nx=label(y)\nx=raw\nresize(x,(8,8))'))

    def test_narrow(self):
        src='import numpy as np\nfrom skimage.measure import label\na=label(mask)\nb=a.astype(np.uint8)'
        self.assertEqual(self.ids(src), ['BTV102'])

    def test_notebook(self):
        cells = [dict(cell_type='code',source=s) for s in ['from skimage.measure import label\nfrom skimage.transform import resize\na=label(mask)', 'resize(a,(4,4))']]
        out=scan('x.ipynb',json.dumps(dict(cells=cells)))
        self.assertEqual(out['findings'][0]['cell'], 2)

    def test_macro(self):
        src = '// run("8-bit");\nrun("Measure");\nrun("8-bit"); run("Measure");'
        self.assertEqual(self.ids(src,'x.ijm'), ['BTV301'])
        self.assertFalse(self.ids('run("8-bit");selectWindow("original"); run("Measure");','x.ijm'))
        self.assertFalse(self.ids('/*run("8-bit");*/run("Measure");','x.ijm'))
        self.assertEqual(self.ids('run("Set Scale...", "distance=10 known=5 unit=um global");','x.ijm'), ['BTV302'])

    def test_pipeline(self):
        src = ("CellProfiler Pipeline: test\nNamesAndTypes:[module_num:3|enabled:True]\n"
               "    Assign a name to:Images matching rules\n    Image set matching method:Order\n    Assignments count:2\n")
        self.assertEqual(self.ids(src,'x.cppipe'), ['BTV401'])
        for before, after in [('Order','Metadata'),('True','False'),('count:2','count:1')]:
            self.assertFalse(self.ids(src.replace(before,after),'x.cppipe'))

    def test_pair(self):
        from pathlib import Path
        for name, expected in [('risky.py',['BTV202','BTV101']),('corrected.py',[])]:
            src = (Path(__file__).parent/'examples'/name).read_text()
            self.assertEqual(self.ids(src), expected)

    def test_dynamic_and_html(self):
        from btv_lint import report
        src = 'from skimage.measure import label\nfrom skimage.transform import resize\nresize(label(x), shape, **kwargs)'
        r=scan('<img onerror=bad>.py',src)
        self.assertEqual(r['findings'][0]['severity'],'review')
        self.assertNotIn('<img onerror', report([r]))

    def test_no_execution(self):
        self.assertEqual(self.ids('raise RuntimeError()'), [])
        with self.assertRaises(ValueError):
            scan('unknown.ilp','')

    def test_tiff_crops(self):
        src = ("import tifffile as tf\nfrom skimage.measure import label, regionprops\n"
               "im=tf.imread('image.tif')\nids=label(im[0:99,0:99]>5)\nregionprops(ids,im[0:99,1:100])")
        self.assertEqual(self.ids(src), ['BTV204'])
        self.assertEqual(self.ids(src.replace('1:100','0:99')), ['BTV203'])

    def test_no_fabricated_axis(self):
        src = 'run("Z Project...", "projection=[Max Intensity]");'
        self.assertEqual(self.ids(src,'test.ijm'),['BTV303'])

    def test_control(self):
        self.assertFalse(self.ids('import skimage.transform as tr\ntr.resize(im,(6,8),order=1)'))
        self.assertEqual(self.ids('from skimage.measure import label\nfrom skimage.transform import resize\nresize(label(x),(2,2),order=0,anti_aliasing=True)'),['BTV101'])
