# -*- coding: utf-8 -*-
"""
浏览器持久化管理器
管理每个用户的持久化浏览器实例
"""
import asyncio
import logging
from typing import Dict, Optional
from playwright.async_api import async_playwright, BrowserContext, Playwright

logger = logging.getLogger(__name__)


class BrowserManager:
    """
    浏览器持久化管理器
    - 为每个用户维护独立的浏览器实例
    - 支持有头/无头模式切换
    - 保持浏览器会话活跃
    """

    def __init__(self):
        self.browsers: Dict[str, BrowserContext] = {}  # {username: BrowserContext}
        self.playwright: Optional[Playwright] = None
        self.keep_alive_tasks: Dict[str, asyncio.Task] = {}  # {username: Task}

    async def initialize(self):
        """初始化Playwright"""
        if not self.playwright:
            self.playwright = await async_playwright().start()
            logger.info("Playwright初始化完成")

    async def start_browser(
        self,
        username: str,
        headless: bool = False,
        trading_url: Optional[str] = None
    ) -> BrowserContext:
        """
        启动持久化浏览器

        Args:
            username: 用户名
            headless: 是否无头模式
            trading_url: 交易页面URL（可选）

        Returns:
            浏览器上下文对象
        """
        try:
            await self.initialize()

            # 使用用户专属的数据目录（保存登录状态）
            user_data_dir = f"/root/.browser_data/{username}"

            logger.info(f"正在为用户 {username} 启动{'无头' if headless else '有头'}浏览器...")

            # 启动持久化浏览器
            context = await self.playwright.chromium.launch_persistent_context(
                user_data_dir=user_data_dir,
                headless=headless,
                args=[
                    '--disable-blink-features=AutomationControlled',  # 禁用自动化检测
                    '--no-sandbox',
                    '--disable-dev-shm-usage',
                    '--disable-web-security',  # 禁用同源策略
                ],
                viewport={'width': 1920, 'height': 1080},
                locale='zh-CN',
                timezone_id='Asia/Shanghai',
                user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36'
            )

            self.browsers[username] = context

            # 如果指定了交易URL，打开页面
            if trading_url:
                page = await context.new_page()
                await page.goto(trading_url, wait_until='networkidle')
                logger.info(f"已导航到交易页面: {trading_url}")

            # 启动保活任务
            self.keep_alive_tasks[username] = asyncio.create_task(
                self._keep_alive_loop(username)
            )

            logger.info(f"用户 {username} 的浏览器已启动")
            return context

        except Exception as e:
            logger.error(f"启动浏览器失败: {e}")
            raise

    async def get_browser(self, username: str) -> Optional[BrowserContext]:
        """
        获取用户的浏览器实例

        Args:
            username: 用户名

        Returns:
            浏览器上下文，如果未启动则返回None
        """
        return self.browsers.get(username)

    async def stop_browser(self, username: str):
        """
        停止用户的浏览器

        Args:
            username: 用户名
        """
        try:
            # 取消保活任务
            if username in self.keep_alive_tasks:
                self.keep_alive_tasks[username].cancel()
                del self.keep_alive_tasks[username]

            # 关闭浏览器
            if username in self.browsers:
                await self.browsers[username].close()
                del self.browsers[username]
                logger.info(f"用户 {username} 的浏览器已停止")

        except Exception as e:
            logger.error(f"停止浏览器失败: {e}")

    async def is_browser_running(self, username: str) -> bool:
        """
        检查浏览器是否运行中

        Args:
            username: 用户名

        Returns:
            是否运行中
        """
        if username not in self.browsers:
            return False

        try:
            # 检查浏览器是否仍然有效
            context = self.browsers[username]
            pages = context.pages
            return len(pages) >= 0  # 有效的上下文对象
        except Exception:
            return False

    async def _keep_alive_loop(self, username: str):
        """
        保活循环 - 定期执行轻量级操作防止会话过期

        Args:
            username: 用户名
        """
        try:
            while True:
                await asyncio.sleep(60)  # 每分钟执行一次

                if username not in self.browsers:
                    break

                context = self.browsers[username]
                pages = context.pages

                if pages:
                    # 执行轻量级操作（获取标题）
                    try:
                        await pages[0].evaluate("document.title")
                        logger.debug(f"用户 {username} 的浏览器保活成功")
                    except Exception as e:
                        logger.warning(f"用户 {username} 的浏览器保活失败: {e}")

        except asyncio.CancelledError:
            logger.info(f"用户 {username} 的保活任务已取消")
        except Exception as e:
            logger.error(f"保活循环异常: {e}")

    async def restart_browser(self, username: str, headless: bool = False, trading_url: Optional[str] = None):
        """
        重启用户的浏览器

        Args:
            username: 用户名
            headless: 是否无头模式
            trading_url: 交易页面URL
        """
        logger.info(f"正在重启用户 {username} 的浏览器...")
        await self.stop_browser(username)
        await asyncio.sleep(2)  # 等待2秒
        await self.start_browser(username, headless, trading_url)

    async def switch_headless_mode(self, username: str, headless: bool):
        """
        切换有头/无头模式（需要重启浏览器）

        Args:
            username: 用户名
            headless: 是否无头模式
        """
        # 获取当前页面URL
        trading_url = None
        if username in self.browsers:
            context = self.browsers[username]
            pages = context.pages
            if pages:
                trading_url = pages[0].url

        # 重启浏览器
        await self.restart_browser(username, headless, trading_url)

    async def cleanup(self):
        """清理所有资源"""
        try:
            # 停止所有浏览器
            usernames = list(self.browsers.keys())
            for username in usernames:
                await self.stop_browser(username)

            # 停止Playwright
            if self.playwright:
                await self.playwright.stop()
                self.playwright = None
                logger.info("Playwright已停止")

        except Exception as e:
            logger.error(f"清理资源失败: {e}")

    def get_all_running_browsers(self) -> list:
        """获取所有运行中的浏览器用户名"""
        return list(self.browsers.keys())

    async def get_browser_info(self, username: str) -> dict:
        """
        获取浏览器详细信息

        Args:
            username: 用户名

        Returns:
            浏览器信息字典
        """
        if username not in self.browsers:
            return {'status': 'not_running'}

        try:
            context = self.browsers[username]
            pages = context.pages

            return {
                'status': 'running',
                'pages_count': len(pages),
                'current_url': pages[0].url if pages else None,
                'has_keep_alive': username in self.keep_alive_tasks
            }
        except Exception as e:
            return {
                'status': 'error',
                'error': str(e)
            }
