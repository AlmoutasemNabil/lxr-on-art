#!/bin/sh
export LD_LIBRARY_PATH=/round/candidate-diagnostic-final-v1/debug:"${LD_LIBRARY_PATH}"
exec "$@"
