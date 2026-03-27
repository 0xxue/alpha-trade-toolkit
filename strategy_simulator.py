# -*- coding: utf-8 -*-
"""
交易策略模拟器
模拟不同策略的胜率和磨损情况
"""
import random
import requests
import json
from dataclasses import dataclass
from typing import List, Tuple
import time


@dataclass
class TradeResult:
    """单笔交易结果"""
    buy_price: float      # 买入价
    sell_price: float     # 卖出价
    quantity: float       # 数量
    buy_volume: float     # 买入金额 (USDT)
    sell_volume: float    # 卖出金额 (USDT)
    profit: float         # 盈亏金额
    profit_rate: float    # 盈亏比例
    is_win: bool          # 是否盈利


class OrderBook:
    """订单簿数据"""
    def __init__(self, bids: List[Tuple[float, float]], asks: List[Tuple[float, float]]):
        # bids: [(price, qty), ...] 买单，价格从高到低
        # asks: [(price, qty), ...] 卖单，价格从低到高
        self.bids = sorted(bids, key=lambda x: -x[0])  # 买单价格降序
        self.asks = sorted(asks, key=lambda x: x[0])   # 卖单价格升序

    @property
    def best_bid(self) -> float:
        """买一价（最高买价）"""
        return self.bids[0][0] if self.bids else 0

    @property
    def best_ask(self) -> float:
        """卖一价（最低卖价）"""
        return self.asks[0][0] if self.asks else 0

    @property
    def mid_price(self) -> float:
        """中间价"""
        return (self.best_bid + self.best_ask) / 2

    @property
    def spread(self) -> float:
        """买卖价差比例"""
        return (self.best_ask - self.best_bid) / self.mid_price

    def get_market_price(self) -> float:
        """模拟市价（中间价 + 随机波动）"""
        # 模拟真实市价在买一卖一之间波动
        return random.uniform(self.best_bid, self.best_ask)

    def simulate_price_movement(self, base_price: float, volatility: float = 0.001) -> float:
        """模拟价格波动

        Args:
            base_price: 基准价格
            volatility: 波动率 (默认0.1% = 万10)

        Returns:
            波动后的价格
        """
        # 价格随机波动，正态分布
        change = random.gauss(0, volatility)
        return base_price * (1 + change)


def fetch_orderbook(symbol: str = "ALPHA_486USDT") -> OrderBook:
    """从Binance获取订单簿数据"""
    url = f"https://www.binance.com/bapi/defi/v1/public/alpha-trade/fullDepth?symbol={symbol}&limit=100"

    try:
        response = requests.get(url, timeout=10)
        data = response.json()

        if data.get('success') and data.get('data'):
            bids = [(float(b[0]), float(b[1])) for b in data['data'].get('bids', [])]
            asks = [(float(a[0]), float(a[1])) for a in data['data'].get('asks', [])]

            # 过滤异常价格（卖单价格应该高于买单）
            if bids and asks:
                max_bid = max(b[0] for b in bids)
                # 只保留价格合理的卖单（高于最高买价）
                valid_asks = [(p, q) for p, q in asks if p > max_bid * 0.95]
                if valid_asks:
                    return OrderBook(bids, valid_asks)

            return OrderBook(bids, asks)
    except Exception as e:
        print(f"获取订单簿失败: {e}")

    return None


def create_mock_orderbook(base_price: float = 0.0167, spread_pct: float = 0.003) -> OrderBook:
    """创建模拟订单簿

    Args:
        base_price: 基准价格
        spread_pct: 买卖价差比例 (默认0.3%)
    """
    mid = base_price
    half_spread = spread_pct / 2

    # 生成买单 (价格从高到低)
    bids = []
    for i in range(50):
        price = mid * (1 - half_spread - i * 0.0001)
        qty = random.uniform(10000, 100000)
        bids.append((price, qty))

    # 生成卖单 (价格从低到高)
    asks = []
    for i in range(50):
        price = mid * (1 + half_spread + i * 0.0001)
        qty = random.uniform(10000, 100000)
        asks.append((price, qty))

    return OrderBook(bids, asks)


class TradingStrategy:
    """交易策略基类"""

    def __init__(self, name: str):
        self.name = name

    def calculate_buy_price(self, orderbook: OrderBook, market_price: float) -> float:
        """计算买入价格"""
        raise NotImplementedError

    def calculate_sell_price(self, orderbook: OrderBook, buy_price: float,
                            current_price: float) -> float:
        """计算卖出价格"""
        raise NotImplementedError

    def should_sell(self, buy_price: float, current_price: float,
                   elapsed_seconds: float) -> Tuple[bool, str]:
        """判断是否应该卖出

        Returns:
            (是否卖出, 原因)
        """
        raise NotImplementedError


