#!/bin/sh
export LD_LIBRARY_PATH=/record/closeout/collector-profiles-reuse-v2/debug:"${LD_LIBRARY_PATH}"
exec "$@"
