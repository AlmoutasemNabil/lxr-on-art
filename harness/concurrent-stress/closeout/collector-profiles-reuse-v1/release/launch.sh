#!/bin/sh
export LD_LIBRARY_PATH=/record/closeout/collector-profiles-reuse-v1/release:"${LD_LIBRARY_PATH}"
exec "$@"
