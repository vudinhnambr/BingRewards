import random
import asyncio
import re
import urllib.parse
from playwright.async_api import Page
from src.config import BotConfig
from src.word_generator import WordGenerator
from src.utils import log_info, log_success, log_warn, random_delay, console
from rich.progress import Progress, BarColumn, TextColumn, TimeRemainingColumn

class BingSearcher:
    """Performs natural searches on Bing to accumulate points with anti-detection and cooldown handling."""

    def __init__(self, page: Page, config: BotConfig, is_mobile: bool = False, expected_points: int = 0, force_sso: bool = False):
        self.page = page
        self.config = config
        self.is_mobile = is_mobile
        self.expected_points = max(0, int(expected_points or 0))
        self.force_sso = force_sso

    async def safe_goto(self, url: str, timeout: int = 30000, retries: int = 2) -> bool:
        """Safely navigate to URL with retry against net::ERR_ABORTED and timeouts."""
        for attempt in range(1, retries + 1):
            try:
                await self.page.goto(url, wait_until="domcontentloaded", timeout=timeout)
                await asyncio.sleep(1.0)
                return True
            except Exception as e:
                err_msg = str(e)
                if ("ERR_ABORTED" in err_msg or "net::ERR" in err_msg or "Timeout" in err_msg) and attempt < retries:
                    log_warn(f"Điều hướng tới '{url[:60]}' gặp sự cố ({err_msg[:60]}), đang thử lại lần {attempt + 1}...")
                    await asyncio.sleep(2.0)
                    continue
                log_warn(f"Không thể tải trang '{url[:60]}': {err_msg[:80]}")
                return False
        return False

    async def dismiss_popups(self):
        """Dismiss common Bing modals, cookie banners, or Copilot prompts that block search."""
        try:
            await self.page.keyboard.press("Escape")
            await asyncio.sleep(0.3)
            dismiss_selectors = [
                "#bnp_btn_accept", "#bnp_btn_reject",
                "button:has-text('Maybe later')", "button:has-text('Để sau')",
                "button:has-text('No thanks')", "button:has-text('Không, cảm ơn')",
                "button:has-text('Got it')", "button:has-text('Đã hiểu')",
                "button:has-text('Stay signed out')", "button:has-text('Duy trì đăng xuất')",
                "[aria-label*='Close']", "[aria-label*='Đóng']", ".bnp_close_btn",
                "#id_cancel", "#bep_close"
            ]
            for sel in dismiss_selectors:
                btn = await self.page.query_selector(sel)
                if btn and await btn.is_visible():
                    try:
                        await btn.click(timeout=1500)
                        await asyncio.sleep(0.5)
                    except Exception:
                        pass
        except Exception:
            pass

    def _is_points_mismatched(self, rc_points: int) -> bool:
        """Check whether a Bing header points counter diverges too far from expected_points (both low and high)."""
        if self.expected_points <= 0 or rc_points <= 0:
            return False
        lower_tol = min(300, max(50, self.expected_points // 2))
        upper_tol = 150
        return rc_points < (self.expected_points - lower_tol) or rc_points > (self.expected_points + upper_tol)

    async def _clear_bing_search_cookies(self):
        """Clear .bing.com cookies while preserving rewards.bing.com and Microsoft SSO cookies."""
        try:
            cookies = await self.page.context.cookies()
            keep = [
                c for c in cookies
                if "bing.com" not in (c.get("domain") or "").lower()
                or "rewards.bing.com" in (c.get("domain") or "").lower()
            ]
            await self.page.context.clear_cookies()
            if keep:
                await self.page.context.add_cookies(keep)
        except Exception:
            pass

    async def _check_bing_auth_state(self) -> dict:
        """Inspect Bing header/flyout DOM to verify true authenticated state vs guest counter."""
        state = {"signed_in": False, "has_signin_btn": False, "user_name": "", "rc_points": 0}
        try:
            dom_state = await self.page.evaluate(r"""
                () => {
                    const isVisible = (el) => Boolean(
                        el && el.offsetWidth > 0 && el.offsetHeight > 0 &&
                        window.getComputedStyle(el).display !== 'none' &&
                        window.getComputedStyle(el).visibility !== 'hidden'
                    );

                    // 1. Check visible Sign-in button FIRST
                    let hasSignInBtn = false;
                    const signInEls = document.querySelectorAll('#id_s, #id_a, #hb_s, a#id_l, a[href*="fd/auth/signin"]');
                    for (const el of signInEls) {
                        if (!isVisible(el)) continue;
                        const txt = ((el.innerText || el.textContent || '') + ' ' + (el.getAttribute('aria-label') || '')).toLowerCase();
                        if (txt.includes('sign in') || txt.includes('đăng nhập') || txt.includes('login')) {
                            hasSignInBtn = true;
                            break;
                        }
                    }

                    // 2. Check authenticated profile name
                    let userName = '';
                    const userEls = document.querySelectorAll('#id_n, .id_n, #hb_n, [data-bm] #id_n');
                    for (const el of userEls) {
                        const txt = (el.innerText || el.textContent || '').trim();
                        const lower = txt.toLowerCase();
                        if (txt.length > 0 && !lower.includes('sign in') && !lower.includes('đăng nhập') && !lower.includes('login')) {
                            userName = txt;
                            break;
                        }
                    }

                    // 3. Check Header Rewards counter (including new #id_h layout like "NAM\n14876")
                    let rcPoints = 0;
                    const rcEls = document.querySelectorAll('#id_rc, #b_id_rc, #hb_rc, .id_rc, #id_rh, #id_h');
                    for (const el of rcEls) {
                        const txt = (el.innerText || el.textContent || '').trim();
                        const lines = txt.split(/\r?\n/).map(s => s.trim()).filter(Boolean);
                        for (const line of lines) {
                            const m = line.match(/^\d[\d,.]*$/);
                            if (m) {
                                const val = parseInt(m[0].replace(/[,.]/g, ''), 10);
                                if (!Number.isNaN(val) && val > 0) {
                                    rcPoints = val;
                                    break;
                                }
                            }
                        }
                        if (rcPoints > 0) break;
                        const mAny = txt.match(/\b\d[\d,.]*\b/);
                        if (mAny && el.id !== 'id_h') {
                            const val = parseInt(mAny[0].replace(/[,.]/g, ''), 10);
                            if (!Number.isNaN(val) && val > 0) {
                                rcPoints = val;
                                break;
                            }
                        }
                    }

                    return { has_signin_btn: hasSignInBtn, user_name: userName, rc_points: rcPoints };
                }
            """)
            if isinstance(dom_state, dict):
                state["has_signin_btn"] = bool(dom_state.get("has_signin_btn", False))
                state["user_name"] = str(dom_state.get("user_name") or "")
                state["rc_points"] = int(dom_state.get("rc_points") or 0)

            # On mobile, inspect hamburger flyout if still uncertain
            if self.is_mobile and not state["has_signin_btn"] and not state["user_name"]:
                try:
                    hamb = await self.page.query_selector("#mHamburger")
                    if hamb and await hamb.is_visible():
                        await hamb.click()
                        await asyncio.sleep(0.8)
                        flyout_state = await self.page.evaluate(r"""
                            () => {
                                const isVisible = (el) => Boolean(
                                    el && el.offsetWidth > 0 && el.offsetHeight > 0 &&
                                    window.getComputedStyle(el).display !== 'none' &&
                                    window.getComputedStyle(el).visibility !== 'hidden'
                                );
                                let hasSignInBtn = false;
                                const signInEls = document.querySelectorAll('#hb_s, a[href*="fd/auth/signin"]');
                                for (const el of signInEls) {
                                    if (!isVisible(el)) continue;
                                    const txt = ((el.innerText || el.textContent || '') + ' ' + (el.getAttribute('aria-label') || '')).toLowerCase();
                                    if (txt.includes('sign in') || txt.includes('đăng nhập') || txt.includes('login')) {
                                        hasSignInBtn = true;
                                        break;
                                    }
                                }
                                let userName = '';
                                const userEl = document.querySelector('#hb_n');
                                if (userEl) {
                                    const txt = (userEl.innerText || userEl.textContent || '').trim();
                                    const lower = txt.toLowerCase();
                                    if (txt.length > 0 && !lower.includes('sign in') && !lower.includes('đăng nhập') && !lower.includes('login')) {
                                        userName = txt;
                                    }
                                }
                                let rcPoints = 0;
                                const rcEl = document.querySelector('#hb_rc');
                                if (rcEl) {
                                    const txt = (rcEl.innerText || rcEl.textContent || '').trim();
                                    const m = txt.match(/\b\d[\d,.]*\b/);
                                    if (m) {
                                        const val = parseInt(m[0].replace(/[,.]/g, ''), 10);
                                        if (!Number.isNaN(val) && val > 0) rcPoints = val;
                                    }
                                }
                                return { has_signin_btn: hasSignInBtn, user_name: userName, rc_points: rcPoints };
                            }
                        """)
                        await self.page.keyboard.press("Escape")
                        await asyncio.sleep(0.4)
                        if isinstance(flyout_state, dict):
                            state["has_signin_btn"] = bool(flyout_state.get("has_signin_btn", False))
                            if flyout_state.get("user_name"):
                                state["user_name"] = str(flyout_state.get("user_name"))
                            if flyout_state.get("rc_points"):
                                state["rc_points"] = int(flyout_state.get("rc_points"))
                except Exception:
                    pass

            if state["has_signin_btn"]:
                state["signed_in"] = False
            elif self._is_points_mismatched(state["rc_points"]):
                state["signed_in"] = False
            elif state["user_name"]:
                state["signed_in"] = True
            elif self.expected_points > 0 and state["rc_points"] > 0:
                state["signed_in"] = True
            else:
                state["signed_in"] = False
        except Exception:
            pass
        return state

    async def _wait_for_bing_oauth(self, max_steps: int = 10):
        """Wait for login.live.com / login.microsoftonline.com SSO handshake back to bing.com."""
        for _ in range(max_steps):
            await asyncio.sleep(1.5)
            curr_url = (self.page.url or "").lower()
            if "login.live.com" in curr_url or "login.microsoftonline.com" in curr_url:
                for sel in [
                    "#idSIButton9",
                    "button[data-testid='primaryButton']",
                    "input[type='submit']#idSIButton9",
                    "button#acceptButton",
                    "div[data-test-id*='@']",
                ]:
                    try:
                        btn = await self.page.query_selector(sel)
                        if btn and await btn.is_visible():
                            await btn.click(timeout=2000)
                            await asyncio.sleep(1.0)
                            break
                    except Exception:
                        pass
            elif "bing.com" in curr_url and "fd/auth/signin" not in curr_url:
                await asyncio.sleep(2.0)
                break

    async def ensure_bing_login(self, force_sso: bool = None):
        """Ensure session is signed in on Bing Search, optionally clearing stale .bing.com cookies first."""
        should_force = self.force_sso if force_sso is None else force_sso
        try:
            state = {"signed_in": False, "has_signin_btn": False, "user_name": "", "rc_points": 0}
            if not should_force:
                await self.safe_goto("https://www.bing.com/", timeout=30000)
                await asyncio.sleep(2)
                await self.dismiss_popups()
                state = await self._check_bing_auth_state()

            if should_force or not state["signed_in"]:
                mode_str = "Mobile" if self.is_mobile else "Desktop"
                log_info(f"Đang đồng bộ đăng nhập tài khoản Microsoft trên Bing Search ({mode_str})...")
                # Clear stale/mismatched .bing.com cookies while keeping rewards/live SSO cookies
                if should_force or state["rc_points"] > 0 or state["user_name"]:
                    await self._clear_bing_search_cookies()
                await self.safe_goto(
                    "https://www.bing.com/fd/auth/signin?action=interactive&provider=windows_live_id&return_url=https%3A%2F%2Fwww.bing.com%2F",
                    timeout=30000
                )
                await self._wait_for_bing_oauth()
                await self.dismiss_popups()
                state = await self._check_bing_auth_state()

                # After a fresh SSO handshake, accept upward jumps (e.g., 1,000-pt bonus claimed prior to search)
                if not state["signed_in"] and not state["has_signin_btn"] and state["rc_points"] > self.expected_points:
                    self.expected_points = state["rc_points"]
                    state = await self._check_bing_auth_state()

                if not state["signed_in"]:
                    try:
                        clicked = False
                        if self.is_mobile:
                            hamb = await self.page.query_selector("#mHamburger")
                            if hamb and await hamb.is_visible():
                                await hamb.click()
                                await asyncio.sleep(0.8)
                                sign_btn = await self.page.query_selector("#hb_s, a[href*='fd/auth/signin']")
                                if sign_btn and await sign_btn.is_visible():
                                    await sign_btn.click(timeout=3000)
                                    clicked = True
                        else:
                            for sel in ["a#id_l", "#id_s", "a[href*='fd/auth/signin']"]:
                                sign_btn = await self.page.query_selector(sel)
                                if sign_btn and await sign_btn.is_visible():
                                    await sign_btn.click(timeout=3000)
                                    clicked = True
                                    break
                        if clicked:
                            await self._wait_for_bing_oauth()
                            await self.dismiss_popups()
                            state = await self._check_bing_auth_state()
                    except Exception:
                        pass

                if state["signed_in"]:
                    log_success(f"Đã đồng bộ đăng nhập Bing Search ({mode_str}): {state['user_name'] or state['rc_points']}!")
                else:
                    log_warn(f"Không thể xác nhận trạng thái đăng nhập Bing Search ({mode_str}) sau đồng bộ SSO (rc={state['rc_points']}, signin_btn={state['has_signin_btn']}).")
        except Exception as e:
            log_warn(f"Lỗi khi đồng bộ đăng nhập Bing: {e}")

    async def get_current_points(self) -> str:
        """Attempt to extract current points counter from Bing header."""
        try:
            # Strategy 1: Try specific points counter selectors first (including #id_h)
            primary_selectors = [
                "#id_rc", "#b_id_rc", "#hb_rc", ".id_rc", "#id_rh",
                "#flyout #id_rc", "#b_header #id_rc", "#mHamburger #id_rc",
                "#rh_meter", "#rh_anim_container", ".b_idPartner #id_rc",
                ".b_idPartner #hb_rc", "#flyout #hb_rc", "#id_h"
            ]
            for selector in primary_selectors:
                el = await self.page.query_selector(selector)
                if el:
                    text = ((await el.inner_text()) or (await el.text_content()) or "").strip()
                    if text and any(c.isdigit() for c in text):
                        matches = re.findall(r"\b\d[\d,.]*\b", text)
                        for raw_num in reversed(matches):
                            val = int(raw_num.replace(",", "").replace(".", ""))
                            if val > 0:
                                if self._is_points_mismatched(val):
                                    continue
                                if val >= self.expected_points:
                                    self.expected_points = val
                                return raw_num

            # Strategy 2: Check labeled elements scoped strictly to header/flyout
            labeled_selectors = [
                "#id_h [aria-label*='points' i]", "#b_header [aria-label*='points' i]",
                "#id_h [aria-label*='điểm' i]", "#b_header [aria-label*='điểm' i]",
                "#flyout [aria-label*='points' i]", "[id*='reward'] [class*='point']",
                "[data-bm] [id*='rc']"
            ]
            for selector in labeled_selectors:
                el = await self.page.query_selector(selector)
                if el:
                    aria = (await el.get_attribute("aria-label") or "") + " " + (await el.text_content() or "")
                    m = re.search(r"(\d[\d,.]*)\s*(points?|pts?|điểm)", aria, re.IGNORECASE)
                    if m:
                        val = int(m.group(1).replace(",", "").replace(".", ""))
                        if val >= 50:  # Exclude single/double digit badge counters like '14' or '22'
                            if self._is_points_mismatched(val):
                                continue
                            if val >= self.expected_points:
                                self.expected_points = val
                            return m.group(1)
        except Exception:
            pass
        return "N/A"

    async def _simulate_human_reading(self):
        """Simulate realistic human scrolling and interaction with search results."""
        try:
            # 1. Random scroll down
            scroll_dist = random.randint(350, 750)
            await self.page.evaluate(f"window.scrollBy({{top: {scroll_dist}, behavior: 'smooth'}})")
            await asyncio.sleep(random.uniform(1.2, 2.8))

            # 2. Occasional hover on a search headline
            if not self.is_mobile and random.random() < 0.6:
                links = await self.page.query_selector_all("#b_results h2 a, #b_results .b_algo h2")
                if links:
                    target_link = random.choice(links[:4])
                    if await target_link.is_visible():
                        await target_link.hover()
                        await asyncio.sleep(random.uniform(0.5, 1.2))

            # 3. Occasional scroll back up slightly
            if random.random() < 0.5:
                scroll_up = random.randint(120, 280)
                await self.page.evaluate(f"window.scrollBy({{top: -{scroll_up}, behavior: 'smooth'}})")
                await asyncio.sleep(random.uniform(0.8, 1.6))
        except Exception:
            pass

    async def run_searches(self, target_count: int):
        """Execute search loop with natural human simulation, retry logic, and cooldown warnings."""
        mode_str = "Mobile" if self.is_mobile else "Desktop"
        log_info(f"Bắt đầu chuỗi tìm kiếm {mode_str} ({target_count} lượt)...")

        # Close leftover extra tabs from Daily Set/activities to free RAM/CPU on CI runners
        try:
            for extra_page in list(self.page.context.pages):
                if extra_page != self.page and not extra_page.is_closed():
                    await extra_page.close()
        except Exception:
            pass

        # 1. Ensure user is logged in to Bing
        await self.ensure_bing_login()
        await asyncio.sleep(1.5)

        words = WordGenerator.generate_words(target_count)

        last_points = None
        stagnant_count = 0
        cooldown_warned = False

        with Progress(
            TextColumn(f"[bold blue]{mode_str} Search:"),
            BarColumn(),
            TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
            TextColumn("({task.completed}/{task.total})"),
            TimeRemainingColumn(),
            console=console
        ) as progress:
            task_id = progress.add_task("searching", total=len(words))

            for i, query in enumerate(words, start=1):
                try:
                    await self.dismiss_popups()

                    form_code = "QBRE" if i > 1 else "QBLH"
                    fallback_url = f"https://www.bing.com/search?q={urllib.parse.quote_plus(query)}&form={form_code}"
                    search_success = False

                    # Check if search input is directly interactable on current page
                    search_input = await self.page.query_selector("#sb_form_q, input[name='q'], input[type='search']")

                    if search_input and await search_input.is_visible():
                        try:
                            await search_input.click(timeout=2500)
                            await asyncio.sleep(random.uniform(0.2, 0.5))
                            await search_input.fill("", timeout=2500)
                            
                            # Type with human typing latency
                            await search_input.type(query, delay=random.randint(50, 120))
                            await asyncio.sleep(random.uniform(0.5, 1.2))

                            # Human Enter press (wait for actual navigation to search results)
                            try:
                                async with self.page.expect_navigation(wait_until="domcontentloaded", timeout=15000):
                                    await search_input.press("Enter")
                            except Exception:
                                pass
                            await asyncio.sleep(1.2)
                            
                            # Verify if the navigation actually occurred for this query
                            curr_url = urllib.parse.unquote_plus(self.page.url).lower()
                            if "search?q=" in self.page.url and any(w.lower() in curr_url for w in query.split()[:2]):
                                search_success = True
                            else:
                                search_success = False
                        except Exception as input_err:
                            log_warn(f"Không thể gõ trực tiếp vào ô tìm kiếm: {input_err}. Đang mở URL...")
                            search_success = False

                    if not search_success:
                        await self.safe_goto(fallback_url, timeout=25000, retries=2)

                    # Simulate realistic reading & scrolling
                    await self._simulate_human_reading()

                    # Points tracking & Cooldown inspection
                    points = await self.get_current_points()
                    if points != "N/A":
                        log_info(f"[{i}/{len(words)}] Tìm kiếm: '{query}' | Điểm hiện tại: [bold green]{points}[/bold green]")
                        if last_points is not None:
                            if points == last_points:
                                stagnant_count += 1
                                if stagnant_count >= 8:
                                    log_warn(f"[COOLDOWN] ⚠️ Điểm không tăng sau {stagnant_count} lượt tìm kiếm liên tiếp (đã đạt giới hạn ngày hoặc đang trong Cooldown 15 phút của Microsoft).")
                                    log_warn(f"🛑 Tự động dừng sớm chuỗi tìm kiếm {mode_str} tại lượt {i}/{len(words)} để tránh spam và bảo vệ tài khoản khỏi bị phạt.")
                                    progress.update(task_id, completed=len(words))
                                    break
                            else:
                                stagnant_count = 0
                                cooldown_warned = False
                        last_points = points
                    else:
                        log_info(f"[{i}/{len(words)}] Tìm kiếm: '{query}'")

                    # Batch cooldown (Giãn cách an toàn sau mỗi đợt)
                    if self.config.search_cooldown_batch_size > 0 and i % self.config.search_cooldown_batch_size == 0 and i < len(words):
                        cooldown = self.config.search_cooldown_wait_sec + random.uniform(2.0, 5.0)
                        log_info(f"Nghỉ giãn cách batch sau {self.config.search_cooldown_batch_size} lượt: {cooldown:.1f}s...")
                        await asyncio.sleep(cooldown)
                    else:
                        await random_delay(self.config.min_delay_sec, self.config.max_delay_sec)

                except Exception as e:
                    log_warn(f"Lỗi ở lượt tìm kiếm #{i} ('{query}'): {e}")
                    await asyncio.sleep(2.0)

                progress.update(task_id, advance=1)

        log_success(f"Hoàn thành {len(words)} lượt tìm kiếm {mode_str}!")
