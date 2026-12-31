#!/data/data/com.termux/files/usr/bin/bash
set +e

# ============================================================
#  NEXO AI — Universal Termux Auto Installer
#  Supports: F-Droid Termux & Google Play Store Termux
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
echo -e "  ${EMERALD}${BOLD}║${RST}  ${GOLD}⚡ UNIVERSAL AUTO SETUP (F-Droid & Play)${RST}    ${EMERALD}${BOLD}║${RST}"
echo -e "  ${EMERALD}${BOLD}║${RST}  ${MUTED}Version 2.5  ·  Powered by NEXO Systems${RST}     ${EMERALD}${BOLD}║${RST}"
echo -e "  ${EMERALD}${BOLD}╚══════════════════════════════════════════════╝${RST}"
echo ""

# Non-interactive pkg options (prevents config prompts on fresh Termux)
export DEBIAN_FRONTEND=noninteractive
PKG_OPTS="-y -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold"

echo -e "  ${BLUE}${BOLD}▸ Initializing Universal Setup${RST}"
echo -e "  ${MUTED}──────────────────────────────────────────────${RST}"

# Step 1: Update repos (works on both Play Store & F-Droid)
run_step "1" "Updating Termux repositories" bash -c "pkg update -y || apt-get update -y"

# Step 2: Install Python, pip, git & prebuilt crypto (NO pip compile errors)
run_step "2" "Installing Python, Git & PIP" bash -c "pkg install $PKG_OPTS python python-pip git curl || apt-get install $PKG_OPTS python python-pip git curl"

# Step 3: Install prebuilt cryptography via pkg (avoids Play Store build crash)
run_step "3" "Installing security libraries" bash -c "pkg install $PKG_OPTS python-cryptography || true"

# Step 4: Install requirements safely (NEVER runs 'pip install --upgrade pip')
if [ -f "requirements.txt" ]; then
    run_step "4" "Installing Python dependencies" bash -c "pip install --no-cache-dir -r requirements.txt || pip install --no-cache-dir --break-system-packages -r requirements.txt || python3 -m pip install --no-cache-dir -r requirements.txt"
else
    run_step "4" "Installing default requests lib" bash -c "pip install --no-cache-dir requests urllib3 || pip install --no-cache-dir --break-system-packages requests urllib3"
fi

# Step 5: Ensure storage/permissions don't crash if missing
run_step "5" "Finalizing environment" bash -c "chmod +x *.sh 2>/dev/null || true"

echo -e "  ${MUTED}──────────────────────────────────────────────${RST}"
echo ""
echo -e "  ${EMERALD}┌──────────────────────────────────────────────┐${RST}"
echo -e "  ${EMERALD}│${RST}  ${EMERALD}${BOLD}✓ SETUP COMPLETE!${RST}  ${MUTED}Launching NEXO AI...${RST}       ${EMERALD}│${RST}"
echo -e "  ${EMERALD}└──────────────────────────────────────────────┘${RST}"
echo ""
sleep 1

# Auto-launch entry script
if [ -f "main.py" ]; then
    exec python3 main.py
elif [ -f "nexo.py" ]; then
    exec python3 nexo.py
else
    echo -e "  ${CRIMSON}┌──────────────────────────────────────────────┐${RST}"
    echo -e "  ${CRIMSON}│${RST}  ${CRIMSON}${BOLD}✗ ERROR:${RST} ${WHITE}main.py or nexo.py not found!${RST}     ${CRIMSON}│${RST}"
    echo -e "  ${CRIMSON}└──────────────────────────────────────────────┘${RST}"
    echo ""
    exit 1
fi
