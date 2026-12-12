#!/usr/bin/env bash
# Build a lightweight Equilibrium Finance zip from committed work only:
#   - tracked source files (git archive) — no node_modules, .venv, __pycache__,
#     dist/www, native build output or anything else gitignored
#   - equilibrium-finance.bundle — full git history, applied by
#     scripts/merge-bundle-and-android.sh so every commit shows in `git log`
#
# Usage: ./scripts/make-bundle.sh [output-dir]     (default: $HOME)
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_DIR="${1:-${HOME}}"
STAMP="$(date +%Y-%m-%d)"
NAME="equilibrium-finance-${STAMP}-light"
ZIP="${OUT_DIR}/${NAME}.zip"
n=2
while [[ -e "${ZIP}" ]]; do ZIP="${OUT_DIR}/${NAME}-${n}.zip"; n=$((n + 1)); done

cd "${REPO}"
if [[ -n "$(git status --porcelain --untracked-files=no)" ]]; then
  echo "[warn] uncommitted changes are NOT included — commit first to ship them" >&2
fi

TMP="$(mktemp -d)"
trap 'rm -rf "${TMP}"' EXIT
STAGE="${TMP}/equilibrium-finance"
mkdir -p "${STAGE}"

git archive --format=tar HEAD | tar -x -C "${STAGE}"
git bundle create -q "${STAGE}/equilibrium-finance.bundle" --branches --tags
git bundle verify -q "${STAGE}/equilibrium-finance.bundle"

(cd "${TMP}" && zip -qr -9 "${ZIP}" equilibrium-finance)

echo "Bundle:  ${ZIP} ($(du -h "${ZIP}" | cut -f1))"
echo "Commits: $(git rev-list --count HEAD) on $(git branch --show-current) (HEAD $(git rev-parse --short HEAD))"
echo "Apply:   unzip -p ${ZIP##*/} equilibrium-finance/scripts/merge-bundle-and-android.sh > merge.sh"
echo "         bash merge.sh ${ZIP##*/} ~/equilibrium-finance"
