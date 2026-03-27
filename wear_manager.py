# -*- coding: utf-8 -*-
"""
每日磨损管理器 - 服务器端版本
记录每个用户每日的初始余额、最终余额和磨损情况
"""
import json
import os
from datetime import datetime
from typing import Dict, Optional
import logging

logger = logging.getLogger(__name__)


class WearRecord:
    """磨损记录"""
    def __init__(self, username: str, trading_date: str = None):
        self.username = username
        self.trading_date = trading_date or datetime.now().strftime("%Y-%m-%d")
        self.start_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.end_time = ""

        # 余额记录（保留用于兼容旧数据）
        self.initial_balance = 0.0
        self.final_balance = 0.0
        self.daily_initial_balance = 0.0
        self.wear_amount = 0.0
        self.wear_percentage = 0.0

        # 新的磨损计算方式 - 基于实际交易
        self.buy_total_cost = 0.0  # 买入总成本 = Σ(买入数量 × 买入价格)
        self.sell_total_income = 0.0  # 卖出总收入 = Σ(卖出数量 × 卖出价格)
        self.buy_trades = []  # 买入记录: [{quantity, price, amount, time}]
        self.sell_trades = []  # 卖出记录: [{quantity, price, amount, time}]
        self.remaining_quantity = 0.0  # 剩余持仓数量
        self.remaining_value = 0.0  # 剩余持仓价值（按最后价格）

        # 交易统计
        self.total_volume = 0.0
        self.trade_cycles = 0
        self.trade_symbol = ""

        # 状态
        self.status = "trading"  # trading, completed
        self.notes = ""

    def add_buy_trade(self, quantity: float, price: float):
        """记录买入交易"""
        amount = quantity * price
        self.buy_total_cost += amount
        self.buy_trades.append({
            "quantity": quantity,
            "price": price,
            "amount": amount,
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        })

    def add_sell_trade(self, quantity: float, price: float):
        """记录卖出交易"""
        amount = quantity * price
        self.sell_total_income += amount
        self.sell_trades.append({
            "quantity": quantity,
            "price": price,
            "amount": amount,
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        })

    def set_remaining_position(self, quantity: float, current_price: float):
        """设置剩余持仓"""
        self.remaining_quantity = quantity
        self.remaining_value = quantity * current_price

    def calculate_wear(self):
        """计算磨损 - 只用配对的买卖交易计算，避免不匹配导致的统计错误"""
        # 只计算配对的交易（取买卖的最小笔数）
        min_len = min(len(self.buy_trades), len(self.sell_trades))

        if min_len > 0:
            # 配对交易的买入总成本
            paired_buy_cost = sum(self.buy_trades[i].get('amount', 0) for i in range(min_len))
            # 配对交易的卖出总收入
            paired_sell_income = sum(self.sell_trades[i].get('amount', 0) for i in range(min_len))

            # 磨损 = 配对卖出收入 - 配对买入成本 + 剩余持仓价值
            self.wear_amount = paired_sell_income - paired_buy_cost + self.remaining_value

            # 磨损百分比 = 磨损 / 配对买入成本
            if paired_buy_cost > 0:
                self.wear_percentage = (self.wear_amount / paired_buy_cost) * 100
            else:
                self.wear_percentage = 0.0
        else:
            # 没有配对交易
            self.wear_amount = self.remaining_value
            self.wear_percentage = 0.0

        # 同时也更新旧的余额方式（兼容）
        if not hasattr(self, 'daily_initial_balance') or self.daily_initial_balance == 0:
            self.daily_initial_balance = self.initial_balance

    def calculate_win_stats(self) -> dict:
        """计算胜率统计 - 逐笔配对计算盈亏"""
        wins = 0
        losses = 0
        total_profit = 0.0

        min_len = min(len(self.buy_trades), len(self.sell_trades))
        for i in range(min_len):
            buy_amt = self.buy_trades[i].get('amount', 0)
            sell_amt = self.sell_trades[i].get('amount', 0)
            profit = sell_amt - buy_amt
            total_profit += profit
            if profit >= 0:
                wins += 1
            else:
                losses += 1

        total_trades = wins + losses
        win_rate = (wins / total_trades * 100) if total_trades > 0 else 0.0

        return {
            "wins": wins,
            "losses": losses,
            "total_trades": total_trades,
            "win_rate": round(win_rate, 2),
            "total_profit": round(total_profit, 6)
        }

    def to_dict(self) -> dict:
        """转为字典"""
        # 计算胜率统计
        win_stats = self.calculate_win_stats()

        return {
            "username": self.username,
            "trading_date": self.trading_date,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "initial_balance": self.initial_balance,
            "final_balance": self.final_balance,
            "daily_initial_balance": self.daily_initial_balance,
            "wear_amount": self.wear_amount,
            "wear_percentage": self.wear_percentage,
            # 新字段
            "buy_total_cost": self.buy_total_cost,
            "sell_total_income": self.sell_total_income,
            "buy_trades": self.buy_trades,
            "sell_trades": self.sell_trades,
            "remaining_quantity": self.remaining_quantity,
            "remaining_value": self.remaining_value,
            # 交易统计
            "total_volume": self.total_volume,
            "trade_cycles": self.trade_cycles,
            "trade_symbol": self.trade_symbol,
            "status": self.status,
            "notes": self.notes,
            # 胜率统计
            "win_stats": win_stats
        }

    @staticmethod
    def from_dict(data: dict):
        """从字典创建"""
        record = WearRecord(data["username"], data["trading_date"])
        record.start_time = data.get("start_time", "")
        record.end_time = data.get("end_time", "")
        record.initial_balance = data.get("initial_balance", 0.0)
        record.final_balance = data.get("final_balance", 0.0)
        record.daily_initial_balance = data.get("daily_initial_balance", 0.0)
        record.wear_amount = data.get("wear_amount", 0.0)
        record.wear_percentage = data.get("wear_percentage", 0.0)
        # 新字段（兼容旧数据）
        record.buy_total_cost = data.get("buy_total_cost", 0.0)
        record.sell_total_income = data.get("sell_total_income", 0.0)
        record.buy_trades = data.get("buy_trades", [])
        record.sell_trades = data.get("sell_trades", [])
        record.remaining_quantity = data.get("remaining_quantity", 0.0)
        record.remaining_value = data.get("remaining_value", 0.0)
        # 交易统计
        record.total_volume = data.get("total_volume", 0.0)
        record.trade_cycles = data.get("trade_cycles", 0)
        record.trade_symbol = data.get("trade_symbol", "")
        record.status = data.get("status", "trading")
        record.notes = data.get("notes", "")
        return record