class Strategy_MarketBased(TradingStrategy):
    """策略A: 市价+万一 (你现有的)"""

    def __init__(self, slippage: float = 0.0001):
        super().__init__(f"市价滑点(万{int(slippage*10000)})")
        self.slippage = slippage

    def calculate_buy_price(self, orderbook: OrderBook, market_price: float) -> float:
        return market_price * (1 + self.slippage)

    def calculate_sell_price(self, orderbook: OrderBook, buy_price: float,
                            current_price: float) -> float:
        return current_price * (1 - self.slippage)

    def should_sell(self, buy_price: float, current_price: float,
                   elapsed_seconds: float) -> Tuple[bool, str]:
        # 立即卖出
        return True, "立即卖出"


class Strategy_BuyPriceBased(TradingStrategy):
    """策略B: 基于买入价+万一"""

    def __init__(self, slippage: float = 0.0001):
        super().__init__(f"买入价基准(万{int(slippage*10000)})")
        self.slippage = slippage

    def calculate_buy_price(self, orderbook: OrderBook, market_price: float) -> float:
        return market_price * (1 + self.slippage)

    def calculate_sell_price(self, orderbook: OrderBook, buy_price: float,
                            current_price: float) -> float:
        return buy_price * (1 - self.slippage)

    def should_sell(self, buy_price: float, current_price: float,
                   elapsed_seconds: float) -> Tuple[bool, str]:
        return True, "立即卖出"


class Strategy_OrderbookMaker(TradingStrategy):
    """策略C: 订单簿做市策略 (买一买入，卖一卖出)"""

    def __init__(self):
        super().__init__("订单簿做市")
        self._cached_ask = None

    def calculate_buy_price(self, orderbook: OrderBook, market_price: float) -> float:
        # 在买一价挂单
        self._cached_ask = orderbook.best_ask
        return orderbook.best_bid

    def calculate_sell_price(self, orderbook: OrderBook, buy_price: float,
                            current_price: float) -> float:
        # 在卖一价挂单
        return self._cached_ask if self._cached_ask else orderbook.best_ask

    def should_sell(self, buy_price: float, current_price: float,
                   elapsed_seconds: float) -> Tuple[bool, str]:
        return True, "挂单成交"


class Strategy_WinRate(TradingStrategy):
    """策略D: 胜率策略 (小赚止盈，大亏止损)"""

    def __init__(self, take_profit: float = 0.0002, stop_loss: float = 0.001,
                 timeout: float = 60):
        super().__init__(f"胜率策略(止盈万{int(take_profit*10000)}/止损万{int(stop_loss*10000)})")
        self.take_profit = take_profit  # 止盈比例
        self.stop_loss = stop_loss      # 止损比例
        self.timeout = timeout          # 超时秒数

    def calculate_buy_price(self, orderbook: OrderBook, market_price: float) -> float:
        # 以卖一价买入 (吃单，确保成交)
        return orderbook.best_ask

    def calculate_sell_price(self, orderbook: OrderBook, buy_price: float,
                            current_price: float) -> float:
        # 根据当前价格决定
        profit_rate = (current_price - buy_price) / buy_price

        if profit_rate >= self.take_profit:
            # 触发止盈，以买一价卖出
            return orderbook.best_bid
        elif profit_rate <= -self.stop_loss:
            # 触发止损，以买一价卖出
            return orderbook.best_bid
        else:
            # 继续持有，返回目标价
            return buy_price * (1 + self.take_profit)

    def should_sell(self, buy_price: float, current_price: float,
                   elapsed_seconds: float) -> Tuple[bool, str]:
        profit_rate = (current_price - buy_price) / buy_price

        if profit_rate >= self.take_profit:
            return True, "止盈"
        elif profit_rate <= -self.stop_loss:
            return True, "止损"
        elif elapsed_seconds >= self.timeout:
            return True, "超时"
        else:
            return False, "持有"


class Strategy_MidPrice(TradingStrategy):
    """策略E: 中间价策略 (中间价买入，买入价+万1卖出)"""

    def __init__(self, profit_target: float = 0.0001):
        super().__init__(f"中间价+万{int(profit_target*10000)}")
        self.profit_target = profit_target

    def calculate_buy_price(self, orderbook: OrderBook, market_price: float) -> float:
        return orderbook.mid_price

    def calculate_sell_price(self, orderbook: OrderBook, buy_price: float,
                            current_price: float) -> float:
        return buy_price * (1 + self.profit_target)

    def should_sell(self, buy_price: float, current_price: float,
                   elapsed_seconds: float) -> Tuple[bool, str]:
        target = buy_price * (1 + self.profit_target)
        if current_price >= target:
            return True, "达到目标"
        elif elapsed_seconds >= 30:
            return True, "超时强制卖出"
        return False, "等待"


