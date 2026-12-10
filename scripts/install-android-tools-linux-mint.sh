#!/usr/bin/env bash
# Install everything Equilibrium Finance needs to build the Android app on
# Linux Mint (64-bit / x86_64, Ubuntu-based). Run it AFTER merging the bundle:
#
#   1. ./scripts/merge-bundle-and-android.sh ~/equilibrium-finance-YYYY-MM-DD.zip
#        (the merge script offers to call this one when tools are missing)
#   2. ./scripts/install-android-tools-linux-mint.sh          # or run it directly
#
# Installs (skips anything already present, safe to re-run):
#   - base packages: git curl wget unzip zip rsync build-essential
#   - Java: OpenJDK 21 (Capacitor 7 / Android Gradle Plugin 8.7 need JDK 17+; the
#     generated Capacitor Android project targets Java 21)
#   - Node.js 20 LTS + npm, and the Ionic CLI
#   - Python 3 + venv + pip (FastAPI backend)
#   - Android Studio (official tarball -> ~/android-studio, with a menu launcher)
#   - Android SDK command-line tools, platform-tools (adb), platform android-35,
#     build-tools 35.0.0 (matches compileSdk 35), licences accepted
#   - adb udev rules + plugdev group, optional KVM for the emulator
#   - ANDROID_HOME / JAVA_HOME / PATH written to ~/.bashrc (and ~/.zshrc if present)
#
# Usage:
#   ./scripts/install-android-tools-linux-mint.sh [options]
#
# Options:
#   --check          only report what is installed / missing, change nothing
#   --no-studio      skip the Android Studio IDE (command-line SDK only, e.g. CI)
#   --no-emulator    skip KVM + emulator packages
#   --with-chrome    also install Google Chrome (needed for `npm test` / Karma)
#   --with-ollama    also install Ollama and pull the AI model (qwen2.5:1.5b)
#   --with-docker    also install Docker (optional local Postgres)
#   -h, --help       show this help
#
# Env overrides:
#   ANDROID_SDK_DIR=~/Android/Sdk
#   ANDROID_STUDIO_URL=<tar.gz>    use a different Android Studio build
#   CMDLINE_TOOLS_URL=<zip>        use a different command-line tools build
#   JAVA_PACKAGE=openjdk-21-jdk
#   NODE_MAJOR=20
#   OLLAMA_MODEL=qwen2.5:1.5b
set -euo pipefail

# --------------------------------------------------------------------------
# Config
# --------------------------------------------------------------------------
ANDROID_SDK_DIR="${ANDROID_SDK_DIR:-${HOME}/Android/Sdk}"
STUDIO_DIR="${HOME}/android-studio"
ANDROID_STUDIO_URL="${ANDROID_STUDIO_URL:-https://dl.google.com/dl/android/studio/ide-zips/2024.2.1.11/android-studio-2024.2.1.11-linux.tar.gz}"
CMDLINE_TOOLS_URL="${CMDLINE_TOOLS_URL:-https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip}"
JAVA_PACKAGE="${JAVA_PACKAGE:-openjdk-21-jdk}"
NODE_MAJOR="${NODE_MAJOR:-20}"
OLLAMA_MODEL="${OLLAMA_MODEL:-qwen2.5:1.5b}"
SDK_PLATFORM="platforms;android-35"
SDK_BUILD_TOOLS="build-tools;35.0.0"

CHECK_ONLY=0
WITH_STUDIO=1
WITH_EMULATOR=1
WITH_CHROME=0
WITH_OLLAMA=0
WITH_DOCKER=0

RED=$'\033[31m'; GRN=$'\033[32m'; YLW=$'\033[33m'; BLU=$'\033[34m'; RST=$'\033[0m'
ok()   { echo "${GRN}[ok]${RST} $*"; }
warn() { echo "${YLW}[warn]${RST} $*"; }
info() { echo "${BLU}[info]${RST} $*"; }
die()  { echo "${RED}[error]${RST} $*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

usage() { sed -n '2,/^set -euo/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//'; }

for arg in "$@"; do
  case "${arg}" in
    --check) CHECK_ONLY=1 ;;
    --no-studio) WITH_STUDIO=0 ;;
    --no-emulator) WITH_EMULATOR=0 ;;
    --with-chrome) WITH_CHROME=1 ;;
    --with-ollama) WITH_OLLAMA=1 ;;
    --with-docker) WITH_DOCKER=1 ;;
    -h|--help) usage; exit 0 ;;
    *) usage; die "unknown option: ${arg}" ;;
  esac
