"""Matched controls. Run with scikit-image 0.26.0, not patient data."""
import numpy as np
from skimage.measure import label, regionprops
from skimage.transform import resize

# Two equally sized crops on the same image, using the same origin.
image = np.zeros((6, 7), dtype=np.uint16)
image[2:4, 2:4] = 100
objects = label(image[:, 0:6] > 0)
measured = regionprops(objects, intensity_image=image[:, 0:6])
print('Object mean:', measured[0].intensity_mean)

# Sparse objects: resampling should not create new object IDs.
mask = np.zeros((2, 7), dtype=bool)
mask[:, ::2] = True
ids = label(mask)
scaled = resize(ids, (2, 14), order=0, anti_aliasing=False, mode='edge', preserve_range=True)
print('IDs before:', np.unique(ids))
print('Values after:', np.unique(scaled))
