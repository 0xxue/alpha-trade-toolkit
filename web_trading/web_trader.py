# -*- coding: utf-8 -*-
"""
Web交易核心类
通过Playwright操作网页元素进行交易
"""
import os
import asyncio
import logging
import pyotp
from typing import Optional, Dict
from playwright.async_api import Page, BrowserContext

from .browser_manager import BrowserManager
from .element_locators import BinanceAlphaLocators

logger = logging.getLogger(__name__)


class WebTrader:
    """
    基于网页元素的交易执行器
    """

    def __init__(self, username: str, browser_manager: BrowserManager):
        self.username = username
        self.browser_manager = browser_manager
        self.page: Optional[Page] = None
        self.locators = BinanceAlphaLocators()

    async def initialize(self, chain: str = None, contract_address: str = None):
        """
        初始化交易页面

        Args:
            chain: 链名称（如 'bsc'）
            contract_address: 合约地址
        """
        try:
            context = await self.browser_manager.get_browser(self.username)
            if not context:
                raise ValueError(f"用户 {self.username} 的浏览器未启动")

            # 获取已有页面或创建新页面
            pages = context.pages
            if pages:
                self.page = pages[0]
            else:
                self.page = await context.new_page()

            # 如果提供了代币信息，导航到交易页面
            if chain and contract_address:
                trading_url = self.locators.get_token_page_url(chain, contract_address)
                await self.page.goto(trading_url, wait_until='networkidle')
                logger.info(f"已导航到代币交易页面: {trading_url}")

            # 等待页面加载完成
            await self.page.wait_for_selector(self.locators.wait_for_page_load(), timeout=10000)

        except Exception as e:
            logger.error(f"初始化交易页面失败: {e}")
            raise

    async def navigate_to_token(self, chain: str, contract_address: str):
        """
        导航到指定代币的交易页面

        Args:
            chain: 链名称（如 'bsc', 'eth', 'base'）
            contract_address: 合约地址
        """
        try:
            trading_url = self.locators.get_token_page_url(chain, contract_address)
            await self.page.goto(trading_url, wait_until='networkidle')
            logger.info(f"已导航到代币 {chain}/{contract_address}")

            # 等待页面加载
            await self.page.wait_for_selector(self.locators.wait_for_page_load(), timeout=10000)

        except Exception as e:
            logger.error(f"导航到代币页面失败: {e}")
            raise

    async def place_order_via_ui(
        self,
        side: str,
        price: float,
        quantity: float,
        reverse_order: bool = False,
        reverse_price: Optional[float] = None
    ) -> dict:
        """
        通过UI下单

        Args:
            side: 'BUY' 或 'SELL'
            price: 价格
            quantity: 数量
            reverse_order: 是否启用反向订单
            reverse_price: 反向订单价格（仅在reverse_order=True时有效）

        Returns:
            {
                'success': True/False,
                'order_id': '订单ID' (如果成功),
                'error': '错误信息' (如果失败),
                'totp_used': 是否使用了2FA
            }
        """
        try:
            logger.info(f"开始UI下单: {side} @ {price} x {quantity}")

            # 步骤1: 点击买入/卖出标签
            await self._switch_to_side(side)

            # 步骤2: 填入价格
            await self.page.fill(self.locators.PRICE_INPUT, str(price))
            logger.info(f"已填入价格: {price}")

            # 步骤3: 填入数量
            await self.page.fill(self.locators.QUANTITY_INPUT, str(quantity))
            logger.info(f"已填入数量: {quantity}")

            # 步骤4: 处理反向订单
            if reverse_order and reverse_price:
                await self._handle_reverse_order(reverse_price)

            # 等待一下，确保输入生效
            await asyncio.sleep(0.5)

            # 步骤5: 点击买入/卖出按钮
            if side == 'BUY':
                await self.page.click(self.locators.BUY_BUTTON)
            else:
                await self.page.click(self.locators.SELL_BUTTON)

            logger.info(f"已点击{side}按钮")

            # 步骤6: 等待确认对话框
            await self.page.wait_for_selector(self.locators.DIALOG, timeout=5000)
            logger.info("确认对话框已出现")

            # 步骤7: 点击确认按钮
            await self.page.click(self.locators.DIALOG_CONFIRM_BUTTON)
            logger.info("已点击确认按钮")

            # 步骤8: 处理2FA（如果需要）
            totp_handled = await self._handle_2fa_if_needed()

            # 步骤9: 等待对话框关闭（说明下单成功）
            await self.page.wait_for_selector(self.locators.DIALOG, state='hidden', timeout=10000)
            logger.info("确认对话框已关闭，下单成功")

            return {
                'success': True,
                'order_id': 'web_order_success',  # 网页下单不返回订单ID，需通过API查询
                'totp_used': totp_handled
            }

        except Exception as e:
            logger.error(f"UI下单失败: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    async def _switch_to_side(self, side: str):
        """
        切换到买入或卖出标签

        Args:
            side: 'BUY' 或 'SELL'
        """
        try:
            if side == 'BUY':
                # 检查是否已经在买入标签
                is_active = await self.page.query_selector(self.locators.BUY_TAB_ACTIVE)
                if not is_active:
                    await self.page.click(self.locators.BUY_TAB)
                    await asyncio.sleep(0.3)
                logger.info("已切换到买入标签")
            else:
                # 检查是否已经在卖出标签
                is_active = await self.page.query_selector(self.locators.SELL_TAB_ACTIVE)
                if not is_active:
                    await self.page.click(self.locators.SELL_TAB)
                    await asyncio.sleep(0.3)
                logger.info("已切换到卖出标签")

        except Exception as e:
            logger.error(f"切换标签失败: {e}")
            raise

    async def _handle_reverse_order(self, reverse_price: float):
        """
        处理反向订单

        Args:
            reverse_price: 反向订单价格
        """
        try:
            # 检查反向订单是否已勾选
            is_checked = await self.page.query_selector(self.locators.REVERSE_ORDER_CHECKBOX_CHECKED)

            if not is_checked:
                # 点击勾选反向订单
                await self.page.click(self.locators.REVERSE_ORDER_CHECKBOX)
                await asyncio.sleep(0.5)
                logger.info("已勾选反向订单")

            # 填入反向订单价格
            await self.page.fill(self.locators.REVERSE_SELL_PRICE_INPUT, str(reverse_price))
            logger.info(f"已填入反向订单价格: {reverse_price}")

        except Exception as e:
            logger.error(f"处理反向订单失败: {e}")
            raise

    async def _handle_2fa_if_needed(self) -> bool:
        """
        处理2FA弹窗（如果出现）

        Returns:
            是否处理了2FA
        """
        try:
            # 这里需要根据实际页面的2FA元素进行调整
            # 目前网页交易可能不需要2FA，或者2FA以不同形式出现
            # 暂时返回False
            logger.debug("检查2FA弹窗...")
            return False

        except Exception as e:
            logger.debug(f"未检测到2FA弹窗: {e}")
            return False

    def generate_totp(self) -> str:
        """
        生成TOTP验证码
        读取本地2FA密钥文件

        Returns:
            6位验证码
        """
        secret_file = f"/root/2fa_secret_{self.username}.txt"

        if not os.path.exists(secret_file):
            raise FileNotFoundError(f"2FA密钥文件不存在: {secret_file}")

        with open(secret_file, 'r') as f:
            secret = f.read().strip()

        totp = pyotp.TOTP(secret)
        return totp.now()

    async def cancel_all_orders(self) -> dict:
        """
        取消所有挂单

        Returns:
            操作结果
        """
        try:
            await self.page.click(self.locators.CANCEL_ALL_ORDERS)
            logger.info("已点击全部取消按钮")

            # 可能会有确认对话框，等待并确认
            await asyncio.sleep(1)

            return {'success': True, 'message': '已取消所有订单'}

        except Exception as e:
            logger.error(f"取消所有订单失败: {e}")
            return {'success': False, 'error': str(e)}

    async def get_current_page_url(self) -> str:
        """获取当前页面URL"""
        if self.page:
            return self.page.url
        return ""

    async def take_screenshot(self, path: str):
        """
        截图

        Args:
            path: 保存路径
        """
        if self.page:
            await self.page.screenshot(path=path)
            logger.info(f"截图已保存到: {path}")

    async def refresh_page(self):
        """刷新页面"""
        if self.page:
            await self.page.reload(wait_until='networkidle')
            logger.info("页面已刷新")

    async def close_page(self):
        """关闭页面"""
        if self.page:
            await self.page.close()
            self.page = None
            logger.info("页面已关闭")
