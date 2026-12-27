#!/usr/bin/env bash
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
# Client Management & Invoicing System — Installation Script
# Product ID: J1K-CMI-006
set -euo pipefail
PRODUCT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA_DIR="${DATA_DIR:-${HOME}/.java1kind/cmi}"
mkdir -p "$DATA_DIR/logs" "$DATA_DIR/backups" "$DATA_DIR/data"
cd "$PRODUCT_DIR"
python3 -m venv "$DATA_DIR/venv"
"$DATA_DIR/venv/bin/pip" install -q --upgrade pip
"$DATA_DIR/venv/bin/pip" install -q -r requirements.txt
echo "Client Management & Invoicing System installed successfully."
echo "Run ./start.sh to launch."
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
