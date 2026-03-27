# -*- coding: utf-8 -*-
"""
WebSocket实时订单簿管理器
通过WebSocket获取实时订单簿数据，比REST API更快
"""
import asyncio
import json
import logging
import threading
import time
from collections import deque
from decimal import Decimal, InvalidOperation
from typing import Any, Deque, Dict, List, Optional, Tuple
from sortedcontainers import SortedDict

try:
    import aiohttp
except ImportError:
    aiohttp = None

try:
    import websockets
except ImportError:
    websockets = None

logger = logging.getLogger(__name__)

# WebSocket URL
WS_URL = "wss://nbstream.binance.com/w3w/wsa/stream"
REST_SNAPSHOT_URL = "https://www.binance.com/bapi/defi/v1/public/alpha-trade/fullDepth"


class OrderBookState:
    """订单簿状态管理"""

    def __init__(self, symbol: str, depth_levels: int = 20):
        self.symbol = symbol
        self.depth_levels = depth_levels

        # 订单簿数据
        self.bids: SortedDict = SortedDict()  # 买单 {price: qty}
        self.asks: SortedDict = SortedDict()  # 卖单 {price: qty}

        # 最优价格
        self.best_bid: Optional[Decimal] = None
        self.best_ask: Optional[Decimal] = None
        self.mid_price: Optional[Decimal] = None
        self.spread: float = 0.0

        # 同步状态
        self.last_update_id: Optional[int] = None
        self.is_synced = False
        self.event_buffer: Deque[Dict] = deque(maxlen=100)

        # 线程锁
        self._lock = threading.RLock()

        # 统计
        self.last_update_time: float = 0
        self.update_count: int = 0

    @staticmethod
    def _to_decimal(value: Any) -> Optional[Decimal]:
        """转换为Decimal"""
        if value is None:
            return None
        try:
            return Decimal(str(value))
        except (InvalidOperation, ValueError):
            return None

    def apply_snapshot(self, snapshot: Dict):
        """应用订单簿快照"""
        with self._lock:
            self.bids.clear()
            self.asks.clear()

            # 解析买单
            for item in snapshot.get('bids', []):
                if len(item) >= 2:
                    price = self._to_decimal(item[0])
                    qty = self._to_decimal(item[1])
                    if price and qty and qty > 0:
                        self.bids[price] = qty

            # 解析卖单
            for item in snapshot.get('asks', []):
                if len(item) >= 2:
                    price = self._to_decimal(item[0])
                    qty = self._to_decimal(item[1])
                    if price and qty and qty > 0:
                        self.asks[price] = qty

            self.last_update_id = snapshot.get('lastUpdateId')
            self._recompute_best_prices()
            self.is_synced = True
            self.last_update_time = time.time()

    def apply_update(self, data: Dict) -> bool:
        """应用增量更新"""
        if not self.is_synced:
            # 未同步，先缓存
            self.event_buffer.append(data)
            return True

        u = data.get('u')  # 更新ID
        U = data.get('U')  # 第一个更新ID

        # 验证更新顺序
        if self.last_update_id is not None:
            if U is not None and U > self.last_update_id + 1:
                # 有gap，需要重新同步
                logger.warning(f"订单簿更新有gap: {self.last_update_id} -> {U}")
                self.is_synced = False
                return False

        with self._lock:
            # 更新卖单
            for item in data.get('a', []):
                if len(item) >= 2:
                    price = self._to_decimal(item[0])
                    qty = self._to_decimal(item[1])
                    if price is not None:
                        if qty is None or qty == 0:
                            self.asks.pop(price, None)
                        else:
                            self.asks[price] = qty

            # 更新买单
            for item in data.get('b', []):
                if len(item) >= 2:
                    price = self._to_decimal(item[0])
                    qty = self._to_decimal(item[1])
                    if price is not None:
                        if qty is None or qty == 0:
                            self.bids.pop(price, None)
                        else:
                            self.bids[price] = qty

            if u is not None:
                self.last_update_id = u

            self._recompute_best_prices()
            self.last_update_time = time.time()
            self.update_count += 1

        return True

    def _recompute_best_prices(self):
        """重新计算最优价格"""
        # 买一价（最高买价）
        self.best_bid = self.bids.peekitem(-1)[0] if self.bids else None

        # 卖一价（最低卖价）- 需要过滤异常低价
        self.best_ask = None
        if self.asks and self.best_bid:
            # 过滤掉价格低于买一价95%的卖单（这些是异常/陈旧数据）
            min_valid_ask = self.best_bid * Decimal('0.95')
            for ask_price in self.asks.keys():
                if ask_price >= min_valid_ask:
                    self.best_ask = ask_price
                    break
            # 如果所有asks都被过滤掉了，记录警告
            if self.best_ask is None and self.asks:
                logger.warning(f"⚠️ 所有卖单价格异常低于买一价95%，最低卖价={float(self.asks.peekitem(0)[0]):.6f}, 买一价={float(self.best_bid):.6f}")
        elif self.asks:
            # 没有买单，直接取最低卖价
            self.best_ask = self.asks.peekitem(0)[0]

        # 中间价和spread
        if self.best_bid and self.best_ask:
            self.mid_price = (self.best_bid + self.best_ask) / 2
            self.spread = float((self.best_ask - self.best_bid) / self.mid_price)
        else:
            self.mid_price = None
            self.spread = 0.0

    def get_orderbook(self) -> Dict:
        """获取当前订单簿状态"""
        with self._lock:
            # 转换为列表格式
            bids_list = [(float(p), float(q)) for p, q in reversed(self.bids.items())][:self.depth_levels]

            # 过滤异常低价的卖单（与_recompute_best_prices保持一致）
            if self.best_bid:
                min_valid_ask = float(self.best_bid) * 0.95
                asks_list = [(float(p), float(q)) for p, q in self.asks.items() if float(p) >= min_valid_ask][:self.depth_levels]
            else:
                asks_list = [(float(p), float(q)) for p, q in self.asks.items()][:self.depth_levels]

            return {
                'best_bid': float(self.best_bid) if self.best_bid else None,
                'best_ask': float(self.best_ask) if self.best_ask else None,
                'mid_price': float(self.mid_price) if self.mid_price else None,
                'spread': self.spread,
                'bids': bids_list,
                'asks': asks_list,
                'is_synced': self.is_synced,
                'last_update_time': self.last_update_time,
                'update_count': self.update_count,
            }