class TradingSimulator:
    """交易模拟器"""

    def __init__(self, strategy: TradingStrategy,
                 min_amount: float = 300,
                 max_amount: float = 400,
                 target_volume: float = 260000,
                 price_volatility: float = 0.0005):
        """
        Args:
            strategy: 交易策略
            min_amount: 最小买入金额 (USDT)
            max_amount: 最大买入金额 (USDT)
            target_volume: 目标交易量 (USDT)
            price_volatility: 价格波动率 (默认万5)
        """
        self.strategy = strategy
        self.min_amount = min_amount
        self.max_amount = max_amount
        self.target_volume = target_volume
        self.price_volatility = price_volatility

        self.trades: List[TradeResult] = []
        self.total_volume = 0

    def run_simulation(self, orderbook: OrderBook, verbose: bool = False) -> dict:
        """运行模拟

        Args:
            orderbook: 订单簿数据
            verbose: 是否打印详细信息
        """
        self.trades = []
        self.total_volume = 0

        initial_balance = 10000  # 假设初始资金 10000 USDT
        balance = initial_balance

        trade_count = 0

        while self.total_volume < self.target_volume and balance > self.min_amount:
            trade_count += 1

            # 随机买入金额
            buy_amount = random.uniform(self.min_amount, self.max_amount)
            buy_amount = min(buy_amount, balance)  # 不超过余额

            # 获取当前市价
            market_price = orderbook.get_market_price()

            # 计算买入价格
            buy_price = self.strategy.calculate_buy_price(orderbook, market_price)

            # 计算买入数量
            quantity = buy_amount / buy_price

            # 模拟价格波动 (等待卖出期间价格变化)
            # 对于胜率策略，模拟多次价格波动
            if isinstance(self.strategy, Strategy_WinRate):
                current_price = buy_price
                elapsed = 0
                sell_reason = ""

                # 模拟价格波动，每秒检查一次
                while elapsed < 60:
                    current_price = orderbook.simulate_price_movement(
                        current_price, self.price_volatility / 10
                    )
                    elapsed += 1

                    should_sell, reason = self.strategy.should_sell(
                        buy_price, current_price, elapsed
                    )
                    if should_sell:
                        sell_reason = reason
                        break

                # 更新订单簿模拟当前状态
                temp_orderbook = create_mock_orderbook(current_price, orderbook.spread)
                sell_price = self.strategy.calculate_sell_price(
                    temp_orderbook, buy_price, current_price
                )
            else:
                # 其他策略立即卖出
                current_price = orderbook.simulate_price_movement(
                    market_price, self.price_volatility
                )
                sell_price = self.strategy.calculate_sell_price(
                    orderbook, buy_price, current_price
                )

            # 计算卖出金额
            sell_amount = quantity * sell_price

            # 计算盈亏
            profit = sell_amount - buy_amount
            profit_rate = profit / buy_amount
            is_win = profit > 0

            # 更新余额
            balance += profit

            # 记录交易
            trade = TradeResult(
                buy_price=buy_price,
                sell_price=sell_price,
                quantity=quantity,
                buy_volume=buy_amount,
                sell_volume=sell_amount,
                profit=profit,
                profit_rate=profit_rate,
                is_win=is_win
            )
            self.trades.append(trade)

            # 累计交易量 (买入+卖出)
            self.total_volume += buy_amount + sell_amount

            if verbose and trade_count <= 10:
                print(f"  交易{trade_count}: 买{buy_price:.6f} 卖{sell_price:.6f} "
                      f"盈亏{profit:+.4f}U ({profit_rate*100:+.4f}%)")

        # 统计结果
        return self.get_statistics(initial_balance, balance)

    def get_statistics(self, initial_balance: float, final_balance: float) -> dict:
        """获取统计结果"""
        if not self.trades:
            return {}

        total_trades = len(self.trades)
        win_trades = sum(1 for t in self.trades if t.is_win)
        lose_trades = total_trades - win_trades

        total_profit = sum(t.profit for t in self.trades)
        total_buy_volume = sum(t.buy_volume for t in self.trades)

        win_profits = [t.profit for t in self.trades if t.is_win]
        lose_profits = [t.profit for t in self.trades if not t.is_win]

        avg_win = sum(win_profits) / len(win_profits) if win_profits else 0
        avg_lose = sum(lose_profits) / len(lose_profits) if lose_profits else 0

        return {
            "策略": self.strategy.name,
            "总交易次数": total_trades,
            "胜利次数": win_trades,
            "失败次数": lose_trades,
            "胜率": f"{win_trades/total_trades*100:.2f}%",
            "总交易量": f"{self.total_volume:.2f} USDT",
            "总盈亏": f"{total_profit:+.4f} USDT",
            "磨损率": f"{abs(total_profit)/total_buy_volume*100:.4f}%" if total_profit < 0 else f"+{total_profit/total_buy_volume*100:.4f}%",
            "平均每笔盈亏": f"{total_profit/total_trades:+.4f} USDT",
            "平均盈利": f"+{avg_win:.4f} USDT",
            "平均亏损": f"{avg_lose:.4f} USDT",
            "初始余额": f"{initial_balance:.2f} USDT",
            "最终余额": f"{final_balance:.2f} USDT",
            "收益率": f"{(final_balance-initial_balance)/initial_balance*100:+.4f}%"
        }


