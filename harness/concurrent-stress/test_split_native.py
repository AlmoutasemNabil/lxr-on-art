import subprocess,sys
import runner as r
subprocess.run([sys.executable,'-u','test_audit_matrix.py','split-compat-v1'],check=True)
r.run('split-diagnostics-v1',['python3','/record/run_audit_cases.py','--prefix','split-diagnostic-v1'],seconds=1200,images='boot-images-v4')