done

# --------------------------------------------------------------------------
# Preflight
# --------------------------------------------------------------------------
[[ "$(uname -s)" == "Linux" ]] || die "This script is for Linux Mint (detected $(uname -s))."
[[ "$(uname -m)" == "x86_64" ]] || die "64-bit x86_64 required (detected $(uname -m)). Android Studio has no Linux ARM build."
[[ "${EUID}" -ne 0 ]] || die "Run as your normal user, not root (the script uses sudo where needed)."

if [[ -r /etc/os-release ]]; then
  # shellcheck disable=SC1091
  . /etc/os-release
  case "${ID:-}:${ID_LIKE:-}" in
    *linuxmint*|*ubuntu*|*debian*) ok "OS: ${PRETTY_NAME:-${ID}} (apt based)" ;;
    *) die "Unsupported distro '${PRETTY_NAME:-unknown}'. This script needs an apt-based Linux Mint/Ubuntu/Debian." ;;
  esac
fi
have apt-get || die "apt-get not found"

APT_UPDATED=0
apt_install() {
  [[ "${CHECK_ONLY}" -eq 1 ]] && return 0
  if [[ "${APT_UPDATED}" -eq 0 ]]; then
    sudo apt-get update -y
    APT_UPDATED=1
  fi
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y "$@"
}

pkg_installed() { dpkg -s "$1" >/dev/null 2>&1; }

STATUS_OK=()
STATUS_MISSING=()
record() { # record <label> <present 0|1>
  if [[ "$2" -eq 0 ]]; then STATUS_OK+=("$1"); else STATUS_MISSING+=("$1"); fi
}

# Work out a sensible JAVA_HOME for the JDK we install.
java_home_guess() {
  local arch dir
  arch="$(dpkg --print-architecture)"
  for dir in "/usr/lib/jvm/java-21-openjdk-${arch}" "/usr/lib/jvm/java-17-openjdk-${arch}"; do
    [[ -d "${dir}" ]] && { echo "${dir}"; return; }
  done
  if have javac; then
    dirname "$(dirname "$(readlink -f "$(command -v javac)")")"
  fi
}

# Download with resume + sanity check on size.
download() { # download <url> <dest>
  local url="$1" dest="$2"
  info "Downloading $(basename "${dest}") …"
  curl -fL --retry 3 --retry-delay 3 -C - --progress-bar -o "${dest}" "${url}" \
    || die "download failed: ${url}"
}

# --------------------------------------------------------------------------
# --check mode
# --------------------------------------------------------------------------
if [[ "${CHECK_ONLY}" -eq 1 ]]; then
  info "=== Check only (nothing will be installed) ==="
  for bin in git curl unzip rsync python3 node npm; do
    if have "${bin}"; then ok "${bin}: $("${bin}" --version 2>&1 | head -1)"; else warn "${bin}: missing"; fi
  done
  if have javac; then ok "JDK: $(javac -version 2>&1)"; else warn "JDK: missing (need ${JAVA_PACKAGE})"; fi
  if have ionic; then ok "Ionic CLI: $(ionic --version 2>/dev/null | head -1)"; else warn "Ionic CLI: missing"; fi
  if [[ -x "${ANDROID_SDK_DIR}/cmdline-tools/latest/bin/sdkmanager" ]]; then ok "Android cmdline-tools: ${ANDROID_SDK_DIR}"; else warn "Android cmdline-tools: missing"; fi
  if [[ -x "${ANDROID_SDK_DIR}/platform-tools/adb" ]]; then ok "adb: present"; else warn "adb / platform-tools: missing"; fi
  [[ -d "${ANDROID_SDK_DIR}/platforms/android-35" ]] && ok "SDK platform android-35" || warn "SDK platform android-35: missing"
  [[ -d "${ANDROID_SDK_DIR}/build-tools/35.0.0" ]] && ok "build-tools 35.0.0" || warn "build-tools 35.0.0: missing"
  [[ -x "${STUDIO_DIR}/bin/studio.sh" ]] && ok "Android Studio: ${STUDIO_DIR}" || warn "Android Studio: missing"
  [[ -e /dev/kvm ]] && ok "KVM: available" || warn "KVM: /dev/kvm not present (emulator will be slow or unavailable)"
  exit 0
