import sys
import numpy as np
from dataset import VideoDataset

arr = np.load(sys.argv[1])
y_true, y_prob = arr
expected = np.array([l for _, l in VideoDataset(split="val").samples])
print("shape", arr.shape)
print("labels match val order:", np.array_equal(y_true.astype(int), expected))
print("prob range:", float(y_prob.min()), float(y_prob.max()))
print("nan:", bool(np.isnan(y_prob).any()))