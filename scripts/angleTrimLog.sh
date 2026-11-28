#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
grep -oE ' [<>]L.*' | LC_ALL=C sort

