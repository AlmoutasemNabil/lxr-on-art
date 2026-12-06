#!/bin/sh
export LD_LIBRARY_PATH=/round/candidate-diagnostic-pre-metadata-v1/release:"${LD_LIBRARY_PATH}"
exec "$@"
