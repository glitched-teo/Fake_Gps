#!/bin/bash
# Double-click to open the Fake GPS map. Close this window to stop the map.
# The iPhone keeps its fake location after you close it.
# Everything printed here is also saved to ~/Library/Logs/fake-gps.log
cd "$(dirname "$0")" || exit 1
/usr/bin/python3 -u server.py 2>&1 | tee -a "$HOME/Library/Logs/fake-gps.log"
