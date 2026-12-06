#!/bin/sh
export LD_LIBRARY_PATH=/round/candidate-diagnostic-pre-metadata-v1/debug:"${LD_LIBRARY_PATH}"
exec "$@"
