#!/bin/sh
# Compile, simulate and fit gbflash.pld with WinCUPL from WSL.
# Produces gbflash.jed (and gbflash.so, the simulation report).
set -e
cd "$(dirname "$0")"
WINCUPL=${WINCUPL:-/mnt/c/Wincupl}
export PATH="$PATH:$WINCUPL/Shared:$WINCUPL/WinCupl/Fitters"

cupl.exe -m1lxfjnabes -u 'C:\Wincupl\Shared\Atmel.dl' gbflash.pld
if tr -d '\r' < gbflash.so | grep -v 'jedec vectors' | grep -q '^\[0'; then
    tr -d '\r' < gbflash.so | grep -v 'jedec vectors' | grep -B2 '^\[0'
    echo "simulation failed" >&2
    exit 1
fi
fit1502.exe gbflash.tt2 -CUPL -dev P1502T44 | grep -E 'fits|rror'
