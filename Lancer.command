#!/bin/bash
# Double-clic : ouvre un Terminal et lance Jungle Debrief.
cd "$(dirname "$0")" || exit 1
exec bash ./lancer.sh
