# -*- coding: utf-8 -*-
"""
订单监控管理面板
集成部署、启动、停止、查看监控功能
"""
import customtkinter as ctk
from tkinter import ttk, messagebox
import threading
import logging
import os
import json
from datetime import datetime, timedelta
from typing import Dict, List
from core.config_manager import ConfigManager
from core.server_manager import ServerManager

logger = logging.getLogger(__name__)

# 颜色定义
COLORS = {
    "surface": "#2b2b2b"
}


class MonitorManagerPanel(ctk.CTkFrame):
    """订单监控管理面板"""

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
        self.order_results = {}
        self.filtered_results = {}
        self.monitor_status = {}  # 监控状态缓存

        # 分页
        self.current_page = 1
        self.page_size = 20
        self.total_pages = 1

        # 选中的用户集合
        self.selected_users = set()

        # 创建UI
        self.create_widgets()

    def create_widgets(self):
        """创建界面组件"""
        # 标题栏
        title_frame = ctk.CTkFrame(self, fg_color=COLORS["surface"])
        title_frame.pack(fill="x", padx=10, pady=(10, 5))

        title_label = ctk.CTkLabel(
            title_frame,
            text="📊 订单监控管理中心",
            font=self.font_title
        )
        title_label.pack(side="left", padx=10, pady=10)

        # 操作按钮区
        action_frame = ctk.CTkFrame(self, fg_color=COLORS["surface"])
        action_frame.pack(fill="x", padx=10, pady=5)

        # 第一行：部署和控制按钮
        row1 = ctk.CTkFrame(action_frame, fg_color="transparent")
        row1.pack(fill="x", padx=10, pady=(10, 5))

        ctk.CTkButton(
            row1,
            text="📦 批量部署监控",
            command=self.deploy_monitor,
            font=self.font_normal,
            fg_color="#2196F3",
            width=150,
            height=40
        ).pack(side="left", padx=5)

        ctk.CTkButton(
            row1,
            text="▶️ 启动监控",
            command=self.start_monitor,
            font=self.font_normal,
            fg_color="#4CAF50",
            width=120,
            height=40
        ).pack(side="left", padx=5)

        ctk.CTkButton(
            row1,
            text="⏸️ 停止监控",
            command=self.stop_monitor,
            font=self.font_normal,
            fg_color="#F44336",
            width=120,
            height=40
        ).pack(side="left", padx=5)

        ctk.CTkButton(
            row1,
            text="🔄 查看监控状态",
            command=self.check_monitor_status,
            font=self.font_normal,
            fg_color="#FF9800",
            width=150,
            height=40
        ).pack(side="left", padx=5)

        ctk.CTkButton(
            row1,
            text="💾 保存订单记录",
            command=self.save_order_records,
            font=self.font_normal,
            fg_color="#9C27B0",
            width=150,
            height=40
        ).pack(side="left", padx=5)

        ctk.CTkButton(
            row1,
            text="📖 查看已保存记录",
            command=self.view_saved_records,
            font=self.font_normal,
            fg_color="#00BCD4",
            width=150,
            height=40
        ).pack(side="left", padx=5)

        ctk.CTkButton(
            row1,
            text="💰 查询余额快照",
            command=self.query_balance_snapshot,
            font=self.font_normal,
            fg_color="#FF5722",
            width=150,
            height=40
        ).pack(side="left", padx=5)

        # 进度条
        self.progress_bar = ctk.CTkProgressBar(row1)
        self.progress_bar.pack(side="right", padx=10, fill="x", expand=True)
        self.progress_bar.set(0)

        # 第二行：用户选择
        row2 = ctk.CTkFrame(action_frame, fg_color="transparent")
        row2.pack(fill="x", padx=10, pady=(5, 10))

        ctk.CTkLabel(row2, text="选择用户:", font=self.font_normal).pack(side="left", padx=(0, 10))

        ctk.CTkButton(
            row2,
            text="全选",
            command=self.select_all_users,
            width=80,
            height=30,
            font=self.font_small
        ).pack(side="left", padx=2)

        ctk.CTkButton(
            row2,
            text="全不选",
            command=self.select_none_users,
            width=80,
            height=30,
            font=self.font_small
        ).pack(side="left", padx=2)

        ctk.CTkButton(
            row2,
            text="反选",
            command=self.invert_selection,
            width=80,
            height=30,
            font=self.font_small
        ).pack(side="left", padx=2)

        # 状态标签
        self.status_label = ctk.CTkLabel(
            row2,
            text="",
            font=self.font_normal
        )
        self.status_label.pack(side="right", padx=10)

        # 用户列表和订单查询区域（左右分栏）
        main_content = ctk.CTkFrame(self, fg_color="transparent")
        main_content.pack(fill="both", expand=True, padx=10, pady=5)

        # 左侧：用户列表（30%宽度）
        left_frame = ctk.CTkFrame(main_content, fg_color=COLORS["surface"])
        left_frame.pack(side="left", fill="both", expand=False, padx=(0, 5), ipadx=200)

        # 用户列表标题和选中数量
        title_frame = ctk.CTkFrame(left_frame, fg_color="transparent")
        title_frame.pack(fill="x", pady=10, padx=10)

        ctk.CTkLabel(
            title_frame,
            text="📋 用户列表",
            font=self.font_normal
        ).pack(side="left")

        self.selected_count_label = ctk.CTkLabel(
            title_frame,
            text="(已选中: 0)",
            font=self.font_small,
            text_color="gray"
        )
        self.selected_count_label.pack(side="left", padx=5)

        # 用户搜索
        search_frame = ctk.CTkFrame(left_frame, fg_color="transparent")
        search_frame.pack(fill="x", padx=10, pady=5)

        self.user_search_entry = ctk.CTkEntry(
            search_frame,
            placeholder_text="搜索用户...",
            font=self.font_small
        )
        self.user_search_entry.pack(side="left", fill="x", expand=True, padx=(0, 5))
        self.user_search_entry.bind("<KeyRelease>", lambda e: self.filter_user_list())

        # 按钮组
        btn_group = ctk.CTkFrame(search_frame, fg_color="transparent")
        btn_group.pack(side="left")

        # 显示已选中按钮
        self.show_selected_btn = ctk.CTkButton(
            btn_group,
            text="已选中",
            command=self.show_selected_users,
            width=70,
            height=28,
            font=self.font_small,
            fg_color="#2196F3"
        )
        self.show_selected_btn.pack(side="left", padx=2)

        # 显示全部按钮
        self.show_all_btn = ctk.CTkButton(
            btn_group,
            text="全部",
            command=self.show_all_users,
            width=60,
            height=28,
            font=self.font_small,
            fg_color="#4CAF50"
        )
        self.show_all_btn.pack(side="left", padx=2)

        # 导入CSV按钮
        self.import_csv_btn = ctk.CTkButton(
            btn_group,
            text="导入",
            command=self.import_csv_and_select,
            width=60,
            height=28,
            font=self.font_small,
            fg_color="#FF9800"
        )
        self.import_csv_btn.pack(side="left", padx=2)

        # 用户Treeview (带勾选框)
        user_tree_frame = ctk.CTkFrame(left_frame, fg_color="transparent")
        user_tree_frame.pack(fill="both", expand=True, padx=10, pady=5)

        columns = ("selected", "用户名", "服务器", "状态")
        self.user_tree = ttk.Treeview(
            user_tree_frame,
            columns=columns,
            show="tree headings",
            height=20
        )

        # 设置列标题和宽度
        self.user_tree.heading("#0", text="")
        self.user_tree.heading("selected", text="")
        self.user_tree.heading("用户名", text="用户名")
        self.user_tree.heading("服务器", text="服务器")
        self.user_tree.heading("状态", text="状态")

        self.user_tree.column("#0", width=40, stretch=False)  # 勾选框列
        self.user_tree.column("selected", width=0, stretch=False)  # 隐藏列
        self.user_tree.column("用户名", width=100)
        self.user_tree.column("服务器", width=100)
        self.user_tree.column("状态", width=80)

        # 绑定点击事件
        self.user_tree.bind("<Button-1>", self.on_user_tree_click)

        user_scrollbar = ttk.Scrollbar(user_tree_frame, orient="vertical", command=self.user_tree.yview)
        self.user_tree.configure(yscrollcommand=user_scrollbar.set)

        self.user_tree.pack(side="left", fill="both", expand=True)
        user_scrollbar.pack(side="right", fill="y")

        # 加载用户列表
        self.load_user_list()

        # 右侧：订单查询区域（70%宽度）
        self.right_frame = ctk.CTkFrame(main_content, fg_color=COLORS["surface"])
        self.right_frame.pack(side="right", fill="both", expand=True, padx=(5, 0))

        # 创建查询界面
        self.create_query_interface()

    def create_query_interface(self):
        """创建订单查询界面（右侧面板）"""
        # 查询筛选区
        query_frame = ctk.CTkFrame(self.right_frame, fg_color="transparent")
        query_frame.pack(fill="x", padx=10, pady=10)

        # 第一行：日期和刷新
        qrow1 = ctk.CTkFrame(query_frame, fg_color="transparent")
        qrow1.pack(fill="x", pady=5)

        ctk.CTkLabel(qrow1, text="📅 时间范围:", font=self.font_normal).pack(side="left", padx=(0, 5))

        # 时间范围选择
        self.time_range_var = ctk.StringVar(value="今天")
        self.time_range_combo = ctk.CTkComboBox(
            qrow1,
            values=["今天", "昨天", "最近7天", "最近30天", "最近90天", "全部时间", "自定义日期"],
            variable=self.time_range_var,
            command=lambda _: self.on_time_range_change(),
            width=120,
            font=self.font_small,
            state="readonly"
        )
        self.time_range_combo.pack(side="left", padx=5)

        # 自定义日期输入框（默认隐藏）
        self.date_entry = ctk.CTkEntry(qrow1, placeholder_text="2025-10-06", width=120, font=self.font_small)
        self.date_entry.insert(0, datetime.now().strftime("%Y-%m-%d"))
        # 初始不显示

        ctk.CTkButton(
            qrow1,
            text="📥 导出CSV",
            command=self.export_orders_to_csv,
            font=self.font_normal,
            fg_color="#9C27B0",
            width=120,
            height=35
        ).pack(side="right", padx=5)

        ctk.CTkButton(
            qrow1,
            text="🔄 查询订单",
            command=self.query_orders,
            font=self.font_normal,
            fg_color="#4CAF50",
            width=120,
            height=35
        ).pack(side="right", padx=5)

        # 第二行：筛选条件
        qrow2 = ctk.CTkFrame(query_frame, fg_color="transparent")
        qrow2.pack(fill="x", pady=5)

        ctk.CTkLabel(qrow2, text="代币:", font=self.font_small).pack(side="left", padx=(0, 5))
        self.symbol_entry = ctk.CTkEntry(qrow2, placeholder_text="输入代币...", width=120, font=self.font_small)
        self.symbol_entry.pack(side="left", padx=5)
        self.symbol_entry.bind("<KeyRelease>", lambda e: self.filter_orders())

        ctk.CTkLabel(qrow2, text="市场:", font=self.font_small).pack(side="left", padx=(10, 5))
        self.market_var = ctk.StringVar(value="Alpha")
        self.market_combo = ctk.CTkComboBox(
            qrow2,
            values=["Alpha", "现货"],
            variable=self.market_var,
            command=lambda _: self.on_market_change(),
            width=80,
            font=self.font_small,
            state="readonly"
        )
        self.market_combo.pack(side="left", padx=5)

        ctk.CTkLabel(qrow2, text="类型:", font=self.font_small).pack(side="left", padx=(10, 5))
        self.type_var = ctk.StringVar(value="全部")
        self.type_combo = ctk.CTkComboBox(
            qrow2,
            values=["全部", "即时单", "限价单"],
            variable=self.type_var,
            command=lambda _: self.filter_orders(),
            width=100,
            font=self.font_small,
            state="readonly"
        )
        self.type_combo.pack(side="left", padx=5)

        # 统计信息
        self.stats_label = ctk.CTkLabel(
            qrow2,
            text="📊 等待查询...",
            font=self.font_small,
            anchor="e"
        )
        self.stats_label.pack(side="right", padx=10)

        # 订单列表
        order_list_frame = ctk.CTkFrame(self.right_frame, fg_color="transparent")
        order_list_frame.pack(fill="both", expand=True, padx=10, pady=5)

        columns = ("用户", "时间", "类型", "代币", "数量", "价格", "金额(USD)", "状态")
        self.order_tree = ttk.Treeview(order_list_frame, columns=columns, show="headings", height=15)

        column_widths = {"用户": 100, "时间": 140, "类型": 70, "代币": 90, "数量": 90, "价格": 90, "金额(USD)": 90, "状态": 70}
        for col in columns:
            self.order_tree.heading(col, text=col)
            self.order_tree.column(col, width=column_widths.get(col, 80), anchor="center")

        order_scrollbar = ttk.Scrollbar(order_list_frame, orient="vertical", command=self.order_tree.yview)
        self.order_tree.configure(yscrollcommand=order_scrollbar.set)

        self.order_tree.pack(side="left", fill="both", expand=True)
        order_scrollbar.pack(side="right", fill="y")

        # 分页控制
        page_frame = ctk.CTkFrame(self.right_frame, fg_color="transparent")
        page_frame.pack(fill="x", padx=10, pady=(5, 10))

        left_page = ctk.CTkFrame(page_frame, fg_color="transparent")
        left_page.pack(side="left")

        ctk.CTkLabel(left_page, text="每页:", font=self.font_small).pack(side="left", padx=(0, 5))
        self.page_size_var = ctk.StringVar(value="20")
        ctk.CTkComboBox(
            left_page,
            values=["10", "20", "50", "100"],
            variable=self.page_size_var,
            command=self.change_page_size,
            width=80,
            font=self.font_small,
            state="readonly"
        ).pack(side="left")

        right_page = ctk.CTkFrame(page_frame, fg_color="transparent")
        right_page.pack(side="right")

        self.page_info_label = ctk.CTkLabel(right_page, text="第 1/1 页", font=self.font_small)
        self.page_info_label.pack(side="left", padx=10)

        ctk.CTkButton(right_page, text="上一页", command=self.prev_page, width=80, height=28, font=self.font_small).pack(side="left", padx=2)
        ctk.CTkButton(right_page, text="下一页", command=self.next_page, width=80, height=28, font=self.font_small).pack(side="left", padx=2)

    def load_user_list(self):
        """加载用户列表"""
        self.user_tree.delete(*self.user_tree.get_children())

        bindings = self.config_manager.bindings
        for username, binding in bindings.items():
            server_ip = binding.server_info.ip if binding.server_info else "未绑定"
            # 检查是否已选中
            checkbox = "☑" if username in self.selected_users else "☐"
            selected_mark = "✓" if username in self.selected_users else ""
            self.user_tree.insert("", "end", text=checkbox, values=(selected_mark, username, server_ip, "未知"), tags=(username,))

    def filter_user_list(self):
        """过滤用户列表"""
        search_text = self.user_search_entry.get().strip().lower()
        self.user_tree.delete(*self.user_tree.get_children())

        bindings = self.config_manager.bindings
        for username, binding in bindings.items():
            if search_text and search_text not in username.lower():
                continue

            server_ip = binding.server_info.ip if binding.server_info else "未绑定"
            status = self.monitor_status.get(username, "未知")
            # 检查是否已选中
            checkbox = "☑" if username in self.selected_users else "☐"
            selected_mark = "✓" if username in self.selected_users else ""
            self.user_tree.insert("", "end", text=checkbox, values=(selected_mark, username, server_ip, status), tags=(username,))

        # 更新选中数量显示
        self.update_selected_count()

    def show_selected_users(self):
        """只显示已选中的用户"""
        # 清空搜索框
        self.user_search_entry.delete(0, "end")

        self.user_tree.delete(*self.user_tree.get_children())

        bindings = self.config_manager.bindings
        for username in self.selected_users:
            if username in bindings:
                binding = bindings[username]
                server_ip = binding.server_info.ip if binding.server_info else "未绑定"
                status = self.monitor_status.get(username, "未知")
                self.user_tree.insert("", "end", text="☑", values=("✓", username, server_ip, status), tags=(username,))

    def show_all_users(self):
        """显示所有用户（恢复全部显示）"""
        # 清空搜索框
        self.user_search_entry.delete(0, "end")
        # 重新加载所有用户
        self.load_user_list()

    def import_csv_and_select(self):
        """导入CSV文件并根据IP匹配选中用户"""
        from tkinter import filedialog
        import csv

        # 选择CSV文件
        file_path = filedialog.askopenfilename(
            title="选择CSV文件",
            filetypes=[("CSV文件", "*.csv"), ("所有文件", "*.*")]
        )

        if not file_path:
            return

        try:
            # 读取CSV文件，提取IP地址
            imported_ips = set()
            with open(file_path, 'r', encoding='utf-8-sig') as f:  # utf-8-sig处理BOM
                reader = csv.DictReader(f)
                for row in reader:
                    # 从QR扫码网址提取IP，格式: http://YOUR_SERVER_IP:5001
                    qr_url = row.get('QR扫码网址', '')
                    if qr_url:
                        # 提取IP地址
                        # http://YOUR_SERVER_IP:5001 -> YOUR_SERVER_IP
                        try:
                            ip = qr_url.split('//')[1].split(':')[0]
                            imported_ips.add(ip)
                        except:
                            pass

            if not imported_ips:
                messagebox.showwarning("提示", "CSV文件中没有找到有效的IP地址")
                return

            # 根据IP匹配用户并选中
            matched_count = 0
            bindings = self.config_manager.bindings
            for username, binding in bindings.items():
                if binding.server_info and binding.server_info.ip in imported_ips:
                    self.selected_users.add(username)
                    matched_count += 1

            # 刷新显示
            self.load_user_list()

            messagebox.showinfo(
                "导入完成",
                f"成功导入 {len(imported_ips)} 个IP地址\n"
                f"匹配到 {matched_count} 个用户并已选中"
            )

        except Exception as e:
            messagebox.showerror("导入失败", f"读取CSV文件失败:\n{str(e)}")
            logger.error(f"导入CSV失败: {e}")

    def update_selected_count(self):
        """更新选中用户数量显示"""
        count = len(self.selected_users)
        self.selected_count_label.configure(text=f"(已选中: {count})")

    def get_selected_users(self) -> List[str]:
        """获取选中的用户(返回勾选框选中的用户)"""
        return list(self.selected_users)

    def select_all_users(self):
        """全选用户"""
        for item in self.user_tree.get_children():
            values = self.user_tree.item(item)['values']
            username = values[1]  # 用户名在第2列
            self.selected_users.add(username)
            self.user_tree.set(item, "selected", "✓")
            self.user_tree.item(item, text="☑")
        self.update_selected_count()

    def select_none_users(self):
        """全不选"""
        self.selected_users.clear()
        for item in self.user_tree.get_children():
            self.user_tree.set(item, "selected", "")
            self.user_tree.item(item, text="☐")
        self.update_selected_count()

    def invert_selection(self):
        """反选"""
        for item in self.user_tree.get_children():
            values = self.user_tree.item(item)['values']
            username = values[1]  # 用户名在第2列

            if username in self.selected_users:
                self.selected_users.remove(username)
                self.user_tree.set(item, "selected", "")
                self.user_tree.item(item, text="☐")
            else:
                self.selected_users.add(username)
                self.user_tree.set(item, "selected", "✓")
                self.user_tree.item(item, text="☑")
        self.update_selected_count()

    def on_user_tree_click(self, event):
        """处理用户列表点击事件"""
        region = self.user_tree.identify("region", event.x, event.y)
        if region == "tree":
            item = self.user_tree.identify_row(event.y)
            if item:
                # 获取用户名
                values = self.user_tree.item(item, "values")
                username = values[1]  # 用户名在第2列

                # 切换选中状态
                if username in self.selected_users:
                    self.selected_users.remove(username)
                    self.user_tree.set(item, "selected", "")
                    self.user_tree.item(item, text="☐")
                else:
                    self.selected_users.add(username)
                    self.user_tree.set(item, "selected", "✓")
                    self.user_tree.item(item, text="☑")
                self.update_selected_count()

    def set_date(self, days_offset: int):
        """设置日期"""
        target_date = datetime.now() + timedelta(days=days_offset)
        self.date_entry.delete(0, "end")
        self.date_entry.insert(0, target_date.strftime("%Y-%m-%d"))

    def on_market_change(self):
        """市场类型改变"""
        market = self.market_var.get()
        if market == "现货":
            # 现货不区分即时单/限价单
            self.type_combo.configure(state="disabled")
            self.type_var.set("全部")
        else:
            # Alpha可以筛选
            self.type_combo.configure(state="readonly")

    def on_time_range_change(self):
        """时间范围改变"""
        time_range = self.time_range_var.get()
        if time_range == "自定义日期":
            # 显示日期输入框
            self.date_entry.pack(side="left", padx=5)
        else:
            # 隐藏日期输入框
            self.date_entry.pack_forget()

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

    def deploy_monitor(self):
        """部署监控程序"""
        selected_users = self.get_selected_users()
        if not selected_users:
            messagebox.showwarning("提示", "请至少选择一个用户")
            return

        if not messagebox.askyesno("确认部署", f"确定要部署监控程序到 {len(selected_users)} 个用户吗？"):
            return

        def deploy_thread():
            from concurrent.futures import ThreadPoolExecutor, as_completed

            self.status_label.configure(text="正在部署...")
            self.progress_bar.set(0)

            monitor_script = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                                         "alpha_order_monitor.py")

            if not os.path.exists(monitor_script):
                self.parent.after(0, lambda: messagebox.showerror("错误", f"监控脚本不存在:\n{monitor_script}"))
                return

            success_count = 0
            failed_count = 0
            total = len(selected_users)
            completed = 0

            def deploy_single(username):
                try:
                    user_binding = self.config_manager.get_user_binding(username)
                    if not user_binding:
                        return False, "未绑定服务器"

                    result = self.server_manager.deploy_user_file(
                        user_binding.server_info, "alpha_order_monitor", monitor_script, "/root/")

                    if not result.success:
                        return False, result.error_message

                    self.server_manager.execute_command(user_binding.server_info, "mkdir -p /root/data/order_monitor")
                    self.server_manager.execute_command(user_binding.server_info, "chmod +x /root/alpha_order_monitor.py")
                    return True, "成功"
                except Exception as e:
                    return False, str(e)

            with ThreadPoolExecutor(max_workers=min(20, total)) as executor:
                future_to_user = {executor.submit(deploy_single, u): u for u in selected_users}

                for future in as_completed(future_to_user):
                    username = future_to_user[future]
                    success, msg = future.result()

                    if success:
                        success_count += 1
                    else:
                        failed_count += 1
                        logger.error(f"部署失败 {username}: {msg}")

                    completed += 1
                    self.parent.after(0, lambda p=completed/total: self.progress_bar.set(p))
                    self.parent.after(0, lambda c=completed, t=total:
                        self.status_label.configure(text=f"部署: {c}/{t}"))

            self.parent.after(0, lambda: self.progress_bar.set(1))
            self.parent.after(0, lambda: self.status_label.configure(text=f"部署完成: ✅{success_count} ❌{failed_count}"))
            self.parent.after(0, lambda: messagebox.showinfo("完成", f"部署完成!\n成功: {success_count}\n失败: {failed_count}"))

        threading.Thread(target=deploy_thread, daemon=True).start()

    def start_monitor(self):
        """启动监控"""
        selected_users = self.get_selected_users()
        if not selected_users:
            messagebox.showwarning("提示", "请至少选择一个用户")
            return

        if not messagebox.askyesno("确认启动", f"确定要启动 {len(selected_users)} 个用户的监控吗？"):
            return

        def start_thread():
            from concurrent.futures import ThreadPoolExecutor, as_completed

            self.status_label.configure(text="正在启动...")
            self.progress_bar.set(0)

            success_count = 0
            failed_count = 0
            total = len(selected_users)
            completed = 0

            def start_single(username):
                try:
                    user_binding = self.config_manager.get_user_binding(username)
                    if not user_binding:
                        return False

                    server_info = user_binding.server_info
                    self.server_manager.execute_command(server_info, f"screen -S order_monitor_{username} -X quit 2>/dev/null; true")

                    start_cmd = f"cd /root && screen -dmS order_monitor_{username} python3 alpha_order_monitor.py {username} --interval 30"
                    success, _, _ = self.server_manager.execute_command(server_info, start_cmd)

                    if success:
                        check_cmd = f"screen -ls | grep order_monitor_{username}"
                        success, output, _ = self.server_manager.execute_command(server_info, check_cmd)
                        return success and output.strip()

                    return False
                except Exception as e:
                    logger.error(f"启动失败 {username}: {e}")
                    return False

            with ThreadPoolExecutor(max_workers=min(20, total)) as executor:
                future_to_user = {executor.submit(start_single, u): u for u in selected_users}

                for future in as_completed(future_to_user):
                    username = future_to_user[future]
                    if future.result():
                        success_count += 1
                        self.monitor_status[username] = "运行中"
                    else:
                        failed_count += 1
                        self.monitor_status[username] = "启动失败"

                    completed += 1
                    self.parent.after(0, lambda p=completed/total: self.progress_bar.set(p))
                    self.parent.after(0, lambda c=completed, t=total:
                        self.status_label.configure(text=f"启动: {c}/{t}"))

            self.parent.after(0, lambda: self.progress_bar.set(1))
            self.parent.after(0, lambda: self.status_label.configure(text=f"启动完成: ✅{success_count} ❌{failed_count}"))
            self.parent.after(0, lambda: messagebox.showinfo("完成", f"启动完成!\n成功: {success_count}\n失败: {failed_count}"))
            self.parent.after(0, self.filter_user_list)

        threading.Thread(target=start_thread, daemon=True).start()

    def stop_monitor(self):
        """停止监控"""
        selected_users = self.get_selected_users()
        if not selected_users:
            messagebox.showwarning("提示", "请至少选择一个用户")
            return

        if not messagebox.askyesno("确认停止", f"确定要停止 {len(selected_users)} 个用户的监控吗？"):
            return

        def stop_thread():
            from concurrent.futures import ThreadPoolExecutor, as_completed

            self.status_label.configure(text="正在停止...")
            self.progress_bar.set(0)

            success_count = 0
            total = len(selected_users)
            completed = 0

            def stop_single(username):
                try:
                    user_binding = self.config_manager.get_user_binding(username)
                    if not user_binding:
                        return False

                    server_info = user_binding.server_info
                    self.server_manager.execute_command(server_info, f"screen -S order_monitor_{username} -X quit")

                    check_cmd = f"screen -ls | grep order_monitor_{username}"
                    success, output, _ = self.server_manager.execute_command(server_info, check_cmd)
                    return not (success and output.strip())
                except Exception as e:
                    logger.error(f"停止失败 {username}: {e}")
                    return False

            with ThreadPoolExecutor(max_workers=min(20, total)) as executor:
                future_to_user = {executor.submit(stop_single, u): u for u in selected_users}

                for future in as_completed(future_to_user):
                    username = future_to_user[future]
                    if future.result():
                        success_count += 1
                        self.monitor_status[username] = "已停止"
                    else:
                        self.monitor_status[username] = "停止失败"

                    completed += 1
                    self.parent.after(0, lambda p=completed/total: self.progress_bar.set(p))
                    self.parent.after(0, lambda c=completed, t=total:
                        self.status_label.configure(text=f"停止: {c}/{t}"))

            self.parent.after(0, lambda: self.progress_bar.set(1))
            self.parent.after(0, lambda: self.status_label.configure(text=f"停止完成: {success_count}/{total}"))
            self.parent.after(0, lambda: messagebox.showinfo("完成", f"停止完成!\n成功: {success_count}"))
            self.parent.after(0, self.filter_user_list)

        threading.Thread(target=stop_thread, daemon=True).start()

    def check_monitor_status(self):
        """检查监控状态"""
        bindings = self.config_manager.bindings
        if not bindings:
            messagebox.showinfo("提示", "没有用户绑定")
            return

        def check_thread():
            from concurrent.futures import ThreadPoolExecutor, as_completed

            self.status_label.configure(text="正在检查状态...")
            self.progress_bar.set(0)

            total = len(bindings)
            completed = 0

            def check_single(username, binding):
                try:
                    if not binding.server_info:
                        return username, "未绑定"

                    check_cmd = f"screen -ls | grep order_monitor_{username}"
                    success, output, _ = self.server_manager.execute_command(binding.server_info, check_cmd)

                    if success and output.strip():
                        return username, "运行中"
                    else:
                        return username, "已停止"
                except Exception as e:
                    logger.error(f"检查状态失败 {username}: {e}")
                    return username, "检查失败"

            with ThreadPoolExecutor(max_workers=20) as executor:
                future_to_user = {executor.submit(check_single, u, b): u for u, b in bindings.items()}

                for future in as_completed(future_to_user):
                    username, status = future.result()
                    self.monitor_status[username] = status

                    completed += 1
                    self.parent.after(0, lambda p=completed/total: self.progress_bar.set(p))
                    self.parent.after(0, lambda c=completed, t=total:
                        self.status_label.configure(text=f"检查: {c}/{t}"))

            running_count = sum(1 for s in self.monitor_status.values() if s == "运行中")
            stopped_count = sum(1 for s in self.monitor_status.values() if s == "已停止")

            self.parent.after(0, lambda: self.progress_bar.set(1))
            self.parent.after(0, lambda: self.status_label.configure(text=f"运行中:{running_count} 已停止:{stopped_count}"))
            self.parent.after(0, self.filter_user_list)

        threading.Thread(target=check_thread, daemon=True).start()

    def query_orders(self):
        """查询订单 - 调用trading_agent查询API"""
        # 获取选中的用户
        selected_users = self.get_selected_users()
        if not selected_users:
            messagebox.showwarning("提示", "请先选择要查询的用户")
            return

        # 获取时间范围
        time_range = self.time_range_var.get()

        # 计算时间戳
        now = datetime.now()
        if time_range == "今天":
            start_dt = now.replace(hour=0, minute=0, second=0, microsecond=0)
            end_dt = now
        elif time_range == "昨天":
            start_dt = (now - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
            end_dt = start_dt + timedelta(days=1)
        elif time_range == "最近7天":
            start_dt = (now - timedelta(days=7)).replace(hour=0, minute=0, second=0, microsecond=0)
            end_dt = now
        elif time_range == "最近30天":
            start_dt = (now - timedelta(days=30)).replace(hour=0, minute=0, second=0, microsecond=0)
            end_dt = now
        elif time_range == "最近90天":
            start_dt = (now - timedelta(days=90)).replace(hour=0, minute=0, second=0, microsecond=0)
            end_dt = now
        elif time_range == "全部时间":
            # 从2020年1月1日开始到现在
            start_dt = datetime(2020, 1, 1)
            end_dt = now
        elif time_range == "自定义日期":
            query_date = self.date_entry.get().strip()
            if not query_date:
                messagebox.showwarning("提示", "请输入查询日期")
                return
            try:
                start_dt = datetime.strptime(query_date, "%Y-%m-%d")
                end_dt = start_dt + timedelta(days=1)
            except ValueError:
                messagebox.showwarning("提示", "日期格式错误，格式：YYYY-MM-DD")
                return
        else:
            messagebox.showwarning("提示", "未知的时间范围")
            return

        # 获取币种（可选）
        symbol = self.symbol_entry.get().strip().upper()

        # 获取市场类型
        market = self.market_var.get()

        # 获取订单类型
        order_type = self.type_var.get()

        def query_thread():
            from concurrent.futures import ThreadPoolExecutor, as_completed
            import time

            self.stats_label.configure(text=f"正在查询...")
            self.order_results.clear()

            total = len(selected_users)
            completed = 0

            # 转换为时间戳
            start_timestamp = int(start_dt.timestamp() * 1000)
            end_timestamp = int(end_dt.timestamp() * 1000)

            def query_single(username):
                try:
                    binding = self.config_manager.get_user_binding(username)
                    if not binding or not binding.server_info:
                        return username, []

                    all_orders = []

                    # 构建查询命令
                    if market == "Alpha":
                        # 查询限价订单
                        if order_type == "限价单" or order_type == "全部":
                            if symbol:
                                cmd = f'cd /root && python3 trading_agent.py query_alpha_limit_orders {username} "{symbol}" {start_timestamp} {end_timestamp}'
                            else:
                                cmd = f'cd /root && python3 trading_agent.py query_alpha_limit_orders {username} "" {start_timestamp} {end_timestamp}'

                            success, output, error = self.server_manager.execute_command(binding.server_info, cmd)
                            if success and output.strip():
                                try:
                                    result = json.loads(output.strip())
                                    if isinstance(result, dict) and result.get('success'):
                                        limit_orders = result.get('data', [])
                                        for order in limit_orders:
                                            order['_username'] = username
                                            order['_order_type'] = 'limit'
                                        all_orders.extend(limit_orders)
                                except json.JSONDecodeError as e:
                                    logger.error(f"解析{username}限价订单JSON失败: {e}")

                        # 查询即时订单
                        if order_type == "即时单" or order_type == "全部":
                            if symbol:
                                cmd = f'cd /root && python3 trading_agent.py query_alpha_instant_orders {username} "{symbol}" {start_timestamp} {end_timestamp}'
                            else:
                                cmd = f'cd /root && python3 trading_agent.py query_alpha_instant_orders {username} "" {start_timestamp} {end_timestamp}'

                            success, output, error = self.server_manager.execute_command(binding.server_info, cmd)
                            if success and output.strip():
                                try:
                                    result = json.loads(output.strip())
                                    if isinstance(result, dict) and result.get('success'):
                                        instant_orders = result.get('data', [])
                                        for order in instant_orders:
                                            order['_username'] = username
                                            order['_order_type'] = 'instant'
                                        all_orders.extend(instant_orders)
                                except json.JSONDecodeError as e:
                                    logger.error(f"解析{username}即时订单JSON失败: {e}")
                    else:
                        # 查询现货订单
                        if symbol:
                            cmd = f'cd /root && python3 trading_agent.py query_spot_orders {username} "{symbol}" {start_timestamp} {end_timestamp}'
                        else:
                            cmd = f'cd /root && python3 trading_agent.py query_spot_orders {username} "" {start_timestamp} {end_timestamp}'

                        success, output, error = self.server_manager.execute_command(binding.server_info, cmd)
                        if success and output.strip():
                            try:
                                result = json.loads(output.strip())
                                if isinstance(result, dict) and result.get('success'):
                                    spot_orders = result.get('data', [])
                                    for order in spot_orders:
                                        order['_username'] = username
                                        order['_order_type'] = 'spot'
                                    all_orders.extend(spot_orders)
                            except json.JSONDecodeError as e:
                                logger.error(f"解析{username}现货订单JSON失败: {e}")

                    return username, all_orders
                except Exception as e:
                    logger.error(f"查询{username}订单失败: {e}")
                    return username, []

            with ThreadPoolExecutor(max_workers=10) as executor:
                future_to_user = {executor.submit(query_single, u): u for u in selected_users}

                for future in as_completed(future_to_user):
                    username, orders = future.result()
                    if orders:
                        self.order_results[username] = orders

                    completed += 1
                    self.parent.after(0, lambda c=completed, t=total:
                        self.stats_label.configure(text=f"查询: {c}/{t}"))

            self.parent.after(0, self.on_query_complete)

        threading.Thread(target=query_thread, daemon=True).start()

    def on_query_complete(self):
        """查询完成"""
        total_orders = sum(len(orders) for orders in self.order_results.values())

        if total_orders == 0:
            self.stats_label.configure(text="未找到订单")
            messagebox.showinfo("结果", "未找到任何订单")
            return

        self.filter_orders()

    def filter_orders(self):
        """筛选订单 - 不再需要额外筛选，已经在查询时指定了"""
        # 由于查询时已经按照市场、币种筛选，这里只需要显示
        total_users = len(self.order_results)
        total_orders = sum(len(orders) for orders in self.order_results.values())

        # 计算总金额
        total_amount = 0
        for username, orders in self.order_results.items():
            for order in orders:
                # 不同API返回的字段不同
                if 'toTokenAmount' in order:  # Alpha即时订单
                    total_amount += float(order.get('toTokenAmount', 0))
                elif 'cumQuote' in order:  # Alpha限价订单
                    total_amount += float(order.get('cumQuote', 0))
                elif 'totalQuota' in order:  # 现货订单
                    total_amount += float(order.get('totalQuota', 0))

        self.stats_label.configure(text=f"📊 {total_users}用户 | {total_orders}笔 | ${total_amount:.2f}")

        self.current_page = 1
        self.display_current_page()

    def display_current_page(self):
        """显示当前页"""
        from datetime import datetime
        self.order_tree.delete(*self.order_tree.get_children())

        all_orders = []
        for username, orders in self.order_results.items():
            for order in orders:
                order_with_user = order.copy()
                order_with_user['_username'] = username
                all_orders.append(order_with_user)

        # 按时间排序（不同API的时间字段不同）
        def get_time(order):
            if 'time' in order:  # Alpha限价订单
                return order['time']
            elif 'dbCreateTime' in order:  # Alpha即时订单
                return order['dbCreateTime']
            elif 'updateTime' in order:  # 通用
                return order['updateTime']
            return 0

        all_orders.sort(key=get_time, reverse=True)

        total_records = len(all_orders)
        self.total_pages = (total_records + self.page_size - 1) // self.page_size if total_records > 0 else 1

        start_idx = (self.current_page - 1) * self.page_size
        end_idx = start_idx + self.page_size
        page_orders = all_orders[start_idx:end_idx]

        for order in page_orders:
            # 判断订单类型和提取数据
            if 'toTokenAmount' in order:  # Alpha即时订单
                order_type = "即时单"
                symbol = order.get('fromToken', '')
                quantity = float(order.get('fromTokenAmount', 0))
                amount_usd = float(order.get('toTokenAmount', 0))
                price = amount_usd / quantity if quantity > 0 else 0
                status = "成功" if order.get('status') == 'success' else order.get('status', '')
                timestamp = order.get('dbCreateTime', 0)
            elif 'cumQuote' in order:  # Alpha限价订单
                order_type = "限价单"
                # 优先使用fromToken字段(包含代币符号),如果没有则使用baseAsset
                symbol = order.get('fromToken', '') or order.get('baseAsset', '').replace('ALPHA_', '')
                quantity = float(order.get('executedQty', 0))
                price = float(order.get('avgPrice', 0) if order.get('avgPrice') else order.get('price', 0))
                amount_usd = float(order.get('cumQuote', 0))
                status = order.get('status', '')
                if status == 'FILLED':
                    status = "完全成交"
                elif status == 'CANCELED':
                    status = "已取消"
                elif status == 'PARTIALLY_FILLED':
                    status = "部分成交"
                timestamp = order.get('time', 0)
            else:  # 现货订单
                order_type = "现货"
                symbol = order.get('baseAsset', '')
                quantity = float(order.get('qty', 0))
                price = float(order.get('price', 0))
                amount_usd = float(order.get('totalQuota', 0))
                status = order.get('side', '')
                timestamp = order.get('time', 0)

            # 格式化时间
            time_str = datetime.fromtimestamp(timestamp / 1000).strftime('%Y-%m-%d %H:%M:%S') if timestamp else ''

            values = (
                order.get('_username', ''),
                time_str,
                order_type,
                symbol,
                f"{quantity:.4f}",
                f"{price:.6f}",
                f"${amount_usd:.2f}",
                status
            )
            self.order_tree.insert("", "end", values=values)

        self.page_info_label.configure(text=f"第 {self.current_page}/{self.total_pages} 页 (共 {total_records} 条)")

    def save_order_records(self):
        """保存订单记录到服务器（并发）"""
        if not self.order_results:
            messagebox.showwarning("提示", "没有订单数据，请先查询订单")
            return

        # 确认是否保存
        total_orders = sum(len(orders) for orders in self.order_results.values())
        if not messagebox.askyesno("确认保存", f"确定要保存 {len(self.order_results)} 个用户的 {total_orders} 条订单记录吗？"):
            return

        def save_thread():
            from concurrent.futures import ThreadPoolExecutor, as_completed
            from collections import defaultdict
            import threading

            self.status_label.configure(text="正在保存订单记录...")
            self.progress_bar.set(0)

            saved_users = 0
            failed_users = []
            completed = 0
            total_users = len(self.order_results)

            # 线程安全锁
            result_lock = threading.Lock()

            def save_single_user(username, orders):
                """保存单个用户的订单记录"""
                try:
                    binding = self.config_manager.get_user_binding(username)
                    if not binding or not binding.server_info:
                        return username, False, "未绑定服务器"

                    # 按日期分组订单
                    orders_by_date = defaultdict(list)
                    for order in orders:
                        # 获取时间戳
                        if 'time' in order:
                            timestamp = order['time']
                        elif 'dbCreateTime' in order:
                            timestamp = order['dbCreateTime']
                        else:
                            continue

                        date_str = datetime.fromtimestamp(timestamp / 1000).strftime('%Y-%m-%d')
                        orders_by_date[date_str].append(order)

                    # 为每个日期生成记录
                    for date_str, day_orders in orders_by_date.items():
                        remote_dir = f"/root/data/order_records/{username}"
                        remote_file = f"{remote_dir}/{date_str}.txt"

                        # 创建目录
                        mkdir_cmd = f"mkdir -p {remote_dir}"
                        self.server_manager.execute_command(binding.server_info, mkdir_cmd)

                        # 读取现有记录,提取已保存的订单ID(去重)
                        read_cmd = f"cat {remote_file} 2>/dev/null || echo ''"
                        success, existing_content, _ = self.server_manager.execute_command(binding.server_info, read_cmd)

                        existing_order_ids = set()
                        if success and existing_content.strip():
                            # 解析现有记录中的订单ID
                            # 格式: 15:30 限价SELL FF 500.00个 -> $200.00 [ID:123456]
                            for line in existing_content.strip().split('\n'):
                                if '[ID:' in line:
                                    try:
                                        order_id_part = line.split('[ID:')[1].split(']')[0]
                                        existing_order_ids.add(order_id_part)
                                    except:
                                        pass

                        # 过滤掉已存在的订单(基于订单ID去重)
                        new_orders = []
                        for order in day_orders:
                            # 获取订单唯一ID
                            order_id = None
                            if 'orderId' in order:  # Alpha限价订单和现货订单
                                order_id = str(order.get('orderId'))
                            elif 'id' in order:  # Alpha即时订单
                                order_id = str(order.get('id'))

                            # 如果没有ID或ID不在已保存列表中,则添加
                            if order_id and order_id not in existing_order_ids:
                                new_orders.append(order)
                            elif not order_id:
                                # 如果订单没有ID字段,则保留(但这不应该发生)
                                logger.warning(f"订单缺少ID字段: {order}")
                                new_orders.append(order)

                        # 如果没有新订单,跳过这个日期
                        if not new_orders:
                            logger.info(f"跳过 {username} 的 {date_str} - 没有新订单(已全部保存)")
                            continue

                        # 按时间排序新订单
                        new_orders.sort(key=lambda x: x.get('time', x.get('dbCreateTime', 0)))

                        # 生成新订单的记录内容
                        record_lines = []

                        # 只有当文件不存在或为空时,才添加日期头
                        if not existing_content.strip():
                            record_lines.append(f"{date_str}")

                        # 添加每条新订单详情
                        for order in new_orders:
                            # 获取订单ID
                            order_id = order.get('orderId') or order.get('id', 'UNKNOWN')

                            # 提取订单信息
                            if 'toTokenAmount' in order:  # Alpha即时订单
                                symbol = order.get('fromToken', '')
                                quantity = float(order.get('fromTokenAmount', 0))
                                amount_usd = float(order.get('toTokenAmount', 0))
                                timestamp = order.get('dbCreateTime', 0)
                                order_type = "即时"
                            elif 'cumQuote' in order:  # Alpha限价订单
                                # 优先使用fromToken字段(包含代币符号),如果没有则使用baseAsset
                                symbol = order.get('fromToken', '') or order.get('baseAsset', '').replace('ALPHA_', '')
                                quantity = float(order.get('executedQty', 0))
                                amount_usd = float(order.get('cumQuote', 0))
                                timestamp = order.get('time', 0)
                                order_type = "限价"
                            else:  # 现货订单
                                symbol = order.get('baseAsset', '')
                                quantity = float(order.get('qty', 0))
                                amount_usd = float(order.get('totalQuota', 0))
                                timestamp = order.get('time', 0)
                                order_type = "现货"

                            # 只记录成交的订单
                            status = order.get('status', '')
                            if status not in ['FILLED', 'success'] and not (order.get('executedQty') and float(order.get('executedQty', 0)) > 0):
                                continue

                            time_str = datetime.fromtimestamp(timestamp / 1000).strftime('%H:%M')
                            # 在订单记录中添加订单ID用于去重
                            record_lines.append(f"{time_str} {order_type}SELL {symbol} {quantity:.2f}个 -> ${amount_usd:.2f} [ID:{order_id}]")

                        # 如果处理后没有有效订单,跳过
                        if not record_lines or (len(record_lines) == 1 and record_lines[0] == date_str):
                            continue

                        # 追加新订单到文件
                        record_content = "\n".join(record_lines)
                        write_cmd = f"cat >> {remote_file} << 'EOFMARKER'\n{record_content}\nEOFMARKER"
                        success, output, error = self.server_manager.execute_command(binding.server_info, write_cmd)

                        if not success:
                            logger.error(f"保存{username}的{date_str}订单记录失败: {error}")
                            return username, False, f"保存{date_str}失败"

                        logger.info(f"已为 {username} 的 {date_str} 追加 {len(record_lines)} 条新订单")

                    logger.info(f"已保存 {username} 的订单记录到服务器")
                    return username, True, "成功"

                except Exception as e:
                    logger.error(f"保存{username}订单记录失败: {e}")
                    return username, False, str(e)

            # 使用线程池并发保存（最多15个并发）
            with ThreadPoolExecutor(max_workers=15) as executor:
                # 提交所有任务
                future_to_user = {executor.submit(save_single_user, username, orders): username
                                  for username, orders in self.order_results.items()}

                # 处理完成的任务
                for future in as_completed(future_to_user):
                    username, success, message = future.result()

                    with result_lock:
                        if success:
                            saved_users += 1
                        else:
                            failed_users.append((username, message))

                        # 更新进度
                        completed += 1
                        progress = completed / total_users
                        self.parent.after(0, lambda p=progress: self.progress_bar.set(p))
                        self.parent.after(0, lambda c=completed, t=total_users:
                            self.status_label.configure(text=f"保存订单记录: {c}/{t}"))

            # 完成
            self.parent.after(0, lambda: self.progress_bar.set(1))

            # 显示结果
            result_msg = f"保存完成！\n\n成功: {saved_users} 个用户"
            if failed_users:
                result_msg += f"\n失败: {len(failed_users)} 个用户\n"
                for user, error in failed_users[:5]:
                    result_msg += f"  {user}: {error}\n"
                if len(failed_users) > 5:
                    result_msg += f"  ... 还有 {len(failed_users) - 5} 个"

            self.parent.after(0, lambda: self.status_label.configure(text=""))
            self.parent.after(0, lambda: self.progress_bar.set(0))
            self.parent.after(0, lambda: messagebox.showinfo("保存完成", result_msg))

        threading.Thread(target=save_thread, daemon=True).start()

    def view_saved_records(self):
        """查看已保存的订单记录（在右侧面板显示）"""
        # 获取所有绑定的用户
        bindings = self.config_manager.bindings
        if not bindings:
            messagebox.showwarning("提示", "没有绑定的用户")
            return

        all_users = list(bindings.keys())

        # 清空右侧面板并创建新的记录查看界面
        import tkinter as tk

        # 销毁右侧面板原有的所有控件
        for widget in self.right_frame.winfo_children():
            widget.destroy()

        # 创建标题
        title_frame = ctk.CTkFrame(self.right_frame, fg_color="transparent")
        title_frame.pack(fill="x", padx=10, pady=10)

        ctk.CTkLabel(
            title_frame,
            text="📖 订单记录查看",
            font=self.font_title
        ).pack(side="left")

        # 返回按钮
        def return_to_query():
            """返回到订单查询界面"""
            # 清空右侧面板
            for widget in self.right_frame.winfo_children():
                widget.destroy()
            # 重新创建订单查询界面
            self.create_query_interface()

        ctk.CTkButton(
            title_frame,
            text="← 返回订单查询",
            command=return_to_query,
            font=self.font_small,
            fg_color="#666666",
            width=120,
            height=30
        ).pack(side="right")

        # 控制面板
        control_frame = ctk.CTkFrame(self.right_frame, fg_color="transparent")
        control_frame.pack(fill="x", padx=10, pady=5)

        # 记录类型选择
        ctk.CTkLabel(control_frame, text="记录类型:", font=self.font_normal).pack(side="left", padx=(0, 5))

        record_type_var = ctk.StringVar(value="订单记录")
        record_type_combo = ctk.CTkComboBox(
            control_frame,
            variable=record_type_var,
            values=["订单记录", "余额快照"],
            state="readonly",
            width=120,
            font=self.font_small
        )
        record_type_combo.pack(side="left", padx=5)

        # 日期范围选择
        ctk.CTkLabel(control_frame, text="日期范围:", font=self.font_normal).pack(side="left", padx=(20, 5))

        date_range_var = ctk.StringVar(value="最近15天")
        date_range_combo = ctk.CTkComboBox(
            control_frame,
            variable=date_range_var,
            values=["今天", "最近3天", "最近7天", "最近15天", "最近30天", "全部", "自定义日期"],
            command=lambda choice: toggle_custom_date_inputs(),
            state="readonly",
            width=120,
            font=self.font_small
        )
        date_range_combo.pack(side="left", padx=5)

        # 自定义日期输入框（默认隐藏）
        custom_date_frame = ctk.CTkFrame(control_frame, fg_color="transparent")

        start_date_entry = ctk.CTkEntry(
            custom_date_frame,
            placeholder_text="开始日期",
            width=100,
            font=self.font_small
        )
        start_date_entry.pack(side="left", padx=2)
        start_date_entry.insert(0, (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d"))

        ctk.CTkLabel(custom_date_frame, text="至", font=self.font_small).pack(side="left", padx=2)

        end_date_entry = ctk.CTkEntry(
            custom_date_frame,
            placeholder_text="结束日期",
            width=100,
            font=self.font_small
        )
        end_date_entry.pack(side="left", padx=2)
        end_date_entry.insert(0, datetime.now().strftime("%Y-%m-%d"))

        def toggle_custom_date_inputs():
            """切换自定义日期输入框的显示/隐藏"""
            if date_range_var.get() == "自定义日期":
                custom_date_frame.pack(side="left", padx=5)
            else:
                custom_date_frame.pack_forget()

        # 加载记录按钮
        load_btn = ctk.CTkButton(
            control_frame,
            text="🔄 加载记录",
            command=lambda: load_records(),
            fg_color="#2196F3",
            font=self.font_normal,
            width=120,
            height=35
        )
        load_btn.pack(side="left", padx=5)

        # 导出CSV按钮
        export_btn = ctk.CTkButton(
            control_frame,
            text="📥 导出CSV",
            command=lambda: self.export_saved_records_to_csv(record_tree),
            fg_color="#9C27B0",
            font=self.font_normal,
            width=120,
            height=35
        )
        export_btn.pack(side="left", padx=5)

        # 提示标签
        hint_label = ctk.CTkLabel(
            control_frame,
            text="💡 提示：从左侧用户列表选择要查看的用户",
            font=self.font_small,
            text_color="gray"
        )
        hint_label.pack(side="right", padx=10)

        # 状态栏
        status_frame = ctk.CTkFrame(self.right_frame, fg_color="transparent")
        status_frame.pack(fill="x", padx=10, pady=5)

        status_label = ctk.CTkLabel(status_frame, text="等待加载...",
                               font=self.font_small, text_color="gray")
        status_label.pack(side="left", padx=5)

        # 表格显示区
        tree_frame = ctk.CTkFrame(self.right_frame, fg_color="transparent")
        tree_frame.pack(fill="both", expand=True, padx=10, pady=5)

        # TreeView显示订单记录（树形结构：用户 → 日期 → 订单）
        columns = ("信息", "时间", "类型", "代币", "数量", "金额", "备注")
        record_tree = ttk.Treeview(tree_frame, columns=columns, show="tree headings", height=25)

        # 设置列
        column_widths = {"信息": 200, "时间": 80, "类型": 60, "代币": 80, "数量": 100, "金额": 100, "备注": 80}
        for col in columns:
            record_tree.heading(col, text=col)
            record_tree.column(col, width=column_widths.get(col, 80), anchor="center")

        # 第一列左对齐（用于树形显示）
        record_tree.column("#0", width=0, stretch=False)
        record_tree.column("信息", anchor="w")

        # 滚动条
        tree_scrollbar = tk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=record_tree.yview)
        record_tree.configure(yscrollcommand=tree_scrollbar.set)

        record_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        tree_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        # 底部汇总信息
        summary_frame = ctk.CTkFrame(self.right_frame, fg_color="transparent")
        summary_frame.pack(fill="x", padx=10, pady=5)

        summary_label = ctk.CTkLabel(summary_frame, text="", font=self.font_normal,
                                text_color="#4CAF50")
        summary_label.pack(side="left", padx=5)

        def load_records():
            """加载选中用户的记录"""
            # 使用左侧已选中的用户
            selected_users = list(self.selected_users)
            if not selected_users:
                messagebox.showwarning("提示", "请先从左侧用户列表选择要查看的用户")
                return
            record_type = record_type_var.get()
            status_label.configure(text=f"正在加载 {len(selected_users)} 个用户的{record_type}...")
            record_tree.delete(*record_tree.get_children())

            def load_thread():
                from concurrent.futures import ThreadPoolExecutor, as_completed

                all_records = []

                # 根据记录类型选择不同的加载方式
                if record_type == "余额快照":
                    # 计算日期范围
                    date_range = date_range_var.get()
                    now = datetime.now()

                    if date_range == "自定义日期":
                        # 使用自定义日期范围
                        try:
                            start_date_str = start_date_entry.get().strip()
                            end_date_str = end_date_entry.get().strip()

                            start_date = datetime.strptime(start_date_str, '%Y-%m-%d')
                            end_date = datetime.strptime(end_date_str, '%Y-%m-%d')

                            # 生成日期范围
                            target_dates = set()
                            current_date = start_date
                            while current_date <= end_date:
                                target_dates.add(current_date.strftime('%Y-%m-%d'))
                                current_date += timedelta(days=1)
                        except Exception as e:
                            messagebox.showerror("日期格式错误", f"请使用正确的日期格式 (YYYY-MM-DD)\n错误: {e}")
                            return
                    else:
                        # 使用预设日期范围
                        if date_range == "今天":
                            days_back = 0
                        elif date_range == "最近3天":
                            days_back = 2
                        elif date_range == "最近7天":
                            days_back = 6
                        elif date_range == "最近15天":
                            days_back = 14
                        elif date_range == "最近30天":
                            days_back = 29
                        else:  # "全部"
                            days_back = 365  # 最多查询1年

                        # 生成日期列表
                        target_dates = set()
                        for i in range(days_back + 1):
                            date_obj = now - timedelta(days=i)
                            target_dates.add(date_obj.strftime('%Y-%m-%d'))

                    # 加载余额快照记录
                    def load_balance_snapshot(username):
                        records = []
                        try:
                            binding = self.config_manager.get_user_binding(username)
                            if not binding or not binding.server_info:
                                return records

                            # 读取余额快照文件
                            remote_file = f"/root/data/balance_snapshots/{username}/balance_history.txt"
                            read_cmd = f"cat {remote_file} 2>/dev/null || echo 'NO_FILE'"

                            success, content, error = self.server_manager.execute_command(binding.server_info, read_cmd)
                            if not success or 'NO_FILE' in content:
                                return records

                            # 解析余额快照记录
                            lines = content.strip().split('\n')
                            for line in lines:
                                line = line.strip()
                                if not line:
                                    continue

                                # 格式: 2025-10-06 20:22:50 余额快照 LYN 110.0000个 单价$0.360372 价值$39.64
                                parts = line.split()
                                if len(parts) >= 7 and '余额快照' in line:
                                    try:
                                        date_str = parts[0]

                                        # 日期范围过滤
                                        if date_str not in target_dates:
                                            continue

                                        time_str = parts[1]
                                        # parts[2] = 余额快照
                                        symbol = parts[3]
                                        quantity = parts[4].replace('个', '')
                                        # parts[5] = 单价$0.360372
                                        price_str = parts[5].replace('单价$', '')
                                        # parts[6] = 价值$39.64
                                        value_str = parts[6].replace('价值$', '')

                                        records.append({
                                            'username': username,
                                            'date': date_str,
                                            'time': time_str,
                                            'type': '余额',
                                            'symbol': symbol,
                                            'quantity': quantity,
                                            'amount': f"${value_str}"
                                        })
                                    except Exception as e:
                                        logger.error(f"解析余额快照行失败: {line}, 错误: {e}")

                        except Exception as e:
                            logger.error(f"加载{username}余额快照失败: {e}")

                        return records

                    # 并发加载余额快照
                    with ThreadPoolExecutor(max_workers=20) as executor:
                        future_to_user = {executor.submit(load_balance_snapshot, u): u for u in selected_users}

                        completed = 0
                        for future in as_completed(future_to_user):
                            user_records = future.result()
                            all_records.extend(user_records)

                            completed += 1
                            self.right_frame.after(0, lambda c=completed, t=len(selected_users):
                                status_label.configure(text=f"正在加载... ({c}/{t})"))

                    # 按日期时间排序
                    all_records.sort(key=lambda x: f"{x['date']} {x['time']}", reverse=True)

                    # 显示记录
                    total_amount = 0
                    for record in all_records:
                        values = (
                            record['username'],
                            record['date'],
                            record['time'],
                            record['type'],
                            record['symbol'],
                            record['quantity'],
                            record['amount']
                        )
                        self.right_frame.after(0, lambda v=values: record_tree.insert("", "end", values=v))

                        # 计算总金额
                        try:
                            amount_val = float(record['amount'].replace('$', '').replace(',', ''))
                            total_amount += amount_val
                        except:
                            pass

                    # 更新状态
                    self.right_frame.after(0, lambda: status_label.configure(
                        text=f"✅ 已加载 {len(all_records)} 条余额快照 (来自 {len(selected_users)} 个用户)"
                    ))
                    self.right_frame.after(0, lambda: summary_label.configure(
                        text=f"💰 总价值: ${total_amount:,.2f}"
                    ))

                    return

                # 否则加载订单记录（原有逻辑）
                all_records = []

                def load_user_records(username):
                    """加载单个用户的记录（支持日期范围筛选）"""
                    user_records = []
                    try:
                        binding = self.config_manager.get_user_binding(username)
                        if not binding or not binding.server_info:
                            return user_records

                        # 计算日期范围
                        date_range = date_range_var.get()
                        now = datetime.now()

                        if date_range == "自定义日期":
                            # 使用自定义日期范围
                            try:
                                start_date_str = start_date_entry.get().strip()
                                end_date_str = end_date_entry.get().strip()

                                start_date = datetime.strptime(start_date_str, '%Y-%m-%d')
                                end_date = datetime.strptime(end_date_str, '%Y-%m-%d')

                                # 生成日期范围
                                target_dates = set()
                                current_date = start_date
                                while current_date <= end_date:
                                    target_dates.add(current_date.strftime('%Y-%m-%d'))
                                    current_date += timedelta(days=1)
                            except Exception as e:
                                logger.error(f"日期格式错误: {e}")
                                return user_records
                        else:
                            # 使用预设日期范围
                            if date_range == "今天":
                                days_back = 0
                            elif date_range == "最近3天":
                                days_back = 2
                            elif date_range == "最近7天":
                                days_back = 6
                            elif date_range == "最近15天":
                                days_back = 14
                            elif date_range == "最近30天":
                                days_back = 29
                            else:  # "全部"
                                days_back = 365  # 最多查询1年

                            # 生成日期列表
                            target_dates = set()
                            for i in range(days_back + 1):
                                date_obj = now - timedelta(days=i)
                                target_dates.add(date_obj.strftime('%Y-%m-%d'))

                        # 获取记录目录
                        remote_dir = f"/root/data/order_records/{username}"
                        list_cmd = f"ls -1 {remote_dir}/*.txt 2>/dev/null | sort -r || echo 'NO_FILES'"

                        success, output, error = self.server_manager.execute_command(binding.server_info, list_cmd)
                        if not success or 'NO_FILES' in output:
                            return user_records

                        files = [f.strip() for f in output.strip().split('\n') if f.strip() and f.endswith('.txt')]

                        # 只读取日期范围内的文件
                        filtered_files = []
                        for file_path in files:
                            # 从文件名提取日期 (YYYY-MM-DD.txt)
                            filename = file_path.split('/')[-1].replace('.txt', '')
                            if filename in target_dates:
                                filtered_files.append(file_path)

                        # 读取每个文件
                        for file_path in filtered_files:
                            read_cmd = f"cat {file_path}"
                            success, content, error = self.server_manager.execute_command(binding.server_info, read_cmd)

                            if success and content.strip():
                                # 解析文件内容
                                lines = content.strip().split('\n')
                                current_date = None

                                for line in lines:
                                    line = line.strip()
                                    if not line or line.startswith('当日汇总') or line.startswith('='):
                                        continue

                                    # 检测日期行
                                    if len(line) == 10 and line.count('-') == 2:
                                        current_date = line
                                        continue

                                    # 解析订单行: 15:30 限价SELL FF 500.00个 -> $200.00
                                    if 'SELL' in line and '->' in line and current_date:
                                        parts = line.split()
                                        if len(parts) >= 5:
                                            time_str = parts[0]
                                            order_type = parts[1].replace('SELL', '').strip()

                                            # 找到SELL后的代币名称
                                            sell_idx = None
                                            for i, p in enumerate(parts):
                                                if 'SELL' in p:
                                                    sell_idx = i
                                                    break

                                            if sell_idx and sell_idx + 1 < len(parts):
                                                symbol = parts[sell_idx + 1]
                                                quantity_str = parts[sell_idx + 2] if sell_idx + 2 < len(parts) else ""
                                                quantity = quantity_str.replace('个', '')

                                                # 找到金额
                                                amount = ""
                                                for p in parts:
                                                    if p.startswith('$'):
                                                        amount = p
                                                        break

                                                user_records.append({
                                                    'username': username,
                                                    'date': current_date,
                                                    'time': time_str,
                                                    'type': order_type if order_type else "限价",
                                                    'symbol': symbol,
                                                    'quantity': quantity,
                                                    'amount': amount
                                                })

                    except Exception as e:
                        logger.error(f"加载{username}记录失败: {e}")

                    return user_records

                # 并发加载所有用户的记录
                with ThreadPoolExecutor(max_workers=20) as executor:
                    future_to_user = {executor.submit(load_user_records, u): u for u in selected_users}

                    completed = 0
                    for future in as_completed(future_to_user):
                        username = future_to_user[future]
                        try:
                            user_records = future.result()
                            all_records.extend(user_records)
                        except Exception as e:
                            logger.error(f"获取{username}记录失败: {e}")

                        completed += 1
                        self.right_frame.after(0, lambda c=completed, t=len(selected_users):
                            status_label.configure(text=f"正在加载... ({c}/{t})"))


                # 按用户和日期组织数据（树形结构）
                from collections import defaultdict
                user_date_records = defaultdict(lambda: defaultdict(list))

                for record in all_records:
                    user_date_records[record['username']][record['date']].append(record)

                # 构建树形结构数据
                def display_tree():
                    """在GUI线程中显示树形结构"""
                    total_amount = 0

                    for username in sorted(user_date_records.keys()):
                        dates_dict = user_date_records[username]

                        # 计算用户汇总
                        user_orders = sum(len(orders) for orders in dates_dict.values())
                        user_amount = 0
                        for orders in dates_dict.values():
                            for order in orders:
                                try:
                                    amount_val = float(order['amount'].replace('$', '').replace(',', ''))
                                    user_amount += amount_val
                                    total_amount += amount_val
                                except:
                                    pass

                        # 插入用户节点（父节点）
                        user_node = record_tree.insert("", "end", values=(
                            f"👤 {username} (共{user_orders}笔)",
                            "",
                            "",
                            "",
                            "",
                            f"${user_amount:.2f}",
                            ""
                        ))

                        # 按日期排序（最新在前）
                        for date in sorted(dates_dict.keys(), reverse=True):
                            orders = dates_dict[date]

                            # 计算日期汇总
                            date_amount = 0
                            for order in orders:
                                try:
                                    amount_val = float(order['amount'].replace('$', '').replace(',', ''))
                                    date_amount += amount_val
                                except:
                                    pass

                            # 插入日期节点（子节点）
                            date_node = record_tree.insert(user_node, "end", values=(
                                f"  📅 {date} (共{len(orders)}笔)",
                                "",
                                "",
                                "",
                                "",
                                f"${date_amount:.2f}",
                                ""
                            ))

                            # 插入订单节点（按时间排序）
                            orders.sort(key=lambda x: x['time'], reverse=True)
                            for order in orders:
                                record_tree.insert(date_node, "end", values=(
                                    f"    {order['symbol']}",
                                    order['time'],
                                    order['type'],
                                    order['symbol'],
                                    order['quantity'],
                                    order['amount'],
                                    ""
                                ))

                    # 更新状态
                    status_label.configure(
                        text=f"✅ 已加载 {len(all_records)} 条记录 (来自 {len(selected_users)} 个用户)"
                    )
                    summary_label.configure(
                        text=f"💰 总收益: ${total_amount:,.2f}"
                    )

                # 在GUI线程中显示树形结构
                self.right_frame.after(0, display_tree)

            threading.Thread(target=load_thread, daemon=True).start()

    def query_balance_snapshot(self):
        """查询余额快照并记录"""
        # 获取选中的用户
        selected_users = self.get_selected_users()
        if not selected_users:
            messagebox.showwarning("提示", "请先选择要查询余额的用户")
            return

        # 获取币种
        symbol = self.symbol_entry.get().strip().upper()
        if not symbol:
            messagebox.showwarning("提示", "请输入要查询的代币符号")
            return

        # 确认是否查询并保存
        if not messagebox.askyesno("确认", f"确定要查询 {len(selected_users)} 个用户的 {symbol} 余额快照并保存吗？"):
            return

        def query_thread():
            from concurrent.futures import ThreadPoolExecutor, as_completed
            import time

            self.status_label.configure(text=f"正在查询 {symbol} 余额...")
            total = len(selected_users)
            completed = 0
            balance_results = []

            def query_single_balance(username):
                """查询单个用户余额"""
                try:
                    binding = self.config_manager.get_user_binding(username)
                    if not binding or not binding.server_info:
                        return None

                    # 调用trading_agent查询余额
                    cmd = f'cd /root && python3 trading_agent.py query_token_balance {username} "{symbol}"'
                    success, output, error = self.server_manager.execute_command(binding.server_info, cmd)

                    if success and output.strip():
                        try:
                            result = json.loads(output.strip())
                            if isinstance(result, dict) and result.get('success'):
                                balance_data = result.get('data', {})
                                return {
                                    'username': username,
                                    'symbol': symbol,
                                    'balance': balance_data.get('balance', 0),
                                    'value_usd': balance_data.get('value_usd', 0),
                                    'price': balance_data.get('price', 0),
                                    'timestamp': int(time.time() * 1000)
                                }
                        except json.JSONDecodeError as e:
                            logger.error(f"解析{username}余额JSON失败: {e}")

                    return None
                except Exception as e:
                    logger.error(f"查询{username}余额失败: {e}")
                    return None

            # 并发查询余额
            with ThreadPoolExecutor(max_workers=20) as executor:
                future_to_user = {executor.submit(query_single_balance, u): u for u in selected_users}

                for future in as_completed(future_to_user):
                    result = future.result()
                    if result:
                        balance_results.append(result)

                    completed += 1
                    self.parent.after(0, lambda c=completed, t=total:
                        self.status_label.configure(text=f"查询余额: {c}/{t}"))

            # 保存余额快照到服务器（并发）
            if balance_results:
                self.parent.after(0, lambda: self.status_label.configure(text="正在保存余额快照..."))
                self.parent.after(0, lambda: self.progress_bar.set(0))

                current_time = datetime.now()
                date_str = current_time.strftime('%Y-%m-%d')
                time_str = current_time.strftime('%H:%M:%S')

                saved_count = 0
                skipped_count = 0
                total_save = len(balance_results)
                completed_save = 0

                # 线程安全锁
                import threading
                save_lock = threading.Lock()

                def save_single_balance(balance):
                    """保存单个用户的余额快照"""
                    try:
                        username = balance['username']
                        binding = self.config_manager.get_user_binding(username)
                        if not binding or not binding.server_info:
                            return False, "未绑定服务器"

                        # 生成新记录内容
                        new_record = f"{date_str} {time_str} 余额快照 {symbol} {balance['balance']:.4f}个 单价${balance['price']:.6f} 价值${balance['value_usd']:.2f}"

                        # 保存到服务器
                        remote_dir = f"/root/data/balance_snapshots/{username}"
                        remote_file = f"{remote_dir}/balance_history.txt"

                        # 创建目录
                        mkdir_cmd = f"mkdir -p {remote_dir}"
                        self.server_manager.execute_command(binding.server_info, mkdir_cmd)

                        # 检查余额是否大于1
                        if balance['balance'] <= 1:
                            logger.info(f"跳过 {username} 的 {symbol} 余额快照（余额 {balance['balance']:.4f} <= 1）")
                            return False, "余额过小"

                        # 读取现有记录，检查是否已经保存过该代币
                        read_cmd = f"cat {remote_file} 2>/dev/null || echo ''"
                        success, content, _ = self.server_manager.execute_command(binding.server_info, read_cmd)

                        # 检查是否已存在该代币的记录
                        lines = content.strip().split('\n') if content.strip() else []
                        symbol_exists = False

                        for line in lines:
                            if line.strip() and f"余额快照 {symbol} " in line:
                                symbol_exists = True
                                logger.info(f"跳过 {username} 的 {symbol} 余额快照（已存在记录）")
                                return False, "已存在"

                        # 如果该代币还没有记录，则追加保存
                        if not symbol_exists:
                            write_cmd = f"echo '{new_record}' >> {remote_file}"
                            self.server_manager.execute_command(binding.server_info, write_cmd)
                            logger.info(f"已保存 {username} 的 {symbol} 余额快照（首次记录）")
                            return True, "成功"

                        return False, "未知原因"

                    except Exception as e:
                        logger.error(f"保存{username}余额快照失败: {e}")
                        return False, str(e)

                # 使用线程池并发保存（最多15个并发）
                with ThreadPoolExecutor(max_workers=15) as executor:
                    future_to_balance = {executor.submit(save_single_balance, b): b for b in balance_results}

                    for future in as_completed(future_to_balance):
                        balance = future_to_balance[future]
                        success, message = future.result()

                        with save_lock:
                            if success:
                                saved_count += 1
                            else:
                                skipped_count += 1

                            # 更新进度
                            completed_save += 1
                            progress_save = completed_save / total_save
                            self.parent.after(0, lambda p=progress_save: self.progress_bar.set(p))
                            self.parent.after(0, lambda c=completed_save, t=total_save:
                                self.status_label.configure(text=f"保存余额快照: {c}/{t}"))

                logger.info(f"余额快照保存完成: 成功{saved_count}个, 跳过{skipped_count}个")
                self.parent.after(0, lambda: self.progress_bar.set(0))

                # 显示结果
                total_balance = sum(b['balance'] for b in balance_results)
                total_value = sum(b['value_usd'] for b in balance_results)

                result_msg = f"✅ 余额快照完成！\n\n"
                result_msg += f"代币: {symbol}\n"
                result_msg += f"用户数: {len(balance_results)}\n"
                result_msg += f"总余额: {total_balance:.4f} 个\n"
                result_msg += f"总价值: ${total_value:,.2f}\n\n"
                result_msg += "详细信息:\n"

                for balance in balance_results[:10]:
                    result_msg += f"  {balance['username']}: {balance['balance']:.4f}个 (${balance['value_usd']:.2f})\n"

                if len(balance_results) > 10:
                    result_msg += f"  ... 还有 {len(balance_results) - 10} 个用户"

                self.parent.after(0, lambda: self.status_label.configure(text=""))
                self.parent.after(0, lambda: messagebox.showinfo("余额快照完成", result_msg))
            else:
                self.parent.after(0, lambda: self.status_label.configure(text=""))
                self.parent.after(0, lambda: messagebox.showwarning("查询失败", "未能获取任何余额信息"))

        threading.Thread(target=query_thread, daemon=True).start()

    def export_orders_to_csv(self):
        """导出查询结果到CSV文件"""
        if not self.order_results:
            messagebox.showwarning("提示", "没有订单数据，请先查询订单")
            return

        from tkinter import filedialog
        import csv

        # 选择保存位置
        timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
        default_filename = f"订单导出_{timestamp_str}.csv"

        file_path = filedialog.asksaveasfilename(
            title="导出订单到CSV",
            defaultextension=".csv",
            initialfile=default_filename,
            filetypes=[("CSV文件", "*.csv"), ("所有文件", "*.*")]
        )

        if not file_path:
            return

        try:
            # 收集所有订单并按用户分组
            all_orders = []
            for username, orders in self.order_results.items():
                for order in orders:
                    order_copy = order.copy()
                    order_copy['_username'] = username
                    all_orders.append(order_copy)

            # 按时间排序
            def get_time(order):
                if 'time' in order:
                    return order['time']
                elif 'dbCreateTime' in order:
                    return order['dbCreateTime']
                elif 'updateTime' in order:
                    return order['updateTime']
                return 0

            all_orders.sort(key=get_time, reverse=True)

            # 写入CSV文件
            with open(file_path, 'w', newline='', encoding='utf-8-sig') as csvfile:
                # CSV表头
                fieldnames = ['用户名', '日期', '时间', '类型', '代币', '数量', '单价', '金额(USD)', '状态']
                writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
                writer.writeheader()

                # 写入每条订单数据
                for order in all_orders:
                    # 判断订单类型和提取数据
                    if 'toTokenAmount' in order:  # Alpha即时订单
                        order_type = "即时单"
                        symbol = order.get('fromToken', '')
                        quantity = float(order.get('fromTokenAmount', 0))
                        amount_usd = float(order.get('toTokenAmount', 0))
                        price = amount_usd / quantity if quantity > 0 else 0
                        status = "成功" if order.get('status') == 'success' else order.get('status', '')
                        timestamp = order.get('dbCreateTime', 0)
                    elif 'cumQuote' in order:  # Alpha限价订单
                        order_type = "限价单"
                        symbol = order.get('fromToken', '') or order.get('baseAsset', '').replace('ALPHA_', '')
                        quantity = float(order.get('executedQty', 0))
                        price = float(order.get('avgPrice', 0) if order.get('avgPrice') else order.get('price', 0))
                        amount_usd = float(order.get('cumQuote', 0))
                        status = order.get('status', '')
                        if status == 'FILLED':
                            status = "完全成交"
                        elif status == 'CANCELED':
                            status = "已取消"
                        elif status == 'PARTIALLY_FILLED':
                            status = "部分成交"
                        timestamp = order.get('time', 0)
                    else:  # 现货订单
                        order_type = "现货"
                        symbol = order.get('baseAsset', '')
                        quantity = float(order.get('qty', 0))
                        price = float(order.get('price', 0))
                        amount_usd = float(order.get('totalQuota', 0))
                        status = order.get('side', '')
                        timestamp = order.get('time', 0)

                    # 格式化时间
                    if timestamp:
                        dt = datetime.fromtimestamp(timestamp / 1000)
                        date_str = dt.strftime('%Y-%m-%d')
                        time_str = dt.strftime('%H:%M:%S')
                    else:
                        date_str = ''
                        time_str = ''

                    # 写入CSV行
                    writer.writerow({
                        '用户名': order.get('_username', ''),
                        '日期': date_str,
                        '时间': time_str,
                        '类型': order_type,
                        '代币': symbol,
                        '数量': f"{quantity:.4f}",
                        '单价': f"{price:.6f}",
                        '金额(USD)': f"{amount_usd:.2f}",
                        '状态': status
                    })

            # 统计信息
            total_orders = len(all_orders)
            total_users = len(self.order_results)

            messagebox.showinfo(
                "导出成功",
                f"成功导出 {total_users} 个用户的 {total_orders} 条订单记录到:\n{file_path}"
            )
            logger.info(f"订单导出成功: {file_path}, 共{total_orders}条记录")

        except Exception as e:
            error_msg = f"导出CSV文件失败:\n{str(e)}"
            messagebox.showerror("导出失败", error_msg)
            logger.error(f"导出CSV失败: {e}")

    def export_saved_records_to_csv(self, tree_widget):
        """从TreeView导出已加载的记录到CSV文件（包含树形结构的所有详情）"""
        from tkinter import filedialog
        import csv

        # 检查是否有数据
        user_items = tree_widget.get_children()
        if not user_items:
            messagebox.showwarning("提示", "没有记录数据，请先加载记录")
            return

        # 选择保存位置
        timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
        default_filename = f"记录导出_{timestamp_str}.csv"

        file_path = filedialog.asksaveasfilename(
            title="导出记录到CSV",
            defaultextension=".csv",
            initialfile=default_filename,
            filetypes=[("CSV文件", "*.csv"), ("所有文件", "*.*")]
        )

        if not file_path:
            return

        try:
            # CSV表头
            fieldnames = ['用户名', '日期', '时间', '类型', '代币', '数量', '金额']

            # 收集所有详细记录（按用户分组，支持去重）
            all_detail_rows = []
            total_records = 0
            total_users = 0
            total_duplicates = 0

            # 遍历所有用户节点
            for user_item in user_items:
                user_values = tree_widget.item(user_item)["values"]
                # 提取用户名（去除前缀和统计信息）
                user_info = str(user_values[0])  # 例如："👤 y1 (共5笔)"
                username = user_info.replace('👤', '').strip().split('(')[0].strip()

                total_users += 1

                # 用于该用户的去重：使用集合记录已添加的订单
                user_orders = []
                seen_orders = set()

                # 遍历该用户的所有日期节点
                date_items = tree_widget.get_children(user_item)
                for date_item in date_items:
                    date_values = tree_widget.item(date_item)["values"]
                    # 提取日期（去除前缀和统计信息）
                    date_info = str(date_values[0])  # 例如："  📅 2025-10-12 (共5笔)"
                    date_str = date_info.replace('📅', '').strip().split('(')[0].strip()

                    # 遍历该日期下的所有订单
                    order_items = tree_widget.get_children(date_item)
                    for order_item in order_items:
                        order_values = tree_widget.item(order_item)["values"]
                        # order_values: (代币, 时间, 类型, 代币, 数量, 金额, 备注)
                        # 索引: 0=信息, 1=时间, 2=类型, 3=代币, 4=数量, 5=金额, 6=备注

                        if len(order_values) >= 6:
                            # 创建去重键：日期+时间+类型+代币+数量+金额
                            dedup_key = (
                                date_str,
                                str(order_values[1]),  # 时间
                                str(order_values[2]),  # 类型
                                str(order_values[3]),  # 代币
                                str(order_values[4]),  # 数量
                                str(order_values[5])   # 金额
                            )

                            # 如果这个订单已经存在，跳过
                            if dedup_key in seen_orders:
                                total_duplicates += 1
                                continue

                            seen_orders.add(dedup_key)

                            order_row = {
                                '用户名': username,
                                '日期': date_str,
                                '时间': str(order_values[1]),
                                '类型': str(order_values[2]),
                                '代币': str(order_values[3]),
                                '数量': str(order_values[4]),
                                '金额': str(order_values[5])
                            }
                            user_orders.append(order_row)

                # 添加该用户的所有去重后的订单
                all_detail_rows.extend(user_orders)
                total_records += len(user_orders)

                # 重新计算该用户的汇总金额（基于去重后的数据）
                if user_orders:
                    user_total_amount = 0
                    for order in user_orders:
                        try:
                            amount_str = order['金额'].replace('$', '').replace(',', '').strip()
                            user_total_amount += float(amount_str)
                        except:
                            pass

                    all_detail_rows.append({
                        '用户名': f"【{username} 汇总】",
                        '日期': '',
                        '时间': '',
                        '类型': '',
                        '代币': '',
                        '数量': '',
                        '金额': f"${user_total_amount:.2f}"
                    })
                    # 添加空行
                    all_detail_rows.append({
                        '用户名': '',
                        '日期': '',
                        '时间': '',
                        '类型': '',
                        '代币': '',
                        '数量': '',
                        '金额': ''
                    })

            # 写入CSV文件
            with open(file_path, 'w', newline='', encoding='utf-8-sig') as csvfile:
                writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
                writer.writeheader()

                # 写入所有数据行
                for row in all_detail_rows:
                    writer.writerow(row)

            # 显示成功消息
            if total_duplicates > 0:
                messagebox.showinfo(
                    "导出成功",
                    f"成功导出 {total_users} 个用户的 {total_records} 条详细记录到:\n{file_path}\n\n"
                    f"✅ 已自动去除 {total_duplicates} 条重复订单"
                )
                logger.info(f"记录导出成功: {file_path}, {total_users}个用户, 共{total_records}条记录, 去重{total_duplicates}条")
            else:
                messagebox.showinfo(
                    "导出成功",
                    f"成功导出 {total_users} 个用户的 {total_records} 条详细记录到:\n{file_path}"
                )
                logger.info(f"记录导出成功: {file_path}, {total_users}个用户, 共{total_records}条记录")

        except Exception as e:
            error_msg = f"导出CSV文件失败:\n{str(e)}"
            messagebox.showerror("导出失败", error_msg)
            logger.error(f"导出记录CSV失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