class WebSocketOrderBook:
    """WebSocket订单簿管理器"""

    def __init__(self, symbol: str, alpha_id: str = None):
        """
        Args:
            symbol: 交易对符号，如 "ZENT"
            alpha_id: Alpha代币ID
        """
        self.symbol = symbol.upper()
        self.alpha_id = alpha_id
        self.symbol_pair = f"ALPHA_{alpha_id}USDT" if alpha_id else f"{symbol}USDT"

        # 订单簿状态
        self.orderbook = OrderBookState(self.symbol_pair)

        # WebSocket连接状态
        self.ws = None
        self.is_connected = False
        self.is_running = False

        # 异步事件循环
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None

        # 回调
        self.on_update_callback = None

    def start(self):
        """启动WebSocket连接（在后台线程中运行）"""
        if self.is_running:
            logger.warning("WebSocket已在运行")
            return

        self.is_running = True
        self._thread = threading.Thread(target=self._run_async_loop, daemon=True)
        self._thread.start()
        logger.info(f"WebSocket订单簿已启动: {self.symbol_pair}")

    def stop(self):
        """停止WebSocket连接"""
        self.is_running = False
        if self._loop:
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread:
            self._thread.join(timeout=5)
        logger.info("WebSocket订单簿已停止")

    def _run_async_loop(self):
        """运行异步事件循环"""
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)

        try:
            self._loop.run_until_complete(self._main_loop())
        except Exception as e:
            logger.error(f"WebSocket事件循环异常: {e}")
        finally:
            self._loop.close()

    async def _main_loop(self):
        """主循环 - 连接、同步、接收更新"""
        while self.is_running:
            try:
                # 1. 获取快照同步订单簿
                await self._sync_orderbook()

                # 2. 连接WebSocket
                await self._connect_websocket()

            except Exception as e:
                logger.error(f"WebSocket主循环异常: {e}")
                await asyncio.sleep(5)  # 重连延迟

    async def _sync_orderbook(self):
        """通过REST API同步订单簿快照"""
        if aiohttp is None:
            logger.error("需要安装aiohttp: pip install aiohttp")
            return

        try:
            async with aiohttp.ClientSession() as session:
                params = {'symbol': self.symbol_pair, 'limit': 50}
                async with session.get(REST_SNAPSHOT_URL, params=params) as resp:
                    if resp.status == 200:
                        result = await resp.json()
                        if result.get('code') == '000000':
                            data = result.get('data', {})
                            snapshot = {
                                'bids': data.get('bids', []),
                                'asks': data.get('asks', []),
                                'lastUpdateId': data.get('lastUpdateId', 0)
                            }
                            self.orderbook.apply_snapshot(snapshot)
                            logger.info(f"订单簿快照同步成功: {len(snapshot['bids'])}买/{len(snapshot['asks'])}卖")
                        else:
                            logger.error(f"获取快照失败: {result}")
                    else:
                        logger.error(f"获取快照HTTP错误: {resp.status}")
        except Exception as e:
            logger.error(f"同步订单簿异常: {e}")

    async def _connect_websocket(self):
        """连接WebSocket并接收更新"""
        if websockets is None:
            logger.error("需要安装websockets: pip install websockets")
            return

        # 构建订阅消息
        stream_name = f"{self.symbol_pair.lower()}@depth@100ms"
        subscribe_msg = {
            "method": "SUBSCRIBE",
            "params": [stream_name],
            "id": 1
        }

        try:
            async with websockets.connect(WS_URL, ping_interval=30) as ws:
                self.ws = ws
                self.is_connected = True
                logger.info(f"WebSocket已连接: {WS_URL}")

                # 发送订阅
                await ws.send(json.dumps(subscribe_msg))
                logger.info(f"已订阅: {stream_name}")

                # 接收消息
                while self.is_running:
                    try:
                        msg = await asyncio.wait_for(ws.recv(), timeout=30)
                        data = json.loads(msg)

                        # 处理深度更新
                        if 'e' in data and data['e'] == 'depthUpdate':
                            self.orderbook.apply_update(data)

                            # 触发回调
                            if self.on_update_callback:
                                self.on_update_callback(self.get_orderbook())

                    except asyncio.TimeoutError:
                        # 发送ping保持连接
                        await ws.ping()

        except Exception as e:
            logger.error(f"WebSocket连接异常: {e}")
        finally:
            self.is_connected = False
            self.ws = None

    def get_orderbook(self) -> Dict:
        """获取当前订单簿（同步方法，可在任何线程调用）"""
        return self.orderbook.get_orderbook()

    def get_best_prices(self) -> Tuple[Optional[float], Optional[float], Optional[float]]:
        """获取最优价格

        Returns:
            (best_bid, best_ask, mid_price)
        """
        ob = self.orderbook
        return (
            float(ob.best_bid) if ob.best_bid else None,
            float(ob.best_ask) if ob.best_ask else None,
            float(ob.mid_price) if ob.mid_price else None
        )

    def get_spread(self) -> float:
        """获取当前spread"""
        return self.orderbook.spread

    def is_ready(self) -> bool:
        """检查订单簿是否就绪"""
        return self.orderbook.is_synced and self.is_connected


