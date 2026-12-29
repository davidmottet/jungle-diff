#!/bin/bash
# Double-clic : ouvre un Terminal et lance Jungle Diff.
cd "$(dirname "$0")" || exit 1
exec bash ./lancer.sh
