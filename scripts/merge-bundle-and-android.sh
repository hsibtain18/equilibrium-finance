#!/usr/bin/env bash
# Merge an Equilibrium Finance zip bundle into a home repo on Linux Mint,
# install frontend deps, check native tooling, then Capacitor-sync Android.
#
# Usage:
#   ./scripts/merge-bundle-and-android.sh /path/to/equilibrium-finance-YYYY-MM-DD.zip
#   ./scripts/merge-bundle-and-android.sh ./equilibrium-finance-2026-12-08.zip ~/equilibrium-finance
#   SKIP_ANDROID=1 ./scripts/merge-bundle-and-android.sh ./bundle.zip   # merge + npm only
#   OPEN_STUDIO=1 ./scripts/merge-bundle-and-android.sh ./bundle.zip    # also open Android Studio
#   INSTALL_TOOLS=1 ./scripts/merge-bundle-and-android.sh ./bundle.zip  # also install Java/Android Studio/SDK
#
# Order on a fresh Linux Mint box: merge bundle -> install-android-tools-linux-mint.sh
# (called from here when tools are missing) -> npm install -> backend -> cap sync.
#
set -euo pipefail

BUNDLE_ZIP="${1:-}"
TARGET_REPO="${2:-${HOME}/equilibrium-finance}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_HINT="$(cd "${SCRIPT_DIR}/.." && pwd)"

RED=$'\033[31m'
GRN=$'\033[32m'
YLW=$'\033[33m'
BLU=$'\033[34m'
RST=$'\033[0m'

ok()   { echo "${GRN}[ok]${RST} $*"; }
warn() { echo "${YLW}[missing]${RST} $*"; }
info() { echo "${BLU}[info]${RST} $*"; }
die()  { echo "${RED}[error]${RST} $*" >&2; exit 1; }

have() { command -v "$1" >/dev/null 2>&1; }

print_usage() {
  cat <<EOF
Usage: $0 <bundle.zip> [target-repo-dir]

Defaults:
  target-repo-dir = \$HOME/equilibrium-finance

Env:
  SKIP_ANDROID=1   skip Capacitor Android sync/export
  SKIP_BACKEND=1   skip backend venv + alembic upgrade head
  OPEN_STUDIO=1    run: npx cap open android (needs Android Studio)
  KEEP_ENV=1       always keep existing target .env (default: keep if present)
  INSTALL_TOOLS=1  run scripts/install-android-tools-linux-mint.sh without asking if tools are missing
  INSTALL_TOOLS=0  never offer to install tools
  INSTALLER_ARGS   extra flags for the installer, e.g. "--no-studio --with-chrome"
EOF
}

[[ -n "${BUNDLE_ZIP}" ]] || { print_usage; die "bundle zip path required"; }
[[ -f "${BUNDLE_ZIP}" ]] || die "zip not found: ${BUNDLE_ZIP}"
BUNDLE_ZIP="$(cd "$(dirname "${BUNDLE_ZIP}")" && pwd)/$(basename "${BUNDLE_ZIP}")"

# ---------------------------------------------------------------------------
# 1) Merge bundle → home repo
# ---------------------------------------------------------------------------
info "Target repo: ${TARGET_REPO}"
mkdir -p "${TARGET_REPO}"

TMP="$(mktemp -d)"
cleanup() { rm -rf "${TMP}"; }
trap cleanup EXIT

info "Unpacking bundle…"
unzip -q "${BUNDLE_ZIP}" -d "${TMP}/extract"

