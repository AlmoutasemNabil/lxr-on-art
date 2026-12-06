#!/bin/sh
export LD_LIBRARY_PATH=/round/candidate-diagnostic-final-v1/release:"${LD_LIBRARY_PATH}"
exec "$@"
