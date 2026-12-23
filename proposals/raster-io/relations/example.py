"""Small Python entry point: replace shape and dtype with array.shape and array.dtype."""
from flow import plan, raster


def example(shape=(512, 768), dtype='uint16'):
    image = raster('dapi', 'yx', shape, dtype, frame='slide',
                   spacing={'x':0.3, 'y':0.3}, origin={'x':0, 'y':0})
    data = dict(name='demo', elements=[image], frames=[
        dict(name='slide', axes=['x','y'], units=['micrometer','micrometer'])])
    steps = [dict(id='cells', profile='detect.instances', inputs={'i1':'dapi'}),
             dict(id='features', profile='measure.instances', inputs={'i1':'cells','i2':'dapi'})]
    return plan(data, steps, frame='slide')


if __name__ == '__main__':
    print(example()['steps'][-1])
