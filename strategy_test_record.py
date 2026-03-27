# -*- coding: utf-8 -*-
"""
策略测试记录系统
用于记录和分析不同交易策略的实际表现
"""
import json
import os
from datetime import datetime
from typing import List, Dict, Optional
import logging

logger = logging.getLogger(__name__)


class TradeRecord:
    """单笔交易记录"""

    def __init__(self, trade_id: int, strategy: str):
        self.trade_id = trade_id
        self.strategy = strategy
        self.timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # 买入信息
        self.buy_price = 0.0
        self.buy_quantity = 0.0
        self.buy_volume = 0.0  # USDT
        self.buy_order_id = ""
        self.buy_time = ""

        # 订单簿信息（下单时）
        self.orderbook_best_bid = 0.0
        self.orderbook_best_ask = 0.0
        self.orderbook_mid_price = 0.0
        self.orderbook_spread = 0.0

        # 卖出信息
        self.sell_price = 0.0
        self.sell_quantity = 0.0
        self.sell_volume = 0.0  # USDT
        self.sell_order_id = ""
        self.sell_time = ""

        # 盈亏信息
        self.profit = 0.0  # USDT
        self.profit_rate = 0.0  # 百分比
        self.is_win = False

        # 状态
        self.status = "pending"  # pending, buy_filled, sell_filled, completed, failed

    def set_buy_info(self, price: float, quantity: float, order_id: str):
        """设置买入信息"""
        self.buy_price = price
        self.buy_quantity = quantity
        self.buy_volume = price * quantity
        self.buy_order_id = order_id
        self.buy_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.status = "buy_filled"

    def set_orderbook_info(self, best_bid: float, best_ask: float):
        """设置订单簿信息"""
        self.orderbook_best_bid = best_bid
        self.orderbook_best_ask = best_ask
        self.orderbook_mid_price = (best_bid + best_ask) / 2
        self.orderbook_spread = (best_ask - best_bid) / self.orderbook_mid_price if self.orderbook_mid_price > 0 else 0

    def set_sell_info(self, price: float, quantity: float, order_id: str):
        """设置卖出信息"""
        self.sell_price = price
        self.sell_quantity = quantity
        self.sell_volume = price * quantity
        self.sell_order_id = order_id
        self.sell_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.status = "sell_filled"

        # 计算盈亏
        self.profit = self.sell_volume - self.buy_volume
        self.profit_rate = (self.profit / self.buy_volume * 100) if self.buy_volume > 0 else 0
        self.is_win = self.profit > 0
        self.status = "completed"

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "trade_id": self.trade_id,
            "strategy": self.strategy,
            "timestamp": self.timestamp,
            "buy": {
                "price": self.buy_price,
                "quantity": self.buy_quantity,
                "volume": round(self.buy_volume, 6),
                "order_id": self.buy_order_id,
                "time": self.buy_time
            },
            "orderbook": {
                "best_bid": self.orderbook_best_bid,
                "best_ask": self.orderbook_best_ask,
                "mid_price": self.orderbook_mid_price,
                "spread_pct": round(self.orderbook_spread * 100, 4)
            },
            "sell": {
                "price": self.sell_price,
                "quantity": self.sell_quantity,
                "volume": round(self.sell_volume, 6),
                "order_id": self.sell_order_id,
                "time": self.sell_time
            },
            "result": {
                "profit": round(self.profit, 6),
                "profit_rate_pct": round(self.profit_rate, 4),
                "is_win": self.is_win
            },
            "status": self.status
        }


