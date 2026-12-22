from check import check, ROOT, PORT, yaml
from copy import deepcopy
s = yaml.safe_load((ROOT/'stack.yaml').read_text())
a = s['axes']
uncal = dict(s, axes=[dict(name=i['name'],size=i['size']) for i in a])
physical = deepcopy(PORT)
physical['input']['require_calibration'] = True
cases = [
 ('stack', s, 'compatible'),
 ('pixel-only', uncal, 'compatible'),
 ('physical', uncal, 'unknown: calibration'),
 ('labels', dict(s,kind='type:Label-instance'), 'incompatible: kind'),
 ('probability',dict(s,kind='type:Image-probability',data_type='float32'),'incompatible: kind'),
 ('wrong dtype',dict(s,data_type='float64'),'incompatible: data_type'),
 ('2D',dict(s,axes=a[1:]),'incompatible: axis_order'),
 ('singleton',dict(s,axes=[dict(a[0],size=1)]+a[1:]),'incompatible: size'),
 ('transpose',dict(s,axes=a[::-1]),'incompatible: axis_order'),
 ('missing X',dict(s,axes=a[:2]),'invalid: spatial'),
 ('duplicate',dict(s,axes=a+a[:1]),'invalid: spatial'),
 ('zero scale',dict(s,axes=[dict(a[0],scale=0)]+a[1:]),'invalid: calibration'),
 ('floating labels',dict(s,kind='type:Label-instance',data_type='float32'),'invalid: noninteger'),
 ('unknown dtype',dict(s,data_type='typo'),'invalid:'),
 ('zero length',dict(s,axes=[dict(a[0],size=0)]+a[1:]),'invalid: 0'),
]
for name, d, expected in cases:
    status, out = check(d,physical if name=='physical' else PORT)
    assert status.startswith(expected), (name,status,expected)
    assert out == (dict(d,axes=d['axes'][1:]) if expected=='compatible' else None)
    print(name, status)
print(len(cases),'passed')
