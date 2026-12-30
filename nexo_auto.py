#!/usr/bin/env python3
"""
nexo_menu.py — menu-driven Termux TUI for nexo_auto.py

Run:
    python nexo_menu.py

Requires:
    nexo_auto.py in the same directory
    Optional: stella_client.py for RangeCheck & Run Job
              telethon (for TG login / bot test)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Callable

# ---- locate & import nexo_auto ----
SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

try:
    import nexo_auto as NX
except ImportError as _e:
    print(f"\n[!] Cannot import nexo_auto.py: {_e}")
    print(f"    Make sure nexo_auto.py is in: {SCRIPT_DIR}\n")
    sys.exit(1)


# ============================================================
# ANSI COLORS
# ============================================================
class C:
    RESET   = "\033[0m"
    BOLD    = "\033[1m"
    DIM     = "\033[2m"
    GREEN   = "\033[38;5;46m"
    CYAN    = "\033[38;5;51m"
    INDIGO  = "\033[38;5;99m"
    RED     = "\033[38;5;203m"
    YELLOW  = "\033[38;5;220m"
    GRAY    = "\033[38;5;240m"
    WHITE   = "\033[38;5;255m"

    @classmethod
    def disable(cls) -> None:
        for k in list(vars(cls)):
            if k.isupper() and isinstance(vars(cls)[k], str):
                setattr(cls, k, "")


if not sys.stdout.isatty():
    C.disable()


# ============================================================
# TERMINAL HELPERS
# ============================================================
def clear() -> None:
    if sys.stdout.isatty():
        print("\033[2J\033[H", end="")


def term_width() -> int:
    try:
        return os.get_terminal_size().columns
    except Exception:
        return 50


def vis_len(s: str) -> int:
    return len(re.sub(r"\033\[[0-9;]*m", "", s))


def pad(s: str, width: int) -> str:
    n = max(0, width - vis_len(s))
    return s + " " * n


def prompt(msg: str = "select") -> str:
    try:
        return input(f"\n  {C.GREEN}▸{C.RESET} {C.BOLD}{msg}{C.RESET}{C.GRAY}:{C.RESET} ").strip()
    except (EOFError, KeyboardInterrupt):
        return ""


def prompt_line(msg: str, default: str | None = None) -> str:
    d = f" {C.GRAY}[{default}]{C.RESET}" if default is not None else ""
    try:
        val = input(f"    {C.GRAY}{msg}{C.RESET}{d}{C.GRAY}:{C.RESET} ").strip()
        return val if val else (default or "")
    except (EOFError, KeyboardInterrupt):
        return default or ""


def pause() -> None:
    try:
        input(f"\n  {C.GRAY}press enter to continue...{C.RESET}")
    except (EOFError, KeyboardInterrupt):
        pass


def ok(msg: str) -> None:
    print(f"  {C.GREEN}✓{C.RESET} {msg}")


def err(msg: str) -> None:
    print(f"  {C.RED}✗{C.RESET} {msg}")


def info(msg: str) -> None:
    print(f"  {C.CYAN}ℹ{C.RESET} {msg}")


def warn(msg: str) -> None:
    print(f"  {C.YELLOW}⚠{C.RESET} {msg}")


def route_nx_log() -> None:
    """Route nexo_auto._log output through our indented prefix."""
    def _tui_log(msg: str) -> None:
        print(f"  {C.GRAY}│{C.RESET} {msg}")
    NX._log = _tui_log


# ============================================================
# DEFAULT ARGS
# ============================================================
def default_args(**overrides: Any) -> argparse.Namespace:
    d = dict(
        range=None, range_id=None, country=None, service=None,
        timeout=30.0,
        no_proxy=False, no_geo_proxy=False,
        init_proxy_file=str(NX.DEFAULT_INIT_PROXY_FILE),
        last_proxy_file=str(NX.DEFAULT_LAST_PROXY_FILE),
        server_username=False, adb_serial=None,
        resend_count=4, init_resends=2, resend_delay=3.0,
        log_file=str(NX.DEFAULT_LOG_FILE),
        sessions_dir=str(NX.DEFAULT_SESSIONS_DIR),
        mo_service=NX.MO_DEFAULT_SERVICE,
        mo_country=NX.MO_DEFAULT_COUNTRY,
        mo_otp_wait=20.0,
        nexo_otp_wait=30.0,
        # rangecheck
        include_oos=False, use_cache=False, limit_ranges=0,
        per_range=2, workers=1, otp_wait=45.0, skip_retries=5,
        out_ranges=str(NX.DEFAULT_WORKING_RANGES),
        rangecheck_log=str(NX.DEFAULT_RANGECHECK_LOG),
    )
    d.update(overrides)
    return argparse.Namespace(**d)


# ============================================================
# APP STATE
# ============================================================
class App:
    def __init__(self) -> None:
        self.api_key: str | None = None
        self.load_key()

    def load_key(self) -> None:
        try:
            self.api_key = NX.load_nexo_api_key()
        except Exception:
            self.api_key = None

    def key_status(self) -> str:
        if self.api_key:
            masked = (
                self.api_key[:4] + "•" * 8 + self.api_key[-4:]
                if len(self.api_key) > 12
                else "•" * 12
            )
            return f"{C.GREEN}● key set{C.RESET} {C.GRAY}({masked}){C.RESET}"
        return f"{C.RED}● no key{C.RESET} {C.GRAY}— set in Config{C.RESET}"

    def stella_status(self) -> str:
        if getattr(NX, "_STELLA_AVAILABLE", False):
            return f"{C.GREEN}● stella{C.RESET}"
        return f"{C.YELLOW}● stella missing{C.RESET}"


# ============================================================
# RENDERING
# ============================================================
def render_header(app: App) -> None:
    w = min(term_width() - 2, 56)
    bar = "═" * (w - 2)
    print(f"{C.GREEN}╔{bar}╗{C.RESET}")

    line1 = f"  {C.BOLD}{C.GREEN}◆ NEXO{C.RESET} {C.GRAY}@ TERMUX{C.RESET}  {C.DIM}v1.0{C.RESET}"
    print(f"{C.GREEN}║{C.RESET}{pad(line1, w - 2)}{C.GREEN}║{C.RESET}")

    line2 = f"  {app.key_status()}  {C.GRAY}·{C.RESET}  {app.stella_status()}"
    print(f"{C.GREEN}║{C.RESET}{pad(line2, w - 2)}{C.GREEN}║{C.RESET}")

    print(f"{C.GREEN}╚{bar}╝{C.RESET}")


def render_section(title: str, items: list[tuple[str, str, str]]) -> None:
    print(f"\n  {C.CYAN}▸ {C.BOLD}{title}{C.RESET}")
    for key, label, desc in items:
        k = f"{C.INDIGO}[{key}]{C.RESET}"
        l = f"{C.WHITE}{label}{C.RESET}"
        d = f"  {C.GRAY}· {desc}{C.RESET}" if desc else ""
        print(f"    {k} {l}{d}")


# ============================================================
# ACTION HANDLERS
# ============================================================
def act_balance(app: App) -> None:
    clear(); render_header(app)
    print(f"\n  {C.CYAN}▸{C.RESET} {C.BOLD}Wallet Balance{C.RESET}")
    print(f"  {C.GRAY}GET /wallet/balance{C.RESET}\n")
    if not app.api_key:
        err("no api key — set it in Config"); pause(); return
    try:
        bal = NX.get_nexo_balance(app.api_key)
        print(f"    {C.GRAY}balance      {C.RESET} {C.BOLD}{C.GREEN}{bal.get('balance')} {bal.get('currency', 'USD')}{C.RESET}")
        print(f"    {C.GRAY}total earned {C.RESET} {bal.get('total_earned')}")
        print(f"    {C.GRAY}total otps   {C.RESET} {bal.get('total_otps')}")
        print(f"    {C.GRAY}custom rate  {C.RESET} {bal.get('custom_rate')}")
    except Exception as e:
        err(str(e))
    pause()


def act_ranges(app: App) -> None:
    clear(); render_header(app)
    print(f"\n  {C.CYAN}▸{C.RESET} {C.BOLD}Live Ranges{C.RESET}")
    print(f"  {C.GRAY}GET /liveaccess{C.RESET}\n")
    if not app.api_key:
        err("no api key — set it in Config"); pause(); return

    svc = prompt_line("service filter (blank = all)")
    ctry = prompt_line("country filter (blank = all)")
    oos = prompt_line("include out-of-stock? (y/N)", "N").lower() == "y"
    cache = prompt_line("use cache? (y/N)", "N").lower() == "y"

    try:
        rows = NX.fetch_nexo_ranges(
            app.api_key,
            service=svc or None,
            country_filter=ctry or None,
            only_in_stock=not oos,
            use_cache=cache,
        )
        print(f"\n  {C.GREEN}found {len(rows)} range(s){C.RESET}\n")
        for r in rows[:30]:
            stock_c = C.GREEN if r["stock"] > 0 else C.RED
            print(f"    {C.INDIGO}{r['range']}{C.RESET}")
            print(f"      {C.GRAY}{r['country']} ({r['country_code']}) · {r['service']} · "
                  f"stock {stock_c}{r['stock']}{C.RESET} · rate {r['rate']} · "
                  f"{C.GRAY}id={r['range_id']}{C.RESET}")
        if len(rows) > 30:
            print(f"\n  {C.GRAY}... {len(rows) - 30} more (use filters){C.RESET}")
    except Exception as e:
        err(str(e))
    pause()


def act_active(app: App) -> None:
    clear(); render_header(app)
    print(f"\n  {C.CYAN}▸{C.RESET} {C.BOLD}Active Numbers{C.RESET}")
    print(f"  {C.GRAY}GET /numbers/active{C.RESET}\n")
    if not app.api_key:
        err("no api key — set it in Config"); pause(); return
    try:
        rows = NX.get_nexo_active_numbers(app.api_key)
        if not rows:
            info("no active numbers held")
        for r in rows:
            otp_s = f" {C.GREEN}otp={r.get('otp')}{C.RESET}" if r.get("otp") else ""
            print(f"    {C.INDIGO}{r.get('number')}{C.RESET}  {C.GRAY}left={r.get('seconds_left')}s{C.RESET}{otp_s}")
            print(f"      {C.GRAY}{r.get('range')} · {r.get('service')} · status={r.get('status')} · id={r.get('id')}{C.RESET}")
    except Exception as e:
        err(str(e))
    pause()


def act_success_otp(app: App) -> None:
    clear(); render_header(app)
    print(f"\n  {C.CYAN}▸{C.RESET} {C.BOLD}Success OTPs{C.RESET}")
    print(f"  {C.GRAY}GET /success-otp{C.RESET}\n")
    if not app.api_key:
        err("no api key — set it in Config"); pause(); return
    limit = prompt_line("limit (1-200)", "50")
    since = prompt_line("since ISO timestamp (blank = all)")
    try:
        rows = NX.get_nexo_success_otps(
            app.api_key, limit=int(limit or 50), since=since or None
        )
        print(f"\n  {C.GREEN}{len(rows)} record(s){C.RESET}\n")
        for r in rows:
            print(f"    {C.GRAY}{r.get('received_at')}{C.RESET}  "
                  f"{C.INDIGO}{r.get('number')}{C.RESET}  "
                  f"{C.GREEN}otp={r.get('otp')}{C.RESET}  "
                  f"{C.GRAY}payout={r.get('payout')} · {r.get('service')}{C.RESET}")
    except Exception as e:
        err(str(e))
    pause()


def act_bulk_messages(app: App) -> None:
    clear(); render_header(app)
    print(f"\n  {C.CYAN}▸{C.RESET} {C.BOLD}Bulk Messages{C.RESET}")
    print(f"  {C.GRAY}GET /bulk-messages{C.RESET}\n")
    if not app.api_key:
        err("no api key — set it in Config"); pause(); return

    limit = prompt_line("limit (1-200)", "50")
    order = prompt_line("order (ASC/DESC)", "DESC").upper()
    number = prompt_line("single number filter (blank = all)")
    cli = prompt_line("cli/service filter (blank = all)")

    try:
        res = NX.get_nexo_bulk_messages(
            app.api_key,
            limit=int(limit or 50),
            order=order,
            number=number or None,
            cli=cli or None,
        )
        msgs = res.get("messages") or []
        print(f"\n  {C.GREEN}count={res.get('count', len(msgs))} nextCursor={res.get('nextCursor')}{C.RESET}\n")
        for m in msgs:
            print(f"    {C.GRAY}{m.get('receivedAt')}{C.RESET}  "
                  f"{C.INDIGO}{m.get('fullNumber')}{C.RESET}  "
                  f"{C.GREEN}otp={m.get('otpCode')}{C.RESET}  "
                  f"{C.GRAY}earned={m.get('earnedAmount')} · {m.get('service')}{C.RESET}")
    except Exception as e:
        err(str(e))
    pause()


def act_check_single(app: App) -> None:
    clear(); render_header(app)
    print(f"\n  {C.CYAN}▸{C.RESET} {C.BOLD}Check Single OTP{C.RESET}")
    print(f"  {C.GRAY}GET /numbers/:id/otps{C.RESET}\n")
    if not app.api_key:
        err("no api key — set it in Config"); pause(); return
    oid = prompt_line("allocation UUID")
    if not oid:
        err("no id given"); pause(); return
    try:
        data = NX.get_nexo_number_otps(app.api_key, oid)
        print()
        print(f"  {C.GRAY}┌─ raw response ────────────────────{C.RESET}")
        print(json.dumps(data, indent=2, ensure_ascii=False))
    except Exception as e:
        err(str(e))
    pause()


def act_allocate(app: App) -> None:
    clear(); render_header(app)
    print(f"\n  {C.CYAN}▸{C.RESET} {C.BOLD}Allocate Number + Poll OTP{C.RESET}")
    print(f"  {C.GRAY}POST /numbers/allocate → POST /numbers/batch-otps{C.RESET}\n")
    if not app.api_key:
        err("no api key — set it in Config"); pause(); return

    service = prompt_line("service", NX.MO_DEFAULT_SERVICE)
    country = prompt_line("country", NX.MO_DEFAULT_COUNTRY)
    rng = prompt_line("range (optional)")
    wait_s = prompt_line("otp wait seconds", "30")

    try:
        info("allocating...")
        alloc = NX.allocate_nexo_number(
            app.api_key,
            service=service,
            country=country,
            number_range=rng or None,
        )
        print()
        ok(f"phone     {C.BOLD}{C.GREEN}{alloc['phone']}{C.RESET}")
        ok(f"order id  {alloc['orderId']}")
        info(f"range     {alloc.get('range')}")
        info(f"expires   {alloc.get('expires_at')}")

        cache = NX.NexoBatchOtpCache(app.api_key, min_interval=2.5)
        cache.register(str(alloc["orderId"]))
        print()
        info(f"polling batch-otps every 2.5s for {wait_s}s...")
        print(f"    {C.GRAY}(ctrl+c to stop){C.RESET}")
        res = cache.wait_for_otp(str(alloc["orderId"]), timeout=float(wait_s or 30))
        print()
        if res and res.get("otp"):
            print(f"    {C.GREEN}{C.BOLD}OTP: {res['otp']}{C.RESET}")
            if res.get("message"):
                print(f"    {C.GRAY}{res['message']}{C.RESET}")
        else:
            warn("no OTP received in window")
    except NX.RangeUnavailableError as e:
        err(f"no stock: {e}")
    except Exception as e:
        err(str(e))
    pause()


def act_rangecheck(app: App) -> None:
    clear(); render_header(app)
    print(f"\n  {C.CYAN}▸{C.RESET} {C.BOLD}RangeCheck{C.RESET}")
    print(f"  {C.GRAY}scan live /liveaccess ranges, test each, save working ranges{C.RESET}\n")

    if not app.api_key:
        err("no api key — set it in Config"); pause(); return
    if not getattr(NX, "_STELLA_AVAILABLE", False):
        err("stella_client.py missing — job runner unavailable"); pause(); return

    service = prompt_line("service (default Facebook)", "Facebook")
    country = prompt_line("country filter (blank = all)")
    per_range = prompt_line("numbers per range", "2")
    workers = prompt_line("workers", "2")
    otp_wait = prompt_line("otp wait seconds", "45")
    limit_ranges = prompt_line("limit ranges (0 = all)", "0")
    include_oos = prompt_line("include out-of-stock? (y/N)", "N").lower() == "y"

    args = default_args(
        service=service or "Facebook",
        country=country or None,
        per_range=int(per_range or 2),
        workers=int(workers or 2),
        otp_wait=float(otp_wait or 45),
        limit_ranges=int(limit_ranges or 0),
        include_oos=include_oos,
    )

    print()
    info("starting rangecheck — ctrl+c to stop")
    print(f"  {C.GRAY}─────{C.RESET}\n")
    route_nx_log()
    try:
        NX.run_rangecheck(args, app.api_key)
    except KeyboardInterrupt:
        warn("stopped by user")
    except Exception as e:
        err(str(e))
    print(f"\n  {C.GRAY}─────{C.RESET}")
    pause()


def act_run_job(app: App) -> None:
    clear(); render_header(app)
    print(f"\n  {C.CYAN}▸{C.RESET} {C.BOLD}Run Single Job (full pipeline){C.RESET}")
    print(f"  {C.GRAY}allocate → stella account → resends → OTP poll{C.RESET}\n")

    if not getattr(NX, "_STELLA_AVAILABLE", False):
        err("stella_client.py missing — job runner unavailable"); pause(); return

    source = prompt_line("number source (nexo/mobot)", "nexo").lower()
    rng = prompt_line("range (blank = auto)")
    service = prompt_line("service", NX.MO_DEFAULT_SERVICE)
    country = prompt_line("country", NX.MO_DEFAULT_COUNTRY)
    resend_count = prompt_line("resend count", "4")
    resend_delay = prompt_line("resend delay seconds", "3.0")
    wait_otp_s = prompt_line("otp wait seconds", "30")

    args = default_args(
        range=rng or None,
        service=service,
        country=country,
        resend_count=int(resend_count or 4),
        resend_delay=float(resend_delay or 3.0),
        nexo_otp_wait=float(wait_otp_s or 30),
        mo_otp_wait=float(wait_otp_s or 30),
    )

    print()
    info(f"source: {source}")
    info("starting job — ctrl+c to stop")
    print(f"  {C.GRAY}─────{C.RESET}\n")
    route_nx_log()

    try:
        if source == "nexo":
            if not app.api_key:
                err("no api key — set in Config"); pause(); return
            NX._load_used_phones(Path(args.log_file), Path(args.sessions_dir))
            NX.run_one_job(
                1, args,
                nexo_api_key=app.api_key,
                nexo_otp_cache=NX.NexoBatchOtpCache(app.api_key),
            )
        else:
            accounts = [
                {"label": "TG-1", "session_path": Path(NX.DEFAULT_TG_SESSION),
                 "api_id": NX.TG_API_ID, "api_hash": NX.TG_API_HASH},
                {"label": "TG-2", "session_path": Path(NX.DEFAULT_TG_SESSION_2),
                 "api_id": NX.TG_API_ID_2, "api_hash": NX.TG_API_HASH_2},
            ]
            pool = NX.MoNumberBotPool(accounts, service_hint=args.mo_service, country_hint=args.mo_country)
            pool.start()
            try:
                NX.run_one_job(1, args, mobot_client=pool)
            finally:
                pool.close()
    except KeyboardInterrupt:
        warn("stopped by user")
    except Exception as e:
        err(str(e))
    print(f"\n  {C.GRAY}─────{C.RESET}")
    pause()


def act_tg_login(app: App) -> None:
    clear(); render_header(app)
    print(f"\n  {C.CYAN}▸{C.RESET} {C.BOLD}Login Telegram Account{C.RESET}")
    print(f"  {C.GRAY}interactive Telethon login → save .session{C.RESET}\n")

    if not NX.TG_API_ID_2 or not NX.TG_API_HASH_2:
        err("TG_API_ID_2 / TG_API_HASH_2 not set in env or .env")
        info("add them to .env then re-run this")
        pause(); return

    phone = prompt_line("phone (+880...)")
    session = prompt_line("session path", str(NX.DEFAULT_TG_SESSION_2))
    print()
    info("starting Telethon login — follow the prompts")
    print(f"  {C.GRAY}─────{C.RESET}\n")
    try:
        NX.login_tg_account_interactive(
            session_path=Path(session),
            api_id=NX.TG_API_ID_2,
            api_hash=NX.TG_API_HASH_2,
            phone_arg=phone or None,
        )
    except Exception as e:
        err(str(e))
    pause()


def act_tg_test(app: App) -> None:
    clear(); render_header(app)
    print(f"\n  {C.CYAN}▸{C.RESET} {C.BOLD}Test Telegram Bot Connection{C.RESET}")
    print(f"  {C.GRAY}connect @{NX.MO_BOT_USERNAME} with configured sessions{C.RESET}\n")

    accounts = [
        {"label": "TG-1", "session_path": Path(NX.DEFAULT_TG_SESSION),
         "api_id": NX.TG_API_ID, "api_hash": NX.TG_API_HASH},
        {"label": "TG-2", "session_path": Path(NX.DEFAULT_TG_SESSION_2),
         "api_id": NX.TG_API_ID_2, "api_hash": NX.TG_API_HASH_2},
    ]
    print(f"  {C.GRAY}accounts:{C.RESET}")
    for acc in accounts:
        sp = acc["session_path"]
        present = "✓" if sp.is_file() else "✗"
        c = C.GREEN if sp.is_file() else C.RED
        print(f"    {c}{present}{C.RESET} {acc['label']}  {C.GRAY}{sp}{C.RESET}")
    print()

    pool = NX.MoNumberBotPool(accounts, service_hint=NX.MO_DEFAULT_SERVICE, country_hint=NX.MO_DEFAULT_COUNTRY)
    try:
        pool.start()
        ok(f"connected: {[c.account_label for c in pool.clients]}")
        info(f"service hint: {NX.MO_DEFAULT_SERVICE} · country: {NX.MO_DEFAULT_COUNTRY}")
    except Exception as e:
        err(str(e))
    finally:
        pool.close()
    pause()


def act_sessions(app: App) -> None:
    """Browse saved session JSONs in sessions/."""
    while True:
        clear(); render_header(app)
        print(f"\n  {C.CYAN}▸{C.RESET} {C.BOLD}Sessions Browser{C.RESET}")
        sess_dir = Path(NX.DEFAULT_SESSIONS_DIR)
        print(f"  {C.GRAY}dir: {sess_dir}{C.RESET}\n")

        if not sess_dir.is_dir():
            warn("sessions dir not found")
            pause(); return

        files = sorted(sess_dir.glob("trial_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not files:
            info("no sessions saved yet")
            pause(); return

        print(f"  {C.GREEN}{len(files)} session(s){C.RESET} (newest first)\n")
        for i, f in enumerate(files[:30], 1):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                d = {}
            phone = d.get("contact_point") or f.stem.replace("trial_", "")
            otp = d.get("otp")
            uid = d.get("created_userid") or "-"
            otp_s = f" {C.GREEN}otp={otp}{C.RESET}" if otp else f" {C.GRAY}no otp{C.RESET}"
            print(f"    {C.INDIGO}[{i:2d}]{C.RESET} {C.WHITE}{phone}{C.RESET}  "
                  f"{C.GRAY}uid={uid}{C.RESET}{otp_s}")
            print(f"          {C.GRAY}{f.name}{C.RESET}")

        if len(files) > 30:
            print(f"\n  {C.GRAY}... {len(files) - 30} older{C.RESET}")

        print(f"\n  {C.GRAY}[d <n>] Delete session   [o <n>] Open raw JSON   [b] Back{C.RESET}")
        choice = prompt("action").lower()
        if choice == "b" or choice == "":
            return

        if choice.startswith("d "):
            try:
                idx = int(choice.split()[1]) - 1
                target = files[idx]
                confirm = prompt_line(f"delete {target.name}? (y/N)", "N").lower()
                if confirm == "y":
                    target.unlink()
                    ok(f"deleted {target.name}")
                else:
                    info("cancelled")
            except (ValueError, IndexError):
                err("invalid index")
            pause()

        elif choice.startswith("o "):
            try:
                idx = int(choice.split()[1]) - 1
                target = files[idx]
                print()
                print(f"  {C.GRAY}───── {target.name} ─────{C.RESET}")
                print(target.read_text(encoding="utf-8")[:3000])
            except (ValueError, IndexError):
                err("invalid index")
            except Exception as e:
                err(str(e))
            pause()

        else:
            err(f"unknown: {choice}")
            time.sleep(0.5)


def act_config(app: App) -> None:
    while True:
        clear(); render_header(app)
        print(f"\n  {C.CYAN}▸{C.RESET} {C.BOLD}Config & Credentials{C.RESET}\n")

        key_line = (
            f"{C.GREEN}set{C.RESET} {C.GRAY}({app.api_key[:4]}...{app.api_key[-4:]}){C.RESET}"
            if app.api_key else f"{C.RED}not set{C.RESET}"
        )
        print(f"    {C.GRAY}api key{C.RESET}       {key_line}")
        print(f"    {C.GRAY}base url{C.RESET}      {NX.NEXO_BASE_URL}")
        print(f"    {C.GRAY}key file{C.RESET}      {NX.DEFAULT_NEXO_KEY_FILE}")
        print(f"    {C.GRAY}log file{C.RESET}      {NX.DEFAULT_LOG_FILE}")
        print(f"    {C.GRAY}sessions{C.RESET}      {NX.DEFAULT_SESSIONS_DIR}")
        print(f"    {C.GRAY}.env exists{C.RESET}   {'yes' if (SCRIPT_DIR / '.env').is_file() else 'no'}")
        print(f"    {C.GRAY}TG_API_ID{C.RESET}     {NX.TG_API_ID or '(unset)'}")
        print(f"    {C.GRAY}TG_API_ID_2{C.RESET}   {NX.TG_API_ID_2 or '(unset)'}")
        print(f"    {C.GRAY}MO service{C.RESET}    {NX.MO_DEFAULT_SERVICE}")
        print(f"    {C.GRAY}MO country{C.RESET}    {NX.MO_DEFAULT_COUNTRY}")

        print()
        render_section("CONFIG ACTIONS", [
            ("1", "Set API Key",      "prompt + save to nexo_api_key.txt"),
            ("2", "Test Connection",  "call /wallet/balance"),
            ("3", "Show .env",        "print file contents"),
            ("4", "Open .env path",   "print full path for manual edit"),
            ("5", "View sessions",    "list saved sessions/*.json"),
            ("6", "View .env keys",   "list env var names only"),
        ])
        print(f"\n  {C.GRAY}[b] Back{C.RESET}")

        choice = prompt("select").lower()
        if choice == "b" or choice == "":
            return

        if choice == "1":
            new_key = prompt_line("paste new api key")
            if new_key:
                NX.DEFAULT_NEXO_KEY_FILE.write_text(new_key + "\n", encoding="utf-8")
                app.load_key()
                ok("api key saved")
            else:
                warn("no key entered")
            pause()

        elif choice == "2":
            if not app.api_key:
                err("no api key — set first"); pause(); continue
            try:
                bal = NX.get_nexo_balance(app.api_key)
                ok(f"connected · balance: {bal.get('balance')} {bal.get('currency', 'USD')}")
            except PermissionError:
                err("401 — key rejected")
            except Exception as e:
                err(str(e))
            pause()

        elif choice == "3":
            env_p = SCRIPT_DIR / ".env"
            if env_p.is_file():
                print(f"\n  {C.GRAY}───── .env ─────{C.RESET}")
                for i, line in enumerate(env_p.read_text(encoding="utf-8").splitlines(), 1):
                    print(f"    {C.GRAY}{i:3d}{C.RESET} {line}")
            else:
                warn(".env not found")
            pause()

        elif choice == "4":
            print(f"\n    {C.CYAN}{SCRIPT_DIR / '.env'}{C.RESET}")
            pause()

        elif choice == "5":
            sess_dir = Path(NX.DEFAULT_SESSIONS_DIR)
            if not sess_dir.is_dir():
                warn("sessions dir not found")
            else:
                files = sorted(sess_dir.glob("*.json"))
                if not files:
                    info("no sessions saved yet")
                else:
                    print(f"\n  {C.GRAY}─ {len(files)} session(s) ─{C.RESET}")
                    for f in files[:50]:
                        print(f"    {C.INDIGO}•{C.RESET} {f.name}")
                    if len(files) > 50:
                        print(f"    {C.GRAY}... {len(files) - 50} more{C.RESET}")
            pause()

        elif choice == "6":
            env_p = SCRIPT_DIR / ".env"
            if env_p.is_file():
                print(f"\n  {C.GRAY}env var names in .env:{C.RESET}")
                for line in env_p.read_text(encoding="utf-8").splitlines():
                    s = line.strip()
                    if s and not s.startswith("#") and "=" in s:
                        k = s.split("=", 1)[0].strip()
                        if k.startswith("export "):
                            k = k[7:].strip()
                        print(f"    {C.CYAN}{k}{C.RESET}")
            else:
                warn(".env not found")
            pause()

        else:
            err(f"unknown: {choice}")
            time.sleep(0.5)


# ============================================================
# MAIN MENU
# ============================================================
def main_menu(app: App) -> None:
    handlers: dict[str, Callable[[App], None]] = {
        "1": act_balance,
        "2": act_ranges,
        "3": act_active,
        "4": act_success_otp,
        "5": act_bulk_messages,
        "6": act_check_single,
        "7": act_allocate,
        "8": act_rangecheck,
        "9": act_run_job,
        "s": act_sessions,
        "t": act_tg_login,
        "b": act_tg_test,
        "c": act_config,
    }

    while True:
        clear()
        render_header(app)

        render_section("NEXO API", [
            ("1", "Wallet Balance",   "GET /wallet/balance"),
            ("2", "Live Ranges",      "GET /liveaccess"),
            ("3", "Active Numbers",   "GET /numbers/active"),
            ("4", "Success OTPs",     "GET /success-otp"),
            ("5", "Bulk Messages",    "GET /bulk-messages"),
            ("6", "Check Single OTP", "GET /numbers/:id/otps"),
        ])

        render_section("ACTIONS", [
            ("7", "Allocate Number",  "reserve + poll OTP"),
            ("8", "RangeCheck",       "scan live ranges"),
            ("9", "Run Single Job",   "allocate → account → resends"),
        ])

        render_section("DATA", [
            ("s", "Sessions Browser", "browse/delete saved sessions"),
        ])

        render_section("TELEGRAM", [
            ("t", "Login TG Account", "interactive telethon login"),
            ("b", "Test Bot",         "verify @MO bot connection"),
        ])

        render_section("CONFIG", [
            ("c", "API Key & Settings", "credentials, .env, sessions"),
        ])

        print(f"\n  {C.GRAY}[q] Quit{C.RESET}")

        choice = prompt("select").lower()
        if choice == "q":
            clear()
            print(f"\n  {C.GREEN}bye.{C.RESET}\n")
            return
        if not choice:
            continue

        h = handlers.get(choice)
        if h:
            try:
                h(app)
            except KeyboardInterrupt:
                print(f"\n  {C.YELLOW}⚠ interrupted{C.RESET}")
                time.sleep(0.6)
            except Exception as e:
                print(f"\n  {C.RED}✗ {e}{C.RESET}")
                pause()
        else:
            err(f"unknown option: {choice}")
            time.sleep(0.7)


# ============================================================
# ENTRY
# ============================================================
def main() -> int:
    if not sys.stdout.isatty():
        print("nexo_menu must run in a terminal (tty).", file=sys.stderr)
        return 1

    app = App()
    try:
        main_menu(app)
    except KeyboardInterrupt:
        print(f"\n  {C.GREEN}bye.{C.RESET}\n")
    except Exception as e:
        print(f"\n  {C.RED}fatal: {e}{C.RESET}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
