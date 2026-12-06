#!/bin/sh
export LD_LIBRARY_PATH=/round/collector-final-profile-v1-release:"${LD_LIBRARY_PATH}"
exec "$@"
