# -*- coding: utf-8 -*-
"""
网页元素定位器
定义Binance Alpha交易页面的所有元素选择器
"""

class BinanceAlphaLocators:
    """
    币安Alpha交易页面元素定位器
    基于实际页面HTML结构
    """

    # ============ 买入/卖出标签切换 ============
    BUY_TAB = 'div[role="tab"].bn-tab__buySell:has-text("买入")'
    SELL_TAB = 'div[role="tab"].bn-tab__buySell:has-text("卖出")'

    # 检查是否已选中（active状态）
    BUY_TAB_ACTIVE = 'div[role="tab"].bn-tab__buySell.active:has-text("买入")'
    SELL_TAB_ACTIVE = 'div[role="tab"].bn-tab__buySell.active:has-text("卖出")'

    # ============ 价格和数量输入 ============
    PRICE_INPUT = 'input#limitPrice'  # 价格输入框（ID定位，最稳定）
    QUANTITY_INPUT = 'input#limitAmount'  # 数量输入框（ID定位）

    # ============ 反向订单 ============
    REVERSE_ORDER_CHECKBOX = 'div[role="checkbox"]'  # 反向订单复选框
    REVERSE_ORDER_CHECKBOX_CHECKED = 'div[role="checkbox"].checked'  # 已勾选状态
    REVERSE_SELL_PRICE_INPUT = 'input#limitTotal'  # 反向订单卖出价格输入框

    # ============ 买入/卖出按钮 ============
    BUY_BUTTON = 'button.bn-button__buy'  # 买入按钮
    SELL_BUTTON = 'button.bn-button__sell'  # 卖出按钮

    # ============ 确认对话框 ============
    DIALOG = 'div[role="dialog"]'  # 确认对话框
    DIALOG_CONFIRM_BUTTON = 'div[role="dialog"] button.bn-button__primary'  # 对话框中的确认按钮
    DIALOG_CLOSE_BUTTON = 'div[role="dialog"] svg.cursor-pointer'  # 对话框关闭按钮

    # ============ 订单管理 ============
    CANCEL_ALL_ORDERS = 'th .text-TextLink.cursor-pointer:has-text("全部取消")'  # 全部取消按钮
    CANCEL_SINGLE_ORDER = 'td svg.cursor-pointer'  # 单个订单的取消图标（在表格行中）

    # ============ 顶部搜索 ============
    TOP_SEARCH_ICON = 'svg.search-icon'  # 顶部搜索图标

    # ============ 余额显示 ============
    USDT_BALANCE = 'div:has-text("USDT")'  # USDT余额区域

    @staticmethod
    def get_token_page_url(chain: str, contract_address: str) -> str:
        """
        生成代币交易页面URL

        Args:
            chain: 链名称，如 'bsc', 'eth', 'base'
            contract_address: 代币合约地址

        Returns:
            完整的页面URL
        """
        return f"https://www.binance.com/zh-CN/alpha/{chain}/{contract_address}"

    @staticmethod
    def wait_for_page_load() -> str:
        """返回等待页面加载完成的选择器"""
        return BinanceAlphaLocators.BUY_TAB

    @staticmethod
    def get_buy_button_text(token_symbol: str) -> str:
        """获取买入按钮的文本"""
        return f"买入 {token_symbol}"

    @staticmethod
    def get_sell_button_text(token_symbol: str) -> str:
        """获取卖出按钮的文本"""
        return f"卖出 {token_symbol}"