class OrderBookManager:
    """订单簿管理器 - 支持REST和WebSocket两种模式"""

    def __init__(self, use_websocket: bool = True):
        self.use_websocket = use_websocket
        self.ws_orderbooks: Dict[str, WebSocketOrderBook] = {}
        self._session = None

    def get_or_create_ws(self, symbol: str, alpha_id: str = None) -> WebSocketOrderBook:
        """获取或创建WebSocket订单簿"""
        key = f"{symbol}_{alpha_id}" if alpha_id else symbol
        if key not in self.ws_orderbooks:
            ws_ob = WebSocketOrderBook(symbol, alpha_id)
            ws_ob.start()
            self.ws_orderbooks[key] = ws_ob
        return self.ws_orderbooks[key]

    def get_orderbook(self, symbol: str, alpha_id: str = None, session=None) -> Dict:
        """获取订单簿（自动选择WebSocket或REST）"""
        if self.use_websocket:
            ws_ob = self.get_or_create_ws(symbol, alpha_id)
            if ws_ob.is_ready():
                return ws_ob.get_orderbook()
            else:
                logger.debug("WebSocket未就绪，使用REST获取")

        # 使用REST API获取
        return self._get_orderbook_rest(symbol, alpha_id, session)

    def _get_orderbook_rest(self, symbol: str, alpha_id: str = None, session=None) -> Dict:
        """通过REST API获取订单簿"""
        import requests

        symbol_pair = f"ALPHA_{alpha_id}USDT" if alpha_id else f"{symbol}USDT"
        url = REST_SNAPSHOT_URL
        params = {'symbol': symbol_pair, 'limit': 20}

        try:
            if session:
                response = session.get(url, params=params, timeout=5)
            else:
                response = requests.get(url, params=params, timeout=5)

            if response.status_code == 200:
                result = response.json()
                if result.get('code') == '000000':
                    data = result.get('data', {})

                    bids = [(float(b[0]), float(b[1])) for b in data.get('bids', []) if len(b) >= 2]
                    asks = [(float(a[0]), float(a[1])) for a in data.get('asks', []) if len(a) >= 2]

                    bids = sorted(bids, key=lambda x: -x[0])
                    asks = sorted(asks, key=lambda x: x[0])

                    best_bid = bids[0][0] if bids else None

                    # 过滤异常低价的卖单（价格应高于买一价的95%）
                    if best_bid and asks:
                        min_valid_ask = best_bid * 0.95
                        valid_asks = [(p, q) for p, q in asks if p >= min_valid_ask]
                        if valid_asks:
                            asks = valid_asks

                    best_ask = asks[0][0] if asks else None
                    mid_price = (best_bid + best_ask) / 2 if best_bid and best_ask else None
                    spread = (best_ask - best_bid) / mid_price if mid_price else 0

                    return {
                        'best_bid': best_bid,
                        'best_ask': best_ask,
                        'mid_price': mid_price,
                        'spread': spread,
                        'bids': bids,
                        'asks': asks,
                        'is_synced': True,
                        'source': 'REST'
                    }
        except Exception as e:
            logger.error(f"REST获取订单簿失败: {e}")

        return None

    def stop_all(self):
        """停止所有WebSocket连接"""
        for ws_ob in self.ws_orderbooks.values():
            ws_ob.stop()
        self.ws_orderbooks.clear()


# 全局订单簿管理器
_orderbook_manager: Optional[OrderBookManager] = None


def get_orderbook_manager(use_websocket: bool = True) -> OrderBookManager:
    """获取全局订单簿管理器"""
    global _orderbook_manager
    if _orderbook_manager is None:
        _orderbook_manager = OrderBookManager(use_websocket)
    return _orderbook_manager
