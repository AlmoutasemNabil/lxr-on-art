#!/bin/sh
export LD_LIBRARY_PATH=/record/closeout/collector-profiles-reuse-v1/debug:"${LD_LIBRARY_PATH}"
exec "$@"
