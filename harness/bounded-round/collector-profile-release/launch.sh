#!/bin/sh
export LD_LIBRARY_PATH=/round/collector-profile-release:"${LD_LIBRARY_PATH}"
exec "$@"
