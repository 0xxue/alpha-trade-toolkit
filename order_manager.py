# -*- coding: utf-8 -*-
"""
WebSocket订单管理器 - 实时接收订单状态更新
通过订阅用户私有流获取订单成交信息，比REST API更快更准确
"""
import asyncio
import json
import logging
import threading
import time
from typing import Dict, Optional

try:
    import websockets
except ImportError:
    websockets = None

logger = logging.getLogger(__name__)


class OrderManager:
    """WebSocket订单管理器 - 实时接收订单状态更新"""

    def __init__(self, user_name: str, listen_key: str):
        """
        初始化订单管理器

        Args:
            user_name: 用户名（用于日志）
            listen_key: 从API获取的监听密钥
        """
        self.user_name = user_name
        self.listen_key = listen_key
        self.websocket_url = "wss://nbstream.binance.com/w3w/stream"

        self._running = False
        self._lock = threading.Lock()
        self._order_status: Dict[str, Dict] = {}  # 订单状态缓存
        self._active_orders: set = set()  # 活跃订单集合

        self.websocket = None
        self._thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def start(self) -> bool:
        """启动WebSocket订单监听（在后台线程中运行）"""
        if websockets is None:
            logger.error("需要安装websockets库: pip install websockets")
            return False

        if self._running:
            logger.warning(f"[{self.user_name}] OrderManager已在运行")
            return True

        self._running = True
        self._thread = threading.Thread(target=self._run_async_loop, daemon=True)
        self._thread.start()
        logger.info(f"[{self.user_name}] ✅ OrderManager已启动")
        return True

    def stop(self):
        """停止WebSocket订单监听"""
        self._running = False
        if self._loop:
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread:
            self._thread.join(timeout=5)
        logger.info(f"[{self.user_name}] OrderManager已停止")

    def _run_async_loop(self):
        """运行异步事件循环"""
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)

        try:
            self._loop.run_until_complete(self._run_websocket())
        except Exception as e:
            logger.error(f"[{self.user_name}] OrderManager事件循环异常: {e}")
        finally:
            self._loop.close()

    async def _run_websocket(self):
        """WebSocket主循环 - 连接并接收订单更新"""
        while self._running:
            try:
                async with websockets.connect(
                    self.websocket_url,
                    ping_interval=30,
                    ping_timeout=10
                ) as ws:
                    self.websocket = ws

                    # 订阅用户私有订单流
                    subscribe_msg = {
                        "method": "SUBSCRIBE",
                        "params": [f"alpha@{self.listen_key}"],
                        "id": int(time.time()),
                    }
                    await ws.send(json.dumps(subscribe_msg))
                    logger.info(f"[{self.user_name}] ✅ 订单WebSocket连接成功，已订阅 alpha@{self.listen_key[:8]}...")

                    # 接收消息循环
                    while self._running:
                        try:
                            message = await asyncio.wait_for(ws.recv(), timeout=30)
                            data = json.loads(message)

                            # 处理订单执行报告
                            if "data" in data and data.get("data", {}).get("e") == "executionReport":
                                order_data = data["data"]
                                self._process_order_update(order_data)

                        except asyncio.TimeoutError:
                            # 发送ping保持连接
                            await ws.ping()
                        except Exception as e:
                            logger.error(f"[{self.user_name}] WebSocket接收异常: {e}")
                            break

            except Exception as e:
                logger.error(f"[{self.user_name}] ❌ 订单WebSocket连接失败: {e}")
                if self._running:
                    await asyncio.sleep(5)  # 5秒后重连
            finally:
                self.websocket = None

    def _process_order_update(self, order_data: Dict):
        """处理订单状态更新"""
        order_id = str(order_data.get("i", ""))
        if not order_id:
            return

        status = order_data.get("X", "")

        # 转换WebSocket数据格式
        converted_data = {
            "orderId": order_id,
            "status": status,
            "executedQty": order_data.get("z"),      # 已成交数量
            "avgPrice": order_data.get("ap"),         # 成交均价
            "cumQuote": order_data.get("Z"),          # 累计成交金额
            "side": order_data.get("S"),              # BUY/SELL
            "price": order_data.get("p"),             # 委托价格
            "origQty": order_data.get("q"),           # 委托数量
            "updateTime": order_data.get("T"),        # 更新时间
            "symbol": order_data.get("s"),            # 交易对
        }

        with self._lock:
            self._order_status[order_id] = converted_data

            # 更新活跃订单集合
            if status in ["NEW", "PARTIALLY_FILLED"]:
                self._active_orders.add(order_id)
            elif status in ["FILLED", "CANCELED", "REJECTED", "EXPIRED"]:
                self._active_orders.discard(order_id)

        # 记录关键状态变化
        if status == "FILLED":
            qty = order_data.get("z", 0)
            price = order_data.get("ap", 0)
            side = order_data.get("S", "")
            logger.info(f"[{self.user_name}] 📊 订单 {order_id} 已成交: {side} {qty}@{price}")
        elif status == "CANCELED":
            logger.info(f"[{self.user_name}] 📊 订单 {order_id} 已取消")

    def get_order_status(self, order_id: str) -> Optional[Dict]:
        """
        获取订单状态

        Args:
            order_id: 订单ID

        Returns:
            订单详情字典，如果不存在返回None
        """
        with self._lock:
            return self._order_status.get(str(order_id))

    def get_order_detail(self, order_id: str) -> Optional[Dict]:
        """
        获取订单成交详情（用于记录交易）

        Returns:
            {
                'price': 成交均价,
                'quantity': 成交数量,
                'volume': 成交金额,
                'side': 交易方向
            }
        """
        status = self.get_order_status(order_id)
        if not status:
            return None

        try:
            executed_qty = float(status.get("executedQty") or 0)
            avg_price = float(status.get("avgPrice") or 0)

            if executed_qty > 0 and avg_price > 0:
                return {
                    'price': avg_price,
                    'quantity': executed_qty,
                    'volume': executed_qty * avg_price,
                    'side': status.get("side", "")
                }
        except (ValueError, TypeError):
            pass

        return None

    def is_order_filled(self, order_id: str) -> bool:
        """检查订单是否已完全成交"""
        status = self.get_order_status(order_id)
        return status is not None and status.get("status") == "FILLED"

    def is_order_active(self, order_id: str) -> bool:
        """检查订单是否仍在活跃（未成交/部分成交）"""
        with self._lock:
            return str(order_id) in self._active_orders

    def clear_order_cache(self, order_id: str = None):
        """清除订单缓存"""
        with self._lock:
            if order_id:
                self._order_status.pop(str(order_id), None)
                self._active_orders.discard(str(order_id))
            else:
                self._order_status.clear()
                self._active_orders.clear()

    def is_connected(self) -> bool:
        """检查WebSocket是否已连接"""
        return self.websocket is not None and self._running
