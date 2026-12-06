#!/bin/sh
export LD_LIBRARY_PATH=/measurement/collector-diagnostic-release:"${LD_LIBRARY_PATH}"
exec "$@"