fi

echo
info "=== 1/8 Base packages ==="
BASE_PKGS=(git curl wget unzip zip rsync ca-certificates gnupg build-essential
  python3 python3-venv python3-pip
  libxtst6 libxrender1 libxi6 libfreetype6 fontconfig libnss3)
missing_pkgs=()
for p in "${BASE_PKGS[@]}"; do pkg_installed "${p}" || missing_pkgs+=("${p}"); done
if [[ ${#missing_pkgs[@]} -gt 0 ]]; then
  info "Installing: ${missing_pkgs[*]}"
  apt_install "${missing_pkgs[@]}"
fi
ok "Base packages ready"

echo
info "=== 2/8 Java (${JAVA_PACKAGE}) ==="
if have javac && javac -version 2>&1 | grep -qE ' (17|21|22|23)\.'; then
  ok "JDK already installed: $(javac -version 2>&1)"
else
  if ! apt_install "${JAVA_PACKAGE}"; then
    warn "${JAVA_PACKAGE} not available from apt on this release; trying openjdk-17-jdk"
    apt_install openjdk-17-jdk || die "Could not install a JDK. Install JDK 17+ manually and re-run."
  fi
  ok "JDK installed: $(javac -version 2>&1)"
fi
JAVA_HOME_RESOLVED="$(java_home_guess || true)"
[[ -n "${JAVA_HOME_RESOLVED}" ]] && info "JAVA_HOME = ${JAVA_HOME_RESOLVED}"
if ! javac -version 2>&1 | grep -q ' 21\.'; then
  warn "JDK is not 21. Capacitor 7's generated Gradle files target Java 21; if the build complains, run: sudo apt install ${JAVA_PACKAGE}"
fi

echo
info "=== 3/8 Node.js ${NODE_MAJOR} + Ionic CLI ==="
node_ok=0
if have node; then
  node_major="$(node -p 'process.versions.node.split(".")[0]')"
  [[ "${node_major}" -ge 20 ]] && node_ok=1
fi
if [[ "${node_ok}" -eq 1 ]]; then
  ok "Node.js: $(node --version), npm: $(npm --version)"
else
  info "Adding the NodeSource repository for Node ${NODE_MAJOR}.x"
  keyring=/etc/apt/keyrings/nodesource.gpg
  sudo mkdir -p /etc/apt/keyrings
  curl -fsSL https://deb.nodesource.com/gpgkey/nodesource-repo.gpg.key | sudo gpg --dearmor --yes -o "${keyring}"
  echo "deb [signed-by=${keyring}] https://deb.nodesource.com/node_${NODE_MAJOR}.x nodistro main" \
    | sudo tee /etc/apt/sources.list.d/nodesource.list >/dev/null
  APT_UPDATED=0
  apt_install nodejs
  ok "Node.js: $(node --version), npm: $(npm --version)"
fi
if have ionic; then
  ok "Ionic CLI: $(ionic --version 2>/dev/null | head -1)"
else
  info "Installing Ionic CLI (global)"
  sudo npm install -g @ionic/cli >/dev/null 2>&1 && ok "Ionic CLI installed" || warn "Ionic CLI install failed (optional; the project uses local Capacitor)"
fi

echo
info "=== 4/8 Android SDK command-line tools → ${ANDROID_SDK_DIR} ==="
SDKMANAGER="${ANDROID_SDK_DIR}/cmdline-tools/latest/bin/sdkmanager"
if [[ -x "${SDKMANAGER}" ]]; then
  ok "cmdline-tools already installed"
else
  mkdir -p "${ANDROID_SDK_DIR}/cmdline-tools"
  tmpzip="$(mktemp --suffix=.zip)"
  tmpdir="$(mktemp -d)"
  download "${CMDLINE_TOOLS_URL}" "${tmpzip}"
  unzip -q "${tmpzip}" -d "${tmpdir}"
  rm -rf "${ANDROID_SDK_DIR}/cmdline-tools/latest"
  mv "${tmpdir}/cmdline-tools" "${ANDROID_SDK_DIR}/cmdline-tools/latest"
  rm -rf "${tmpzip}" "${tmpdir}"
  ok "cmdline-tools installed"
fi

export JAVA_HOME="${JAVA_HOME_RESOLVED:-${JAVA_HOME:-}}"
export ANDROID_HOME="${ANDROID_SDK_DIR}"
export ANDROID_SDK_ROOT="${ANDROID_SDK_DIR}"
export PATH="${ANDROID_HOME}/cmdline-tools/latest/bin:${ANDROID_HOME}/platform-tools:${PATH}"

echo
info "=== 5/8 SDK packages (platform-tools, ${SDK_PLATFORM}, ${SDK_BUILD_TOOLS}) ==="
info "Accepting SDK licences"
yes | "${SDKMANAGER}" --sdk_root="${ANDROID_SDK_DIR}" --licenses >/dev/null 2>&1 || true
SDK_PKGS=("platform-tools" "${SDK_PLATFORM}" "${SDK_BUILD_TOOLS}")
if [[ "${WITH_EMULATOR}" -eq 1 ]]; then
  SDK_PKGS+=("emulator" "system-images;android-35;google_apis;x86_64")
fi
"${SDKMANAGER}" --sdk_root="${ANDROID_SDK_DIR}" --install "${SDK_PKGS[@]}" \
  || die "sdkmanager failed. Check your network and re-run the script."
ok "SDK packages installed"

echo
info "=== 6/8 Android Studio ==="
if [[ "${WITH_STUDIO}" -eq 0 ]]; then
  info "--no-studio: skipped"
elif [[ -x "${STUDIO_DIR}/bin/studio.sh" ]]; then
  ok "Android Studio already at ${STUDIO_DIR}"
else
  tmptar="$(mktemp --suffix=.tar.gz)"
  download "${ANDROID_STUDIO_URL}" "${tmptar}"
  info "Extracting to ${STUDIO_DIR} (this takes a minute)"
  tmpx="$(mktemp -d)"
  tar -xzf "${tmptar}" -C "${tmpx}"
  rm -rf "${STUDIO_DIR}"
  mv "${tmpx}/android-studio" "${STUDIO_DIR}"
  rm -rf "${tmptar}" "${tmpx}"
  ok "Android Studio extracted"
fi
if [[ "${WITH_STUDIO}" -eq 1 && -x "${STUDIO_DIR}/bin/studio.sh" ]]; then
  mkdir -p "${HOME}/.local/share/applications"
  cat > "${HOME}/.local/share/applications/android-studio.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Android Studio
Comment=Android IDE
Exec=env JAVA_HOME=${JAVA_HOME_RESOLVED:-/usr/lib/jvm/default-java} ANDROID_HOME=${ANDROID_SDK_DIR} ${STUDIO_DIR}/bin/studio.sh %f
Icon=${STUDIO_DIR}/bin/studio.png
Terminal=false
Categories=Development;IDE;
StartupWMClass=jetbrains-studio
EOF
  ok "Menu launcher: Android Studio"
fi

echo
info "=== 7/8 Device access + emulator ==="
apt_install adb 2>/dev/null || true   # supplies the udev rules for phones
for grp in plugdev; do
  if getent group "${grp}" >/dev/null && ! id -nG "${USER}" | tr ' ' '\n' | grep -qx "${grp}"; then
    sudo usermod -aG "${grp}" "${USER}" && info "Added ${USER} to '${grp}' (log out/in to apply)"
  fi
done
if [[ "${WITH_EMULATOR}" -eq 1 ]]; then
  apt_install qemu-kvm cpu-checker libvirt-daemon-system || warn "KVM packages failed to install"
  if getent group kvm >/dev/null && ! id -nG "${USER}" | tr ' ' '\n' | grep -qx kvm; then
    sudo usermod -aG kvm "${USER}" && info "Added ${USER} to 'kvm' (log out/in to apply)"
  fi
  if [[ -e /dev/kvm ]]; then ok "KVM available"; else warn "/dev/kvm missing: enable virtualisation (VT-x/AMD-V) in BIOS for a fast emulator"; fi
fi

echo
info "=== 8/8 Shell environment + optional apps ==="
MARK_BEGIN="# >>> equilibrium android env >>>"
MARK_END="# <<< equilibrium android env <<<"
write_env_block() {
  local rc="$1"
  [[ -f "${rc}" ]] || return 0
  # drop an older managed block, then append a fresh one
  if grep -qF "${MARK_BEGIN}" "${rc}"; then
    sed -i "/${MARK_BEGIN//\//\\/}/,/${MARK_END//\//\\/}/d" "${rc}"
  fi
  {
    echo "${MARK_BEGIN}"
    [[ -n "${JAVA_HOME_RESOLVED}" ]] && echo "export JAVA_HOME=\"${JAVA_HOME_RESOLVED}\""
    echo "export ANDROID_HOME=\"${ANDROID_SDK_DIR}\""
    echo "export ANDROID_SDK_ROOT=\"${ANDROID_SDK_DIR}\""
    echo 'export PATH="$PATH:$ANDROID_HOME/cmdline-tools/latest/bin:$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator"'
    [[ "${WITH_STUDIO}" -eq 1 ]] && echo "export PATH=\"\$PATH:${STUDIO_DIR}/bin\""
    echo "${MARK_END}"
  } >> "${rc}"
}
touch "${HOME}/.bashrc"
write_env_block "${HOME}/.bashrc"
write_env_block "${HOME}/.zshrc"
ok "ANDROID_HOME / JAVA_HOME / PATH saved to ~/.bashrc (open a new terminal or: source ~/.bashrc)"

if [[ "${WITH_CHROME}" -eq 1 ]]; then
  if have google-chrome || have google-chrome-stable; then
    ok "Google Chrome already installed"
  else
    deb="$(mktemp --suffix=.deb)"
    download "https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb" "${deb}"
    sudo DEBIAN_FRONTEND=noninteractive apt-get install -y "${deb}" && ok "Google Chrome installed (CHROME_BIN is auto-detected by Karma)"
    rm -f "${deb}"
  fi
fi

if [[ "${WITH_DOCKER}" -eq 1 ]]; then
  if have docker; then
    ok "Docker already installed"
  else
    apt_install docker.io docker-compose-v2 2>/dev/null || apt_install docker.io docker-compose || warn "Docker install failed"
    sudo usermod -aG docker "${USER}" 2>/dev/null || true
    ok "Docker installed (log out/in to run without sudo)"
  fi
fi

if [[ "${WITH_OLLAMA}" -eq 1 ]]; then
  if have ollama; then
    ok "Ollama already installed"
  else
    info "Installing Ollama with the official installer (https://ollama.com/install.sh)"
    curl -fsSL https://ollama.com/install.sh | sh || warn "Ollama install failed"
  fi
  if have ollama; then
    ollama pull "${OLLAMA_MODEL}" || warn "Could not pull ${OLLAMA_MODEL} (is the ollama service running? try: ollama serve)"
  fi
fi

# --------------------------------------------------------------------------
# Verification summary
# --------------------------------------------------------------------------
echo
info "=== Verification ==="
chk() { # chk <label> <command...>
  local label="$1"; shift
  if "$@" >/dev/null 2>&1; then record "${label}" 0; ok "${label}"; else record "${label}" 1; warn "${label}"; fi
}
chk "java $(java -version 2>&1 | head -1)" have java
chk "javac" have javac
chk "node $(node --version 2>/dev/null)" have node
chk "npm" have npm
chk "python3 venv" python3 -c "import venv"
chk "adb $(adb version 2>/dev/null | head -1)" test -x "${ANDROID_SDK_DIR}/platform-tools/adb"
chk "sdkmanager" test -x "${SDKMANAGER}"
chk "platform android-35" test -d "${ANDROID_SDK_DIR}/platforms/android-35"
chk "build-tools 35.0.0" test -d "${ANDROID_SDK_DIR}/build-tools/35.0.0"
[[ "${WITH_STUDIO}" -eq 1 ]] && chk "Android Studio (${STUDIO_DIR})" test -x "${STUDIO_DIR}/bin/studio.sh"

echo
if [[ ${#STATUS_MISSING[@]} -gt 0 ]]; then
  warn "Some checks failed: ${STATUS_MISSING[*]}"
  exit 1
fi
ok "All set."
cat <<EOF

Next steps:
  1. Open a NEW terminal (or: source ~/.bashrc). Log out/in once if you were added to plugdev/kvm.
  2. Build the Android app:
       cd ~/equilibrium-finance/frontend
       npm install
       [ -d android ] || npx cap add android     # the bundle ships without android/
       npm run cap:sync
       cd android && ./gradlew assembleDebug      # APK: app/build/outputs/apk/debug/app-debug.apk
  3. Or open it in Android Studio:  npm run cap:android   (first launch: choose "Standard" setup and point
     the SDK at ${ANDROID_SDK_DIR})
  4. Real phone: enable USB debugging, then  adb devices
EOF