class StrategyTestRecord:
    """策略测试记录"""

    def __init__(self, username: str, strategy: str, test_amount: float, target_volume: float):
        """
        Args:
            username: 用户名
            strategy: 策略名称 (orderbook_maker, win_rate, hybrid)
            test_amount: 测试金额 (USDT)
            target_volume: 目标交易量 (USDT)
        """
        self.username = username
        self.strategy = strategy
        self.test_amount = test_amount
        self.target_volume = target_volume

        self.start_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.end_time = ""
        self.status = "running"  # running, completed, stopped

        self.trades: List[TradeRecord] = []
        self.trade_count = 0

        # 统计数据
        self.total_buy_volume = 0.0
        self.total_sell_volume = 0.0
        self.total_volume = 0.0  # 买入+卖出
        self.total_profit = 0.0
        self.win_count = 0
        self.lose_count = 0

        # 记录文件路径
        self.record_dir = f"策略测试记录/{username}"
        os.makedirs(self.record_dir, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.record_file = f"{self.record_dir}/{strategy}_{timestamp}.json"

    def new_trade(self) -> TradeRecord:
        """创建新交易记录"""
        self.trade_count += 1
        trade = TradeRecord(self.trade_count, self.strategy)
        self.trades.append(trade)
        return trade

    def complete_trade(self, trade: TradeRecord):
        """完成交易记录"""
        if trade.status == "completed":
            self.total_buy_volume += trade.buy_volume
            self.total_sell_volume += trade.sell_volume
            self.total_volume = self.total_buy_volume + self.total_sell_volume
            self.total_profit += trade.profit

            if trade.is_win:
                self.win_count += 1
            else:
                self.lose_count += 1

            # 保存记录
            self.save()

            # 打印交易结果
            win_str = "✅赢" if trade.is_win else "❌亏"
            logger.info(f"📊 交易#{trade.trade_id} {win_str}: "
                       f"买{trade.buy_volume:.4f}U@{trade.buy_price:.6f} → "
                       f"卖{trade.sell_volume:.4f}U@{trade.sell_price:.6f} = "
                       f"{trade.profit:+.6f}U ({trade.profit_rate:+.4f}%)")

    def get_statistics(self) -> dict:
        """获取统计数据"""
        total_trades = self.win_count + self.lose_count
        win_rate = (self.win_count / total_trades * 100) if total_trades > 0 else 0
        avg_profit = self.total_profit / total_trades if total_trades > 0 else 0
        loss_rate = abs(self.total_profit / self.total_buy_volume * 100) if self.total_buy_volume > 0 else 0

        return {
            "strategy": self.strategy,
            "total_trades": total_trades,
            "win_count": self.win_count,
            "lose_count": self.lose_count,
            "win_rate_pct": round(win_rate, 2),
            "total_buy_volume": round(self.total_buy_volume, 4),
            "total_sell_volume": round(self.total_sell_volume, 4),
            "total_volume": round(self.total_volume, 4),
            "total_profit": round(self.total_profit, 6),
            "avg_profit_per_trade": round(avg_profit, 6),
            "loss_rate_pct": round(loss_rate, 4) if self.total_profit < 0 else 0,
            "profit_rate_pct": round(loss_rate, 4) if self.total_profit > 0 else 0
        }

    def print_summary(self):
        """打印汇总信息"""
        stats = self.get_statistics()
        logger.info("=" * 60)
        logger.info(f"📈 策略测试汇总 - {self.strategy}")
        logger.info("=" * 60)
        logger.info(f"总交易次数: {stats['total_trades']}")
        logger.info(f"胜利次数: {stats['win_count']}")
        logger.info(f"失败次数: {stats['lose_count']}")
        logger.info(f"胜率: {stats['win_rate_pct']}%")
        logger.info(f"总交易量: {stats['total_volume']:.4f} USDT")
        logger.info(f"总盈亏: {stats['total_profit']:+.6f} USDT")
        logger.info(f"平均每笔盈亏: {stats['avg_profit_per_trade']:+.6f} USDT")
        if stats['total_profit'] < 0:
            logger.info(f"磨损率: {stats['loss_rate_pct']}%")
        else:
            logger.info(f"盈利率: {stats['profit_rate_pct']}%")
        logger.info("=" * 60)

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "username": self.username,
            "strategy": self.strategy,
            "test_amount": self.test_amount,
            "target_volume": self.target_volume,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "status": self.status,
            "statistics": self.get_statistics(),
            "trades": [t.to_dict() for t in self.trades]
        }

    def save(self):
        """保存记录到文件"""
        try:
            with open(self.record_file, 'w', encoding='utf-8') as f:
                json.dump(self.to_dict(), f, indent=2, ensure_ascii=False)
        except Exception as e:
            logger.error(f"保存策略测试记录失败: {e}")

    def complete(self):
        """完成测试"""
        self.end_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.status = "completed"
        self.save()
        self.print_summary()


class StrategyTestManager:
    """策略测试管理器 - 支持同时测试多种策略"""

    def __init__(self, username: str):
        self.username = username
        self.active_tests: Dict[str, StrategyTestRecord] = {}

    def start_test(self, strategy: str, test_amount: float, target_volume: float) -> StrategyTestRecord:
        """开始一个策略测试"""
        record = StrategyTestRecord(username, strategy, test_amount, target_volume)
        self.active_tests[strategy] = record
        logger.info(f"🚀 开始策略测试: {strategy}, 测试金额={test_amount}U, 目标交易量={target_volume}U")
        return record

    def get_test(self, strategy: str) -> Optional[StrategyTestRecord]:
        """获取策略测试记录"""
        return self.active_tests.get(strategy)

    def stop_all_tests(self):
        """停止所有测试"""
        for strategy, record in self.active_tests.items():
            record.complete()
        self.active_tests.clear()

    def print_comparison(self):
        """打印策略对比"""
        if not self.active_tests:
            logger.info("没有活动的策略测试")
            return

        logger.info("=" * 70)
        logger.info("📊 策略对比汇总")
        logger.info("=" * 70)
        logger.info(f"{'策略':<20} {'交易次数':<10} {'胜率':<10} {'总盈亏':<15} {'磨损率':<10}")
        logger.info("-" * 70)

        for strategy, record in self.active_tests.items():
            stats = record.get_statistics()
            profit_str = f"{stats['total_profit']:+.4f}U"
            loss_str = f"{stats['loss_rate_pct']:.4f}%" if stats['total_profit'] < 0 else f"+{stats['profit_rate_pct']:.4f}%"
            logger.info(f"{strategy:<20} {stats['total_trades']:<10} {stats['win_rate_pct']:.2f}%{'':<5} {profit_str:<15} {loss_str:<10}")

        logger.info("=" * 70)
