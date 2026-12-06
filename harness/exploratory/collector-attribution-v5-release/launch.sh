#!/bin/sh
export LD_LIBRARY_PATH=/measurement/collector-attribution-v5-release:"${LD_LIBRARY_PATH}"
exec "$@"
