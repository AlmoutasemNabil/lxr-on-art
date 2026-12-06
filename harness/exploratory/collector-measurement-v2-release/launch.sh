#!/bin/sh
export LD_LIBRARY_PATH=/measurement/collector-measurement-v2-release:"${LD_LIBRARY_PATH}"
exec "$@"
