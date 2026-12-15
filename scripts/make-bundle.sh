#!/usr/bin/env bash
# Build an Equilibrium Finance zip from committed work plus a ready .env:
#   - tracked source files (git archive) — no node_modules, .venv, __pycache__,
#     dist/www, native build output or anything else gitignored
#   - equilibrium-finance.bundle — full git history, applied by
#     scripts/merge-bundle-and-android.sh so every commit shows in `git log`
#   - .env — your repo's .env when it exists, otherwise built from .env.example with
#     fresh random SECRET_KEY / ADMIN_API_KEY / CONFIG_ENCRYPTION_KEY (NO_ENV=1 leaves it out)
#
# The zip holds secrets: it is written with mode 600, stays outside the repo and is never committed.
#
# Usage: ./scripts/make-bundle.sh [output-dir]
#   default output-dir: $BUNDLE_DIR or ~/repos/bundles_EQ_FInance
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_DIR="${1:-${BUNDLE_DIR:-${HOME}/repos/bundles_EQ_FInance}}"
STAMP="$(date +%Y-%m-%d)"
SUFFIX="env"
[[ "${NO_ENV:-0}" == "1" ]] && SUFFIX="light"
NAME="equilibrium-finance-${STAMP}-${SUFFIX}"
mkdir -p "${OUT_DIR}"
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

ENV_NOTE="not included"
if [[ "${NO_ENV:-0}" != "1" ]]; then
  git check-ignore -q .env || { echo "[error] .env is not gitignored — refusing to bundle secrets" >&2; exit 1; }
  rand() { openssl rand -hex 32; }
  if [[ -f "${REPO}/.env" ]]; then
    cp "${REPO}/.env" "${STAGE}/.env"
    ENV_NOTE="copied from ${REPO}/.env"
  else
    [[ -f "${REPO}/.env.example" ]] || { echo "[error] no .env and no .env.example" >&2; exit 1; }
    sed -e "s|^SECRET_KEY=.*|SECRET_KEY=$(rand)|" \
        -e "s|^ADMIN_API_KEY=.*|ADMIN_API_KEY=$(rand)|" \
        -e "s|^CONFIG_ENCRYPTION_KEY=.*|CONFIG_ENCRYPTION_KEY=$(rand)|" \
        "${REPO}/.env.example" > "${STAGE}/.env"
    ENV_NOTE="built from .env.example with new random secrets (fill DATABASE_URL / GOOGLE_* / LLM_API_KEY as needed)"
  fi
  chmod 600 "${STAGE}/.env"
fi

(cd "${TMP}" && zip -qr -9 "${ZIP}" equilibrium-finance)
chmod 600 "${ZIP}"

echo "Bundle:  ${ZIP} ($(du -h "${ZIP}" | cut -f1))"
echo "Env:     ${ENV_NOTE}"
echo "Commits: $(git rev-list --count HEAD) on $(git branch --show-current) (HEAD $(git rev-parse --short HEAD))"
echo "Install: scripts/install-bundle.sh ${ZIP##*/}"
