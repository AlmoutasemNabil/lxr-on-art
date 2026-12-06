"""Compare the completed replay's start/end hashes to both frozen harnesses."""
from pathlib import Path
import datetime
import hashlib
import json

O=Path(__file__).resolve().parent
D=O/'v6-validator-integrity-after-replay.json'
def read(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    assert not D.exists()
    protocol=read(O/'partial-v7-revalidation-v6/protocol.json')
    summary=read(O/'partial-v7-revalidation-v6/summary.json')
    assert summary['status']=='passed' and summary['records']==33893
    names=('validate_stress_case.py','validate_stress_case_v6.py','validate_cm_cycle_v6.py','cm_reference_validator.py')
    hashes={n:sha(O/n) for n in names}
    for version in ('harness-candidate-v6','harness-candidate-v7'):
        manifest=read(O/version/'manifest.json')
        assert all(hashes[n]==manifest[n]==sha(O/version/n) for n in names)
    assert protocol['validator_sha256']==summary['validator_sha256']==hashes['validate_stress_case.py']==hashes['validate_stress_case_v6.py']
    assert protocol['cycle_validator_sha256']==summary['cycle_validator_sha256']==hashes['validate_cm_cycle_v6.py']
    assert sha(O/'partial-v7-revalidation-v6/records.jsonl')==summary['records_sha256']
    D.write_text(json.dumps({'status':'passed','validator_modules_sha256':hashes,
        'revalidation_protocol_sha256':sha(O/'partial-v7-revalidation-v6/protocol.json'),
        'revalidation_summary_sha256':sha(O/'partial-v7-revalidation-v6/summary.json'),
        'scope':'start/end/current/frozen module identities agree; replay imported modules once and no source changes were made during execution',
        'verified_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()},indent=2)+'\n')
    print(D.name,'passed',flush=True)
if __name__=='__main__':
    try:main()
    except BaseException as error:
        with (O/'failures.jsonl').open('a') as f:f.write(json.dumps({'id':'V6-REPLAY-PROVENANCE-CHECK','status':'open','category':'evidence_provenance','summary':repr(error),'time_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()})+'\n')
        raise
