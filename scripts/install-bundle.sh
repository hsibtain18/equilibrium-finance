#!/usr/bin/env bash
# Install an Equilibrium Finance bundle zip into the repo on this machine.
#
#   bundle zip : ~/repos/bundles_EQ_FInance/<filename>
#   repo       : /home/syed/repos/equilibrium-finance
#
# Usage:
#   ./install-bundle.sh equilibrium-finance-2026-12-15-env.zip
#   ./install-bundle.sh                       # newest zip in the bundle folder
#
# It checks the zip, then runs the merge script that ships inside it (git history,
# .env, npm install, backend venv + migrations, Android sync). An existing repo .env is
# never overwritten. Env switches are passed through: SKIP_ANDROID=1, SKIP_BACKEND=1,
# OPEN_STUDIO=1, INSTALL_TOOLS=0|1. Override the paths with BUNDLE_DIR and TARGET_REPO.
set -euo pipefail

BUNDLE_DIR="${BUNDLE_DIR:-${HOME}/repos/bundles_EQ_FInance}"
TARGET_REPO="${TARGET_REPO:-/home/syed/repos/equilibrium-finance}"
INNER="equilibrium-finance"

RED=$'\033[31m'; GRN=$'\033[32m'; YLW=$'\033[33m'; BLU=$'\033[34m'; RST=$'\033[0m'
ok()   { echo "${GRN}[ok]${RST} $*"; }
warn() { echo "${YLW}[warn]${RST} $*"; }
info() { echo "${BLU}[info]${RST} $*"; }
die()  { echo "${RED}[error]${RST} $*" >&2; exit 1; }

case "${1:-}" in
  -h|--help) sed -n '2,15p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
esac

command -v unzip >/dev/null || die "unzip is required: sudo apt install -y unzip"

[[ -d "${BUNDLE_DIR}" ]] || die "bundle folder not found: ${BUNDLE_DIR}"

NAME="${1:-}"
if [[ -z "${NAME}" ]]; then
  NAME="$(cd "${BUNDLE_DIR}" && ls -t -- *.zip 2>/dev/null | head -1 || true)"
  [[ -n "${NAME}" ]] || die "no .zip files in ${BUNDLE_DIR}"
  info "No filename given, using newest: ${NAME}"
fi
if [[ "${NAME}" == */* ]]; then
  ZIP="${NAME/#\~/${HOME}}"
else
  ZIP="${BUNDLE_DIR}/${NAME}"
fi
[[ -f "${ZIP}" ]] || die "bundle not found: ${ZIP}"

info "Bundle: ${ZIP}"
info "Repo:   ${TARGET_REPO}"

unzip -tq "${ZIP}" >/dev/null || die "zip is damaged: ${ZIP}"
LISTING="$(unzip -Z1 "${ZIP}")"
has() { grep -qxF -- "$1" <<<"${LISTING}"; }
has "${INNER}/scripts/merge-bundle-and-android.sh" \
  || die "zip has no scripts/merge-bundle-and-android.sh — build it with scripts/make-bundle.sh"
has "${INNER}/frontend/package.json" || die "zip does not look like equilibrium-finance"

HAS_ENV=0
has "${INNER}/.env" && HAS_ENV=1
if [[ "${HAS_ENV}" -eq 1 ]]; then ok "zip contains .env"; else warn "zip has no .env (an .env.example copy will be used)"; fi

# The zip can hold secrets: keep it private.
chmod 600 "${ZIP}" 2>/dev/null || true

WORK="$(mktemp -d)"
trap 'rm -rf "${WORK}"' EXIT
mkdir -p "${WORK}/scripts"
unzip -p "${ZIP}" "${INNER}/scripts/merge-bundle-and-android.sh" > "${WORK}/scripts/merge-bundle-and-android.sh"

mkdir -p "$(dirname "${TARGET_REPO}")"
bash "${WORK}/scripts/merge-bundle-and-android.sh" "${ZIP}" "${TARGET_REPO}"

# ---------------------------------------------------------------------------
# Check the result (never prints secret values)
# ---------------------------------------------------------------------------
echo
info "=== Checking ${TARGET_REPO} ==="
ENV_FILE="${TARGET_REPO}/.env"
[[ -d "${TARGET_REPO}/.git" ]] && ok "git history present ($(git -C "${TARGET_REPO}" rev-list --count HEAD) commits, HEAD $(git -C "${TARGET_REPO}" rev-parse --short HEAD))" \
  || warn "no .git in ${TARGET_REPO}"

if [[ -f "${ENV_FILE}" ]]; then
  chmod 600 "${ENV_FILE}"
  ok ".env present (mode 600)"
  git -C "${TARGET_REPO}" check-ignore -q .env && ok ".env is gitignored" || warn ".env is NOT gitignored — do not commit it"
  value() { grep -E "^$1=" "${ENV_FILE}" | tail -1 | cut -d= -f2- || true; }
  for key in SECRET_KEY ADMIN_API_KEY; do
    v="$(value "${key}")"
    if [[ -z "${v}" || "${v}" == change-me* ]]; then warn "${key} is not set — edit ${ENV_FILE}"; else ok "${key} set"; fi
  done
  for key in DATABASE_URL GOOGLE_CLIENT_ID GOOGLE_CLIENT_SECRET LLM_API_KEY; do
    [[ -n "$(value "${key}")" ]] && ok "${key} set" || info "${key} empty (fill in if you need it)"
  done
else
  warn "no .env in ${TARGET_REPO} — copy .env.example to .env and edit it"
fi

echo
ok "Done. Start it with: ${TARGET_REPO}/scripts/dev.sh"
