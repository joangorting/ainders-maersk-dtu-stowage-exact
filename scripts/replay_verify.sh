#!/usr/bin/env bash
# One-command offline exact rational replay verification (zero third-party dependencies).
# Verifies ALL 350 compressed certificate SHA-256 digests, checks every exact rational bound
# against the published summary JSONs (including B&B root-certificate cross-checks),
# and runs the 50-attack + 32-guard/regression security suite.
# Usage: bash scripts/replay_verify.sh <PATH_TO_EXTRACTED_DTU_INSTANCES_DIR>
set -euo pipefail

if [ $# -ne 1 ]; then
  echo "Usage: $0 <DTU_INSTANCES_DIR>" >&2
  exit 2
fi

INST_DIR="$1"
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"

echo "=== [0/6] Verifying SHA-256 manifest across all code, tables, PDF, JSONs, and 350 certificates ==="
(cd "$ROOT_DIR" && shasum -a 256 -c MANIFEST.sha256 | tail -n 5)

echo "=== [1/6] Verifying 162/162 physical port-1 ROB (o=0) root dual certificates ==="
python3 -O "$ROOT_DIR/src/verify_certificate.py" --workers 4 \
  --instance-dir "$INST_DIR" --cT 1 --cO 100 --rob-convention port1_ov --require-distinct-count 162 \
  --check-summary-json "$ROOT_DIR/results/full162_summary.json" \
  "$ROOT_DIR"/results/certs_162/*.json.gz

echo "=== [2/6] Verifying 162/162 literal ROB overstowage (o=1) root dual certificates ==="
python3 -O "$ROOT_DIR/src/verify_certificate.py" --workers 4 \
  --instance-dir "$INST_DIR" --cT 1 --cO 100 --rob-convention literal_c3 --require-distinct-count 162 \
  --check-summary-json "$ROOT_DIR/results/full162_literal_c3_summary.json" \
  "$ROOT_DIR"/results/certs_162_literal_c3/*.json.gz

echo "=== [3/6] Verifying 18/18 five-port exact IPM Branch-and-Bound binary proof trees ==="
python3 -O "$ROOT_DIR/src/verify_certificate.py" --workers 4 \
  --instance-dir "$INST_DIR" --cT 1 --cO 100 --rob-convention port1_ov --require-distinct-count 18 \
  --check-summary-json "$ROOT_DIR/results/bb18_summary.json" \
  --root-cert-dir "$ROOT_DIR/results/certs_162" \
  "$ROOT_DIR"/results/bb_trees_18/*.json.gz

echo "=== [4/6] Verifying 4/4 seven/ten-port exact IPM Branch-and-Bound binary proof trees ==="
python3 -O "$ROOT_DIR/src/verify_certificate.py" --workers 4 \
  --instance-dir "$INST_DIR" --cT 1 --cO 100 --rob-convention port1_ov --require-distinct-count 4 \
  --check-summary-json "$ROOT_DIR/results/bb4_multiport_summary.json" \
  --root-cert-dir "$ROOT_DIR/results/certs_162" \
  "$ROOT_DIR"/results/bb_trees_mp4/*.json.gz

echo "=== [5/6] Verifying 4/4 exact original 28-type integer-x stowage plans ==="
python3 -O "$ROOT_DIR/src/verify_certificate.py" --workers 4 \
  --instance-dir "$INST_DIR" --cT 1 --cO 100 --rob-convention port1_ov --require-distinct-count 4 \
  --check-summary-json "$ROOT_DIR/results/int28_certs/int28_summary.json" \
  "$ROOT_DIR"/results/int28_certs/*.json.gz

echo "=== [6/6] Running 50-attack + 32-guard/regression adversarial verifier security suite ==="
python3 -O "$ROOT_DIR/src/test_verifier_security.py" \
  "$INST_DIR" \
  "$ROOT_DIR/results/certs_162/S_5_15_80_1_root_dual.json.gz" \
  "$ROOT_DIR/results/bb_trees_18/S_5_15_80_1_bb_tree.json.gz" \
  "$ROOT_DIR/results/int28_certs/S_5_15_80_1_int28.json.gz"

echo "ALL OFFLINE EXACT RATIONAL REPLAY CHECKS PASSED WITH 0 ERRORS."