# Zip may contain files at root or nested under one folder
SRC="${TMP}/extract"
if [[ ! -d "${SRC}/frontend" && ! -d "${SRC}/backend" ]]; then
  # single top-level folder
  top=("${SRC}"/*/)
  if [[ ${#top[@]} -eq 1 && -d "${top[0]}" ]]; then
    SRC="${top[0]%/}"
  fi
fi
[[ -d "${SRC}/frontend" ]] || die "bundle does not look like equilibrium-finance (no frontend/)"

# Preserve local secrets / installs
PRESERVE_ENV=0
if [[ -f "${TARGET_REPO}/.env" ]]; then
  PRESERVE_ENV=1
  cp "${TARGET_REPO}/.env" "${TMP}/.env.keep"
  info "Keeping existing .env"
fi

info "Merging into ${TARGET_REPO} (rsync; node_modules in target kept if present)…"
# Do not wipe target node_modules / .venv — only overlay project files from bundle
rsync -a \
  --exclude 'node_modules/' \
  --exclude 'frontend/node_modules/' \
  --exclude 'backend/.venv/' \
  --exclude '.git/' \
  "${SRC}/" "${TARGET_REPO}/"

if [[ "${PRESERVE_ENV}" -eq 1 ]]; then
  cp "${TMP}/.env.keep" "${TARGET_REPO}/.env"
elif [[ ! -f "${TARGET_REPO}/.env" && -f "${TARGET_REPO}/.env.example" ]]; then
  cp "${TARGET_REPO}/.env.example" "${TARGET_REPO}/.env"
  warn "Created .env from .env.example — edit SECRET_KEY / DATABASE_URL / LLM_* before running API"
fi

ok "Merge complete"

# ---------------------------------------------------------------------------
# 2) Software check (Linux Mint / Ubuntu family)
# ---------------------------------------------------------------------------
echo
info "=== Software check (Linux Mint) ==="

MISSING=()
HINTS=()

need() {
  local bin="$1" label="$2" hint="$3"
  if have "${bin}"; then
    local ver
    ver="$("${bin}" --version 2>/dev/null | head -1 || echo installed)"
    ok "${label}: ${ver}"
  else
    warn "${label}: not found"
    MISSING+=("${label}")
    HINTS+=("${hint}")
  fi
}

need node "Node.js" "curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash - && sudo apt install -y nodejs"
need npm  "npm"     "comes with Node.js 20+"
need java "Java JDK" "sudo apt install -y openjdk-17-jdk   # or openjdk-21-jdk"
need unzip "unzip"  "sudo apt install -y unzip"
need rsync "rsync"  "sudo apt install -y rsync"

# Android SDK / Studio
ANDROID_HOME_RESOLVED="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}"
if [[ -z "${ANDROID_HOME_RESOLVED}" ]]; then
  for cand in \
    "${HOME}/Android/Sdk" \
    "${HOME}/Library/Android/sdk" \
    "/usr/lib/android-sdk"; do
    if [[ -d "${cand}" ]]; then
      ANDROID_HOME_RESOLVED="${cand}"
      break
    fi
  done
fi

if [[ -n "${ANDROID_HOME_RESOLVED}" && -d "${ANDROID_HOME_RESOLVED}" ]]; then
  ok "Android SDK: ${ANDROID_HOME_RESOLVED}"
  export ANDROID_HOME="${ANDROID_HOME_RESOLVED}"
  export ANDROID_SDK_ROOT="${ANDROID_HOME_RESOLVED}"
  export PATH="${ANDROID_HOME}/platform-tools:${ANDROID_HOME}/cmdline-tools/latest/bin:${PATH}"
else
  warn "Android SDK: not found (set ANDROID_HOME or install Android Studio)"
  MISSING+=("Android SDK / Android Studio")
  HINTS+=("Install Android Studio from https://developer.android.com/studio — SDK usually at ~/Android/Sdk. Then: echo 'export ANDROID_HOME=\$HOME/Android/Sdk' >> ~/.bashrc && echo 'export PATH=\$PATH:\$ANDROID_HOME/platform-tools' >> ~/.bashrc")
fi

if have adb; then
  ok "adb: $(adb version 2>/dev/null | head -1)"
else
  warn "adb: not found"
  MISSING+=("adb (platform-tools)")
  HINTS+=("Install Android Studio SDK Platform-Tools, or: sudo apt install -y adb")
fi

if have studio.sh || have android-studio || [[ -x "${HOME}/android-studio/bin/studio.sh" ]] || [[ -d "/opt/android-studio" ]]; then
  ok "Android Studio: detected"
else
  warn "Android Studio: not detected on PATH"
  MISSING+=("Android Studio (optional for open)")
  HINTS+=("Download Android Studio; needed for npm run cap:android / OPEN_STUDIO=1")
fi

# Ionic CLI is optional — project uses local Capacitor + @ionic/angular
if have ionic; then
  ok "Ionic CLI: $(ionic --version 2>/dev/null | head -1)"
else
  info "Ionic CLI (global): not required — app uses @ionic/angular + Capacitor locally"
fi

# Optional backend helpers
if have python3; then
  ok "python3: $(python3 --version 2>/dev/null)"
else
  warn "python3: not found (needed for FastAPI backend)"
  MISSING+=("python3")
  HINTS+=("sudo apt install -y python3 python3-venv python3-pip")
fi

if have docker; then
  ok "docker: $(docker --version 2>/dev/null | head -1)"
else
  info "docker: optional (local Postgres via docker compose)"
fi

if have ollama; then
  ok "ollama: $(ollama --version 2>/dev/null | head -1)"
else
  info "ollama: optional (local LLM for AI text→txn). Install: https://ollama.com + ollama pull qwen2.5:1.5b"
fi

echo
if [[ ${#MISSING[@]} -gt 0 ]]; then
  echo "${YLW}=== Not installed / not configured ===${RST}"
  for i in "${!MISSING[@]}"; do
    echo "  - ${MISSING[$i]}"
    echo "      ${HINTS[$i]}"
  done
  echo
else
  ok "All core tools look present"
fi

# Offer to install what is missing (Java, Android Studio/SDK, Node, ...) now that the
# bundle is merged. Needs a real terminal for the prompt, or INSTALL_TOOLS=1.
INSTALLER="${TARGET_REPO}/scripts/install-android-tools-linux-mint.sh"
[[ -f "${INSTALLER}" ]] || INSTALLER="${SCRIPT_DIR}/install-android-tools-linux-mint.sh"
if [[ ${#MISSING[@]} -gt 0 && "${INSTALL_TOOLS:-}" != "0" && -f "${INSTALLER}" ]]; then
  RUN_INSTALLER=0
  if [[ "${INSTALL_TOOLS:-}" == "1" ]]; then
    RUN_INSTALLER=1
  elif [[ -t 0 ]]; then
    read -r -p "Install the missing tools now (Java, Android Studio + SDK, Node, ...)? [y/N] " reply
    if [[ "${reply}" =~ ^[Yy]$ ]]; then RUN_INSTALLER=1; fi
  fi
  if [[ "${RUN_INSTALLER}" -eq 1 ]]; then
    info "Running ${INSTALLER}"
    # INSTALLER_ARGS e.g. "--no-studio --with-chrome"
    # shellcheck disable=SC2086
    bash "${INSTALLER}" ${INSTALLER_ARGS:-} || warn "Installer reported problems; continuing with what is available"
    # pick up ANDROID_HOME / JAVA_HOME / PATH written by the installer
    export ANDROID_HOME="${ANDROID_HOME:-${HOME}/Android/Sdk}"
    export ANDROID_SDK_ROOT="${ANDROID_HOME}"
    export PATH="${PATH}:${ANDROID_HOME}/cmdline-tools/latest/bin:${ANDROID_HOME}/platform-tools"
    if [[ -z "${JAVA_HOME:-}" ]]; then
      for jh in /usr/lib/jvm/java-21-openjdk-amd64 /usr/lib/jvm/java-17-openjdk-amd64; do
        [[ -d "${jh}" ]] && { export JAVA_HOME="${jh}"; break; }
      done
    fi
  else
    info "Skipping installer. Run later: ${INSTALLER}"
  fi
fi

# Hard requirements for npm + android sync
have node || die "Install Node.js before continuing"
have npm  || die "Install npm before continuing"

# ---------------------------------------------------------------------------
# 3) npm install
# ---------------------------------------------------------------------------
echo
info "=== npm install (frontend) ==="
cd "${TARGET_REPO}/frontend"
npm install
ok "npm install done"

# ---------------------------------------------------------------------------
# 3b) Backend venv + DB migrations (new tables, e.g. merchant_memories)
# ---------------------------------------------------------------------------
if [[ "${SKIP_BACKEND:-0}" == "1" ]]; then
  warn "SKIP_BACKEND=1 — skipping backend venv + alembic"
elif have python3; then
  echo
  info "=== Backend venv + alembic upgrade head ==="
  cd "${TARGET_REPO}/backend"
  if [[ ! -x .venv/bin/python ]]; then
    python3 -m venv .venv || warn "python3 -m venv failed — sudo apt install -y python3-venv"
  fi
  if [[ -x .venv/bin/python ]]; then
    .venv/bin/python -m pip install -q -r requirements.txt && ok "backend requirements installed"
    if .venv/bin/alembic upgrade head; then
      ok "database migrated to head"
    else
      warn "alembic upgrade failed — check DATABASE_URL in ${TARGET_REPO}/.env, then: cd backend && .venv/bin/alembic upgrade head"
    fi
  fi
  cd "${TARGET_REPO}/frontend"
fi

# ---------------------------------------------------------------------------
# 4) Ionic / Capacitor → Android
# ---------------------------------------------------------------------------
if [[ "${SKIP_ANDROID:-0}" == "1" ]]; then
  warn "SKIP_ANDROID=1 — skipping Capacitor Android export"
  echo
  info "Later: cd ${TARGET_REPO}/frontend && npm run cap:sync && npm run cap:android"
  exit 0
fi

echo
info "=== Capacitor Android export ==="

if [[ -z "${ANDROID_HOME:-}" || ! -d "${ANDROID_HOME}" ]]; then
  warn "ANDROID_HOME not set — will still build web assets + cap sync; Gradle may fail without SDK"
fi

# Bundles are built without android/ and ios/ to stay small. Keep an existing
# android/ project; create one only if it is missing.
if [[ ! -d "${TARGET_REPO}/frontend/android" ]]; then
  info "frontend/android not found — creating it with: npx cap add android"
  npm run build:native
  npx cap add android
fi

# Capacitor sync = Ionic web build (native config) + copy into android/
npm run cap:sync
ok "cap sync complete (web assets → android/)"

if [[ "${OPEN_STUDIO:-0}" == "1" ]]; then
  info "Opening Android Studio…"
  npm run cap:android || warn "Could not open Android Studio — open frontend/android manually"
else
  info "Android project ready at: ${TARGET_REPO}/frontend/android"
  info "Open with: cd ${TARGET_REPO}/frontend && npm run cap:android"
  info "Or Android Studio → Open → ${TARGET_REPO}/frontend/android"
fi

# Optional assembleDebug if SDK + java present
if have java && [[ -n "${ANDROID_HOME:-}" && -d "${ANDROID_HOME}" ]]; then
  echo
  info "Attempting debug APK assemble (optional)…"
  if (cd "${TARGET_REPO}/frontend/android" && ./gradlew assembleDebug); then
    APK="${TARGET_REPO}/frontend/android/app/build/outputs/apk/debug/app-debug.apk"
    if [[ -f "${APK}" ]]; then
      ok "Debug APK: ${APK}"
    else
      ok "assembleDebug finished"
    fi
  else
    warn "assembleDebug failed — open Android Studio and sync Gradle / install SDK packages"
  fi
else
  warn "Skipping assembleDebug (need Java + ANDROID_HOME)"
fi

echo
ok "Done."
echo "Repo:     ${TARGET_REPO}"
echo "Frontend: ${TARGET_REPO}/frontend"
echo "Android:  ${TARGET_REPO}/frontend/android"
echo "Model:    edit ${TARGET_REPO}/.env → LLM_MODEL / LLM_BASE_URL (see .env.example)"
if [[ "${REPO_HINT}" != "${TARGET_REPO}" ]]; then
  info "Script originated from: ${REPO_HINT}"
fi
