"""Render the closeout journal rows without altering the accepted cutoff or ledger."""
from collections import Counter
from pathlib import Path
import datetime, json
D=Path(__file__).resolve().parent; O=D.parent
all_rows=[json.loads(line) for line in (O/'failures.jsonl').read_text().splitlines()]
controls={'intentional_marking_omission','offline_validator_selfcheck','offline_validator_mutation'}
entries=[dict(ledger_row=i+1,record=row) for i,row in enumerate(all_rows) if i>=22240 and row.get('category') not in controls]
counts=Counter((x['record'].get('category','(missing)'),x['record'].get('status','(missing)')) for x in entries)
latest={}
for x in entries:latest[x['record'].get('id','row-'+str(x['ledger_row']))]=x
result={'generated_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'accepted_cutoff':22240,
        'physical_rows_at_capture':len(all_rows),'non_control_closeout_rows':len(entries),
        'excluded_closeout_control_rows':len(all_rows)-22240-len(entries),
        'category_status_counts':[{'category':k[0],'status':k[1],'rows':v} for k,v in sorted(counts.items())],
        'rows':entries,'latest_per_id':latest}
(D/'ledger-closeout-addendum.json').write_text(json.dumps(result,indent=2)+'\n')
lines=['# Closeout issue-ledger addendum','',f'The accepted first 22,240 rows remain frozen in ledger-non-control-table.md. This addendum covers the {len(all_rows)-22240} subsequent journal rows at capture: {len(entries)} non-control rows and {result["excluded_closeout_control_rows"]} planned controls. Rows are status/history entries, not distinct bugs. A fixed issue does not turn its original failed run into a pass.','','| Category | Recorded status | Rows |','|---|---|---:|']
for (category,status),number in sorted(counts.items()):lines.append(f'| {category} | {status} | {number} |')
lines+=['','## Latest recorded state by issue ID','','| ID | Latest status | Latest row | Detail |','|---|---|---:|---|']
for key,x in sorted(latest.items()):
 r=x['record']; detail=r.get('summary','').replace('|','\\|').replace('\n',' ')
 lines.append(f'| {key} | {r.get("status", "(missing)")} | {x["ledger_row"]} | {detail} |')
lines+=['','All included original records and their ledger row numbers are in ledger-closeout-addendum.json. The accepted-prefix table separately includes every one of its 101 non-control rows and the older 70-row baseline.','']
(D/'ledger-closeout-addendum.md').write_text('\n'.join(lines))
print('Closeout non-control rows:',len(entries),'(plus',result['excluded_closeout_control_rows'],'planned controls)')
