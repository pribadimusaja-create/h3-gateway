#!/usr/bin/env bash
tmux kill-session -t h3 2>/dev/null && echo "Session h3 dihentikan." || echo "Tidak ada session h3."
