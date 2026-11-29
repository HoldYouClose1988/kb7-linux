#!/usr/bin/env bash
# Install the KB7 app (settings window + background service) and the driver.
# Same as: cd app && ./install.sh   (options are passed through, see app/install.sh)
exec "$(dirname "$0")/app/install.sh" "$@"
