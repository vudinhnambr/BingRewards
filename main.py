import argparse
import asyncio
import sys

# Ensure UTF-8 output on Windows console
if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

from rich.table import Table
from rich.panel import Panel
from rich.prompt import Prompt, Confirm


from src.config import BotConfig
from src.browser import BrowserManager
from src.searcher import BingSearcher
from src.activities import RewardsDashboard
from src.utils import console, log_info, log_success, log_warn, log_error, log_step, parse_pts

async def login_session(config: BotConfig, is_mobile: bool = False, force_clean: bool = True):
    """Open browser in visible mode for user to log in."""
    import shutil
    import json
    import base64
    import subprocess
    from pathlib import Path
    from export_session import clean_session_data

    # Always clean session files when initiating a new login
    profile_dir = Path(__file__).resolve().parent / "browser_data" / "desktop_profile"
    session_file = Path(__file__).resolve().parent / "session.json"
    txt_file = Path(__file__).resolve().parent / "session_base64.txt"

    if profile_dir.exists():
        try:
            shutil.rmtree(profile_dir, ignore_errors=True)
        except Exception:
            pass
    if session_file.exists():
        session_file.unlink(missing_ok=True)
    if txt_file.exists():
        txt_file.unlink(missing_ok=True)

    log_info("Đã làm sạch dữ liệu trình duyệt và phiên đăng nhập cũ!")

    bm = BrowserManager(config)
    mode_str = "Mobile" if is_mobile else "Desktop"
    log_info(f"Đang mở trình duyệt {mode_str} để đăng nhập tài khoản mới...")
    
    try:
        context = await bm.get_context(is_mobile=is_mobile, force_headed=True, is_login=True)
        page = await context.new_page()
        
        # Ensure logout of any previous session first
        try:
            await page.goto("https://login.live.com/logout.srf", wait_until="domcontentloaded", timeout=10000)
            await asyncio.sleep(1)
        except Exception:
            pass

        # Open Microsoft login page directly
        await page.goto("https://login.live.com/", wait_until="domcontentloaded", timeout=30000)
        
        console.print(Panel.fit(
            f"[bold yellow]HƯỚNG DẪN ĐĂNG NHẬP ({mode_str}):[/bold yellow]\n"
            "1. Nhập email và mật khẩu của [bold cyan]TÀI KHOẢN MỚI[/bold cyan] trên trình duyệt vừa mở ra.\n"
            "2. Sau khi đăng nhập thành công, mở trang https://rewards.bing.com/ để kiểm tra.\n"
            "3. Quay lại cửa sổ này và nhấn [bold green]ENTER[/bold green] để tự động lưu và copy mã session vào bộ nhớ tạm (Clipboard).",
            title=f"Đăng nhập Microsoft Rewards ({mode_str})",
            border_style="cyan"
        ))
        
        await asyncio.to_thread(input, "\n👉 Nhấn ENTER sau khi bạn đã đăng nhập xong trên trình duyệt...")
        
        # Save and auto-export session
        try:
            # Navigate to rewards and bing to ensure all auth tokens are set
            try:
                if not page.is_closed():
                    await page.goto("https://rewards.bing.com/", wait_until="domcontentloaded", timeout=15000)
                    await asyncio.sleep(2)
                    await page.goto("https://www.bing.com/fd/auth/signin?action=interactive&provider=windows_live_id&return_url=https%3A%2F%2Fwww.bing.com%2F", wait_until="domcontentloaded", timeout=20000)
                    await asyncio.sleep(4)
            except Exception:
                pass

            raw_state = await context.storage_state()
            cleaned_state = clean_session_data(raw_state)
            compact_json = json.dumps(cleaned_state, separators=(',', ':'))

            with open(session_file, "w", encoding="utf-8") as f:
                f.write(compact_json)

            b64_session = base64.b64encode(compact_json.encode("utf-8")).decode("utf-8")
            with open(txt_file, "w", encoding="utf-8") as f:
                f.write(b64_session)

            # Copy to clipboard
            copied = False
            try:
                process = subprocess.Popen('clip', stdin=subprocess.PIPE, shell=True)
                process.communicate(input=b64_session.encode('utf-8'))
                copied = True
            except Exception:
                pass

            size_kb = len(b64_session) / 1024
            console.print(Panel.fit(
                f"[bold green]✅ ĐÃ LƯU VÀ SAO CHÉP MÃ SESSION THÀNH CÔNG![/bold green]\n\n"
                f"{'👉 Đã copy vào bộ nhớ tạm (Clipboard) — Bạn có thể nhấn Ctrl+V để dán ngay!' if copied else 'Mã session đã lưu tại file session_base64.txt'}\n"
                f"⚡ Dung lượng: [bold yellow]{size_kb:.1f} KB[/bold yellow] (Hợp lệ cho GitHub Secret < 48 KB)\n\n"
                "📌 [bold cyan]HƯỚNG DẪN THÊM VÀO GITHUB ACTIONS (Nhiều tài khoản):[/bold cyan]\n"
                "1. Vào GitHub repo ➔ [bold white]Settings[/bold white] ➔ [bold white]Secrets and variables[/bold white] ➔ [bold white]Actions[/bold white]\n"
                "2. Nhấn [bold green]New repository secret[/bold green]\n"
                "   • [bold white]Name:[/bold white] [bold yellow]MICROSOFT_SESSION_3[/bold yellow] (hoặc _2, _4, _5 tương ứng)\n"
                "   • [bold white]Secret:[/bold white] Nhấn [bold yellow]Ctrl + V[/bold yellow] để dán mã\n"
                "3. Nhấn [bold green]Add secret[/bold green]. GitHub Actions sẽ tự động chạy tài khoản này mỗi ngày!",
                title="ĐĂNG NHẬP & XUẤT SESSION THÀNH CÔNG",
                border_style="green"
            ))

            # Optional: save directly into local sessions.env for multi-account local runs
            slot = await asyncio.to_thread(
                input,
                "\n💾 Lưu vào sessions.env để chạy nhiều acc trên máy local? Nhập số (1=Acc1, 2=Acc2, 4=Acc4/vudinhnambr2, Enter=bỏ qua): "
            )
            slot = slot.strip()
            if slot.isdigit() and 1 <= int(slot) <= 10:
                env_file = Path(__file__).resolve().parent / "sessions.env"
                key_name = f"MICROSOFT_SESSION_{int(slot)}"
                existing_lines = []
                if env_file.exists():
                    existing_lines = env_file.read_text(encoding="utf-8").splitlines()
                new_lines = [ln for ln in existing_lines if not ln.strip().startswith(f"{key_name}=")]
                new_lines.append(f"{key_name}={b64_session}")
                env_file.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
                log_success(f"Đã lưu {key_name} vào sessions.env (chạy local nhiều tài khoản tự động)!")
        except Exception as e:
            log_error(f"Lỗi khi trích xuất session: {e}")

    finally:
        await bm.close()

