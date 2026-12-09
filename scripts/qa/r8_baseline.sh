#!/bin/bash
# rts job: run modules against the baseline checkout by putting it first on PYTHONPATH (huf.pth appends the tip checkout after it).
# Usage: r8_baseline.sh BASELINE_WT BENCH OUTDIR MODULE...
BASE=$1; shift
export PYTHONPATH=$BASE
mkdir -p "$2"; "$HOME/rts/frappe/benches/$1/env/bin/python" -c "import huf; print('huf from', huf.__file__)" > "$2/which_huf.txt" 2>&1
exec bash "$(dirname "$0")/r8_py_tests.sh" "$@"
