# Scrub verification

All commands below returned exit status `1`, with empty stdout and stderr: ripgrep found no matches. The Git metadata directory is excluded from content scans; commit identity uses noreply separately. Hidden and ignored working files are included.

```sh
rg --hidden --no-ignore -n --glob "!.git/**" -f harness/release/scrub-patterns.txt .
```

Result: no matches.

```sh
rg --hidden --no-ignore -n -i --glob "!.git/**" -f "$PRIVATE_ID_PATTERNS" .
```

Result: no matches.

```sh
rg --hidden --no-ignore -n -f "$ARTIFACT/harness/release/scrub-patterns.txt" "$RAW_STAGING"
```

Result: no matches.

```sh
rg --hidden --no-ignore -n -i -f "$PRIVATE_ID_PATTERNS" "$RAW_STAGING"
```

Result: no matches.

`PRIVATE_ID_PATTERNS` is a local-only file of observed account/host identifiers and broader account-name variants. `ARTIFACT` and `RAW_STAGING` refer to the artifact and scrubbed archive staging directories. No literal private identities are placed in this report. Filenames were also scanned.

Portable container mount contracts and standard system interfaces remain for reproduction, alongside public upstream URLs and required attribution. The exact licence texts contain no email addresses; no legal-notice exception is hidden from the email scan. Pattern-based checks cannot prove the absence of every unknown secret encoding.
