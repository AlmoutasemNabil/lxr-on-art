#!/bin/sh
export LD_LIBRARY_PATH=/measurement/collector-attribution-v3-release:"${LD_LIBRARY_PATH}"
exec "$@"
