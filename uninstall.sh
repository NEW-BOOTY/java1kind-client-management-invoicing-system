#!/usr/bin/env bash
# Copyright © Devin B. Royal. All Rights Reserved.
DATA_DIR="${HOME}/.java1kind/cmi"
read -r -p "Remove all Client Management & Invoicing System data and virtual environment? [y/N] " confirm
if [[ "$confirm" =~ ^[Yy]$ ]]; then
  ./stop.sh 2>/dev/null || true
  rm -rf "$DATA_DIR"
  echo "Client Management & Invoicing System uninstalled."
fi
# Copyright © Devin B. Royal. All Rights Reserved.
