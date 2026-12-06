"""Run in the build container with matching LD_LIBRARY_PATH; no workload."""
import ctypes,json,os,sys
from pathlib import Path
variant=sys.argv[1]
p=Path('/metrics')/variant/'libsignal_metrics.so'
ctypes.CDLL(str(p),mode=os.RTLD_NOW)
print(json.dumps({'variant':variant,'rtld_now_load':'passed','path':str(p)}))
