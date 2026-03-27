# -*- coding: utf-8 -*-
"""
Alpha订单监控程序 - 服务器端版本
持续监控用户的Alpha代币卖出订单（即时单 + 限价单）
"""
import requests
import json
import os
import time
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('/root/order_monitor.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


class AlphaOrderMonitor:
    """Alpha订单监控器"""

    def __init__(self, username: str, headers_file: str = None):
        """
        初始化监控器

        Args:
            username: 用户名
            headers_file: 头文件路径，默认为 /root/new_account_headers_{username}.txt
        """
        self.username = username
        self.headers_file = headers_file or f"/root/new_account_headers_{username}.txt"
        self.session = requests.Session()

        # 数据目录
        self.data_dir = Path("/root/data/order_monitor")
        self.data_dir.mkdir(parents=True, exist_ok=True)

        # 加载请求头
        self.load_headers()

        # 记录已处理的订单ID（避免重复记录）
        self.processed_order_ids = set()

        # 监控状态
        self.is_running = False
        self.monitor_interval = 30  # 监控间隔（秒）

        logger.info(f"✅ 订单监控器已初始化 - 用户: {username}")

    def load_headers(self):
        """从文件加载请求头"""
        try:
            if not os.path.exists(self.headers_file):
                raise FileNotFoundError(f"头文件不存在: {self.headers_file}")

            with open(self.headers_file, 'r', encoding='utf-8') as f:
                headers_text = f.read()

            # 解析请求头
            headers = {}
            for line in headers_text.strip().split('\n'):
                if ':' in line:
                    key, value = line.split(':', 1)
                    headers[key.strip()] = value.strip()

            # 设置session headers
            self.session.headers.update(headers)
            self.session.headers.update({
                'content-type': 'application/json',
            })

            logger.info(f"✅ 已加载请求头，共 {len(headers)} 个字段")

        except Exception as e:
            logger.error(f"❌ 加载请求头失败: {e}")
            raise

    def get_instant_sell_orders(self, start_time: int, end_time: int) -> List[Dict]:
        """
        获取即时卖出订单（市价单）

        Args:
            start_time: 开始时间戳（毫秒）
            end_time: 结束时间戳（毫秒）

        Returns:
            订单列表
        """
        try:
            url = "https://www.binance.com/bapi/defi/v1/private/wallet-direct/swap/cex/batch/order/history"

            payload = {
                "page": 1,
                "pageSize": 100,
                "startTime": start_time,
                "endTime": end_time,
                "status": ["success", "failure"],
                "direction": "sell"
            }

            response = self.session.post(url, json=payload, timeout=10)

            if response.status_code == 200:
                result = response.json()

                if result.get('success') and result.get('data'):
                    orders = result['data']
                    logger.debug(f"查询到 {len(orders)} 个即时卖出订单")
                    return orders
                else:
                    logger.debug("未查询到即时卖出订单")
                    return []
            else:
                logger.warning(f"查询即时订单失败: HTTP {response.status_code}")
                return []

        except Exception as e:
            logger.error(f"查询即时订单异常: {e}")
            return []

    def get_limit_sell_orders(self, start_time: int, end_time: int) -> List[Dict]:
        """
        获取限价卖出订单

        Args:
            start_time: 开始时间戳（毫秒）
            end_time: 结束时间戳（毫秒）

        Returns:
            订单列表
        """
        try:
            url = "https://www.binance.com/bapi/defi/v1/private/alpha-trade/order/get-order-history-web"

            params = {
                "page": 1,
                "rows": 100,
                "side": "SELL",
                "orderStatus": "FILLED,PARTIALLY_FILLED",
                "startTime": start_time,
                "endTime": end_time
            }

            response = self.session.get(url, params=params, timeout=10)

            if response.status_code == 200:
                result = response.json()

                if result.get('success') and result.get('data'):
                    orders = result['data']
                    logger.debug(f"查询到 {len(orders)} 个限价卖出订单")
                    return orders
                else:
                    logger.debug("未查询到限价卖出订单")
                    return []
            else:
                logger.warning(f"查询限价订单失败: HTTP {response.status_code}")
                return []

        except Exception as e:
            logger.error(f"查询限价订单异常: {e}")
            return []

    def parse_instant_order(self, order: Dict) -> Dict:
        """解析即时订单数据"""
        try:
            order_id = order.get('orderId', '')

            # 如果已处理过，跳过
            if order_id in self.processed_order_ids:
                return None

            # 时间戳转换
            timestamp = order.get('dbCreateTime', 0)
            order_time = datetime.fromtimestamp(timestamp / 1000).strftime("%Y-%m-%d %H:%M:%S")

            parsed = {
                "order_id": order_id,
                "time": order_time,
                "timestamp": timestamp,
                "type": "instant",  # 即时单
                "symbol": order.get('fromToken', ''),
                "quantity": float(order.get('fromTokenAmount', 0)),
                "amount_usd": float(order.get('toTokenAmount', 0)),
                "to_token": order.get('toToken', 'USDT'),
                "status": order.get('status', ''),
                "chain_id": order.get('fromBinanceChainId', ''),
                "contract_address": order.get('fromContractAddress', '')
            }

            # 计算平均价格
            if parsed['quantity'] > 0 and parsed['amount_usd'] > 0:
                parsed['price'] = parsed['amount_usd'] / parsed['quantity']
            else:
                parsed['price'] = 0.0

            # 标记为已处理
            self.processed_order_ids.add(order_id)

            return parsed

        except Exception as e:
            logger.error(f"解析即时订单失败: {e}")
            return None

    def parse_limit_order(self, order: Dict) -> Dict:
        """解析限价订单数据"""
        try:
            order_id = str(order.get('orderId', ''))

            # 如果已处理过，跳过
            if order_id in self.processed_order_ids:
                return None

            # 时间戳转换
            timestamp = order.get('updateTime', order.get('time', 0))
            order_time = datetime.fromtimestamp(timestamp / 1000).strftime("%Y-%m-%d %H:%M:%S")

            # 从symbol中提取代币名称 (如 ALPHA_411USDC -> ALPHA_411)
            symbol_full = order.get('symbol', '')
            base_asset = order.get('baseAsset', '')

            parsed = {
                "order_id": order_id,
                "time": order_time,
                "timestamp": timestamp,
                "type": "limit",  # 限价单
                "symbol": base_asset or symbol_full.replace('USDT', '').replace('USDC', ''),
                "quantity": float(order.get('executedQty', 0)),
                "price": float(order.get('avgPrice', 0)),
                "amount_usd": float(order.get('cumQuote', 0)),
                "to_token": order.get('quoteAsset', 'USDT'),
                "status": order.get('status', ''),
                "symbol_full": symbol_full
            }

            # 标记为已处理
            self.processed_order_ids.add(order_id)

            return parsed

        except Exception as e:
            logger.error(f"解析限价订单失败: {e}")
            return None

    def save_order(self, order: Dict):
        """保存订单到JSON文件"""
        try:
            # 获取订单日期
            order_date = order['time'].split(' ')[0]  # 2025-10-06

            # 日期目录
            date_dir = self.data_dir / order_date
            date_dir.mkdir(exist_ok=True)

            # 订单文件
            order_file = date_dir / f"{self.username}_orders.json"

            # 读取现有订单
            if order_file.exists():
                with open(order_file, 'r', encoding='utf-8') as f:
                    orders = json.load(f)
            else:
                orders = []

            # 添加新订单
            orders.append(order)

            # 按时间戳倒序排序
            orders.sort(key=lambda x: x['timestamp'], reverse=True)

            # 保存
            with open(order_file, 'w', encoding='utf-8') as f:
                json.dump(orders, f, indent=2, ensure_ascii=False)

            # 记录日志
            logger.info(f"📝 新订单: [{order['type']}] {order['symbol']} | "
                       f"数量:{order['quantity']:.2f} | "
                       f"价格:{order['price']:.6f} | "
                       f"金额:${order['amount_usd']:.2f}")

        except Exception as e:
            logger.error(f"保存订单失败: {e}")

    def check_new_orders(self):
        """检查新订单"""
        try:
            # 查询最近2分钟的订单（避免遗漏）
            end_time = int(time.time() * 1000)
            start_time = end_time - (2 * 60 * 1000)  # 2分钟前

            logger.debug(f"🔍 检查新订单 ({datetime.fromtimestamp(start_time/1000).strftime('%H:%M:%S')} - "
                        f"{datetime.fromtimestamp(end_time/1000).strftime('%H:%M:%S')})")

            # 查询即时订单
            instant_orders = self.get_instant_sell_orders(start_time, end_time)
            for order_data in instant_orders:
                parsed = self.parse_instant_order(order_data)
                if parsed:
                    self.save_order(parsed)

            # 查询限价订单
            limit_orders = self.get_limit_sell_orders(start_time, end_time)
            for order_data in limit_orders:
                parsed = self.parse_limit_order(order_data)
                if parsed:
                    self.save_order(parsed)

        except Exception as e:
            logger.error(f"检查订单时发生异常: {e}")

    def start_monitoring(self, interval: int = 30):
        """
        开始监控

        Args:
            interval: 监控间隔（秒），默认30秒
        """
        self.monitor_interval = interval
        self.is_running = True

        logger.info(f"🚀 开始监控用户 {self.username} 的Alpha订单（间隔: {interval}秒）")

        try:
            while self.is_running:
                self.check_new_orders()

                # 等待下次检查
                time.sleep(self.monitor_interval)

        except KeyboardInterrupt:
            logger.info("⚠️ 收到中断信号，停止监控...")
            self.is_running = False
        except Exception as e:
            logger.error(f"❌ 监控过程中发生异常: {e}")
            self.is_running = False

    def stop_monitoring(self):
        """停止监控"""
        self.is_running = False
        logger.info(f"🛑 已停止监控用户 {self.username}")


def main():
    """主函数 - 支持命令行启动"""
    import sys
    import argparse

    parser = argparse.ArgumentParser(description='Alpha订单监控程序')
    parser.add_argument('username', help='用户名')
    parser.add_argument('--interval', type=int, default=30, help='监控间隔（秒），默认30')
    parser.add_argument('--headers', help='头文件路径（可选）')

    args = parser.parse_args()

    try:
        monitor = AlphaOrderMonitor(
            username=args.username,
            headers_file=args.headers
        )

        monitor.start_monitoring(interval=args.interval)

    except Exception as e:
        logger.error(f"❌ 程序启动失败: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
