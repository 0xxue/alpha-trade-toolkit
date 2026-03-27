# Web交易系统架构设计文档

> **版本**: v1.0
> **日期**: 2025-10-20
> **目标**: 在保留原有API交易系统的基础上，新增基于网页元素交互的Web交易系统

---

## 📋 目录

1. [系统概述](#系统概述)
2. [核心设计原则](#核心设计原则)
3. [系统架构](#系统架构)
4. [目录结构](#目录结构)
5. [核心模块设计](#核心模块设计)
6. [部署流程对比](#部署流程对比)
7. [交易流程对比](#交易流程对比)
8. [用户模式管理](#用户模式管理)
9. [GUI面板设计](#gui面板设计)
10. [服务端脚本设计](#服务端脚本设计)
11. [数据存储结构](#数据存储结构)
12. [关键技术实现](#关键技术实现)
13. [开发计划](#开发计划)

---

## 系统概述

### 现状
当前系统使用 **Binance API** 进行交易下单：
- 通过 `/bapi/asset/v1/private/alpha-trade/order/place` API下单
- 扫码获取headers后关闭浏览器
- 完全依赖API接口进行交易操作

### 新需求
新增一套 **基于网页元素交互** 的交易系统：
- 通过 **Playwright** 操作浏览器DOM元素（点击按钮、填入价格等）
- 扫码登录后 **浏览器保持运行**（不关闭）
- **保留公共API**（余额查询、订单查询、代币信息查询、用户信息查询）
- 与原API交易系统 **完全隔离**，作为独立模块并存

### 设计目标
✅ **完全隔离** - 新旧系统互不影响
✅ **共享基础设施** - 配置管理、用户管理、服务器管理共用
✅ **独立部署** - 两套独立的部署面板
✅ **独立交易** - 两套独立的交易面板
✅ **模式标记** - 清晰标记用户使用哪种模式

---

## 核心设计原则

### 1. 模块隔离原则
```
原API交易系统 ━━━━━━━━━━━━━━ 完全独立
                              ┃
                         共享基础设施
                              ┃
新Web交易系统 ━━━━━━━━━━━━━━ 完全独立
```

### 2. 用户模式标记原则
每个用户只能处于一种模式：
- **API模式**: 使用API交易，浏览器已关闭
- **Web模式**: 使用网页交易，浏览器保持运行

模式标记存储在 `config/deployment_mode.json`

### 3. 批量部署隔离原则
- **API批量部署** - 部署 `trading_agent.py`，关闭浏览器
- **Web批量部署** - 部署 `web_trading_server.py`，保持浏览器

### 4. 交易面板隔离原则
- **API交易面板** - 只能操作API模式用户
- **Web交易面板** - 只能操作Web模式用户

---

## 系统架构

### 总体架构图

```
┌─────────────────────────────────────────────────────────────┐
│                      GUI主窗口 (main_window.py)              │
├─────────────────────────────────────────────────────────────┤
│                                                               │
│  ┌────────────────────┐       ┌────────────────────┐        │
│  │  原API交易系统     │       │  新Web交易系统     │        │
│  ├────────────────────┤       ├────────────────────┤        │
│  │ • 批量部署(API)    │       │ • 批量部署(Web)    │        │
│  │ • 交易功能(API)    │       │ • 交易功能(Web)    │        │
│  │ • Alpha交易(API)   │       │                    │        │
│  │ • 账户交易(API)    │       │                    │        │
│  └────────────────────┘       └────────────────────┘        │
│                                                               │
│  ┌───────────────────────────────────────────────┐          │
│  │            共享基础设施                         │          │
│  ├───────────────────────────────────────────────┤          │
│  │ • 用户管理         • 绑定关系                  │          │
│  │ • 服务器管理       • 团队管理                  │          │
│  │ • 订单监控(API查询) • 交易量统计               │          │
│  │ • 磨损统计         • 日志查看                  │          │
│  └───────────────────────────────────────────────┘          │
└─────────────────────────────────────────────────────────────┘
                              │
                              │ SSH管理
                              ▼
┌─────────────────────────────────────────────────────────────┐
│                         远程服务器                            │
├─────────────────────────────────────────────────────────────┤
│                                                               │
│  ┌────────────────────┐       ┌────────────────────┐        │
│  │  API交易服务       │       │  Web交易服务        │        │
│  ├────────────────────┤       ├────────────────────┤        │
│  │ trading_agent.py   │       │web_trading_server.py│       │
│  │                    │       │                     │       │
│  │ • API下单          │       │ • 浏览器持久化      │       │
│  │ • 浏览器已关闭     │       │ • 网页元素点击      │       │
│  │ • headers文件认证  │       │ • 会话保持运行      │       │
│  └────────────────────┘       └────────────────────┘        │
│                                                               │
│  ┌───────────────────────────────────────────────┐          │
│  │            共享数据文件                         │          │
│  ├───────────────────────────────────────────────┤          │
│  │ • /root/new_account_headers_{username}.txt    │          │
│  │ • /root/2fa_secret_{username}.txt             │          │
│  │ • /root/qr_token_status.json                  │          │
│  │ • /root/.browser_data/{username}/ (Web模式)   │          │
│  └───────────────────────────────────────────────┘          │
└─────────────────────────────────────────────────────────────┘
```

---

## 目录结构

```
D:\code-program\oneserver-binance\
│
├── 📁 【原有API交易系统 - 保持不变】
│   ├── trading_agent.py                    # 原API交易核心 (282KB)
│   ├── alpha_order_monitor.py              # 订单监控
│   ├── wear_manager.py                     # 磨损管理
│   │
│   ├── gui/panels/
│   │   ├── deploy_panel.py                 # API批量部署面板 (151KB)
│   │   ├── trading_panel.py                # API交易面板 (78KB)
│   │   ├── advanced_trading_panel.py       # Alpha交易面板 (171KB)
│   │   └── account_trading_panel.py        # 账户交易面板 (134KB)
│   │
│   └── qr_service/
│       ├── qr_server.py                    # 原QR服务 (扫码后关闭浏览器)
│       ├── qr_server_api.py                # API方式QR登录
│       └── qr_server_v2.py                 # QR服务V2
│
├── 📁 【新Web交易系统 - 完全独立】
│   ├── web_trading/                        # 🆕 新模块根目录
│   │   ├── __init__.py                     # 模块初始化
│   │   ├── browser_manager.py              # 🆕 浏览器持久化管理器
│   │   ├── element_locators.py             # 🆕 网页元素定位器
│   │   ├── web_trader.py                   # 🆕 Web交易核心类
│   │   └── web_trading_server.py           # 🆕 服务端脚本 (部署到服务器)
│   │
│   ├── gui/panels/
│   │   ├── web_deploy_panel.py             # 🆕 Web批量部署面板
│   │   └── web_trading_panel.py            # 🆕 Web交易面板
│   │
│   └── qr_service/
│       └── qr_server_web.py                # 🆕 Web版QR服务 (浏览器不关闭)
│
├── 📁 【共享基础设施 - 两套系统共用】
│   ├── core/
│   │   ├── config_manager.py               # 配置管理 (13.9KB)
│   │   ├── user_manager.py                 # 用户管理 (27.7KB)
│   │   ├── server_manager.py               # 服务器管理 (18.6KB)
│   │   ├── team_manager.py                 # 团队管理 (15.5KB)
│   │   ├── binance_api_client.py           # API客户端 (仅查询用)
│   │   └── deployment_mode_manager.py      # 🆕 部署模式管理器
│   │
│   ├── gui/panels/ (共享面板)
│   │   ├── user_panel.py                   # 用户管理面板 (89KB)
│   │   ├── server_panel.py                 # 服务器管理面板 (14KB)
│   │   ├── binding_panel.py                # 绑定关系面板 (17KB)
│   │   ├── team_password_panel.py          # 团队密码面板 (60KB)
│   │   ├── order_monitor_panel.py          # 订单监控面板 (30KB)
│   │   ├── volume_panel.py                 # 交易量面板 (56KB)
│   │   ├── wear_panel.py                   # 磨损统计面板 (42KB)
│   │   └── log_panel.py                    # 日志查看面板 (9KB)
│   │
│   ├── gui/
│   │   └── main_window.py                  # 主窗口 (需修改 - 集成Web面板)
│   │
│   ├── config/
│   │   ├── servers.txt                     # 服务器列表
│   │   ├── server_bindings.json            # 用户-服务器绑定
│   │   ├── deployment_mode.json            # 🆕 用户部署模式标记
│   │   ├── team_passwords.json             # 团队密码
│   │   └── team_notes.json                 # 团队备注
│   │
│   ├── account/
│   │   └── new_account_headers_{username}.txt  # 用户headers
│   │
│   ├── 2fa验证秘钥/
│   │   └── {username}_2fa_secret.txt       # 2FA密钥
│   │
│   ├── logs/
│   │   └── app.log                         # 应用日志
│   │
│   ├── 交易量记录/
│   │   └── {date}/                         # 日期目录
│   │       └── 批次交易记录_*.json
│   │
│   ├── 删除记录/                            # 删除日志
│   │   └── 删除非活跃服务器_*.json
│   │
│   └── docs/                                # 🆕 文档目录
│       └── Web交易系统架构设计.md           # 本文档
│
└── main.py                                  # 主入口
```

---

## 核心模块设计

### 1. 浏览器持久化管理器 (`web_trading/browser_manager.py`)

#### 职责
- 管理每个用户的持久化浏览器实例
- 支持有头/无头模式切换
- 保持浏览器会话活跃（防止超时）
- 管理浏览器生命周期

#### 核心类

```python
class BrowserManager:
    """
    浏览器持久化管理器
    """

    def __init__(self):
        self.browsers = {}  # {username: BrowserContext}
        self.playwright = None

    async def start_browser(self, username: str, headless: bool = False,
                           trading_url: str = None) -> BrowserContext:
        """
        启动持久化浏览器

        Args:
            username: 用户名
            headless: 是否无头模式
            trading_url: 交易页面URL（待用户提供）

        Returns:
            浏览器上下文对象
        """
        # 使用用户专属的数据目录（保存登录状态）
        user_data_dir = f"/root/.browser_data/{username}"

        context = await self.playwright.chromium.launch_persistent_context(
            user_data_dir=user_data_dir,
            headless=headless,
            args=[
                '--disable-blink-features=AutomationControlled',
                '--no-sandbox',
                '--disable-dev-shm-usage'
            ],
            viewport={'width': 1920, 'height': 1080}
        )

        self.browsers[username] = context

        # 如果指定了交易URL，打开页面
        if trading_url:
            page = await context.new_page()
            await page.goto(trading_url)

        return context

    async def get_browser(self, username: str) -> Optional[BrowserContext]:
        """获取用户的浏览器实例"""
        if username not in self.browsers:
            raise ValueError(f"用户{username}的浏览器未启动")
        return self.browsers[username]

    async def stop_browser(self, username: str):
        """停止浏览器（清理资源）"""
        if username in self.browsers:
            await self.browsers[username].close()
            del self.browsers[username]

    async def is_browser_running(self, username: str) -> bool:
        """检查浏览器是否运行中"""
        return username in self.browsers

    async def keep_alive(self, username: str):
        """
        保持浏览器活跃
        定期执行简单操作，防止会话过期
        """
        context = await self.get_browser(username)
        pages = context.pages
        if pages:
            # 定期刷新页面标题（轻量级操作）
            await pages[0].evaluate("document.title")
```

#### 关键特性
✅ **持久化上下文** - 使用 `launch_persistent_context` 保存cookies和登录状态
✅ **独立数据目录** - 每个用户独立的 `/root/.browser_data/{username}/`
✅ **反检测** - 禁用自动化控制特征
✅ **会话保持** - 定期ping防止超时

---

### 2. 网页元素定位器 (`web_trading/element_locators.py`)

#### 职责
- 定义目标交易页面的所有元素选择器
- 支持灵活的元素定位方式（CSS、XPath、文本）
- 提供元素等待和验证方法

#### 核心类

```python
class ElementLocators:
    """
    网页元素定位器基类

    注意：具体的选择器需要根据实际交易页面填写
    """

    def __init__(self):
        pass

    # ============ 代币选择相关 ============
    TOKEN_SEARCH_INPUT = "input[placeholder*='搜索']"  # 代币搜索框
    TOKEN_ITEM_TEMPLATE = "div[data-symbol='{symbol}']"  # 代币列表项（动态）

    # ============ 交易操作相关 ============
    BUY_BUTTON = "button:has-text('买入')"  # 买入按钮
    SELL_BUTTON = "button:has-text('卖出')"  # 卖出按钮

    PRICE_INPUT = "input[name='price']"  # 价格输入框
    QUANTITY_INPUT = "input[name='quantity']"  # 数量输入框

    CONFIRM_ORDER_BUTTON = "button:has-text('确认')"  # 确认下单按钮
    CANCEL_ORDER_BUTTON = "button:has-text('取消')"  # 取消按钮

    # ============ 2FA验证相关 ============
    TOTP_INPUT = "input[placeholder*='验证码']"  # 2FA输入框
    SUBMIT_2FA_BUTTON = "button:has-text('提交')"  # 2FA提交按钮

    # ============ 余额显示相关 ============
    USDT_BALANCE = "div.balance-usdt"  # USDT余额显示

    # ============ 订单状态相关 ============
    ORDER_SUCCESS_MESSAGE = "div:has-text('下单成功')"  # 成功提示
    ORDER_ERROR_MESSAGE = "div.error-message"  # 错误提示

    @staticmethod
    def get_token_item_selector(symbol: str) -> str:
        """获取特定代币的选择器"""
        return ElementLocators.TOKEN_ITEM_TEMPLATE.format(symbol=symbol)
```

#### 使用说明
⚠️ **重要**: 此类的选择器需要根据实际交易页面调整！
等待用户提供具体的交易页面URL后，需要：
1. 访问目标页面
2. 使用浏览器开发者工具检查元素
3. 填写正确的CSS选择器或XPath

---

### 3. Web交易核心类 (`web_trading/web_trader.py`)

#### 职责
- 执行基于网页元素的交易操作
- 处理2FA验证弹窗
- 等待订单确认
- 错误处理和重试逻辑

#### 核心类

```python
class WebTrader:
    """
    基于网页元素的交易执行器
    """

    def __init__(self, username: str, browser_manager: BrowserManager):
        self.username = username
        self.browser_manager = browser_manager
        self.page = None
        self.locators = ElementLocators()

    async def initialize(self, trading_url: str = None):
        """
        初始化交易页面

        Args:
            trading_url: 交易页面URL（用户需提供）
        """
        context = await self.browser_manager.get_browser(self.username)

        # 获取已有页面或创建新页面
        pages = context.pages
        if pages:
            self.page = pages[0]
            if trading_url:
                await self.page.goto(trading_url)
        else:
            self.page = await context.new_page()
            if trading_url:
                await self.page.goto(trading_url)

    async def place_order_via_ui(self, symbol: str, side: str,
                                  price: float, quantity: float) -> dict:
        """
        通过UI下单

        Args:
            symbol: 代币符号，如 'ZENT'
            side: 'BUY' 或 'SELL'
            price: 价格
            quantity: 数量

        Returns:
            {
                'success': True/False,
                'order_id': '订单ID' (如果成功),
                'error': '错误信息' (如果失败)
            }
        """
        try:
            logger.info(f"开始UI下单: {side} {symbol} @ {price} x {quantity}")

            # 步骤1: 搜索代币
            await self.search_token(symbol)

            # 步骤2: 点击买入/卖出按钮
            if side == 'BUY':
                await self.page.click(self.locators.BUY_BUTTON)
            else:
                await self.page.click(self.locators.SELL_BUTTON)

            # 步骤3: 填入价格和数量
            await self.page.fill(self.locators.PRICE_INPUT, str(price))
            await self.page.fill(self.locators.QUANTITY_INPUT, str(quantity))

            # 步骤4: 确认下单
            await self.page.click(self.locators.CONFIRM_ORDER_BUTTON)

            # 步骤5: 处理2FA（如果弹出）
            totp_handled = await self.handle_2fa_if_needed()

            # 步骤6: 等待订单确认
            order_id = await self.wait_for_order_confirmation()

            logger.info(f"UI下单成功: {order_id}")
            return {
                'success': True,
                'order_id': order_id,
                'totp_used': totp_handled
            }

        except Exception as e:
            logger.error(f"UI下单失败: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    async def search_token(self, symbol: str):
        """搜索代币"""
        # 填入搜索框
        await self.page.fill(self.locators.TOKEN_SEARCH_INPUT, symbol)
        await self.page.wait_for_timeout(500)  # 等待搜索结果

        # 点击代币项
        token_selector = self.locators.get_token_item_selector(symbol)
        await self.page.click(token_selector)

    async def handle_2fa_if_needed(self) -> bool:
        """
        处理2FA弹窗（如果出现）

        Returns:
            是否处理了2FA
        """
        try:
            # 等待2FA输入框出现（最多3秒）
            totp_input = await self.page.wait_for_selector(
                self.locators.TOTP_INPUT,
                timeout=3000
            )

            if totp_input:
                logger.info("检测到2FA弹窗，开始自动填入")

                # 生成TOTP验证码
                totp_code = self.generate_totp()
                logger.info(f"生成的TOTP验证码: {totp_code}")

                # 填入验证码
                await self.page.fill(self.locators.TOTP_INPUT, totp_code)

                # 提交
                await self.page.click(self.locators.SUBMIT_2FA_BUTTON)

                # 等待2FA验证完成
                await self.page.wait_for_timeout(2000)

                logger.info("2FA验证完成")
                return True

        except Exception as e:
            # 没有2FA弹窗或超时，说明不需要2FA
            logger.debug(f"未检测到2FA弹窗: {e}")
            return False

    def generate_totp(self) -> str:
        """
        生成TOTP验证码
        读取本地2FA密钥文件
        """
        secret_file = f"/root/2fa_secret_{self.username}.txt"

        if not os.path.exists(secret_file):
            raise FileNotFoundError(f"2FA密钥文件不存在: {secret_file}")

        with open(secret_file, 'r') as f:
            secret = f.read().strip()

        totp = pyotp.TOTP(secret)
        return totp.now()

    async def wait_for_order_confirmation(self, timeout: int = 10000) -> str:
        """
        等待订单确认

        Args:
            timeout: 超时时间（毫秒）

        Returns:
            订单ID（从页面提取）
        """
        try:
            # 等待成功提示消息
            await self.page.wait_for_selector(
                self.locators.ORDER_SUCCESS_MESSAGE,
                timeout=timeout
            )

            # 提取订单ID（这里需要根据实际页面调整）
            # 示例：假设订单ID显示在某个元素中
            order_id_element = await self.page.query_selector("span.order-id")
            if order_id_element:
                order_id = await order_id_element.inner_text()
                return order_id
            else:
                return "web_order_success_no_id"

        except Exception as e:
            logger.error(f"等待订单确认超时: {e}")
            raise

    async def get_balance_via_api(self) -> dict:
        """
        通过API查询余额（保留公共API）

        注意：这里调用原有的 BinanceAPIClient
        """
        # 导入原有的API客户端
        from core.binance_api_client import BinanceAPIClient

        api_client = BinanceAPIClient(self.username)
        balance = await api_client.get_balance()

        return balance
```

#### 关键特性
✅ **UI操作** - 完全通过DOM元素交互
✅ **自动2FA** - 检测弹窗并自动填入TOTP
✅ **API查询** - 余额等信息仍使用API
✅ **错误处理** - 完善的异常捕获

---

### 4. 服务端脚本 (`web_trading/web_trading_server.py`)

#### 职责
- 部署到远程服务器运行
- 接收命令行参数执行交易操作
- 管理浏览器生命周期
- 提供命令行接口供SSH调用

#### 核心结构

```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Web交易服务端脚本
部署到远程服务器，通过SSH命令调用
"""

import asyncio
import argparse
import json
import sys
import logging

from browser_manager import BrowserManager
from web_trader import WebTrader

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('/root/web_trading_server.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# 全局浏览器管理器
browser_manager = None

async def start_browser_action(args):
    """启动持久化浏览器"""
    global browser_manager

    browser_manager = BrowserManager()

    context = await browser_manager.start_browser(
        username=args.username,
        headless=args.headless,
        trading_url=args.trading_url
    )

    logger.info(f"用户{args.username}的浏览器已启动")

    # 保持运行
    while True:
        await asyncio.sleep(60)  # 每分钟检查一次
        await browser_manager.keep_alive(args.username)

async def place_order_action(args):
    """执行下单操作"""
    global browser_manager

    if not browser_manager:
        browser_manager = BrowserManager()

    trader = WebTrader(args.username, browser_manager)
    await trader.initialize(args.trading_url)

    result = await trader.place_order_via_ui(
        symbol=args.symbol,
        side=args.side,
        price=float(args.price),
        quantity=float(args.quantity)
    )

    # 输出JSON结果（供SSH解析）
    print(json.dumps(result, ensure_ascii=False))

    return result

async def stop_browser_action(args):
    """停止浏览器"""
    global browser_manager

    if browser_manager:
        await browser_manager.stop_browser(args.username)
        logger.info(f"用户{args.username}的浏览器已停止")

    return {'success': True, 'message': '浏览器已停止'}

def main():
    parser = argparse.ArgumentParser(description='Web Trading Server')

    # 通用参数
    parser.add_argument('--username', required=True, help='用户名')
    parser.add_argument('--action', required=True,
                       choices=['start_browser', 'place_order', 'stop_browser'],
                       help='操作类型')
    parser.add_argument('--trading_url', default=None, help='交易页面URL')

    # 浏览器启动参数
    parser.add_argument('--headless', type=bool, default=False,
                       help='是否无头模式')

    # 下单参数
    parser.add_argument('--symbol', help='代币符号')
    parser.add_argument('--side', choices=['BUY', 'SELL'], help='买入或卖出')
    parser.add_argument('--price', type=float, help='价格')
    parser.add_argument('--quantity', type=float, help='数量')

    args = parser.parse_args()

    # 根据action执行不同操作
    try:
        if args.action == 'start_browser':
            asyncio.run(start_browser_action(args))
        elif args.action == 'place_order':
            asyncio.run(place_order_action(args))
        elif args.action == 'stop_browser':
            asyncio.run(stop_browser_action(args))
    except Exception as e:
        logger.error(f"操作失败: {e}")
        print(json.dumps({'success': False, 'error': str(e)}))
        sys.exit(1)

if __name__ == '__main__':
    main()
```

#### 调用示例

```bash
# 启动浏览器（有头模式）
python3 /root/web_trading_server.py \
    --username user1 \
    --action start_browser \
    --trading_url "https://example.com/trade" \
    --headless False

# 执行买入操作
python3 /root/web_trading_server.py \
    --username user1 \
    --action place_order \
    --symbol ZENT \
    --side BUY \
    --price 1.5 \
    --quantity 100

# 停止浏览器
python3 /root/web_trading_server.py \
    --username user1 \
    --action stop_browser
```

---

### 5. 部署模式管理器 (`core/deployment_mode_manager.py`)

#### 职责
- 管理用户的部署模式（API或Web）
- 读写 `config/deployment_mode.json`
- 提供模式查询和切换接口

#### 核心类

```python
class DeploymentModeManager:
    """用户部署模式管理器"""

    def __init__(self, config_dir: str = "config"):
        self.config_file = os.path.join(config_dir, "deployment_mode.json")
        self.modes = {}  # {username: mode_info}
        self.load_modes()

    def load_modes(self):
        """加载部署模式配置"""
        if os.path.exists(self.config_file):
            with open(self.config_file, 'r', encoding='utf-8') as f:
                self.modes = json.load(f)
        else:
            self.modes = {}

    def save_modes(self):
        """保存部署模式配置"""
        with open(self.config_file, 'w', encoding='utf-8') as f:
            json.dump(self.modes, f, indent=2, ensure_ascii=False)

    def set_mode(self, username: str, mode: str, server_ip: str,
                 headless: bool = False):
        """
        设置用户部署模式

        Args:
            username: 用户名
            mode: 'api' 或 'web'
            server_ip: 服务器IP
            headless: 是否无头模式（仅Web模式有效）
        """
        self.modes[username] = {
            'mode': mode,
            'deployed_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'server_ip': server_ip,
            'browser_headless': headless if mode == 'web' else None
        }
        self.save_modes()

    def get_mode(self, username: str) -> Optional[str]:
        """获取用户部署模式"""
        if username in self.modes:
            return self.modes[username]['mode']
        return None

    def is_api_mode(self, username: str) -> bool:
        """判断是否为API模式"""
        return self.get_mode(username) == 'api'

    def is_web_mode(self, username: str) -> bool:
        """判断是否为Web模式"""
        return self.get_mode(username) == 'web'

    def get_all_api_users(self) -> List[str]:
        """获取所有API模式用户"""
        return [u for u, m in self.modes.items() if m['mode'] == 'api']

    def get_all_web_users(self) -> List[str]:
        """获取所有Web模式用户"""
        return [u for u, m in self.modes.items() if m['mode'] == 'web']

    def clear_mode(self, username: str):
        """清除用户部署模式"""
        if username in self.modes:
            del self.modes[username]
            self.save_modes()
```

#### 配置文件示例 (`config/deployment_mode.json`)

```json
{
  "user1": {
    "mode": "api",
    "deployed_at": "2025-10-20 15:30:00",
    "server_ip": "YOUR_SERVER_IP",
    "browser_headless": null
  },
  "user2": {
    "mode": "web",
    "deployed_at": "2025-10-20 16:00:00",
    "server_ip": "YOUR_SERVER_IP",
    "browser_headless": false
  },
  "user3": {
    "mode": "web",
    "deployed_at": "2025-10-20 16:15:00",
    "server_ip": "YOUR_SERVER_IP",
    "browser_headless": true
  }
}
```

---

## 部署流程对比

### API部署流程（原系统）

```
┌────────────────────────────────────────────────────┐
│ 1. 用户在GUI选择要部署的用户                         │
│    • 批量部署(API)面板 - deploy_panel.py             │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 2. QR扫码登录                                        │
│    • 启动临时浏览器 (Playwright)                     │
│    • 显示QR码                                        │
│    • 用户扫码登录                                    │
│    • 捕获headers和cookies                           │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 3. 保存认证信息                                      │
│    • 本地保存: account/new_account_headers_user.txt │
│    • SSH上传到服务器: /root/new_account_headers_*.txt│
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 4. 关闭浏览器                                        │
│    • browser.close()                                │
│    • 浏览器进程结束                                  │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 5. 部署交易脚本                                      │
│    • SSH上传 trading_agent.py 到服务器              │
│    • 上传依赖文件                                    │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 6. 标记部署模式                                      │
│    • deployment_mode.json: mode = 'api'             │
└────────────────────────────────────────────────────┘
                      │
                      ▼
                  ✅ 部署完成
```

---

### Web部署流程（新系统）

```
┌────────────────────────────────────────────────────┐
│ 1. 用户在GUI选择要部署的用户                         │
│    • 批量部署(Web)面板 - web_deploy_panel.py         │
│    • 选择有头/无头模式                               │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 2. 部署Web交易服务器脚本                             │
│    • SSH上传 web_trading_server.py                  │
│    • 上传依赖: browser_manager.py, web_trader.py    │
│    • 上传依赖: element_locators.py                  │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 3. SSH启动持久化浏览器                               │
│    • python3 web_trading_server.py \                │
│      --username user1 \                              │
│      --action start_browser \                        │
│      --headless False \                              │
│      --trading_url "https://..."                     │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 4. 浏览器持久化运行                                  │
│    • launch_persistent_context()                    │
│    • user_data_dir: /root/.browser_data/user1/      │
│    • 浏览器保持打开状态                              │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 5. QR扫码登录（在持久化浏览器中）                    │
│    • 显示QR码                                        │
│    • 用户扫码登录                                    │
│    • 登录状态保存在 user_data_dir                   │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 6. 浏览器不关闭                                      │
│    • 保持登录状态                                    │
│    • 后台运行（nohup）                               │
│    • 定期keep_alive                                 │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 7. 标记部署模式                                      │
│    • deployment_mode.json: mode = 'web'             │
│    • browser_headless = True/False                  │
└────────────────────────────────────────────────────┘
                      │
                      ▼
                  ✅ 部署完成
                  （浏览器持续运行）
```

---

## 交易流程对比

### API交易流程（原系统）

```
┌────────────────────────────────────────────────────┐
│ 1. 用户在GUI发起交易                                 │
│    • 交易功能(API)面板 - trading_panel.py            │
│    • 输入: 代币、价格、数量                          │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 2. 检查部署模式                                      │
│    • deployment_mode_manager.is_api_mode(username)  │
│    • 如果不是API模式，拒绝操作                       │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 3. SSH启动trading_agent.py                          │
│    • python3 trading_agent.py \                      │
│      --username user1 \                              │
│      --symbol ZENT \                                 │
│      --action start_trading                          │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 4. trading_agent加载headers                         │
│    • 读取 /root/new_account_headers_user1.txt       │
│    • 构建requests.Session                           │
│    • 设置headers和cookies                           │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 5. API下单                                           │
│    • POST /bapi/asset/v1/private/alpha-trade/order/place │
│    • JSON payload: {symbol, side, price, quantity}  │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 6. 检测2FA需求                                       │
│    • 响应头包含 risk_challenge_biz_no               │
│    • 读取 /root/2fa_secret_user1.txt                │
│    • pyotp生成TOTP验证码                            │
│    • POST /bapi/.../verifySingleFactor              │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 7. 获取challenge token                              │
│    • GET /bapi/.../getChallengeToken                │
│    • 设置 x-passthrough-token header                │
│    • 重试原下单请求                                  │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 8. 订单执行监控                                      │
│    • GET /bapi/.../get-open-order                   │
│    • 轮询订单状态                                    │
│    • 等待成交                                        │
└────────────────────────────────────────────────────┘
                      │
                      ▼
                  ✅ 交易完成
```

---

### Web交易流程（新系统）

```
┌────────────────────────────────────────────────────┐
│ 1. 用户在GUI发起交易                                 │
│    • 交易功能(Web)面板 - web_trading_panel.py        │
│    • 输入: 代币、价格、数量                          │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 2. 检查部署模式                                      │
│    • deployment_mode_manager.is_web_mode(username)  │
│    • 如果不是Web模式，拒绝操作                       │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 3. SSH调用web_trading_server.py                     │
│    • python3 web_trading_server.py \                 │
│      --username user1 \                              │
│      --action place_order \                          │
│      --symbol ZENT \                                 │
│      --side BUY \                                    │
│      --price 1.5 \                                   │
│      --quantity 100                                  │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 4. 获取持久化浏览器实例                              │
│    • browser_manager.get_browser(username)          │
│    • 浏览器已经在运行中                              │
│    • 已保持登录状态                                  │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 5. 网页元素操作 - 搜索代币                           │
│    • page.fill(TOKEN_SEARCH_INPUT, "ZENT")          │
│    • page.click(TOKEN_ITEM)                         │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 6. 网页元素操作 - 点击买入/卖出                      │
│    • page.click(BUY_BUTTON) 或 page.click(SELL_BUTTON) │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 7. 网页元素操作 - 填入价格和数量                     │
│    • page.fill(PRICE_INPUT, "1.5")                  │
│    • page.fill(QUANTITY_INPUT, "100")               │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 8. 网页元素操作 - 确认下单                           │
│    • page.click(CONFIRM_ORDER_BUTTON)               │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 9. 检测2FA弹窗                                       │
│    • page.wait_for_selector(TOTP_INPUT, timeout=3s) │
│    • 如果出现，读取 /root/2fa_secret_user1.txt      │
│    • pyotp生成TOTP验证码                            │
│    • page.fill(TOTP_INPUT, totp_code)               │
│    • page.click(SUBMIT_2FA_BUTTON)                  │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 10. 等待订单确认                                     │
│    • page.wait_for_selector(ORDER_SUCCESS_MESSAGE)  │
│    • 提取订单ID                                      │
└────────────────────────────────────────────────────┘
                      │
                      ▼
┌────────────────────────────────────────────────────┐
│ 11. 返回结果到GUI                                    │
│    • JSON输出: {"success": true, "order_id": "..."} │
│    • SSH读取stdout解析结果                          │
└────────────────────────────────────────────────────┘
                      │
                      ▼
                  ✅ 交易完成
                  （浏览器继续运行）
```

---

## 用户模式管理

### 模式标记规则

| 用户状态 | API模式 | Web模式 | 未部署 |
|---------|---------|---------|--------|
| **deployment_mode.json中的标记** | `"mode": "api"` | `"mode": "web"` | 不存在记录 |
| **服务器上的浏览器** | ❌ 已关闭 | ✅ 运行中 | ❌ 未启动 |
| **可用操作** | API交易面板 | Web交易面板 | 需先部署 |
| **不可用操作** | Web交易面板 | API交易面板 | 所有交易 |

### 模式切换流程

```
┌──────────────┐       部署为API        ┌──────────────┐
│   未部署     │ ──────────────────────> │   API模式    │
│   状态       │                          │   状态       │
└──────────────┘                          └──────────────┘
       │                                         │
       │ 部署为Web                               │ 重新部署为Web
       │                                         │ (需先卸载)
       ▼                                         ▼
┌──────────────┐       重新部署为API    ┌──────────────┐
│   Web模式    │ <────────────────────  │   API模式    │
│   状态       │      (需先停止浏览器)   │   状态       │
└──────────────┘                          └──────────────┘
```

### 模式检查逻辑

#### API交易面板检查

```python
def start_trading(self):
    username = self.user_combo.get()

    # 检查部署模式
    mode = self.mode_manager.get_mode(username)

    if mode != 'api':
        if mode == 'web':
            messagebox.showerror(
                "模式错误",
                f"用户{username}已部署为Web模式\n"
                f"请使用 [交易功能(Web)] 面板进行交易"
            )
        else:
            messagebox.showerror(
                "未部署",
                f"用户{username}尚未部署\n"
                f"请先在 [批量部署(API)] 面板进行部署"
            )
        return

    # 继续API交易流程...
```

#### Web交易面板检查

```python
def buy_via_web(self):
    username = self.user_combo.get()

    # 检查部署模式
    mode = self.mode_manager.get_mode(username)

    if mode != 'web':
        if mode == 'api':
            messagebox.showerror(
                "模式错误",
                f"用户{username}已部署为API模式\n"
                f"请使用 [交易功能(API)] 面板进行交易"
            )
        else:
            messagebox.showerror(
                "未部署",
                f"用户{username}尚未部署\n"
                f"请先在 [批量部署(Web)] 面板进行部署"
            )
        return

    # 继续Web交易流程...
```

---

## GUI面板设计

### 主窗口标签页布局

```python
class MainWindow:
    def create_tabs(self):
        self.tabview = ctk.CTkTabview(self.root)

        # ========== 共享基础面板 ==========
        self.user_panel = UserPanel(
            self.tabview.add("用户管理"),
            self.config_manager,
            self.user_manager,
            self.server_manager
        )

        self.server_panel = ServerPanel(
            self.tabview.add("服务器管理"),
            self.config_manager,
            self.server_manager
        )

        self.binding_panel = BindingPanel(
            self.tabview.add("绑定关系"),
            self.config_manager,
            self.user_manager,
            self.server_manager
        )

        # ========== API交易系统面板 ==========
        self.deploy_panel = DeployPanel(
            self.tabview.add("批量部署(API)"),
            self.config_manager,
            self.user_manager,
            self.server_manager,
            self.mode_manager  # 传入模式管理器
        )

        self.trading_panel = TradingPanel(
            self.tabview.add("交易功能(API)"),
            self.config_manager,
            self.user_manager,
            self.server_manager,
            self.mode_manager
        )

        self.advanced_trading_panel = AdvancedTradingPanel(
            self.tabview.add("Alpha交易(API)"),
            ...
        )

        # ========== Web交易系统面板 ==========
        self.web_deploy_panel = WebDeployPanel(
            self.tabview.add("批量部署(Web)"),
            self.config_manager,
            self.user_manager,
            self.server_manager,
            self.mode_manager
        )

        self.web_trading_panel = WebTradingPanel(
            self.tabview.add("交易功能(Web)"),
            self.config_manager,
            self.user_manager,
            self.server_manager,
            self.mode_manager
        )

        # ========== 共享监控面板 ==========
        self.order_monitor_panel = OrderMonitorPanel(
            self.tabview.add("订单监控"),
            ...
        )

        self.volume_panel = VolumePanel(
            self.tabview.add("每日交易量"),
            ...
        )

        self.wear_panel = WearPanel(
            self.tabview.add("磨损统计"),
            ...
        )

        # ========== 移除Token检测面板 ==========
        # self.token_check_panel = TokenCheckPanel(...)  # ❌ 已移除
```

### Web批量部署面板 (`gui/panels/web_deploy_panel.py`)

#### 界面布局

```
┌─────────────────────────────────────────────────────────┐
│                  批量部署(Web)面板                       │
├─────────────────────────────────────────────────────────┤
│                                                          │
│  ┌────────────────────────────────────────────────┐    │
│  │ 用户列表 (未部署的用户)                         │    │
│  ├────────────────────────────────────────────────┤    │
│  │ ☐ user1          Server: YOUR_SERVER_IP         │    │
│  │ ☐ user2          Server: YOUR_SERVER_IP         │    │
│  │ ☐ user3          Server: YOUR_SERVER_IP         │    │
│  └────────────────────────────────────────────────┘    │
│                                                          │
│  ┌────────────────────────────────────────────────┐    │
│  │ 部署配置                                         │    │
│  ├────────────────────────────────────────────────┤    │
│  │ 交易页面URL: [_____________________________]    │    │
│  │ 浏览器模式:  ( ) 有头模式  (•) 无头模式        │    │
│  └────────────────────────────────────────────────┘    │
│                                                          │
│  [全选] [反选]  [开始部署(Web)]  [停止浏览器]         │
│                                                          │
│  ┌────────────────────────────────────────────────┐    │
│  │ 部署日志                                         │    │
│  ├────────────────────────────────────────────────┤    │
│  │ [15:30:00] 开始部署 user1...                    │    │
│  │ [15:30:05] 上传web_trading_server.py...         │    │
│  │ [15:30:10] 启动持久化浏览器...                  │    │
│  │ [15:30:15] 等待用户扫码登录...                  │    │
│  │ [15:30:45] user1 部署完成！                     │    │
│  └────────────────────────────────────────────────┘    │
│                                                          │
│  状态: 已部署 2/5  |  运行中浏览器: 2  |  失败: 0       │
└─────────────────────────────────────────────────────────┘
```

#### 核心功能

```python
class WebDeployPanel:
    def __init__(self, parent, config_manager, user_manager,
                 server_manager, mode_manager):
        self.parent = parent
        self.config_manager = config_manager
        self.user_manager = user_manager
        self.server_manager = server_manager
        self.mode_manager = mode_manager

    def deploy_selected_users(self):
        """部署选中的用户（Web模式）"""
        selected_users = self.get_selected_users()
        trading_url = self.trading_url_entry.get().strip()
        headless = self.headless_var.get()

        if not trading_url:
            messagebox.showwarning("提示", "请输入交易页面URL")
            return

        for username in selected_users:
            self.deploy_one_user_web(username, trading_url, headless)

    def deploy_one_user_web(self, username, trading_url, headless):
        """部署单个用户（Web模式）"""
        try:
            # 1. 获取用户绑定的服务器
            binding = self.config_manager.get_user_binding(username)
            if not binding:
                self.log(f"用户{username}未绑定服务器")
                return

            server_ip = binding.server_info.ip

            # 2. 上传Web交易脚本
            self.log(f"[{username}] 上传Web交易脚本...")
            self.upload_web_trading_files(server_ip)

            # 3. 启动持久化浏览器
            self.log(f"[{username}] 启动持久化浏览器...")
            self.start_persistent_browser(
                server_ip,
                username,
                trading_url,
                headless
            )

            # 4. 等待用户扫码登录
            self.log(f"[{username}] 等待扫码登录...")
            # 这里可以通过SSH监控日志来判断是否登录成功
            # 或者让服务端脚本返回登录状态

            # 5. 标记为Web模式
            self.mode_manager.set_mode(
                username,
                mode='web',
                server_ip=server_ip,
                headless=headless
            )

            self.log(f"[{username}] 部署完成！")

        except Exception as e:
            self.log(f"[{username}] 部署失败: {e}")

    def upload_web_trading_files(self, server_ip):
        """上传Web交易相关文件到服务器"""
        files_to_upload = [
            ('web_trading/web_trading_server.py', '/root/web_trading_server.py'),
            ('web_trading/browser_manager.py', '/root/web_trading/browser_manager.py'),
            ('web_trading/web_trader.py', '/root/web_trading/web_trader.py'),
            ('web_trading/element_locators.py', '/root/web_trading/element_locators.py'),
        ]

        for local_path, remote_path in files_to_upload:
            self.server_manager.upload_file(
                server_ip,
                local_path,
                remote_path
            )

    def start_persistent_browser(self, server_ip, username,
                                 trading_url, headless):
        """在服务器上启动持久化浏览器"""
        command = f"""
        cd /root && nohup python3 web_trading_server.py \
            --username {username} \
            --action start_browser \
            --trading_url "{trading_url}" \
            --headless {headless} \
            > web_browser_{username}.log 2>&1 &
        """

        self.server_manager.execute_command(server_ip, command)

    def stop_browser(self, username):
        """停止用户的浏览器"""
        binding = self.config_manager.get_user_binding(username)
        if not binding:
            return

        server_ip = binding.server_info.ip

        command = f"""
        python3 /root/web_trading_server.py \
            --username {username} \
            --action stop_browser
        """

        self.server_manager.execute_command(server_ip, command)

        # 清除模式标记
        self.mode_manager.clear_mode(username)
```

---

### Web交易面板 (`gui/panels/web_trading_panel.py`)

#### 界面布局

```
┌─────────────────────────────────────────────────────────┐
│                  交易功能(Web)面板                       │
├─────────────────────────────────────────────────────────┤
│                                                          │
│  ┌────────────────────────────────────────────────┐    │
│  │ 交易配置                                         │    │
│  ├────────────────────────────────────────────────┤    │
│  │ 用户: [user1 ▼]     状态: ● 浏览器运行中       │    │
│  │ 代币: [ZENT____]    余额: 1000 USDT            │    │
│  └────────────────────────────────────────────────┘    │
│                                                          │
│  ┌────────────────────────────────────────────────┐    │
│  │ 下单参数                                         │    │
│  ├────────────────────────────────────────────────┤    │
│  │ 价格:   [1.5______]  USDT                       │    │
│  │ 数量:   [100______]  个                         │    │
│  │                                                  │    │
│  │ [  买入(Web)  ]  [  卖出(Web)  ]               │    │
│  └────────────────────────────────────────────────┘    │
│                                                          │
│  ┌────────────────────────────────────────────────┐    │
│  │ 浏览器控制                                       │    │
│  ├────────────────────────────────────────────────┤    │
│  │ 模式: 无头模式  [切换为有头模式]                │    │
│  │ 操作: [刷新页面] [重启浏览器] [停止浏览器]      │    │
│  └────────────────────────────────────────────────┘    │
│                                                          │
│  ┌────────────────────────────────────────────────┐    │
│  │ 交易日志                                         │    │
│  ├────────────────────────────────────────────────┤    │
│  │ [16:30:00] 开始买入 ZENT @ 1.5 x 100           │    │
│  │ [16:30:01] 搜索代币 ZENT...                     │    │
│  │ [16:30:02] 点击买入按钮...                      │    │
│  │ [16:30:03] 填入价格 1.5, 数量 100...            │    │
│  │ [16:30:04] 点击确认下单...                      │    │
│  │ [16:30:05] 检测到2FA弹窗，自动填入验证码...     │    │
│  │ [16:30:07] 订单成功！订单ID: web_order_12345    │    │
│  └────────────────────────────────────────────────┘    │
│                                                          │
└─────────────────────────────────────────────────────────┘
```

#### 核心功能

```python
class WebTradingPanel:
    def __init__(self, parent, config_manager, user_manager,
                 server_manager, mode_manager):
        self.parent = parent
        self.config_manager = config_manager
        self.user_manager = user_manager
        self.server_manager = server_manager
        self.mode_manager = mode_manager

    def buy_via_web(self):
        """通过Web界面买入"""
        username = self.user_combo.get()

        # 检查模式
        if not self.mode_manager.is_web_mode(username):
            messagebox.showerror("错误", f"用户{username}未部署为Web模式")
            return

        # 获取参数
        symbol = self.token_entry.get().strip()
        price = float(self.price_entry.get())
        quantity = float(self.quantity_entry.get())

        # 执行下单
        self.log(f"开始买入 {symbol} @ {price} x {quantity}")
        result = self.place_order_web(username, symbol, 'BUY', price, quantity)

        if result['success']:
            messagebox.showinfo("成功", f"买入成功！\n订单ID: {result['order_id']}")
            self.log(f"买入成功！订单ID: {result['order_id']}")
        else:
            messagebox.showerror("失败", f"买入失败: {result['error']}")
            self.log(f"买入失败: {result['error']}")

    def sell_via_web(self):
        """通过Web界面卖出"""
        # 类似buy_via_web，side改为SELL
        pass

    def place_order_web(self, username, symbol, side, price, quantity):
        """
        通过SSH调用服务器的web_trading_server进行下单

        Returns:
            {"success": bool, "order_id": str, "error": str}
        """
        try:
            # 获取服务器IP
            binding = self.config_manager.get_user_binding(username)
            server_ip = binding.server_info.ip

            # 构建命令
            command = f"""
            python3 /root/web_trading_server.py \
                --username {username} \
                --action place_order \
                --symbol {symbol} \
                --side {side} \
                --price {price} \
                --quantity {quantity}
            """

            # 执行命令
            output = self.server_manager.execute_command(server_ip, command)

            # 解析JSON结果
            result = json.loads(output)
            return result

        except Exception as e:
            logger.error(f"Web下单失败: {e}")
            return {'success': False, 'error': str(e)}

    def refresh_balance(self):
        """刷新余额（使用API查询）"""
        username = self.user_combo.get()

        # 通过API查询余额（保留的公共API）
        from core.binance_api_client import BinanceAPIClient

        api_client = BinanceAPIClient(username)
        balance = api_client.get_balance()

        self.balance_label.configure(text=f"余额: {balance['USDT']} USDT")
```

---

## 数据存储结构

### 本地机器

```
D:\code-program\oneserver-binance\
├── config/
│   ├── servers.txt                     # 服务器列表（共用）
│   ├── server_bindings.json            # 用户绑定（共用）
│   └── deployment_mode.json            # 🆕 部署模式标记
│       {
│         "user1": {"mode": "api", ...},
│         "user2": {"mode": "web", ...}
│       }
│
├── account/
│   └── new_account_headers_{user}.txt  # Headers文件（API模式使用）
│
├── 2fa验证秘钥/
│   └── {user}_2fa_secret.txt           # 2FA密钥（两种模式共用）
│
└── logs/
    └── app.log                          # 应用日志
```

### 远程服务器

```
/root/
├── 【API交易系统文件】
│   ├── trading_agent.py                # API交易脚本
│   ├── trading_agent.log               # API交易日志
│   ├── trading_status_{user}.json      # 交易状态
│   ├── stop_signal_{user}.flag         # 停止信号
│   └── pause_signal_{user}.flag        # 暂停信号
│
├── 【Web交易系统文件】
│   ├── web_trading_server.py           # Web交易服务端
│   ├── web_trading/                    # 依赖模块目录
│   │   ├── browser_manager.py
│   │   ├── web_trader.py
│   │   └── element_locators.py
│   ├── web_browser_{user}.log          # 浏览器日志
│   └── .browser_data/{user}/           # 🆕 持久化浏览器数据目录
│       ├── Default/                    # Chromium数据
│       │   ├── Cookies                 # Cookies文件
│       │   ├── Local Storage/          # 本地存储
│       │   └── Session Storage/        # 会话存储
│       └── ...
│
├── 【共享文件】
│   ├── new_account_headers_{user}.txt  # Headers（API模式使用）
│   ├── 2fa_secret_{user}.txt           # 2FA密钥（两种模式共用）
│   └── qr_token_status.json            # Token状态
│
└── 交易量记录/                          # 交易量记录（共用）
    └── {date}/
        └── 批次交易记录_*.json
```

---

## 关键技术实现

### 1. 持久化浏览器实现

#### 技术方案
使用 Playwright 的 `launch_persistent_context` API：

```python
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    # 持久化上下文 - 保存所有浏览器数据
    context = p.chromium.launch_persistent_context(
        user_data_dir="/root/.browser_data/user1",  # 数据目录
        headless=False,                              # 有头/无头
        args=['--disable-blink-features=AutomationControlled']
    )

    # 浏览器保持运行，不调用 context.close()
    # 会话、cookies、local storage全部保存
```

#### 与临时浏览器的区别

| 特性 | 临时浏览器 | 持久化浏览器 |
|------|-----------|-------------|
| API | `browser.new_context()` | `launch_persistent_context()` |
| 数据保存 | ❌ 关闭后丢失 | ✅ 保存到磁盘 |
| 登录状态 | ❌ 每次重新登录 | ✅ 保持登录 |
| Cookies | ❌ 临时 | ✅ 持久化 |
| Local Storage | ❌ 临时 | ✅ 持久化 |
| 适用场景 | QR扫码获取headers | Web交易长期运行 |

---

### 2. 网页元素定位

#### 推荐的定位策略

```python
# 1. CSS选择器（推荐）
await page.click("button:has-text('买入')")
await page.fill("input[name='price']", "1.5")

# 2. XPath（精确定位）
await page.click("//button[contains(text(), '买入')]")

# 3. 数据属性（最稳定）
await page.click("[data-testid='buy-button']")

# 4. 等待元素出现
await page.wait_for_selector("input[name='price']", state="visible")

# 5. 动态内容
symbol = "ZENT"
await page.click(f"div[data-symbol='{symbol}']")
```

#### 元素等待策略

```python
# 等待元素可见
await page.wait_for_selector("button.buy", state="visible")

# 等待网络空闲
await page.wait_for_load_state("networkidle")

# 等待特定条件
await page.wait_for_function("document.querySelectorAll('.token').length > 0")
```

---

### 3. 2FA自动化

#### TOTP生成

```python
import pyotp

# 读取密钥
with open(f"/root/2fa_secret_{username}.txt", 'r') as f:
    secret = f.read().strip()

# 生成验证码
totp = pyotp.TOTP(secret)
code = totp.now()  # 例如: "123456"

# 验证码有效期
remaining_time = 30 - (int(time.time()) % 30)  # 剩余秒数
```

#### 2FA检测逻辑

```python
async def handle_2fa_if_needed(self):
    try:
        # 等待2FA输入框（超时3秒）
        totp_input = await self.page.wait_for_selector(
            "input[placeholder*='验证码']",
            timeout=3000  # 3秒
        )

        if totp_input:
            # 有2FA弹窗
            code = self.generate_totp()
            await self.page.fill("input[placeholder*='验证码']", code)
            await self.page.click("button:has-text('提交')")
            return True
        else:
            return False

    except TimeoutError:
        # 没有2FA弹窗
        return False
```

---

### 4. SSH命令执行与结果解析

#### 执行命令

```python
def execute_web_trading_command(self, server_ip, username, action, **kwargs):
    """
    执行Web交易命令

    Args:
        server_ip: 服务器IP
        username: 用户名
        action: 操作类型 (start_browser, place_order, stop_browser)
        **kwargs: 其他参数

    Returns:
        解析后的JSON结果
    """
    # 构建命令
    cmd_parts = [
        "python3 /root/web_trading_server.py",
        f"--username {username}",
        f"--action {action}"
    ]

    # 添加其他参数
    for key, value in kwargs.items():
        cmd_parts.append(f"--{key} {value}")

    command = " ".join(cmd_parts)

    # 执行
    output = self.server_manager.execute_command(server_ip, command)

    # 解析JSON
    try:
        result = json.loads(output)
        return result
    except json.JSONDecodeError:
        return {'success': False, 'error': 'Invalid JSON response', 'raw_output': output}
```

#### 后台运行浏览器

```bash
# 使用nohup后台运行
nohup python3 web_trading_server.py \
    --username user1 \
    --action start_browser \
    --headless False \
    > web_browser_user1.log 2>&1 &

# 获取进程PID
echo $!

# 检查进程是否运行
ps aux | grep web_trading_server
```

---

## 开发计划

### 第一阶段：基础架构搭建 ✅

- [x] 文档编写
- [ ] 目录结构创建
- [ ] 依赖文件准备

### 第二阶段：核心模块开发

#### 2.1 浏览器管理模块
- [ ] 实现 `browser_manager.py`
  - [ ] 启动持久化浏览器
  - [ ] 浏览器实例管理
  - [ ] keep_alive机制

#### 2.2 元素定位器模块
- [ ] 获取目标交易页面URL（❗待用户提供）
- [ ] 分析页面元素
- [ ] 编写 `element_locators.py`

#### 2.3 Web交易核心模块
- [ ] 实现 `web_trader.py`
  - [ ] 搜索代币
  - [ ] 点击买入/卖出
  - [ ] 填入价格/数量
  - [ ] 处理2FA
  - [ ] 等待订单确认

#### 2.4 服务端脚本
- [ ] 实现 `web_trading_server.py`
  - [ ] 命令行参数解析
  - [ ] start_browser操作
  - [ ] place_order操作
  - [ ] stop_browser操作

#### 2.5 模式管理器
- [ ] 实现 `deployment_mode_manager.py`
  - [ ] 读写deployment_mode.json
  - [ ] 模式查询接口
  - [ ] 模式切换接口

### 第三阶段：GUI面板开发

#### 3.1 Web部署面板
- [ ] 创建 `web_deploy_panel.py`
  - [ ] 用户列表显示
  - [ ] 部署配置输入
  - [ ] 批量部署逻辑
  - [ ] 日志显示

#### 3.2 Web交易面板
- [ ] 创建 `web_trading_panel.py`
  - [ ] 交易参数输入
  - [ ] 买入/卖出按钮
  - [ ] 浏览器状态显示
  - [ ] 余额查询（API）
  - [ ] 交易日志

### 第四阶段：集成与测试

#### 4.1 主窗口集成
- [ ] 修改 `main_window.py`
  - [ ] 添加Web部署面板标签页
  - [ ] 添加Web交易面板标签页
  - [ ] 传递mode_manager实例

#### 4.2 API面板改造
- [ ] 修改 `deploy_panel.py`
  - [ ] 添加模式检查
  - [ ] 部署后标记为API模式

- [ ] 修改 `trading_panel.py`
  - [ ] 添加模式检查
  - [ ] 拒绝操作Web模式用户

#### 4.3 移除Token检测面板
- [ ] 从 `main_window.py` 中移除 `TokenCheckPanel`
- [ ] 删除或注释 `gui/panels/token_check_panel.py`

#### 4.4 测试
- [ ] 单元测试
  - [ ] browser_manager测试
  - [ ] web_trader测试
  - [ ] deployment_mode_manager测试

- [ ] 集成测试
  - [ ] Web部署流程测试
  - [ ] Web交易流程测试
  - [ ] 模式切换测试

- [ ] 端到端测试
  - [ ] 完整部署+交易流程

### 第五阶段：文档与部署

- [ ] 用户使用文档
- [ ] 开发者文档
- [ ] 部署指南
- [ ] 常见问题解答

---

## 附录

### A. 依赖包清单

#### 本地机器依赖

```txt
# GUI
customtkinter>=5.2.0

# SSH
paramiko>=3.3.0

# HTTP请求（API查询）
requests>=2.31.0

# 其他
pyotp>=2.9.0  # TOTP生成
```

#### 服务器依赖

```txt
# 浏览器自动化
playwright>=1.40.0

# 2FA
pyotp>=2.9.0

# 异步支持
asyncio (Python内置)
```

安装Playwright浏览器：
```bash
python3 -m playwright install chromium
```

---

### B. 待用户提供的信息

⚠️ **关键**: 以下信息需要用户提供才能完成开发：

1. **交易页面URL**
   - 完整的交易页面地址
   - 例如: `https://www.binance.com/zh-CN/alpha-trade`

2. **页面元素信息**
   - 代币搜索框的选择器
   - 买入/卖出按钮的选择器
   - 价格/数量输入框的选择器
   - 确认下单按钮的选择器
   - 2FA输入框的选择器

3. **页面交互流程**
   - 是否需要先选择交易对？
   - 是否有市价/限价切换？
   - 确认下单后是否有二次确认？

4. **特殊说明**
   - 页面是否有反爬虫机制？
   - 是否需要特殊的headers？
   - 是否有频率限制？

---

### C. 风险提示

#### 技术风险
- **网页元素变化**: 网站更新可能导致元素定位失效，需定期维护
- **反爬虫检测**: 网站可能检测到自动化操作，需要反反爬策略
- **浏览器资源**: 持久化浏览器会占用服务器内存和CPU

#### 业务风险
- **账号安全**: 自动化操作可能触发风控，需谨慎使用
- **数据同步**: API查询和Web操作可能存在数据延迟
- **异常处理**: 网络异常、页面加载失败等需要完善的重试机制

---

### D. 后续优化方向

#### 性能优化
- [ ] 浏览器资源监控
- [ ] 内存泄漏检测
- [ ] 并发交易支持

#### 功能增强
- [ ] 截图功能（记录每步操作）
- [ ] 视频录制（记录交易过程）
- [ ] 智能重试机制
- [ ] 元素自动识别（AI辅助定位）

#### 监控告警
- [ ] 浏览器崩溃告警
- [ ] 登录过期检测
- [ ] 交易异常告警

---

## 总结

本文档详细设计了**Web交易系统**的完整架构，确保与原**API交易系统**完全隔离但共享基础设施。

### 核心特点
✅ **模块隔离** - API和Web系统互不影响
✅ **持久化浏览器** - 登录状态保持，无需重复扫码
✅ **灵活部署** - 支持有头/无头模式切换
✅ **模式管理** - 清晰的用户模式标记
✅ **保留API** - 余额查询等功能继续使用API

### 下一步
1. ✅ 用户审阅本文档，确认架构设计
2. ❗ 用户提供交易页面URL和元素信息
3. 🚀 开始代码实现

---

**文档版本**: v1.0
**最后更新**: 2025-10-20
**作者**: Claude (Anthropic)