async def run_full_bot(config: BotConfig, account_label: str = "", session_b64: str = None) -> dict:
    """Run full automation workflow for a specific account and return result dict."""
    bm = BrowserManager(config, session_b64=session_b64)
    start_points = "N/A"
    end_points = "N/A"
    streak = "0"
    account_name = account_label or "Account 1"

    try:
        # Phase 1: Desktop Context (Daily set, More activities, Desktop Search)
        log_step(f"GIAI ĐOẠN 1: DESKTOP WORKFLOW {f'({account_label})' if account_label else ''}")
        context_desk = await bm.get_context(is_mobile=False)
        page_desk = await context_desk.new_page()

        dashboard = RewardsDashboard(page_desk, context_desk, config)
        is_logged_in = await dashboard.open_dashboard()

        if not is_logged_in:
            log_error(f"Chưa đăng nhập tài khoản Microsoft {f'[{account_label}]' if account_label else ''}!")
            from src.telegram_bot import TelegramNotifier
            from src.reporter import AccountReporter
            AccountReporter.log_account_run(account_name, "N/A", "N/A", streak="0", status="Lỗi đăng nhập")
            notifier = TelegramNotifier()
            import html
            safe_lbl = html.escape(account_label) if account_label else ""
            if notifier.is_configured:
                notifier.send_message(f"⚠️ <b>LỖI ĐĂNG NHẬP {f'({safe_lbl})' if safe_lbl else ''}:</b>\nKhông thể truy cập Rewards Dashboard (Session có thể đã hết hạn hoặc cookie bị thiếu). Vui lòng cập nhật lại Secret trên GitHub!")
            return {"account": account_name, "start_points": "N/A", "end_points": "N/A", "gained": 0, "streak": "0", "status": "Lỗi đăng nhập"}

        summary = await dashboard.get_account_summary()
        start_points = summary.get("points", "N/A")
        streak = summary.get("streak", "0")
        detected_email = summary.get("email", "")
        if detected_email and (not account_label or account_label.startswith("Account ") or account_label == "Local Account"):
            log_info(f"Phát hiện email tài khoản từ trang Rewards: [bold cyan]{detected_email}[/bold cyan]")
            account_name = detected_email
            account_label = detected_email
        log_info(f"Số điểm ban đầu: [bold green]{start_points}[/bold green] (Chuỗi: {streak} ngày)")

        desk_expected = parse_pts(start_points)
        if config.run_daily_set:
            await dashboard.solve_daily_set()
            if await dashboard.open_dashboard("https://rewards.bing.com/dashboard"):
                post_daily = await dashboard.get_account_summary()
                desk_expected = max(desk_expected, parse_pts(post_daily.get("points", "N/A")))

        ran_desktop_search = False
        # 2. Desktop Search
        if config.run_desktop_search and config.desktop_searches > 0:
            searcher_desk = BingSearcher(page_desk, config, is_mobile=False, expected_points=desk_expected, force_sso=True)
            await searcher_desk.run_searches(config.desktop_searches)
            desk_expected = max(desk_expected, searcher_desk.expected_points)
            ran_desktop_search = True

        await bm.close_context()

        # Phase 2: Mobile Context (Mobile Check-in, Visual Search, Mobile Search & MSN News)
        if config.run_mobile_search or config.run_msn_news or config.run_daily_set or getattr(config, "run_mobile_checkin", True) or getattr(config, "run_visual_search", True):
            log_step(f"GIAI ĐOẠN 2: MOBILE TASKS & MOBILE SEARCH {f'({account_label})' if account_label else ''}")
            context_mob = await bm.get_context(is_mobile=True)
            page_mob = await context_mob.new_page()

            dash_mob = RewardsDashboard(page_mob, context_mob, config, is_mobile=True)

            # 1. Mobile Dashboard Check-in & Visual Search
            mob_expected = desk_expected
            if await dash_mob.open_dashboard("https://rewards.bing.com/dashboard"):
                mob_sum = await dash_mob.get_account_summary()
                mob_expected = max(mob_expected, parse_pts(mob_sum.get("points", "N/A")))
                if getattr(config, "run_mobile_checkin", True):
                    await dash_mob.solve_mobile_app_checkin()
                if getattr(config, "run_visual_search", True):
                    await dash_mob.solve_visual_search()

            # 2. Check /earn drawers & promotions
            if await dash_mob.open_dashboard("https://rewards.bing.com/earn"):
                await dash_mob.handle_drawer_actions()

            # 3. MSN News Read to Earn (+30 pts bonus) - Chạy trước Mobile Search để tạo giãn cách tự nhiên
            if config.run_msn_news:
                from src.msn_news import MSNNewsReader
                news_reader = MSNNewsReader(page_mob, context_mob)
                await news_reader.read_articles(count=10)

            # 4. Giãn cách an toàn trước Mobile Search để tránh Cooldown tìm kiếm của Microsoft
            if config.run_mobile_search and config.mobile_searches > 0:
                log_info("Nghỉ giãn cách 60s trước Mobile Search để tránh Cooldown tìm kiếm của Microsoft...")
                await asyncio.sleep(60)
                searcher_mob = BingSearcher(page_mob, config, is_mobile=True, expected_points=mob_expected, force_sso=not ran_desktop_search)
                await searcher_mob.run_searches(config.mobile_searches)

            await bm.close_context()

        # Phase 3: Final Point Summary + UrlReward retry on /earn
        log_step(f"TỔNG KẾT {f'({account_label})' if account_label else ''}")
        context_final = await bm.get_context(is_mobile=False)
        page_final = await context_final.new_page()
        dash_final = RewardsDashboard(page_final, context_final, config)

        # Try /earn first for urlreward, then fallback to /dashboard for points
        earn_loaded = await dash_final.open_dashboard("https://rewards.bing.com/earn")
        if earn_loaded:
            await dash_final.handle_urlreward_promotions()
        # Always read final points from /dashboard (more reliable)
        if await dash_final.open_dashboard("https://rewards.bing.com/dashboard"):
            end_summary = await dash_final.get_account_summary()
            end_points = end_summary.get("points", "N/A")
            streak = end_summary.get("streak", streak)
            if not detected_email and end_summary.get("email"):
                detected_email = end_summary.get("email")
                if not account_label or account_label.startswith("Account ") or account_label == "Local Account":
                    account_name = detected_email
                    account_label = detected_email

        # Retry up to 2 times if end_points is N/A
        if end_points == "N/A":
            import asyncio as _asyncio
            for _retry in range(2):
                await _asyncio.sleep(5)
                if await dash_final.open_dashboard("https://rewards.bing.com/dashboard"):
                    _s = await dash_final.get_account_summary()
                    _p = _s.get("points", "N/A")
                    if _p != "N/A":
                        end_points = _p
                        streak = _s.get("streak", streak)
                        break
        # Last fallback: keep start_points to avoid N/A in history
        if end_points == "N/A" and start_points != "N/A":
            log_warn("Khong doc duoc diem cuoi, dung lai diem ban dau de ghi history.")
            end_points = start_points

        table = Table(title=f"Kết Quả Microsoft Rewards {f'[{account_label}]' if account_label else ''}", style="cyan")
        table.add_column("Mục", style="bold white")
        table.add_column("Chi tiết", style="bold yellow")
        table.add_row("Điểm ban đầu", str(start_points))
        table.add_row("Điểm sau khi chạy", str(end_points))
        table.add_row("Chuỗi ngày (Streak)", f"🔥 {streak} ngày")
        table.add_row("Trạng thái", "[bold green]HOÀN TẤT THÀNH CÔNG[/bold green]")
        console.print(table)

        # Log to AccountReporter and generate dashboard
        from src.reporter import AccountReporter
        AccountReporter.log_account_run(account_name, start_points, end_points, streak=streak, status="Thành công")

        # Send Telegram notification for this account
        from src.telegram_bot import TelegramNotifier
        notifier = TelegramNotifier()
        if notifier.is_configured:
            notifier.send_rewards_summary(start_pts=start_points, end_pts=end_points, status="Thành công", account_label=account_label)

        gained = max(0, parse_pts(end_points) - parse_pts(start_points))
        return {"account": account_name, "start_points": str(start_points), "end_points": str(end_points), "gained": gained, "streak": str(streak), "status": "Thành công"}

    except Exception as e:
        import traceback
        log_error(f"Đã xảy ra lỗi trong quá trình chạy {f'({account_label})' if account_label else ''}: {e}")
        log_error(f"Traceback:\n{traceback.format_exc()}")
        from src.reporter import AccountReporter
        AccountReporter.log_account_run(account_name, start_points, end_points, streak=streak, status="Lỗi")
        from src.telegram_bot import TelegramNotifier
        import html
        notifier = TelegramNotifier()
        if notifier.is_configured:
            safe_lbl = html.escape(account_label) if account_label else ""
            safe_err = html.escape(str(e))
            notifier.send_message(f"⚠️ <b>LỖI CHẠY BOT MICROSOFT REWARDS {f'({safe_lbl})' if safe_lbl else ''}:</b>\n<code>{safe_err}</code>")
        return {"account": account_name, "start_points": str(start_points), "end_points": str(end_points), "gained": 0, "streak": str(streak), "status": "Lỗi"}
    finally:
        await bm.close()

