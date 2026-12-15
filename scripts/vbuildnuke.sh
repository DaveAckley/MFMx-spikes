#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# A nuke build (make nuke) streamed to RTMP, from the repo root.
cd "$(dirname "$(dirname "$(readlink -f "$0")")")" || exit 1
./scripts/buildcast14.py --tee --cmd 'make nuke' --rtmp-file ~/.config/MFMx-spikes/rtmp-url.txt --width 1920 --height 1080 --fps 10 --font-size 24