def main():
    print("=" * 70)
    print("Trading Strategy Simulator / 交易策略模拟器")
    print("=" * 70)
    print("Buy Amount: 300-400 USDT random")
    print("Target Volume: 260,000 USDT")
    print("Price Volatility: 0.05% (万5)")
    print("=" * 70)

    # 使用模拟订单簿（真实订单簿数据有异常）
    print("\nCreating simulated orderbook...")
    # 模拟真实的Alpha代币订单簿：买卖价差约0.2%
    orderbook = create_mock_orderbook(0.0167, 0.002)

    print(f"Best Bid (买一): {orderbook.best_bid:.6f}")
    print(f"Best Ask (卖一): {orderbook.best_ask:.6f}")
    print(f"Mid Price (中间价): {orderbook.mid_price:.6f}")
    print(f"Spread (价差): {orderbook.spread*100:.4f}%")

    # 定义要测试的策略
    strategies = [
        # 现有策略（对照组）
        Strategy_BuyPriceBased(0.0001),         # 买入价基准+万一 (你现有的)

        # 订单簿策略
        Strategy_OrderbookMaker(),              # 订单簿做市 (买一买，卖一卖)
        Strategy_MidPrice(0.0001),              # 中间价+万一
        Strategy_MidPrice(0.00005),             # 中间价+万0.5

        # 胜率策略 - 极小磨损版本
        Strategy_WinRate(0.00005, 0.0002, 60),  # 止盈万0.5, 止损万2
        Strategy_WinRate(0.0001, 0.0003, 60),   # 止盈万1, 止损万3
        Strategy_WinRate(0.0001, 0.0005, 60),   # 止盈万1, 止损万5
        Strategy_WinRate(0.00015, 0.0005, 60),  # 止盈万1.5, 止损万5
        Strategy_WinRate(0.0002, 0.0005, 60),   # 止盈万2, 止损万5
        Strategy_WinRate(0.0002, 0.001, 60),    # 止盈万2, 止损万10
    ]

    results = []

    for strategy in strategies:
        print(f"\n{'='*70}")
        print(f"测试策略: {strategy.name}")
        print("-" * 70)

        simulator = TradingSimulator(
            strategy=strategy,
            min_amount=300,
            max_amount=400,
            target_volume=260000,
            price_volatility=0.0005  # 万5波动
        )

        stats = simulator.run_simulation(orderbook, verbose=True)
        results.append(stats)

        print("\n统计结果:")
        for key, value in stats.items():
            print(f"  {key}: {value}")

    # 汇总对比
    print("\n" + "=" * 70)
    print("Strategy Comparison Summary")
    print("=" * 70)
    print(f"{'Strategy':<35} {'WinRate':<10} {'PnL Rate':<15} {'Total PnL':<15}")
    print("-" * 70)

    for r in results:
        strategy_name = r['策略']
        win_rate = r['胜率']
        pnl_rate = r['磨损率']
        total_pnl = r['总盈亏']
        print(f"{strategy_name:<35} {win_rate:<10} {pnl_rate:<15} {total_pnl:<15}")

    # 找出最佳策略
    print("\n" + "=" * 70)
    best = max(results, key=lambda x: float(x['总盈亏'].replace('+', '').replace(' USDT', '')))
    print(f"[BEST] Strategy: {best['策略']}")
    print(f"       Total PnL: {best['总盈亏']}")
    print(f"       PnL Rate: {best['磨损率']}")
    print(f"       Win Rate: {best['胜率']}")


if __name__ == "__main__":
    main()