def show_menu(config: BotConfig):
    """Show interactive CLI menu."""
    while True:
        console.clear()
        console.print(Panel.fit(
            "[bold cyan]🤖 BING REWARDS AUTOMATION TOOL 🤖[/bold cyan]\n"
            f"[dim]Trình duyệt: {config.browser_channel} | Headless: {config.headless} | Desktop: {config.desktop_searches} | Mobile: {config.mobile_searches}[/dim]",
            border_style="bright_blue"
        ))

        console.print("[1] 🚀 Chạy toàn bộ nhiệm vụ (Daily Set + Searches + Mobile Check-in + Visual Search)")
        console.print("[2] 📋 Chỉ làm Daily Set & More Activities")
        console.print("[3] 💻 Chỉ chạy Desktop Search")
        console.print("[4] 📱 Chỉ chạy Mobile Search")
        console.print("[5] 🔑 Đăng nhập / Đổi tài khoản (Mở trình duyệt Desktop)")
        console.print("[6] 📲 Đăng nhập tài khoản Mobile (Nếu cần)")
        console.print("[7] ⚙️  Cài đặt cấu hình (Headless, số lượt tìm kiếm...)")
        console.print("[8] 📊 Mở Bảng Tổng Quan Điểm Thưởng (Web Dashboard)")
        console.print("[0] 🚪 Thoát")

        choice = Prompt.ask("\nNhập lựa chọn của bạn", choices=["0", "1", "2", "3", "4", "5", "6", "7", "8"], default="1")

        if choice == "0":
            console.print("[green]Tạm biệt![/green]")
            break
        elif choice == "1":
            asyncio.run(run_full_bot(config))
            Prompt.ask("\nNhấn Enter để quay lại menu...")
        elif choice == "2":
            sub_cfg = BotConfig.load()
            sub_cfg.run_desktop_search = False
            sub_cfg.run_mobile_search = False
            asyncio.run(run_full_bot(sub_cfg))
            Prompt.ask("\nNhấn Enter để quay lại menu...")
        elif choice == "3":
            sub_cfg = BotConfig.load()
            sub_cfg.run_daily_set = False
            sub_cfg.run_more_activities = False
            sub_cfg.run_mobile_search = False
            asyncio.run(run_full_bot(sub_cfg))
            Prompt.ask("\nNhấn Enter để quay lại menu...")
        elif choice == "4":
            sub_cfg = BotConfig.load()
            sub_cfg.run_daily_set = False
            sub_cfg.run_more_activities = False
            sub_cfg.run_desktop_search = False
            asyncio.run(run_full_bot(sub_cfg))
            Prompt.ask("\nNhấn Enter để quay lại menu...")
        elif choice == "5":
            asyncio.run(login_session(config, is_mobile=False))
            Prompt.ask("\nNhấn Enter để quay lại menu...")
        elif choice == "6":
            asyncio.run(login_session(config, is_mobile=True))
            Prompt.ask("\nNhấn Enter để quay lại menu...")
        elif choice == "7":
            config.headless = Confirm.ask("Chạy ở chế độ ẩn danh (Headless - không hiện cửa sổ trình duyệt)?", default=config.headless)
            config.run_mobile_checkin = Confirm.ask("Tự động điểm danh Mobile App (Check-in Streak)?", default=config.run_mobile_checkin)
            config.run_visual_search = Confirm.ask("Tự động làm nhiệm vụ Visual Search (Tìm kiếm bằng hình ảnh)?", default=config.run_visual_search)
            config.desktop_searches = int(Prompt.ask("Số lượt tìm kiếm Desktop", default=str(config.desktop_searches)))
            config.mobile_searches = int(Prompt.ask("Số lượt tìm kiếm Mobile", default=str(config.mobile_searches)))
            config.min_delay_sec = float(Prompt.ask("Thời gian chờ tối thiểu giữa các tìm kiếm (giây)", default=str(config.min_delay_sec)))
            config.max_delay_sec = float(Prompt.ask("Thời gian chờ tối đa giữa các tìm kiếm (giây)", default=str(config.max_delay_sec)))
            config.save()
            log_success("Đã lưu cấu hình mới!")
            Prompt.ask("\nNhấn Enter để quay lại menu...")
        elif choice == "8":
            import webbrowser
            from src.reporter import AccountReporter
            dash_path = AccountReporter.generate_html_dashboard()
            webbrowser.open(dash_path.as_uri())
            log_success(f"Đã mở Bảng tổng quan tại: {dash_path}")
            Prompt.ask("\nNhấn Enter để quay lại menu...")

