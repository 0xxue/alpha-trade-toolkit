# -*- coding: utf-8 -*-
"""
Alpha订单监控面板
查询所有服务器上监控到的订单记录
支持日期范围查询、用户多选、树形展示
"""
import customtkinter as ctk
from tkinter import ttk, messagebox
from tkcalendar import DateEntry
import threading
import logging
from datetime import datetime, timedelta
from typing import Dict, List
from core.config_manager import ConfigManager
from core.server_manager import ServerManager
from gui.styles import COLORS
import json

logger = logging.getLogger(__name__)


class OrderMonitorPanel(ctk.CTkFrame):
    """订单监控面板"""

    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")
        self.parent = parent

        # 管理器
        self.config_manager = ConfigManager()
        self.server_manager = ServerManager()

        # 字体
        self.font_title = ("Microsoft YaHei UI", 16, "bold")
        self.font_normal = ("Microsoft YaHei UI", 12)
        self.font_small = ("Microsoft YaHei UI", 10)

        # 查询结果
        self.order_results = {}  # {username: {date: [订单列表]}}
        self.filtered_results = {}  # 过滤后的结果

        # 用户选择
        self.selected_users = set()  # 选中的用户集合
        self.user_checkboxes = {}  # 用户复选框状态

        # 分页
        self.current_page = 1
        self.page_size = 50  # 增加每页显示数量
        self.total_pages = 1

        # 创建UI
        self.create_widgets()

    def create_widgets(self):
        """创建界面组件"""
        # 标题栏
        title_frame = ctk.CTkFrame(self, fg_color=COLORS["surface"])
        title_frame.pack(fill="x", padx=10, pady=(10, 5))

        title_label = ctk.CTkLabel(
            title_frame,
            text="📊 Alpha订单监控",
            font=self.font_title
        )
        title_label.pack(side="left", padx=10, pady=10)

        # 刷新按钮
        refresh_btn = ctk.CTkButton(
            title_frame,
            text="🔄 刷新",
            command=self.start_query,
            font=self.font_normal,
            width=100,
            height=35
        )
        refresh_btn.pack(side="right", padx=10, pady=10)

        # 筛选栏
        filter_frame = ctk.CTkFrame(self, fg_color=COLORS["surface"])
        filter_frame.pack(fill="x", padx=10, pady=5)

        # 第一行：日期范围选择
        row1 = ctk.CTkFrame(filter_frame, fg_color="transparent")
        row1.pack(fill="x", padx=10, pady=5)

        # 起始日期
        ctk.CTkLabel(row1, text="起始日期:", font=self.font_normal).pack(side="left", padx=(0, 5))

        self.start_date_entry = DateEntry(
            row1,
            width=12,
            background='darkblue',
            foreground='white',
            borderwidth=2,
            date_pattern='yyyy-mm-dd',
            font=("Arial", 12)
        )
        self.start_date_entry.set_date(datetime.now() - timedelta(days=14))  # 默认最近15天
        self.start_date_entry.pack(side="left", padx=5)

        # 结束日期
        ctk.CTkLabel(row1, text="结束日期:", font=self.font_normal).pack(side="left", padx=(15, 5))

        self.end_date_entry = DateEntry(
            row1,
            width=12,
            background='darkblue',
            foreground='white',
            borderwidth=2,
            date_pattern='yyyy-mm-dd',
            font=("Arial", 12)
        )
        self.end_date_entry.set_date(datetime.now())  # 默认今天
        self.end_date_entry.pack(side="left", padx=5)

        # 快捷日期范围按钮
        ctk.CTkButton(
            row1,
            text="今天",
            command=lambda: self.set_date_range(0),
            width=60,
            height=30,
            font=self.font_small
        ).pack(side="left", padx=2)

        ctk.CTkButton(
            row1,
            text="最近7天",
            command=lambda: self.set_date_range(7),
            width=70,
            height=30,
            font=self.font_small
        ).pack(side="left", padx=2)

        ctk.CTkButton(
            row1,
            text="最近15天",
            command=lambda: self.set_date_range(15),
            width=80,
            height=30,
            font=self.font_small
        ).pack(side="left", padx=2)

        ctk.CTkButton(
            row1,
            text="最近30天",
            command=lambda: self.set_date_range(30),
            width=80,
            height=30,
            font=self.font_small
        ).pack(side="left", padx=2)

        # 第二行：筛选条件
        row2 = ctk.CTkFrame(filter_frame, fg_color="transparent")
        row2.pack(fill="x", padx=10, pady=5)

        # 用户名搜索
        ctk.CTkLabel(row2, text="用户名:", font=self.font_normal).pack(side="left", padx=(0, 5))
        self.search_entry = ctk.CTkEntry(
            row2,
            placeholder_text="输入用户名模糊搜索...",
            width=200,
            font=self.font_normal
        )
        self.search_entry.pack(side="left", padx=5)
        self.search_entry.bind("<KeyRelease>", lambda e: self.filter_results())

        # 代币筛选
        ctk.CTkLabel(row2, text="代币:", font=self.font_normal).pack(side="left", padx=(20, 5))
        self.symbol_entry = ctk.CTkEntry(
            row2,
            placeholder_text="输入代币名称...",
            width=150,
            font=self.font_normal
        )
        self.symbol_entry.pack(side="left", padx=5)
        self.symbol_entry.bind("<KeyRelease>", lambda e: self.filter_results())

        # 订单类型
        ctk.CTkLabel(row2, text="类型:", font=self.font_normal).pack(side="left", padx=(20, 5))
        self.type_var = ctk.StringVar(value="全部")
        self.type_combo = ctk.CTkComboBox(
            row2,
            values=["全部", "即时单", "限价单"],
            variable=self.type_var,
            command=lambda _: self.filter_results(),
            width=100,
            font=self.font_normal,
            state="readonly"
        )
        self.type_combo.pack(side="left", padx=5)

        # 用户选择栏
        user_select_frame = ctk.CTkFrame(self, fg_color=COLORS["surface"])
        user_select_frame.pack(fill="x", padx=10, pady=5)

        # 标题和全选按钮
        user_title_frame = ctk.CTkFrame(user_select_frame, fg_color="transparent")
        user_title_frame.pack(fill="x", padx=10, pady=5)

        ctk.CTkLabel(
            user_title_frame,
            text="👥 用户筛选:",
            font=self.font_normal
        ).pack(side="left", padx=(0, 10))

        self.select_all_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            user_title_frame,
            text="全选",
            variable=self.select_all_var,
            command=self.toggle_all_users,
            font=self.font_normal
        ).pack(side="left", padx=5)

        # 用户复选框区域（滚动）
        self.user_checkbox_frame = ctk.CTkScrollableFrame(
            user_select_frame,
            height=80,
            fg_color="transparent"
        )
        self.user_checkbox_frame.pack(fill="x", padx=10, pady=(0, 5))

        # 统计信息栏
        stats_frame = ctk.CTkFrame(self, fg_color=COLORS["surface"])
        stats_frame.pack(fill="x", padx=10, pady=5)

        self.stats_label = ctk.CTkLabel(
            stats_frame,
            text="📈 统计: 等待查询...",
            font=self.font_normal,
            anchor="w"
        )
        self.stats_label.pack(fill="x", padx=10, pady=8)

        # 订单列表（使用Treeview，性能好）
        list_frame = ctk.CTkFrame(self, fg_color=COLORS["surface"])
        list_frame.pack(fill="both", expand=True, padx=10, pady=5)

        # 创建Treeview（树形结构：用户 → 日期 → 订单）
        columns = ("信息", "时间", "类型", "代币", "数量", "价格", "金额(USD)", "状态")
        self.tree = ttk.Treeview(
            list_frame,
            columns=columns,
            show="tree headings",  # 显示树形结构和表头
            height=15
        )

        # 设置列
        column_widths = {
            "信息": 180,
            "时间": 150,
            "类型": 80,
            "代币": 100,
            "数量": 100,
            "价格": 100,
            "金额(USD)": 100,
            "状态": 80
        }

        for col in columns:
            self.tree.heading(col, text=col)
            self.tree.column(col, width=column_widths.get(col, 100), anchor="center")

        # 第一列左对齐（用于树形显示）
        self.tree.column("#0", width=0, stretch=False)  # 隐藏默认树列
        self.tree.column("信息", anchor="w")

        # 滚动条
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # 分页控制栏
        page_frame = ctk.CTkFrame(self, fg_color=COLORS["surface"])
        page_frame.pack(fill="x", padx=10, pady=(5, 10))

        # 左侧：每页显示数量
        left_frame = ctk.CTkFrame(page_frame, fg_color="transparent")
        left_frame.pack(side="left", padx=10, pady=8)

        ctk.CTkLabel(left_frame, text="每页显示:", font=self.font_small).pack(side="left", padx=(0, 5))

        self.page_size_var = ctk.StringVar(value="20")
        page_size_combo = ctk.CTkComboBox(
            left_frame,
            values=["10", "20", "50", "100"],
            variable=self.page_size_var,
            command=self.change_page_size,
            width=80,
            font=self.font_small,
            state="readonly"
        )
        page_size_combo.pack(side="left", padx=5)

        # 右侧：分页按钮
        right_frame = ctk.CTkFrame(page_frame, fg_color="transparent")
        right_frame.pack(side="right", padx=10, pady=8)

        self.page_info_label = ctk.CTkLabel(
            right_frame,
            text="第 1/1 页",
            font=self.font_small
        )
        self.page_info_label.pack(side="left", padx=10)

        ctk.CTkButton(
            right_frame,
            text="上一页",
            command=self.prev_page,
            width=80,
            height=30,
            font=self.font_small
        ).pack(side="left", padx=2)

        ctk.CTkButton(
            right_frame,
            text="下一页",
            command=self.next_page,
            width=80,
            height=30,
            font=self.font_small
        ).pack(side="left", padx=2)

    def set_date_range(self, days: int):
        """设置日期范围（最近N天）"""
        end_date = datetime.now()
        if days == 0:
            # 今天
            start_date = end_date
        else:
            # 最近N天
            start_date = end_date - timedelta(days=days - 1)

        self.start_date_entry.set_date(start_date)
        self.end_date_entry.set_date(end_date)

    def toggle_all_users(self):
        """切换全选/全不选"""
        select_all = self.select_all_var.get()
        for var in self.user_checkboxes.values():
            var.set(select_all)

        # 更新选中用户集合
        if select_all:
            self.selected_users = set(self.user_checkboxes.keys())
        else:
            self.selected_users.clear()

        # 重新筛选
        self.filter_results()

    def update_user_checkboxes(self):
        """更新用户复选框列表"""
        # 清空现有复选框
        for widget in self.user_checkbox_frame.winfo_children():
            widget.destroy()

        self.user_checkboxes.clear()
        self.selected_users.clear()

        # 获取所有用户
        all_usernames = sorted(self.order_results.keys())

        if not all_usernames:
            ctk.CTkLabel(
                self.user_checkbox_frame,
                text="(查询后显示用户列表)",
                font=self.font_small,
                text_color="gray"
            ).pack(side="left", padx=10)
            return

        # 创建复选框（每行显示多个）
        row_frame = ctk.CTkFrame(self.user_checkbox_frame, fg_color="transparent")
        row_frame.pack(fill="x")

        for idx, username in enumerate(all_usernames):
            var = ctk.BooleanVar(value=True)
            self.user_checkboxes[username] = var
            self.selected_users.add(username)

            cb = ctk.CTkCheckBox(
                row_frame,
                text=username,
                variable=var,
                command=self.on_user_checkbox_changed,
                font=self.font_small,
                width=120
            )
            cb.pack(side="left", padx=5, pady=2)

            # 每5个换行
            if (idx + 1) % 5 == 0 and idx < len(all_usernames) - 1:
                row_frame = ctk.CTkFrame(self.user_checkbox_frame, fg_color="transparent")
                row_frame.pack(fill="x")

    def on_user_checkbox_changed(self):
        """用户复选框变化时"""
        # 更新选中用户集合
        self.selected_users.clear()
        for username, var in self.user_checkboxes.items():
            if var.get():
                self.selected_users.add(username)

        # 更新全选状态
        if len(self.selected_users) == len(self.user_checkboxes):
            self.select_all_var.set(True)
        elif len(self.selected_users) == 0:
            self.select_all_var.set(False)

        # 重新筛选
        self.filter_results()

    def change_page_size(self, value):
        """改变每页显示数量"""
        self.page_size = int(value)
        self.current_page = 1
        self.display_current_page()

    def prev_page(self):
        """上一页"""
        if self.current_page > 1:
            self.current_page -= 1
            self.display_current_page()

    def next_page(self):
        """下一页"""
        if self.current_page < self.total_pages:
            self.current_page += 1
            self.display_current_page()

    def start_query(self):
        """开始查询（后台线程）"""
        # 获取日期范围
        start_date = self.start_date_entry.get_date()
        end_date = self.end_date_entry.get_date()

        # 转换为字符串
        start_date_str = start_date.strftime("%Y-%m-%d")
        end_date_str = end_date.strftime("%Y-%m-%d")

        # 验证日期范围
        if start_date > end_date:
            messagebox.showwarning("提示", "起始日期不能晚于结束日期")
            return

        # 计算天数
        days_diff = (end_date - start_date).days + 1
        if days_diff > 90:
            messagebox.showwarning("提示", "查询范围不能超过90天")
            return

        # 获取所有用户绑定
        bindings_dict = self.config_manager.user_bindings

        if not bindings_dict:
            messagebox.showinfo("提示", "未找到任何用户绑定")
            return

        # 更新状态
        self.stats_label.configure(
            text=f"📡 正在查询 {len(bindings_dict)} 个用户 {days_diff} 天的订单..."
        )

        # 启动后台线程查询
        thread = threading.Thread(
            target=self._query_thread,
            args=(bindings_dict, start_date_str, end_date_str),
            daemon=True
        )
        thread.start()

    def _query_thread(self, bindings_dict: dict, start_date: str, end_date: str):
        """查询线程 - 并发查询所有服务器的日期范围数据"""
        from concurrent.futures import ThreadPoolExecutor, as_completed

        self.order_results.clear()

        # 生成日期列表
        date_list = []
        current = datetime.strptime(start_date, "%Y-%m-%d")
        end = datetime.strptime(end_date, "%Y-%m-%d")

        while current <= end:
            date_list.append(current.strftime("%Y-%m-%d"))
            current += timedelta(days=1)

        # 计算总任务数
        total_tasks = len(bindings_dict) * len(date_list)
        completed = 0

        # 并发查询（最多20个并发）
        max_workers = min(20, total_tasks)

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            # 提交所有任务（用户 × 日期）
            future_to_info = {}
            for username, user_binding in bindings_dict.items():
                for query_date in date_list:
                    future = executor.submit(
                        self._query_user_orders_ssh,
                        username,
                        user_binding.server_info.ip,
                        query_date
                    )
                    future_to_info[future] = (username, query_date)

            # 收集结果
            for future in as_completed(future_to_info):
                username, query_date = future_to_info[future]
                try:
                    orders = future.result()
                    if orders:
                        # 构建数据结构：{username: {date: [orders]}}
                        if username not in self.order_results:
                            self.order_results[username] = {}
                        self.order_results[username][query_date] = orders

                    completed += 1

                    # 更新进度
                    self.parent.after(0, lambda c=completed, t=total_tasks:
                        self.stats_label.configure(text=f"📡 查询进度: {c}/{t}"))

                except Exception as e:
                    logger.error(f"查询用户 {username} 日期 {query_date} 订单失败: {e}")
                    completed += 1

        # 查询完成，显示结果
        self.parent.after(0, self.on_query_complete)

    def _query_user_orders_ssh(self, username: str, server_ip: str, query_date: str) -> List[Dict]:
        """通过SSH查询单个用户的订单"""
        try:
            # 订单文件路径
            order_file = f"/root/data/order_monitor/{query_date}/{username}_orders.json"

            # SSH命令：读取JSON文件
            command = f"cat {order_file} 2>/dev/null || echo '[]'"

            # 获取服务器信息
            server_info = None
            for server in self.config_manager.available_servers:
                if server.ip == server_ip:
                    server_info = server
                    break

            if not server_info:
                logger.warning(f"未找到服务器信息: {server_ip}")
                return []

            # 执行命令
            success, output, error = self.server_manager.execute_command(server_info, command)

            if success and output.strip():
                try:
                    orders = json.loads(output.strip())
                    if orders and isinstance(orders, list):
                        logger.debug(f"用户 {username} 查询到 {len(orders)} 条订单")
                        return orders
                except json.JSONDecodeError as e:
                    logger.warning(f"解析用户 {username} 订单JSON失败: {e}")
                    return []

            return []

        except Exception as e:
            logger.error(f"SSH查询用户 {username} 订单失败: {e}")
            return []

    def on_query_complete(self):
        """查询完成处理"""
        # 统计
        total_users = len(self.order_results)
        total_orders = 0
        for user_data in self.order_results.values():
            if isinstance(user_data, dict):
                # 新格式：{date: [orders]}
                for orders in user_data.values():
                    total_orders += len(orders)
            else:
                # 旧格式兼容：直接是订单列表
                total_orders += len(user_data)

        if total_orders == 0:
            self.stats_label.configure(text=f"📊 查询完成: 未找到任何订单记录")
            messagebox.showinfo("查询结果", "未找到任何订单记录\n\n提示：请确保监控程序已部署并运行")
            # 更新用户复选框（显示空状态）
            self.update_user_checkboxes()
            return

        # 更新用户复选框
        self.update_user_checkboxes()

        # 应用筛选
        self.filter_results()

    def filter_results(self):
        """筛选结果（支持用户选择和新数据结构）"""
        search_text = self.search_entry.get().strip().lower()
        symbol_text = self.symbol_entry.get().strip().upper()
        type_filter = self.type_var.get()

        self.filtered_results.clear()

        for username, user_data in self.order_results.items():
            # 用户复选框筛选
            if self.selected_users and username not in self.selected_users:
                continue

            # 用户名搜索筛选
            if search_text and search_text not in username.lower():
                continue

            # 处理新数据结构：{date: [orders]}
            if isinstance(user_data, dict):
                filtered_dates = {}
                for date, orders in user_data.items():
                    filtered_orders = []
                    for order in orders:
                        # 代币筛选
                        if symbol_text and symbol_text not in order.get('symbol', '').upper():
                            continue

                        # 类型筛选
                        if type_filter != "全部":
                            order_type = order.get('type', '')
                            if type_filter == "即时单" and order_type != "instant":
                                continue
                            if type_filter == "限价单" and order_type != "limit":
                                continue

                        filtered_orders.append(order)

                    if filtered_orders:
                        filtered_dates[date] = filtered_orders

                if filtered_dates:
                    self.filtered_results[username] = filtered_dates

            # 旧格式兼容：直接是订单列表
            else:
                filtered_orders = []
                for order in user_data:
                    if symbol_text and symbol_text not in order.get('symbol', '').upper():
                        continue
                    if type_filter != "全部":
                        order_type = order.get('type', '')
                        if type_filter == "即时单" and order_type != "instant":
                            continue
                        if type_filter == "限价单" and order_type != "limit":
                            continue
                    filtered_orders.append(order)

                if filtered_orders:
                    self.filtered_results[username] = filtered_orders

        # 更新统计
        total_users = len(self.filtered_results)
        total_orders = 0
        total_amount = 0.0

        for user_data in self.filtered_results.values():
            if isinstance(user_data, dict):
                # 新格式
                for orders in user_data.values():
                    total_orders += len(orders)
                    total_amount += sum(order.get('amount_usd', 0) for order in orders)
            else:
                # 旧格式
                total_orders += len(user_data)
                total_amount += sum(order.get('amount_usd', 0) for order in user_data)

        self.stats_label.configure(
            text=f"📊 统计: {total_users} 个用户 | {total_orders} 笔订单 | 总金额: ${total_amount:.2f}"
        )

        # 重置到第一页
        self.current_page = 1
        self.display_current_page()

    def display_current_page(self):
        """显示当前页（树形结构：用户 → 日期 → 订单）"""
        # 清空列表
        for item in self.tree.get_children():
            self.tree.delete(item)

        if not self.filtered_results:
            self.total_pages = 1
            self.page_info_label.configure(text="第 1/1 页 (共 0 条)")
            return

        # 按用户名排序
        sorted_users = sorted(self.filtered_results.items())

        # 计算总订单数（用于分页）
        total_orders = 0
        for user_data in self.filtered_results.values():
            if isinstance(user_data, dict):
                for orders in user_data.values():
                    total_orders += len(orders)
            else:
                total_orders += len(user_data)

        # 计算分页
        self.total_pages = (total_orders + self.page_size - 1) // self.page_size if total_orders > 0 else 1

        # 展平所有订单用于分页
        all_items = []  # [(username, date, order)]
        for username, user_data in sorted_users:
            if isinstance(user_data, dict):
                # 新格式：{date: [orders]}
                for date in sorted(user_data.keys()):
                    for order in user_data[date]:
                        all_items.append((username, date, order))
            else:
                # 旧格式：直接是订单列表
                for order in user_data:
                    all_items.append((username, None, order))

        # 当前页数据
        start_idx = (self.current_page - 1) * self.page_size
        end_idx = start_idx + self.page_size
        page_items = all_items[start_idx:end_idx]

        # 按用户和日期组织数据
        display_data = {}  # {username: {date: [orders]}}
        for username, date, order in page_items:
            if username not in display_data:
                display_data[username] = {}
            if date not in display_data[username]:
                display_data[username][date] = []
            display_data[username][date].append(order)

        # 显示树形结构
        for username in sorted(display_data.keys()):
            dates_dict = display_data[username]

            # 计算用户汇总
            user_total_orders = sum(len(orders) for orders in dates_dict.values())
            user_total_amount = sum(
                order.get('amount_usd', 0)
                for orders in dates_dict.values()
                for order in orders
            )

            # 插入用户节点（父节点）
            user_node = self.tree.insert(
                "",
                "end",
                text=username,
                values=(
                    f"👤 {username} (共{user_total_orders}笔)",
                    "",
                    "",
                    "",
                    "",
                    "",
                    f"${user_total_amount:.2f}",
                    ""
                ),
                tags=("user",)
            )

            # 按日期排序
            for date in sorted(dates_dict.keys(), reverse=True):  # 最新日期在前
                orders = dates_dict[date]

                # 计算日期汇总
                date_total_amount = sum(order.get('amount_usd', 0) for order in orders)

                # 插入日期节点（子节点）
                date_display = date if date else "未知日期"
                date_node = self.tree.insert(
                    user_node,
                    "end",
                    text=date_display,
                    values=(
                        f"  📅 {date_display} (共{len(orders)}笔)",
                        "",
                        "",
                        "",
                        "",
                        "",
                        f"${date_total_amount:.2f}",
                        ""
                    ),
                    tags=("date",)
                )

                # 插入订单节点（按时间戳排序）
                sorted_orders = sorted(orders, key=lambda x: x.get('timestamp', 0), reverse=True)
                for order in sorted_orders:
                    # 类型显示
                    type_text = "即时单" if order.get('type') == 'instant' else "限价单"

                    # 状态显示
                    status = order.get('status', '')
                    status_text = "成功" if status in ['success', 'FILLED'] else status

                    self.tree.insert(
                        date_node,
                        "end",
                        values=(
                            f"    {order.get('symbol', '')}",
                            order.get('time', ''),
                            type_text,
                            order.get('symbol', ''),
                            f"{order.get('quantity', 0):.4f}",
                            f"{order.get('price', 0):.6f}",
                            f"${order.get('amount_usd', 0):.2f}",
                            status_text
                        ),
                        tags=("order",)
                    )

        # 更新分页信息
        self.page_info_label.configure(text=f"第 {self.current_page}/{self.total_pages} 页 (共 {total_orders} 条)")
