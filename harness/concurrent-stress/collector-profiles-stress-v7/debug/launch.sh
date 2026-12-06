#!/bin/sh
export LD_LIBRARY_PATH=/record/collector-profiles-stress-v7/debug:"${LD_LIBRARY_PATH}"
exec "$@"