def _reset_local_profile():
    """Reset desktop_profile directory and session.json for isolated clean run."""
    import shutil
    from pathlib import Path
    profile_dir = Path(__file__).resolve().parent / "browser_data" / "desktop_profile"
    session_file = Path(__file__).resolve().parent / "session.json"
    if profile_dir.exists():
        try:
            shutil.rmtree(profile_dir, ignore_errors=True)
        except Exception:
            pass
    if session_file.exists():
        try:
            session_file.unlink(missing_ok=True)
        except Exception:
            pass


async def run_multi_accounts_round_robin(config: BotConfig, accounts: list):
    """Run multiple accounts in 4 cooldown-aware rounds (~15-16m apart, 5 searches/round) to bypass 15m Cooldown."""
    import os
    import time
    import random
    import html
    from src.reporter import AccountReporter
    from src.telegram_bot import TelegramNotifier

    log_step(f"CHẾ ĐỘ XOAY VÒNG CHỐNG COOLDOWN ({len(accounts)} TÀI KHOẢN × 4 VÒNG)")

    acc_states = []
    for idx, (label, session_b64) in enumerate(accounts, start=1):
        idx_num = label.replace("Account ", "").strip()
        env_label = os.environ.get(f"ACCOUNT_LABEL_{idx_num}", "").strip()
        if env_label:
            display_name = env_label
        elif config.account_labels:
            display_name = config.account_labels.get(label, label)
        else:
            display_name = label
        acc_states.append({
            "idx": idx,
            "label": label,
            "display_name": display_name,
            "session_b64": session_b64,
            "start_points": "N/A",
            "end_points": "N/A",
            "expected_points": 0,
            "streak": "0",
            "failed": False,
            "status": "Chưa chạy",
            "last_search_ts": 0.0,
        })

    # === ROUND 1: Daily Set / Earn / Visual Search / MSN News + 5 Desktop Searches ===
    log_step("VÒNG 1/4: NHIỆM VỤ NGÀY + 5 LƯỢT DESKTOP SEARCH")
    for s in acc_states:
        log_step(f"[Vòng 1/4] Tài khoản [{s['idx']}/{len(acc_states)}]: {s['display_name']}")
        _reset_local_profile()
        bm = BrowserManager(config, session_b64=s["session_b64"])
        try:
            context_desk = await bm.get_context(is_mobile=False)
            page_desk = await context_desk.new_page()
            dashboard = RewardsDashboard(page_desk, context_desk, config)
            if not await dashboard.open_dashboard():
                log_error(f"Chưa đăng nhập tài khoản Microsoft [{s['display_name']}]!")
                s["failed"] = True
                s["status"] = "Lỗi đăng nhập"
                AccountReporter.log_account_run(s["display_name"], "N/A", "N/A", streak="0", status="Lỗi đăng nhập")
                notifier = TelegramNotifier()
                if notifier.is_configured:
                    notifier.send_message(f"⚠️ <b>LỖI ĐĂNG NHẬP ({html.escape(s['display_name'])}):</b>\nSession có thể đã hết hạn. Vui lòng cập nhật lại!")
                continue

            summary = await dashboard.get_account_summary()
            s["start_points"] = summary.get("points", "N/A")
            s["streak"] = summary.get("streak", "0")
            s["expected_points"] = parse_pts(s["start_points"])
            detected_email = summary.get("email", "")
            if detected_email and (not s["display_name"] or s["display_name"].startswith("Account ")):
                s["display_name"] = detected_email
            log_info(f"Số điểm ban đầu ({s['display_name']}): [bold green]{s['start_points']}[/bold green] (Chuỗi: {s['streak']} ngày)")

            if config.run_daily_set:
                await dashboard.solve_daily_set()
                if await dashboard.open_dashboard("https://rewards.bing.com/dashboard"):
                    post_daily = await dashboard.get_account_summary()
                    s["expected_points"] = max(s["expected_points"], parse_pts(post_daily.get("points", "N/A")))

            if config.run_desktop_search and config.desktop_searches > 0:
                searcher_desk = BingSearcher(page_desk, config, is_mobile=False, expected_points=s["expected_points"], force_sso=True)
                await searcher_desk.run_searches(min(5, config.desktop_searches))
                s["expected_points"] = max(s["expected_points"], searcher_desk.expected_points)
                s["last_search_ts"] = time.monotonic()

            await bm.close_context()

            if config.run_msn_news or getattr(config, "run_mobile_checkin", True) or getattr(config, "run_visual_search", True):
                context_mob = await bm.get_context(is_mobile=True)
                page_mob = await context_mob.new_page()
                dash_mob = RewardsDashboard(page_mob, context_mob, config, is_mobile=True)
                if await dash_mob.open_dashboard("https://rewards.bing.com/dashboard"):
                    if getattr(config, "run_mobile_checkin", True):
                        await dash_mob.solve_mobile_app_checkin()
                    if getattr(config, "run_visual_search", True):
                        await dash_mob.solve_visual_search()
                if await dash_mob.open_dashboard("https://rewards.bing.com/earn"):
                    await dash_mob.handle_drawer_actions()
                if config.run_msn_news:
                    from src.msn_news import MSNNewsReader
                    await MSNNewsReader(page_mob, context_mob).read_articles(count=10)
        except Exception as e:
            log_error(f"Lỗi Vòng 1 ({s['display_name']}): {e}")
        finally:
            await bm.close()

        if s["idx"] < len(acc_states):
            await asyncio.sleep(random.randint(15, 30))

    # === ROUNDS 2, 3, 4: Cooldown-aware 5 searches per account ===
    round_specs = [
        (2, False, "VÒNG 2/4: 5 LƯỢT DESKTOP SEARCH"),
        (3, True, "VÒNG 3/4: 5 LƯỢT MOBILE SEARCH"),
        (4, True, "VÒNG 4/4: 5 LƯỢT MOBILE SEARCH + TỔNG KẾT"),
    ]

    for round_num, is_mob, title in round_specs:
        active = [s for s in acc_states if not s["failed"]]
        if not active:
            break

        log_step(title)
        cooldown_target = random.randint(940, 1020)  # ~15m40s - 17m00s
        for pos, s in enumerate(active):
            if s["last_search_ts"] > 0:
                elapsed = time.monotonic() - s["last_search_ts"]
                wait_sec = max(0.0, cooldown_target - elapsed)
                if wait_sec > 5:
                    mins, secs = divmod(int(wait_sec), 60)
                    log_info(f"⏳ Chờ hồi Cooldown cho {s['display_name']}: {mins} phút {secs} giây (trình duyệt đã đóng)...")
                    await asyncio.sleep(wait_sec)

            _reset_local_profile()
            bm = BrowserManager(config, session_b64=s["session_b64"])
            try:
                run_search = (config.run_mobile_search and config.mobile_searches > 0) if is_mob else (config.run_desktop_search and config.desktop_searches > 0)
                if run_search:
                    ctx = await bm.get_context(is_mobile=is_mob)
                    page = await ctx.new_page()
                    searcher = BingSearcher(page, config, is_mobile=is_mob, expected_points=s["expected_points"], force_sso=True)
                    await searcher.run_searches(5)
                    s["expected_points"] = max(s["expected_points"], searcher.expected_points)
                    s["last_search_ts"] = time.monotonic()
                    await bm.close_context()

                if round_num == 4:
                    ctx_final = await bm.get_context(is_mobile=False)
                    page_final = await ctx_final.new_page()
                    dash_final = RewardsDashboard(page_final, ctx_final, config)
                    if await dash_final.open_dashboard("https://rewards.bing.com/earn"):
                        await dash_final.handle_urlreward_promotions()
                    if await dash_final.open_dashboard("https://rewards.bing.com/dashboard"):
                        end_sum = await dash_final.get_account_summary()
                        s["end_points"] = end_sum.get("points", "N/A")
                        s["streak"] = end_sum.get("streak", s["streak"])
                    if s["end_points"] == "N/A" and s["start_points"] != "N/A":
                        s["end_points"] = s["start_points"]
                    s["status"] = "Thành công"

                    table = Table(title=f"Kết Quả Microsoft Rewards [{s['display_name']}]", style="cyan")
                    table.add_column("Mục", style="bold white")
                    table.add_column("Chi tiết", style="bold yellow")
                    table.add_row("Điểm ban đầu", str(s["start_points"]))
                    table.add_row("Điểm sau khi chạy", str(s["end_points"]))
                    table.add_row("Chuỗi ngày (Streak)", f"🔥 {s['streak']} ngày")
                    table.add_row("Trạng thái", "[bold green]HOÀN TẤT THÀNH CÔNG[/bold green]")
                    console.print(table)

                    AccountReporter.log_account_run(s["display_name"], s["start_points"], s["end_points"], streak=s["streak"], status="Thành công")
                    notifier = TelegramNotifier()
                    if notifier.is_configured:
                        notifier.send_rewards_summary(start_pts=s["start_points"], end_pts=s["end_points"], status="Thành công", account_label=s["display_name"])
            except Exception as e:
                log_error(f"Lỗi Vòng {round_num} ({s['display_name']}): {e}")
                if round_num == 4:
                    s["status"] = "Lỗi"
                    AccountReporter.log_account_run(s["display_name"], s["start_points"], s["end_points"], streak=s["streak"], status="Lỗi")
            finally:
                await bm.close()

            if pos < len(active) - 1:
                await asyncio.sleep(random.randint(10, 25))

    all_results = [
        {
            "account": s["display_name"],
            "start_points": str(s["start_points"]),
            "end_points": str(s["end_points"]),
            "gained": max(0, parse_pts(s["end_points"]) - parse_pts(s["start_points"])),
            "streak": str(s["streak"]),
            "status": s["status"],
        }
        for s in acc_states
    ]
    AccountReporter.generate_html_dashboard()
    if len(all_results) > 1:
        notifier = TelegramNotifier()
        if notifier.is_configured:
            notifier.send_grand_multi_account_summary(all_results)


