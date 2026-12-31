#!/data/data/com.termux/files/usr/bin/bash
set -e

# ============================================================
#  NEXO — Colorful Auto Setup Script (Termux)
# ============================================================

# Truecolor / ANSI Palette (NEXO Theme)
RST="\033[0m"
BOLD="\033[1m"
DIM="\033[2m"

EMERALD="\033[38;2;0;230;120m"     # #00E678
BLUE="\033[38;2;37;99;235m"        # #2563EB
CYAN="\033[38;2;56;189;248m"       # #38BDF8
CRIMSON="\033[38;2;200;16;46m"     # #C8102E
GOLD="\033[38;2;255;200;87m"       # #FFC857
MUTED="\033[38;2;134;158;146m"     # #869E92
WHITE="\033[97m"

# Animated spinner for running commands quietly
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
        printf "\r  ${CYAN}%s${RST} ${MUTED}[%s/4]${RST} ${WHITE}%-36s${RST}" "$c" "$step_num" "$label"
        i=$((i+1))
        sleep 0.08
    done

    if wait "$pid"; then
        printf "\r  ${EMERALD}✓${RST} ${MUTED}[%s/4]${RST} ${WHITE}%-36s${RST} ${EMERALD}DONE${RST}\n" "$step_num" "$label"
        rm -f "$log_file"
    else
        printf "\r  ${CRIMSON}✗${RST} ${MUTED}[%s/4]${RST} ${WHITE}%-36s${RST} ${CRIMSON}FAIL${RST}\n" "$step_num" "$label"
        echo -e "\n  ${CRIMSON}┌─ Error Details ───────────────────────────────┐${RST}"
        tail -n 10 "$log_file" | sed "s/^/  ${CRIMSON}│${RST} /"
        echo -e "  ${CRIMSON}└───────────────────────────────────────────────┘${RST}\n"
        rm -f "$log_file"
        exit 1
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
echo -e "  ${EMERALD}${BOLD}║${RST}  ${GOLD}⚡ AUTO INSTALLER & ENVIRONMENT LAUNCHER${RST}    ${EMERALD}${BOLD}║${RST}"
echo -e "  ${EMERALD}${BOLD}║${RST}  ${MUTED}Version 2.0  ·  Powered by NEXO Systems${RST}     ${EMERALD}${BOLD}║${RST}"
echo -e "  ${EMERALD}${BOLD}╚══════════════════════════════════════════════╝${RST}"
echo ""

# Steps
echo -e "  ${BLUE}${BOLD}▸ Initializing Setup Pipeline${RST}"
echo -e "  ${MUTED}──────────────────────────────────────────────${RST}"

run_step "1" "Updating Termux repositories"      pkg update -y
run_step "2" "Installing Python & Git runtime"   pkg install -y python git

if [ -f "requirements.txt" ]; then
    run_step "3" "Upgrading pip package manager" pip install --upgrade pip -q
    run_step "4" "Installing Python dependencies" pip install -r requirements.txt -q
else
    printf "  ${GOLD}!${RST} ${MUTED}[3/4]${RST} ${WHITE}%-36s${RST} ${GOLD}SKIP${RST}\n" "requirements.txt not found"
    printf "  ${GOLD}!${RST} ${MUTED}[4/4]${RST} ${WHITE}%-36s${RST} ${GOLD}SKIP${RST}\n" "No extra dependencies"
fi

echo -e "  ${MUTED}──────────────────────────────────────────────${RST}"
echo ""
echo -e "  ${EMERALD}┌──────────────────────────────────────────────┐${RST}"
echo -e "  ${EMERALD}│${RST}  ${EMERALD}${BOLD}✓ ALL SYSTEMS READY!${RST}  ${MUTED}Launching NEXO...${RST}     ${EMERALD}│${RST}"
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
