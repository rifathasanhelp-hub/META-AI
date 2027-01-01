#!/data/data/com.termux/files/usr/bin/bash
set +e

# ============================================================
#  NEXO AI — Smart Universal Auto Installer
#  Supports: F-Droid & Play Store Termux (Python 3.10 - 3.14+)
# ============================================================

RST="\033[0m"
BOLD="\033[1m"
EMERALD="\033[38;2;0;230;120m"
BLUE="\033[38;2;37;99;235m"
CYAN="\033[38;2;56;189;248m"
CRIMSON="\033[38;2;200;16;46m"
GOLD="\033[38;2;255;200;87m"
MUTED="\033[38;2;134;158;146m"
WHITE="\033[97m"

run_step() {
    local step_num="$1"
    local label="$2"
    shift 2
    local log_file
    log_file=$(mktemp)

    ("$@" >"$log_file" 2>&1) &
    local pid=$!
    local spin='⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'
    local i=0

    while kill -0 "$pid" 2>/dev/null; do
        local c="${spin:i%10:1}"
        printf "\r  ${CYAN}%s${RST} ${MUTED}[%s/5]${RST} ${WHITE}%-36s${RST}" "$c" "$step_num" "$label"
        i=$((i+1))
        sleep 0.08
    done

    if wait "$pid"; then
        printf "\r  ${EMERALD}✓${RST} ${MUTED}[%s/5]${RST} ${WHITE}%-36s${RST} ${EMERALD}DONE${RST}\n" "$step_num" "$label"
        rm -f "$log_file"
        return 0
    else
        printf "\r  ${GOLD}!${RST} ${MUTED}[%s/5]${RST} ${WHITE}%-36s${RST} ${GOLD}WARN${RST}\n" "$step_num" "$label"
        rm -f "$log_file"
        return 1
    fi
}

clear
echo ""
echo -e "  ${EMERALD}${BOLD}╔══════════════════════════════════════════════╗${RST}"
echo -e "  ${EMERALD}${BOLD}║${RST}                                              ${EMERALD}${BOLD}║${RST}"
echo -e "  ${EMERALD}${BOLD}║${RST}    ${CYAN}${BOLD}███╗   ██╗${BLUE}███████╗${EMERALD}██╗  ██╗${GOLD} ██████╗${RST}     ${EMERALD}${BOLD}║${RST}"
echo -e "  ${EMERALD}${BOLD}║${RST}    ${CYAN}${BOLD}████╗  ██║${BLUE}██╔════╝${EMERALD}╚██╗██╔╝${GOLD}██╔═══██╗${RST}    ${EMERALD}${BOLD}║${RST}"
echo -e "  ${EMERALD}${BOLD}║${RST}    ${CYAN}${BOLD}██╔██╗ ██║${BLUE}█████╗  ${EMERALD} ╚███╔╝ ${GOLD}██║   ██║${RST}    ${EMERALD}${BOLD}║${RST}"
echo -e "  ${EMERALD}${BOLD}║${RST}    ${CYAN}${BOLD}██║╚██╗██║${BLUE}██╔══╝  ${EMERALD} ██╔██╗ ${GOLD}██║   ██║${RST}    ${EMERALD}${BOLD}║${RST}"
echo -e "  ${EMERALD}${BOLD}║${RST}    ${CYAN}${BOLD}██║ ╚████║${BLUE}███████╗${EMERALD}██╔╝ ██╗${GOLD}╚██████╔╝${RST}    ${EMERALD}${BOLD}║${RST}"
echo -e "  ${EMERALD}${BOLD}║${RST}    ${CYAN}${BOLD}╚═╝  ╚═══╝${BLUE}╚══════╝${EMERALD}╚═╝  ╚═╝${GOLD} ╚═════╝${RST}     ${EMERALD}${BOLD}║${RST}"
echo -e "  ${EMERALD}${BOLD}║${RST}                                              ${EMERALD}${BOLD}║${RST}"
echo -e "  ${EMERALD}${BOLD}╠══════════════════════════════════════════════╣${RST}"
echo -e "  ${EMERALD}${BOLD}║${RST}  ${GOLD}⚡ SMART AUTO INSTALLER (v3.0)${RST}              ${EMERALD}${BOLD}║${RST}"
echo -e "  ${EMERALD}${BOLD}║${RST}  ${MUTED}F-Droid & Play Store  ·  NEXO Systems${RST}       ${EMERALD}${BOLD}║${RST}"
echo -e "  ${EMERALD}${BOLD}╚══════════════════════════════════════════════╝${RST}"
echo ""

export DEBIAN_FRONTEND=noninteractive
PKG_OPTS="-y -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold"

echo -e "  ${BLUE}${BOLD}▸ Initializing Smart Environment${RST}"
echo -e "  ${MUTED}──────────────────────────────────────────────${RST}"

# Step 1: Update Termux repositories
run_step "1" "Updating Termux repositories" bash -c "pkg update -y || apt-get update -y"

# Step 2: Install core Termux packages (safe on both Play Store & F-Droid)
run_step "2" "Installing Python, Git & CURL" bash -c "pkg install $PKG_OPTS python python-pip git curl || apt-get install $PKG_OPTS python python-pip git curl"

# Step 3: Detect Python version for smart zstd handling
PY_VER=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>/dev/null || echo "3.12")
PY_MINOR=$(echo "$PY_VER" | cut -d'.' -f2)

if [ "$PY_MINOR" -ge 14 ] 2>/dev/null; then
    run_step "3" "Python $PY_VER detected (built-in zstd)" bash -c "pkg install $PKG_OPTS python-cryptography || true"
    BASE_PKGS="requests urllib3 httpx[http2]"
else
    run_step "3" "Installing security & zstd libs" bash -c "pkg install $PKG_OPTS python-cryptography clang zstd || true"
    BASE_PKGS="requests urllib3 httpx[http2] zstandard"
fi

# Step 4: Install Python dependencies (NEVER runs pip --upgrade pip)
run_step "4" "Installing Python dependencies" bash -c "pip install --no-cache-dir $BASE_PKGS || pip install --no-cache-dir --break-system-packages $BASE_PKGS || python3 -m pip install --no-cache-dir $BASE_PKGS"

# Step 5: Finalize permissions
run_step "5" "Finalizing environment" bash -c "chmod +x *.sh 2>/dev/null || true"

echo -e "  ${MUTED}──────────────────────────────────────────────${RST}"
echo ""
echo -e "  ${EMERALD}┌──────────────────────────────────────────────┐${RST}"
echo -e "  ${EMERALD}│${RST}  ${EMERALD}${BOLD}✓ ALL SYSTEMS READY!${RST}  ${MUTED}Launching NEXO AI...${RST}  ${EMERALD}│${RST}"
echo -e "  ${EMERALD}└──────────────────────────────────────────────┘${RST}"
echo ""
sleep 1

# Auto-launch entry script
if [ -f "nexo.py" ]; then
    exec python3 nexo.py
elif [ -f "main.py" ]; then
    exec python3 main.py
else
    echo -e "  ${CRIMSON}┌──────────────────────────────────────────────┐${RST}"
    echo -e "  ${CRIMSON}│${RST}  ${CRIMSON}${BOLD}✗ ERROR:${RST} ${WHITE}nexo.py or main.py not found!${RST}     ${CRIMSON}│${RST}"
    echo -e "  ${CRIMSON}└──────────────────────────────────────────────┘${RST}"
    echo ""
    exit 1
fi