async def run_multi_accounts(config: BotConfig, target_account: str = None):
    """Detect all configured account sessions and run sequentially (or round-robin when >1 account)."""
    import os
    from pathlib import Path
    from src.reporter import AccountReporter
    from src.telegram_bot import TelegramNotifier

    # Load local sessions.env into dict (avoids Windows 32,767-char env var limit)
    file_sessions = {}
    env_file = Path(__file__).resolve().parent / "sessions.env"
    if env_file.exists():
        try:
            for raw_line in env_file.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k and v:
                    file_sessions[k] = v
        except Exception as e:
            log_warn(f"Không thể đọc sessions.env: {e}")

    # Collect all available account sessions
    accounts = []
    
    def _is_valid_session(val: str) -> bool:
        """Check if session string looks like valid base64-encoded JSON."""
        if not val or len(val.strip()) < 50:
            return False
        try:
            import base64
            decoded = base64.b64decode(val.strip())
            return decoded.startswith(b'{') or decoded.startswith(b'[')
        except Exception:
            return False

    # Check default session
    sec_1 = (
        os.environ.get("MICROSOFT_SESSION")
        or os.environ.get("MICROSOFT_SESSION_1")
        or file_sessions.get("MICROSOFT_SESSION")
        or file_sessions.get("MICROSOFT_SESSION_1")
    )
    if _is_valid_session(sec_1):
        accounts.append(("Account 1", sec_1.strip()))
        
    # Check numbered sessions (MICROSOFT_SESSION_2, 3, 4, 5...)
    for i in range(2, 11):
        val = os.environ.get(f"MICROSOFT_SESSION_{i}") or file_sessions.get(f"MICROSOFT_SESSION_{i}")
        if _is_valid_session(val):
            accounts.append((f"Account {i}", val.strip()))

    # If no env sessions found, run default local profile
    if not accounts:
        res = await run_full_bot(config, account_label="Local Account")
        return

    # Filter target account if requested
    if target_account and target_account.strip().lower() != "all":
        t = target_account.strip().lower().replace("account", "").strip()
        filtered = [a for a in accounts if a[0].lower() == target_account.lower() or a[0].lower().endswith(t)]
        if filtered:
            accounts = filtered
            log_info(f"Đã chọn chạy riêng biệt: {[a[0] for a in accounts]}")
        else:
            log_warn(f"Không tìm thấy cấu hình phiên cho '{target_account}'. Sẽ chạy các tài khoản khả dụng: {[a[0] for a in accounts]}")

    log_info(f"Phát hiện {len(accounts)} tài khoản Microsoft được cấu hình: {[a[0] for a in accounts]}!")

    if len(accounts) > 1:
        await run_multi_accounts_round_robin(config, accounts)
        return

    all_results = []
    for idx, (label, session_b64) in enumerate(accounts, start=1):
        # Resolve display name: env ACCOUNT_LABEL_{i} > config.account_labels > label
        idx_num = label.replace("Account ", "").strip()
        env_label = os.environ.get(f"ACCOUNT_LABEL_{idx_num}", "").strip()
        if env_label:
            display_name = env_label
        elif config.account_labels:
            display_name = config.account_labels.get(label, label)
        else:
            display_name = label
        log_step(f"BẮT ĐẦU TÀI KHOẢN [{idx}/{len(accounts)}]: {display_name}")
        
        _reset_local_profile()

        # Pass session directly to run_full_bot (avoids Windows 32,767-char env var limit)
        res = None
        try:
            # Gioi han toi da 90 phut cho moi tai khoan de tranh bi treo vo tan
            res = await asyncio.wait_for(run_full_bot(config, account_label=display_name, session_b64=session_b64), timeout=5400)
        except asyncio.TimeoutError:
            log_error(f"Quá thời gian tối đa (90 phút) khi chạy {display_name}!")
            res = {"account": display_name, "start_points": "N/A", "end_points": "N/A", "gained": 0, "streak": "0", "status": "Quá thời gian (Timeout)"}
        except Exception as e:
            log_error(f"Lỗi khi chạy {display_name}: {e}")
            res = {"account": display_name, "start_points": "N/A", "end_points": "N/A", "gained": 0, "streak": "0", "status": "Lỗi"}

        if res:
            all_results.append(res)

        # Cool down between different accounts to avoid temporary limits
        if idx < len(accounts):
            import random
            delay_secs = random.randint(60, 150)
            log_info(f"Nghỉ {delay_secs} giây trước khi chuyển sang tài khoản tiếp theo...")
            await asyncio.sleep(delay_secs)

    # Generate visual dashboard and send Grand Multi-Account Summary via Telegram
    AccountReporter.generate_html_dashboard()
    if len(all_results) > 1:
        notifier = TelegramNotifier()
        if notifier.is_configured:
            notifier.send_grand_multi_account_summary(all_results)

def main():
    parser = argparse.ArgumentParser(description="Bing Rewards Automation Bot")
    parser.add_argument("--all", action="store_true", help="Chạy toàn bộ tự động không cần menu tương tác")
    parser.add_argument("--account", type=str, default="All", help="Chọn tài khoản cụ thể để chạy (ví dụ: 'Account 3' hoặc '3' hoặc 'All')")
    parser.add_argument("--login", action="store_true", help="Mở trình duyệt để đăng nhập")
    parser.add_argument("--headless", action="store_true", help="Chạy ở chế độ không mở cửa sổ trình duyệt")
    parser.add_argument("--dashboard", action="store_true", help="Mở Bảng tổng quan Dashboard trên trình duyệt")

    args = parser.parse_args()
    config = BotConfig.load()

    if args.headless:
        config.headless = True

    if args.dashboard:
        import webbrowser
        from src.reporter import AccountReporter
        p = AccountReporter.generate_html_dashboard()
        webbrowser.open(p.as_uri())
    elif args.login:
        asyncio.run(login_session(config))
    elif args.all:
        asyncio.run(run_multi_accounts(config, target_account=args.account))
    else:
        show_menu(config)

if __name__ == "__main__":
    main()