class WearManager:
    """磨损管理器"""

    def __init__(self, base_dir: str = "data/daily_wear"):
        self.base_dir = base_dir
        self.ensure_base_directory()

    def ensure_base_directory(self):
        """确保基础目录存在"""
        os.makedirs(self.base_dir, exist_ok=True)
        logger.debug(f"磨损记录目录: {self.base_dir}")  # 改为debug级别

    def get_date_directory(self, date: str = None) -> str:
        """获取指定日期的目录路径"""
        if date is None:
            date = datetime.now().strftime("%Y-%m-%d")

        date_dir = os.path.join(self.base_dir, date)
        os.makedirs(date_dir, exist_ok=True)
        return date_dir

    def get_user_file_path(self, username: str, date: str = None) -> str:
        """获取用户磨损记录文件路径"""
        date_dir = self.get_date_directory(date)
        return os.path.join(date_dir, f"{username}_wear.json")

    def start_trading_record(self, username: str, initial_balance: float,
                           symbol: str, date: str = None) -> bool:
        """开始交易记录"""
        logger.info(f"🔍 [wear_manager] start_trading_record被调用: username={username}, initial_balance={initial_balance}, symbol={symbol}, date={date}")
        try:
            if date is None:
                date = datetime.now().strftime("%Y-%m-%d")

            logger.info(f"🔍 [wear_manager] 使用日期: {date}")
            user_file = self.get_user_file_path(username, date)
            logger.info(f"🔍 [wear_manager] 用户文件路径: {user_file}")

            # 检查是否已有今日记录
            existing_record = None
            if os.path.exists(user_file):
                logger.info(f"🔍 [wear_manager] 文件已存在，尝试读取...")
                try:
                    with open(user_file, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                    existing_record = WearRecord.from_dict(data)
                    logger.info(f"🔍 [wear_manager] 读取到现有记录: status={existing_record.status}, cycles={existing_record.trade_cycles}")
                except Exception as e:
                    logger.warning(f"读取现有记录失败: {e}")
            else:
                logger.info(f"🔍 [wear_manager] 文件不存在，将创建新记录")

            if existing_record:
                # 今日已有记录 - 追加累计模式
                if existing_record.status == "completed":
                    logger.info(f"📊 用户 {username} 今日第{existing_record.trade_cycles + 1}次交易，追加累计模式")
                else:
                    logger.info(f"📊 用户 {username} 继续未完成的交易记录")

                # 继承已有记录，追加新交易
                record = existing_record
                record.status = "trading"  # 重新设置为交易中
                # 保留所有累计数据：buy_trades, sell_trades, buy_total_cost, sell_total_income
                # 保留 daily_initial_balance（第一次的初始余额）
            else:
                # 全新记录
                logger.info(f"🔍 [wear_manager] 创建全新WearRecord对象...")
                record = WearRecord(username, date)
                record.initial_balance = initial_balance
                record.daily_initial_balance = initial_balance
                record.trade_symbol = symbol
                logger.info(f"🔍 [wear_manager] WearRecord创建成功: status={record.status}")

            # 保存
            logger.info(f"🔍 [wear_manager] 准备保存到文件: {user_file}")
            with open(user_file, 'w', encoding='utf-8') as f:
                json.dump(record.to_dict(), f, indent=2, ensure_ascii=False)
            logger.info(f"🔍 [wear_manager] 文件保存成功！")

            logger.info(f"📊 开始记录用户 {username} 的交易磨损 (初始: {record.initial_balance:.2f}U)")
            return True

        except Exception as e:
            logger.error(f"开始磨损记录失败: {e}")
            import traceback
            logger.error(f"异常堆栈:\n{traceback.format_exc()}")
            return False

    def end_trading_record(self, username: str, final_balance: float,
                          volume: float = 0.0, cycles: int = 0,
                          date: str = None, notes: str = "") -> bool:
        """结束交易记录"""
        try:
            if date is None:
                date = datetime.now().strftime("%Y-%m-%d")

            user_file = self.get_user_file_path(username, date)

            if not os.path.exists(user_file):
                logger.error(f"用户 {username} 的磨损记录文件不存在")
                return False

            # 读取记录
            with open(user_file, 'r', encoding='utf-8') as f:
                data = json.load(f)

            record = WearRecord.from_dict(data)
            record.end_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            record.final_balance = final_balance
            record.total_volume += volume
            record.trade_cycles += cycles
            record.status = "completed"
            record.notes = notes

            # 计算磨损
            record.calculate_wear()

            # 保存
            with open(user_file, 'w', encoding='utf-8') as f:
                json.dump(record.to_dict(), f, indent=2, ensure_ascii=False)

            wear_emoji = "📉" if record.wear_amount < 0 else "📈"
            logger.info(f"📊 用户 {username} 磨损记录完成: {wear_emoji} {record.wear_amount:+.2f}U ({record.wear_percentage:+.2f}%)")

            return True

        except Exception as e:
            logger.error(f"结束磨损记录失败: {e}")
            return False

    def get_user_wear_record(self, username: str, date: str = None) -> Optional[WearRecord]:
        """获取用户磨损记录"""
        try:
            user_file = self.get_user_file_path(username, date)

            if not os.path.exists(user_file):
                return None

            with open(user_file, 'r', encoding='utf-8') as f:
                data = json.load(f)

            return WearRecord.from_dict(data)

        except Exception as e:
            logger.error(f"获取磨损记录失败: {e}")
            return None

    def get_user_wear_range(self, username: str, start_date: str, end_date: str) -> dict:
        """获取用户在日期范围内的磨损记录

        返回格式:
        {
            'username': 'xxx',
            'start_date': '2025-10-05',
            'end_date': '2025-10-10',
            'daily_records': {
                '2025-10-05': WearRecord对象,
                '2025-10-06': WearRecord对象,
                ...
            },
            'summary': {
                'total_buy_cost': 总买入成本,
                'total_sell_income': 总卖出收入,
                'total_remaining_value': 最后一天的剩余价值,
                'total_wear_amount': 总磨损,
                'total_wear_percentage': 总磨损率,
                'total_volume': 总交易量,
                'total_cycles': 总周期数,
                'days_count': 交易天数
            }
        }
        """
        from datetime import datetime, timedelta

        try:
            # 解析日期
            start = datetime.strptime(start_date, "%Y-%m-%d")
            end = datetime.strptime(end_date, "%Y-%m-%d")

            if start > end:
                start, end = end, start

            # 遍历日期范围，收集记录
            daily_records = {}
            current = start

            while current <= end:
                date_str = current.strftime("%Y-%m-%d")
                record = self.get_user_wear_record(username, date_str)

                if record and record.status == "completed":
                    daily_records[date_str] = record

                current += timedelta(days=1)

            # 计算汇总
            if not daily_records:
                return {
                    'username': username,
                    'start_date': start_date,
                    'end_date': end_date,
                    'daily_records': {},
                    'summary': None
                }

            total_buy_cost = sum(r.buy_total_cost for r in daily_records.values())
            total_sell_income = sum(r.sell_total_income for r in daily_records.values())
            total_volume = sum(r.total_volume for r in daily_records.values())
            total_cycles = sum(r.trade_cycles for r in daily_records.values())

            # 剩余价值：取最后一天的
            sorted_dates = sorted(daily_records.keys())
            last_record = daily_records[sorted_dates[-1]]
            total_remaining_value = last_record.remaining_value

            # 总磨损 = 总卖出收入 + 最后剩余价值 - 总买入成本
            total_wear_amount = total_sell_income + total_remaining_value - total_buy_cost
            total_wear_percentage = (total_wear_amount / total_buy_cost * 100) if total_buy_cost > 0 else 0.0

            summary = {
                'total_buy_cost': total_buy_cost,
                'total_sell_income': total_sell_income,
                'total_remaining_value': total_remaining_value,
                'total_wear_amount': total_wear_amount,
                'total_wear_percentage': total_wear_percentage,
                'total_volume': total_volume,
                'total_cycles': total_cycles,
                'days_count': len(daily_records)
            }

            return {
                'username': username,
                'start_date': start_date,
                'end_date': end_date,
                'daily_records': daily_records,
                'summary': summary
            }

        except Exception as e:
            logger.error(f"获取用户 {username} 日期范围磨损失败: {e}")
            return {
                'username': username,
                'start_date': start_date,
                'end_date': end_date,
                'daily_records': {},
                'summary': None
            }

    def get_daily_summary(self, date: str = None) -> dict:
        """获取每日汇总"""
        try:
            if date is None:
                date = datetime.now().strftime("%Y-%m-%d")

            date_dir = self.get_date_directory(date)

            # 统计所有用户记录
            total_users = 0
            total_initial = 0.0
            total_final = 0.0
            total_wear = 0.0
            total_volume = 0.0
            users_detail = []

            for filename in os.listdir(date_dir):
                if filename.endswith("_wear.json"):
                    file_path = os.path.join(date_dir, filename)
                    with open(file_path, 'r', encoding='utf-8') as f:
                        data = json.load(f)

                    record = WearRecord.from_dict(data)
                    if record.status == "completed":
                        total_users += 1
                        total_initial += record.daily_initial_balance
                        total_final += record.final_balance
                        total_wear += record.wear_amount
                        total_volume += record.total_volume
                        users_detail.append({
                            "username": record.username,
                            "wear_amount": record.wear_amount,
                            "wear_percentage": record.wear_percentage,
                            "volume": record.total_volume
                        })

            avg_wear_percentage = (total_wear / total_initial * 100) if total_initial > 0 else 0.0

            return {
                "date": date,
                "total_users": total_users,
                "total_initial_balance": total_initial,
                "total_final_balance": total_final,
                "total_wear_amount": total_wear,
                "average_wear_percentage": avg_wear_percentage,
                "total_volume": total_volume,
                "users_detail": users_detail
            }

        except Exception as e:
            logger.error(f"获取每日汇总失败: {e}")
            return {}


# 全局单例
_wear_manager = None

def get_wear_manager() -> WearManager:
    """获取全局磨损管理器"""
    global _wear_manager
    if _wear_manager is None:
        _wear_manager = WearManager()
    return _wear_manager