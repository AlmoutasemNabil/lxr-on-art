#!/bin/sh
export LD_LIBRARY_PATH=/measurement/collector-diagnostic-debug:"${LD_LIBRARY_PATH}"
exec "$@"
