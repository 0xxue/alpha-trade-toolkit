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
import os
import logging
from pathlib import Path

# 添加当前目录到Python路径
sys.path.insert(0, str(Path(__file__).parent.parent))

from web_trading.browser_manager import BrowserManager
from web_trading.web_trader import WebTrader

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

    try:
        if not browser_manager:
            browser_manager = BrowserManager()

        # 启动浏览器
        await browser_manager.start_browser(
            username=args.username,
            headless=args.headless,
            trading_url=args.trading_url
        )

        logger.info(f"用户 {args.username} 的浏览器已启动")

        # 保持运行
        while True:
            await asyncio.sleep(60)
            # 检查浏览器是否仍在运行
            if not await browser_manager.is_browser_running(args.username):
                logger.warning(f"用户 {args.username} 的浏览器已停止")
                break

    except Exception as e:
        logger.error(f"启动浏览器失败: {e}")
        print(json.dumps({'success': False, 'error': str(e)}))
        sys.exit(1)


async def place_order_action(args):
    """执行下单操作"""
    global browser_manager

    try:
        if not browser_manager:
            browser_manager = BrowserManager()

        # 创建交易器
        trader = WebTrader(args.username, browser_manager)

        # 初始化（导航到代币页面）
        if args.chain and args.contract_address:
            await trader.initialize(args.chain, args.contract_address)
        else:
            await trader.initialize()

        # 执行下单
        result = await trader.place_order_via_ui(
            side=args.side,
            price=float(args.price),
            quantity=float(args.quantity),
            reverse_order=args.reverse_order if hasattr(args, 'reverse_order') else False,
            reverse_price=float(args.reverse_price) if hasattr(args, 'reverse_price') and args.reverse_price else None
        )

        # 输出JSON结果（供SSH解析）
        print(json.dumps(result, ensure_ascii=False))

        return result

    except Exception as e:
        logger.error(f"下单失败: {e}")
        error_result = {'success': False, 'error': str(e)}
        print(json.dumps(error_result, ensure_ascii=False))
        sys.exit(1)


async def stop_browser_action(args):
    """停止浏览器"""
    global browser_manager

    try:
        if browser_manager:
            await browser_manager.stop_browser(args.username)
            logger.info(f"用户 {args.username} 的浏览器已停止")

        result = {'success': True, 'message': '浏览器已停止'}
        print(json.dumps(result, ensure_ascii=False))
        return result

    except Exception as e:
        logger.error(f"停止浏览器失败: {e}")
        error_result = {'success': False, 'error': str(e)}
        print(json.dumps(error_result, ensure_ascii=False))
        sys.exit(1)


async def restart_browser_action(args):
    """重启浏览器"""
    global browser_manager

    try:
        if not browser_manager:
            browser_manager = BrowserManager()

        await browser_manager.restart_browser(
            username=args.username,
            headless=args.headless,
            trading_url=args.trading_url
        )

        logger.info(f"用户 {args.username} 的浏览器已重启")
        result = {'success': True, 'message': '浏览器已重启'}
        print(json.dumps(result, ensure_ascii=False))
        return result

    except Exception as e:
        logger.error(f"重启浏览器失败: {e}")
        error_result = {'success': False, 'error': str(e)}
        print(json.dumps(error_result, ensure_ascii=False))
        sys.exit(1)


async def get_browser_status_action(args):
    """获取浏览器状态"""
    global browser_manager

    try:
        if not browser_manager:
            browser_manager = BrowserManager()

        info = await browser_manager.get_browser_info(args.username)
        print(json.dumps(info, ensure_ascii=False))
        return info

    except Exception as e:
        logger.error(f"获取浏览器状态失败: {e}")
        error_result = {'success': False, 'error': str(e)}
        print(json.dumps(error_result, ensure_ascii=False))
        sys.exit(1)


async def cancel_all_orders_action(args):
    """取消所有订单"""
    global browser_manager

    try:
        if not browser_manager:
            browser_manager = BrowserManager()

        trader = WebTrader(args.username, browser_manager)
        await trader.initialize()

        result = await trader.cancel_all_orders()
        print(json.dumps(result, ensure_ascii=False))
        return result

    except Exception as e:
        logger.error(f"取消所有订单失败: {e}")
        error_result = {'success': False, 'error': str(e)}
        print(json.dumps(error_result, ensure_ascii=False))
        sys.exit(1)


def main():
    """主函数"""
    parser = argparse.ArgumentParser(description='Web Trading Server')

    # 通用参数
    parser.add_argument('--username', required=True, help='用户名')
    parser.add_argument('--action', required=True,
                        choices=['start_browser', 'place_order', 'stop_browser',
                                 'restart_browser', 'get_status', 'cancel_all'],
                        help='操作类型')

    # 浏览器启动参数
    parser.add_argument('--headless', type=lambda x: x.lower() == 'true',
                        default=False, help='是否无头模式 (true/false)')
    parser.add_argument('--trading_url', default=None, help='交易页面URL')

    # 下单参数
    parser.add_argument('--chain', help='链名称 (如: bsc, eth, base)')
    parser.add_argument('--contract_address', help='合约地址')
    parser.add_argument('--side', choices=['BUY', 'SELL'], help='买入或卖出')
    parser.add_argument('--price', type=float, help='价格')
    parser.add_argument('--quantity', type=float, help='数量')
    parser.add_argument('--reverse_order', type=lambda x: x.lower() == 'true',
                        default=False, help='是否启用反向订单')
    parser.add_argument('--reverse_price', type=float, help='反向订单价格')

    args = parser.parse_args()

    # 根据action执行不同操作
    try:
        if args.action == 'start_browser':
            asyncio.run(start_browser_action(args))
        elif args.action == 'place_order':
            asyncio.run(place_order_action(args))
        elif args.action == 'stop_browser':
            asyncio.run(stop_browser_action(args))
        elif args.action == 'restart_browser':
            asyncio.run(restart_browser_action(args))
        elif args.action == 'get_status':
            asyncio.run(get_browser_status_action(args))
        elif args.action == 'cancel_all':
            asyncio.run(cancel_all_orders_action(args))

    except KeyboardInterrupt:
        logger.info("接收到中断信号，正在退出...")
        sys.exit(0)
    except Exception as e:
        logger.error(f"操作失败: {e}")
        print(json.dumps({'success': False, 'error': str(e)}))
        sys.exit(1)


if __name__ == '__main__':
    main()
