# -*- coding: utf-8 -*-
"""
余额详情弹出窗口 - 优化版（使用Treeview）
"""
import customtkinter as ctk
from tkinter import ttk, messagebox
import tkinter as tk
from typing import Dict, List
import logging
from datetime import datetime
import os

logger = logging.getLogger(__name__)

# 字体大小配置
FONT_SIZE_SMALL = 12
FONT_SIZE_NORMAL = 14
FONT_SIZE_LARGE = 16
FONT_SIZE_TITLE = 18

class BalanceDetailsDialog:
    """余额详情弹出窗口 - 使用Treeview优化性能"""

    def __init__(self, parent, balance_results: Dict):
        self.parent = parent
        self.balance_results = balance_results

        # 筛选相关
        self.filter_token = None  # 筛选的币种
        self.filter_min_amount = None  # 最小数量
        self.filtered_results = {}

        # 创建弹出窗口
        self.dialog = ctk.CTkToplevel(parent)
        self.setup_window()
        self.create_widgets()
        self.display_results()

    def setup_window(self):
        """设置窗口属性"""
        self.dialog.title("用户余额详情")
        self.dialog.geometry("1200x800")
        self.dialog.minsize(1000, 600)

        # 居中显示
        self.dialog.transient(self.parent)
        self.dialog.grab_set()

        # 使窗口在最前面
        self.dialog.lift()
        self.dialog.focus()

    def create_widgets(self):
        """创建组件"""
        # 主框架
        self.main_frame = ctk.CTkFrame(self.dialog)
        self.main_frame.pack(fill="both", expand=True, padx=10, pady=10)

        # 标题框架
        title_frame = ctk.CTkFrame(self.main_frame)
        title_frame.pack(fill="x", padx=10, pady=(10, 5))

        title_label = ctk.CTkLabel(title_frame, text="用户余额详情",
                                 font=ctk.CTkFont(size=FONT_SIZE_TITLE, weight="bold"))
        title_label.pack(pady=10)

        # 筛选框架
        filter_frame = ctk.CTkFrame(self.main_frame)
        filter_frame.pack(fill="x", padx=10, pady=5)

        filter_title = ctk.CTkLabel(filter_frame, text="筛选条件:",
                                   font=ctk.CTkFont(size=FONT_SIZE_NORMAL, weight="bold"))
        filter_title.pack(side="left", padx=5)

        # 币种筛选
        ctk.CTkLabel(filter_frame, text="币种:").pack(side="left", padx=5)
        self.token_entry = ctk.CTkEntry(filter_frame, width=100, placeholder_text="如: CURD")
        self.token_entry.pack(side="left", padx=5)

        # 最小数量筛选
        ctk.CTkLabel(filter_frame, text="最小数量:").pack(side="left", padx=5)
        self.min_amount_entry = ctk.CTkEntry(filter_frame, width=100, placeholder_text="如: 2")
        self.min_amount_entry.pack(side="left", padx=5)

        # 筛选按钮
        self.filter_btn = ctk.CTkButton(filter_frame, text="应用筛选",
                                       command=self.apply_filter,
                                       width=100)
        self.filter_btn.pack(side="left", padx=5)

        # 清除筛选按钮
        self.clear_filter_btn = ctk.CTkButton(filter_frame, text="清除筛选",
                                             command=self.clear_filter,
                                             width=100)
        self.clear_filter_btn.pack(side="left", padx=5)

        # 统计信息框架
        stats_frame = ctk.CTkFrame(self.main_frame)
        stats_frame.pack(fill="x", padx=10, pady=5)

        self.stats_label = ctk.CTkLabel(stats_frame, text="",
                                       font=ctk.CTkFont(size=FONT_SIZE_NORMAL))
        self.stats_label.pack(pady=5)

        # Treeview 框架
        tree_frame = ctk.CTkFrame(self.main_frame)
        tree_frame.pack(fill="both", expand=True, padx=10, pady=5)

        # 创建 Treeview
        columns = ("username", "status", "usdt_balance", "alpha_tokens", "query_time")
        self.tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=20)

        # 定义列
        self.tree.heading("username", text="用户名")
        self.tree.heading("status", text="状态")
        self.tree.heading("usdt_balance", text="USDT总余额")
        self.tree.heading("alpha_tokens", text="Alpha代币")
        self.tree.heading("query_time", text="查询时间")

        # 设置列宽
        self.tree.column("username", width=150, anchor="center")
        self.tree.column("status", width=80, anchor="center")
        self.tree.column("usdt_balance", width=150, anchor="center")
        self.tree.column("alpha_tokens", width=300, anchor="w")
        self.tree.column("query_time", width=150, anchor="center")

        # 滚动条
        scrollbar_y = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        scrollbar_x = ttk.Scrollbar(tree_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scrollbar_y.set, xscrollcommand=scrollbar_x.set)

        # 布局
        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar_y.pack(side="right", fill="y")
        scrollbar_x.pack(side="bottom", fill="x")

        # 双击查看详情
        self.tree.bind("<Double-Button-1>", self.on_double_click)

        # 按钮框架
        button_frame = ctk.CTkFrame(self.main_frame)
        button_frame.pack(fill="x", padx=10, pady=(5, 10))

        # 导出低余额用户按钮
        export_low_btn = ctk.CTkButton(button_frame, text="📤 导出低余额用户",
                                      command=self.export_low_balance_users,
                                      font=ctk.CTkFont(size=FONT_SIZE_NORMAL),
                                      fg_color="#FF9500")
        export_low_btn.pack(side="left", padx=5, pady=5)

        # 导出所有按钮
        export_all_btn = ctk.CTkButton(button_frame, text="导出全部",
                                      command=self.export_all,
                                      font=ctk.CTkFont(size=FONT_SIZE_NORMAL))
        export_all_btn.pack(side="left", padx=5, pady=5)

        # 关闭按钮
        close_btn = ctk.CTkButton(button_frame, text="关闭",
                                 command=self.close_dialog,
                                 font=ctk.CTkFont(size=FONT_SIZE_NORMAL))
        close_btn.pack(side="right", padx=5, pady=5)

    def apply_filter(self):
        """应用筛选"""
        token = self.token_entry.get().strip().upper()
        min_amount_str = self.min_amount_entry.get().strip()

        self.filter_token = token if token else None

        if min_amount_str:
            try:
                self.filter_min_amount = float(min_amount_str)
            except ValueError:
                messagebox.showerror("错误", "最小数量必须是数字")
                return
        else:
            self.filter_min_amount = None

        self.display_results()

    def clear_filter(self):
        """清除筛选"""
        self.filter_token = None
        self.filter_min_amount = None
        self.token_entry.delete(0, 'end')
        self.min_amount_entry.delete(0, 'end')
        self.display_results()

    def display_results(self):
        """显示结果"""
        # 清空 Treeview
        for item in self.tree.get_children():
            self.tree.delete(item)

        # 应用筛选
        self.filtered_results = {}
        for username, result in self.balance_results.items():
            if not result.get('success'):
                # 失败的查询也显示
                self.filtered_results[username] = result
                continue

            balance_info = result.get('balance', {})

            # 检查筛选条件
            if self.filter_token or self.filter_min_amount is not None:
                # 获取所有余额数据
                usdt_info = balance_info.get('usdt', {})
                alpha_tokens = balance_info.get('alpha_tokens', [])
                usdt_balances = usdt_info.get('balances', {})

                # 检查USDT账户
                matched = False
                if self.filter_token:
                    # 检查USDT账户（如CURD）
                    for account_type, balance in usdt_balances.items():
                        if self.filter_token in account_type.upper():
                            if self.filter_min_amount is None or balance >= self.filter_min_amount:
                                matched = True
                                break

                    # 检查Alpha代币
                    if not matched:
                        for token in alpha_tokens:
                            if self.filter_token in token.get('symbol', '').upper():
                                amount = token.get('amount', 0)
                                if self.filter_min_amount is None or amount >= self.filter_min_amount:
                                    matched = True
                                    break
                else:
                    # 没有指定币种，检查所有余额
                    for balance in usdt_balances.values():
                        if balance >= self.filter_min_amount:
                            matched = True
                            break

                    if not matched:
                        for token in alpha_tokens:
                            if token.get('amount', 0) >= self.filter_min_amount:
                                matched = True
                                break

                if matched:
                    self.filtered_results[username] = result
            else:
                # 没有筛选条件，显示所有
                self.filtered_results[username] = result

        # 填充 Treeview
        for username, result in self.filtered_results.items():
            if result.get('success'):
                balance_info = result.get('balance', {})
                usdt_info = balance_info.get('usdt', {})
                alpha_tokens = balance_info.get('alpha_tokens', [])
                usdt_balances = usdt_info.get('balances', {})

                # USDT总余额
                total_usdt = sum(usdt_balances.values())

                # Alpha代币摘要
                alpha_summary = []
                for token in alpha_tokens[:3]:
                    symbol = token.get('symbol', 'UNKNOWN')
                    amount = token.get('amount', 0)
                    alpha_summary.append(f"{symbol}: {amount:.2f}")

                if len(alpha_tokens) > 3:
                    alpha_summary.append(f"...还有{len(alpha_tokens)-3}种")

                alpha_text = ", ".join(alpha_summary) if alpha_summary else "无"

                # 查询时间
                timestamp = usdt_info.get('timestamp', '')
                try:
                    dt = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
                    time_str = dt.strftime('%H:%M:%S')
                except:
                    time_str = '-'

                self.tree.insert("", "end", values=(
                    username,
                    "✓ 成功",
                    f"{total_usdt:.2f}",
                    alpha_text,
                    time_str
                ), tags=('success',))
            else:
                # 失败的查询
                error_msg = result.get('error', '未知错误')
                self.tree.insert("", "end", values=(
                    username,
                    "✗ 失败",
                    "-",
                    error_msg[:30],
                    "-"
                ), tags=('error',))

        # 设置行颜色
        self.tree.tag_configure('success', background='#e8f5e9')
        self.tree.tag_configure('error', background='#ffebee')

        # 更新统计信息
        total_users = len(self.balance_results)
        successful = sum(1 for r in self.balance_results.values() if r.get('success'))
        failed = total_users - successful
        filtered = len(self.filtered_results)

        filter_text = ""
        if self.filter_token or self.filter_min_amount:
            parts = []
            if self.filter_token:
                parts.append(f"币种={self.filter_token}")
            if self.filter_min_amount:
                parts.append(f"数量≥{self.filter_min_amount}")
            filter_text = f" | 筛选: {', '.join(parts)}"

        stats_text = f"总用户: {total_users} | 成功: {successful} | 失败: {failed} | 显示: {filtered}{filter_text}"
        self.stats_label.configure(text=stats_text)

    def on_double_click(self, event):
        """双击查看详情"""
        selection = self.tree.selection()
        if not selection:
            return

        item = selection[0]
        values = self.tree.item(item)['values']
        username = values[0]

        result = self.balance_results.get(username)
        if not result:
            return

        # 创建详情窗口
        detail_dialog = ctk.CTkToplevel(self.dialog)
        detail_dialog.title(f"{username} - 余额详情")
        detail_dialog.geometry("600x500")
        detail_dialog.transient(self.dialog)

        # 详情文本框
        text_frame = ctk.CTkFrame(detail_dialog)
        text_frame.pack(fill="both", expand=True, padx=10, pady=10)

        textbox = ctk.CTkTextbox(text_frame, font=ctk.CTkFont(size=12))
        textbox.pack(fill="both", expand=True)

        # 填充详情
        detail_text = f"用户: {username}\n\n"

        if result.get('success'):
            balance_info = result.get('balance', {})
            usdt_info = balance_info.get('usdt', {})
            alpha_tokens = balance_info.get('alpha_tokens', [])
            usdt_balances = usdt_info.get('balances', {})

            detail_text += "=" * 50 + "\n"
            detail_text += "USDT账户余额:\n"
            detail_text += "=" * 50 + "\n\n"

            total_usdt = 0
            for account_type, balance in usdt_balances.items():
                detail_text += f"{account_type}: {balance:.8f} USDT\n"
                total_usdt += balance

            detail_text += f"\n总计: {total_usdt:.8f} USDT\n"

            if alpha_tokens:
                detail_text += "\n" + "=" * 50 + "\n"
                detail_text += "Alpha钱包代币:\n"
                detail_text += "=" * 50 + "\n\n"

                for token in alpha_tokens:
                    symbol = token.get('symbol', 'UNKNOWN')
                    amount = token.get('amount', 0)
                    value_usd = token.get('value_usd', 0)

                    if value_usd > 0:
                        detail_text += f"{symbol}: {amount:.6f} (${value_usd:.2f})\n"
                    else:
                        detail_text += f"{symbol}: {amount:.6f}\n"
        else:
            detail_text += f"查询失败: {result.get('error', '未知错误')}"

        textbox.insert("1.0", detail_text)
        textbox.configure(state="disabled")

    def export_low_balance_users(self):
        """导出低余额用户"""
        # 弹出对话框让用户输入币种和阈值
        dialog = ctk.CTkToplevel(self.dialog)
        dialog.title("导出低余额用户")
        dialog.geometry("400x250")
        dialog.transient(self.dialog)
        dialog.grab_set()

        ctk.CTkLabel(dialog, text="币种（如CURD）:", font=ctk.CTkFont(size=14)).pack(pady=10)
        token_entry = ctk.CTkEntry(dialog, width=200)
        token_entry.pack(pady=5)

        ctk.CTkLabel(dialog, text="最大余额（少于此值）:", font=ctk.CTkFont(size=14)).pack(pady=10)
        threshold_entry = ctk.CTkEntry(dialog, width=200)
        threshold_entry.insert(0, "2")  # 默认2
        threshold_entry.pack(pady=5)

        def confirm_export():
            token = token_entry.get().strip().upper()
            threshold_str = threshold_entry.get().strip()

            if not token:
                messagebox.showerror("错误", "请输入币种")
                return

            try:
                threshold = float(threshold_str)
            except ValueError:
                messagebox.showerror("错误", "阈值必须是数字")
                return

            dialog.destroy()
            self._do_export_low_balance(token, threshold)

        ctk.CTkButton(dialog, text="确定导出", command=confirm_export).pack(pady=20)

    def _do_export_low_balance(self, token: str, threshold: float):
        """执行导出低余额用户"""
        try:
            # 筛选低余额用户
            low_balance_users = []

            for username, result in self.balance_results.items():
                if not result.get('success'):
                    continue

                balance_info = result.get('balance', {})
                usdt_info = balance_info.get('usdt', {})
                alpha_tokens = balance_info.get('alpha_tokens', [])
                usdt_balances = usdt_info.get('balances', {})

                # 检查USDT账户
                for account_type, balance in usdt_balances.items():
                    if token in account_type.upper() and balance < threshold:
                        low_balance_users.append((username, account_type, balance))
                        break

                # 检查Alpha代币
                if not low_balance_users or low_balance_users[-1][0] != username:
                    for t in alpha_tokens:
                        if token in t.get('symbol', '').upper():
                            amount = t.get('amount', 0)
                            if amount < threshold:
                                low_balance_users.append((username, t.get('symbol', ''), amount))
                            break

            if not low_balance_users:
                messagebox.showinfo("提示", f"没有{token}余额少于{threshold}的用户")
                return

            # 创建导出目录
            now = datetime.now()
            date_str = now.strftime('%Y-%m-%d')
            time_str = now.strftime('%H-%M-%S')

            base_dir = "每日余额查询记录"
            record_dir = os.path.join(base_dir, date_str)
            os.makedirs(record_dir, exist_ok=True)

            filename = f'{token}余额不足_{time_str}.txt'
            filepath = os.path.join(record_dir, filename)

            # 写入文件
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(f'{token}余额不足用户导出\n')
                f.write(f'导出时间: {now.strftime("%Y-%m-%d %H:%M:%S")}\n')
                f.write(f'筛选条件: {token} < {threshold}\n')
                f.write('=' * 60 + '\n\n')
                f.write(f'符合条件的用户数: {len(low_balance_users)}\n')
                f.write('\n' + '=' * 60 + '\n')
                f.write('用户列表（按余额从低到高排序）:\n')
                f.write('=' * 60 + '\n\n')

                # 排序
                sorted_users = sorted(low_balance_users, key=lambda x: x[2])

                for idx, (username, account_type, balance) in enumerate(sorted_users, 1):
                    f.write(f'{idx}. {username}\n')
                    f.write(f'   账户类型: {account_type}\n')
                    f.write(f'   当前余额: {balance:.8f}\n')
                    f.write(f'   距离阈值: 少 {threshold - balance:.8f}\n')
                    f.write('\n')

                f.write('=' * 60 + '\n')
                f.write('说明: 以上用户需要补充余额\n')
                f.write('=' * 60 + '\n')

            messagebox.showinfo("导出成功",
                              f"已导出到:\n{filepath}\n\n"
                              f"共筛选出 {len(low_balance_users)} 个用户")

        except Exception as e:
            logger.error(f"导出失败: {e}")
            messagebox.showerror("错误", f"导出失败: {str(e)}")

    def export_all(self):
        """导出所有余额数据"""
        try:
            now = datetime.now()
            date_str = now.strftime('%Y-%m-%d')
            time_str = now.strftime('%H-%M-%S')

            base_dir = "每日余额查询记录"
            record_dir = os.path.join(base_dir, date_str)
            os.makedirs(record_dir, exist_ok=True)

            filename = f'全部余额_{time_str}.txt'
            filepath = os.path.join(record_dir, filename)

            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(f'用户余额导出\n')
                f.write(f'导出时间: {now.strftime("%Y-%m-%d %H:%M:%S")}\n')
                f.write('=' * 60 + '\n\n')

                for username, result in self.balance_results.items():
                    f.write(f'用户: {username}\n')
                    f.write('-' * 60 + '\n')

                    if result.get('success'):
                        balance_info = result.get('balance', {})
                        usdt_info = balance_info.get('usdt', {})
                        alpha_tokens = balance_info.get('alpha_tokens', [])
                        usdt_balances = usdt_info.get('balances', {})

                        if usdt_balances:
                            f.write('USDT账户:\n')
                            total = 0
                            for account_type, balance in usdt_balances.items():
                                f.write(f'  {account_type}: {balance:.8f}\n')
                                total += balance
                            f.write(f'  总计: {total:.8f}\n\n')

                        if alpha_tokens:
                            f.write('Alpha代币:\n')
                            for token in alpha_tokens:
                                symbol = token.get('symbol', '')
                                amount = token.get('amount', 0)
                                value = token.get('value_usd', 0)
                                if value > 0:
                                    f.write(f'  {symbol}: {amount:.6f} (${value:.2f})\n')
                                else:
                                    f.write(f'  {symbol}: {amount:.6f}\n')
                    else:
                        f.write(f'查询失败: {result.get("error", "未知错误")}\n')

                    f.write('\n')

            messagebox.showinfo("导出成功", f"已导出到:\n{filepath}")

        except Exception as e:
            logger.error(f"导出失败: {e}")
            messagebox.showerror("错误", f"导出失败: {str(e)}")

    def close_dialog(self):
        """关闭对话框"""
        self.dialog.destroy()
