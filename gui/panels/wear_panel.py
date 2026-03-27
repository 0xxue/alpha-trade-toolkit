# -*- coding: utf-8 -*-
"""
磨损查询面板 - 通过SSH从服务器获取磨损数据
支持日期筛选、用户名模糊查询、分页展示
"""
import customtkinter as ctk
import tkinter as tk
from tkinter import ttk, messagebox
from tkcalendar import DateEntry
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional
import json
import threading

logger = logging.getLogger(__name__)

# 字体大小配置
FONT_SIZE_SMALL = 12
FONT_SIZE_NORMAL = 14
FONT_SIZE_LARGE = 16
FONT_SIZE_TITLE = 18

class WearPanel:
    """磨损查询面板"""

    def __init__(self, parent, config_manager, user_manager, server_manager):
        self.parent = parent
        self.config_manager = config_manager
        self.user_manager = user_manager
        self.server_manager = server_manager

        # 当前选择的日期范围
        self.start_date = (datetime.now() - timedelta(days=6)).strftime("%Y-%m-%d")  # 默认最近7天
        self.end_date = datetime.now().strftime("%Y-%m-%d")

        # 查询结果 - 改为支持范围查询
        self.wear_results = {}  # {username: {daily_records: {}, summary: {}}}
        self.filtered_results = {}  # 筛选后的结果
        self.is_querying = False

        # 用户选择
        self.selected_users = set()  # 选中的用户名集合

        # 分页参数
        self.current_page = 1
        self.page_size = 20
        self.total_pages = 0

        # 字体
        self.font_normal = ctk.CTkFont(size=FONT_SIZE_NORMAL)
        self.font_large = ctk.CTkFont(size=FONT_SIZE_LARGE, weight="bold")
        self.font_title = ctk.CTkFont(size=FONT_SIZE_TITLE, weight="bold")

        # 创建界面
        self.create_widgets()

        logger.info("磨损查询面板初始化完成")

    def create_widgets(self):
        """创建组件"""
        # 主框架 - 分为左右两部分
        main_frame = ctk.CTkFrame(self.parent)
        main_frame.pack(fill="both", expand=True, padx=10, pady=10)

        # 标题
        title_label = ctk.CTkLabel(main_frame, text="📊 磨损统计查询",
                                  font=self.font_title)
        title_label.pack(pady=(10, 5))

        # 内容框架 - 左右分栏
        content_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        content_frame.pack(fill="both", expand=True, padx=10, pady=5)

        # 左侧：用户选择列表
        self.create_user_selection_panel(content_frame)

        # 右侧：查询结果
        right_frame = ctk.CTkFrame(content_frame, fg_color="transparent")
        right_frame.pack(side="right", fill="both", expand=True, padx=(10, 0))

        # 顶部筛选栏
        self.create_filter_bar(right_frame)

        # 汇总框架
        self.create_summary_section(right_frame)

        # 用户列表框架
        self.create_users_section(right_frame)

        # 分页控制
        self.create_pagination_section(right_frame)

        # 状态栏
        self.status_label = ctk.CTkLabel(main_frame, text="就绪",
                                        font=ctk.CTkFont(size=FONT_SIZE_SMALL))
        self.status_label.pack(side="bottom", pady=5)

    def create_user_selection_panel(self, parent):
        """创建左侧用户选择面板（与查看已保存记录一致）"""
        left_frame = ctk.CTkFrame(parent, width=300)
        left_frame.pack(side="left", fill="both", expand=False, padx=(0, 10))
        left_frame.pack_propagate(False)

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
            font=ctk.CTkFont(size=12),
            text_color="gray"
        )
        self.selected_count_label.pack(side="left", padx=5)

        # 用户搜索
        search_frame = ctk.CTkFrame(left_frame, fg_color="transparent")
        search_frame.pack(fill="x", padx=10, pady=5)

        self.user_search_entry = ctk.CTkEntry(
            search_frame,
            placeholder_text="搜索用户...",
            font=ctk.CTkFont(size=12)
        )
        self.user_search_entry.pack(fill="x", padx=0)
        self.user_search_entry.bind("<KeyRelease>", lambda e: self.filter_user_list())

        # 按钮组（单独一行）
        btn_frame = ctk.CTkFrame(left_frame, fg_color="transparent")
        btn_frame.pack(fill="x", padx=10, pady=5)

        btn_group = ctk.CTkFrame(btn_frame, fg_color="transparent")
        btn_group.pack()

        # 显示已选中按钮
        self.show_selected_btn = ctk.CTkButton(
            btn_group,
            text="已选中",
            command=self.show_selected_users,
            width=70,
            height=28,
            font=ctk.CTkFont(size=12),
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
            font=ctk.CTkFont(size=12),
            fg_color="#4CAF50"
        )
        self.show_all_btn.pack(side="left", padx=2)

        # 导入CSV按钮
        self.import_csv_btn = ctk.CTkButton(
            btn_group,
            text="导入",
            command=self.import_users_from_csv,
            width=60,
            height=28,
            font=ctk.CTkFont(size=12),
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
        self.user_tree.column("用户名", width=120)
        self.user_tree.column("服务器", width=80)
        self.user_tree.column("状态", width=60)

        # 绑定点击事件
        self.user_tree.bind("<Button-1>", self.on_user_tree_click)

        user_scrollbar = ttk.Scrollbar(user_tree_frame, orient="vertical", command=self.user_tree.yview)
        self.user_tree.configure(yscrollcommand=user_scrollbar.set)

        self.user_tree.pack(side="left", fill="both", expand=True)
        user_scrollbar.pack(side="right", fill="y")

        # 初始化变量
        self.view_mode = "all"  # 显示模式: "all" 或 "selected"
        self.all_users_data = []  # 存储所有用户数据

        # 加载用户列表
        self.load_user_list()

    def load_user_list(self):
        """加载用户列表（带勾选框的Treeview）"""
        try:
            # 清空现有列表
            for item in self.user_tree.get_children():
                self.user_tree.delete(item)

            self.all_users_data = []

            # 获取所有用户
            all_users_dict = self.user_manager.get_all_users()

            # 获取所有绑定信息
            all_bindings = self.config_manager.get_all_bindings()

            # 构建用户数据
            for username in sorted(all_users_dict.keys()):
                binding = all_bindings.get(username)
                server_ip = binding.server_info.ip if binding and binding.server_info else "未绑定"
                status = "✓" if binding and binding.server_info else "✗"

                user_data = {
                    'username': username,
                    'server': server_ip,
                    'status': status,
                    'selected': False
                }
                self.all_users_data.append(user_data)

                # 添加到Treeview
                self.user_tree.insert("", "end", text="☐", values=(
                    False,
                    username,
                    server_ip,
                    status
                ))

            logger.info(f"加载了 {len(self.all_users_data)} 个用户")

        except Exception as e:
            logger.error(f"加载用户列表失败: {e}")

    def filter_user_list(self):
        """过滤用户列表"""
        search_text = self.user_search_entry.get().strip().lower()

        # 清空Treeview
        for item in self.user_tree.get_children():
            self.user_tree.delete(item)

        # 根据视图模式和搜索文本过滤
        for user_data in self.all_users_data:
            username = user_data['username']
            is_selected = user_data['selected']

            # 过滤条件
            matches_search = not search_text or search_text in username.lower()
            matches_view = self.view_mode == "all" or (self.view_mode == "selected" and is_selected)

            if matches_search and matches_view:
                checkbox_text = "☑" if is_selected else "☐"
                self.user_tree.insert("", "end", text=checkbox_text, values=(
                    is_selected,
                    username,
                    user_data['server'],
                    user_data['status']
                ))

    def on_user_tree_click(self, event):
        """处理用户树的点击事件"""
        try:
            region = self.user_tree.identify("region", event.x, event.y)
            if region == "tree":
                item = self.user_tree.identify_row(event.y)
                if item:
                    # 切换勾选状态
                    values = self.user_tree.item(item)["values"]
                    username = values[1]

                    # 在all_users_data中查找并切换状态
                    for user_data in self.all_users_data:
                        if user_data['username'] == username:
                            user_data['selected'] = not user_data['selected']
                            is_selected = user_data['selected']

                            # 更新Treeview显示
                            checkbox_text = "☑" if is_selected else "☐"
                            self.user_tree.item(item, text=checkbox_text, values=(
                                is_selected,
                                username,
                                user_data['server'],
                                user_data['status']
                            ))

                            # 更新selected_users集合
                            if is_selected:
                                self.selected_users.add(username)
                            else:
                                self.selected_users.discard(username)

                            break

                    # 更新统计
                    self.update_selected_count()

        except Exception as e:
            logger.error(f"处理点击事件失败: {e}")

    def update_selected_count(self):
        """更新选中数量显示"""
        count = len(self.selected_users)
        self.selected_count_label.configure(text=f"(已选中: {count})")

    def show_selected_users(self):
        """只显示已选中的用户"""
        self.view_mode = "selected"
        self.filter_user_list()

    def show_all_users(self):
        """显示所有用户"""
        self.view_mode = "all"
        self.filter_user_list()

    def import_users_from_csv(self):
        """从CSV文件导入用户名并自动选中"""
        try:
            from tkinter import filedialog
            import csv

            # 选择CSV文件
            file_path = filedialog.askopenfilename(
                title="选择CSV文件",
                filetypes=[("CSV文件", "*.csv"), ("所有文件", "*.*")]
            )

            if not file_path:
                return

            # 读取CSV文件，提取用户名
            imported_usernames = set()
            with open(file_path, 'r', encoding='utf-8-sig') as csvfile:
                reader = csv.DictReader(csvfile)

                # 检查是否有"用户名"列
                if '用户名' not in reader.fieldnames:
                    messagebox.showerror("导入失败", "CSV文件中没有找到'用户名'列")
                    return

                for row in reader:
                    username = row.get('用户名', '').strip()
                    # 跳过空行和汇总行
                    if username and not username.startswith('【') and username:
                        imported_usernames.add(username)

            if not imported_usernames:
                messagebox.showinfo("提示", "CSV文件中没有找到有效的用户名")
                return

            # 获取所有可用用户
            all_users_dict = self.user_manager.get_all_users()
            all_users = list(all_users_dict.keys())

            # 找出CSV中存在且系统中也存在的用户
            valid_users = imported_usernames.intersection(set(all_users))
            invalid_users = imported_usernames - valid_users

            if not valid_users:
                messagebox.showwarning("提示", f"CSV中的 {len(imported_usernames)} 个用户都不在系统中")
                return

            # 清空当前选择
            self.selected_users.clear()

            # 勾选CSV中的用户
            for user_data in self.all_users_data:
                username = user_data['username']
                if username in valid_users:
                    user_data['selected'] = True
                    self.selected_users.add(username)
                else:
                    user_data['selected'] = False

            # 刷新显示
            self.filter_user_list()
            self.update_selected_count()

            # 显示导入结果
            result_msg = f"成功导入 {len(valid_users)} 个用户"
            if invalid_users:
                result_msg += f"\n\n以下 {len(invalid_users)} 个用户不在系统中:\n"
                result_msg += "\n".join(sorted(list(invalid_users)[:10]))
                if len(invalid_users) > 10:
                    result_msg += f"\n... 还有 {len(invalid_users) - 10} 个"

            messagebox.showinfo("导入成功", result_msg)
            logger.info(f"从CSV导入用户: 成功{len(valid_users)}个, 失败{len(invalid_users)}个")

        except Exception as e:
            error_msg = f"导入CSV文件失败:\n{str(e)}"
            messagebox.showerror("导入失败", error_msg)
            logger.error(f"导入CSV失败: {e}")
            import traceback
            logger.error(traceback.format_exc())

    def create_filter_bar(self, parent):
        """创建筛选栏"""
        filter_frame = ctk.CTkFrame(parent)
        filter_frame.pack(fill="x", padx=10, pady=10)

        # 第一行：日期范围选择
        row1 = ctk.CTkFrame(filter_frame, fg_color="transparent")
        row1.pack(fill="x", pady=5)

        # 起始日期
        start_label = ctk.CTkLabel(row1, text="起始日期:", font=self.font_normal)
        start_label.pack(side="left", padx=5)

        self.start_date_entry = DateEntry(
            row1,
            width=12,
            background='darkblue',
            foreground='white',
            borderwidth=2,
            date_pattern='yyyy-mm-dd',
            font=("Arial", 12)
        )
        self.start_date_entry.set_date(datetime.now() - timedelta(days=6))
        self.start_date_entry.pack(side="left", padx=5)

        # 结束日期
        end_label = ctk.CTkLabel(row1, text="结束日期:", font=self.font_normal)
        end_label.pack(side="left", padx=5)

        self.end_date_entry = DateEntry(
            row1,
            width=12,
            background='darkblue',
            foreground='white',
            borderwidth=2,
            date_pattern='yyyy-mm-dd',
            font=("Arial", 12)
        )
        self.end_date_entry.set_date(datetime.now())
        self.end_date_entry.pack(side="left", padx=5)

        # 日期快捷按钮
        today_btn = ctk.CTkButton(row1, text="今天", width=60,
                                command=lambda: self.select_quick_range("today"))
        today_btn.pack(side="left", padx=2)

        yesterday_btn = ctk.CTkButton(row1, text="昨天", width=60,
                                     command=lambda: self.select_quick_range("yesterday"))
        yesterday_btn.pack(side="left", padx=2)

        week_btn = ctk.CTkButton(row1, text="最近7天", width=70,
                                command=lambda: self.select_quick_range("week"))
        week_btn.pack(side="left", padx=2)

        month_btn = ctk.CTkButton(row1, text="最近30天", width=80,
                                 command=lambda: self.select_quick_range("month"))
        month_btn.pack(side="left", padx=2)

        # 查询按钮
        query_btn = ctk.CTkButton(row1, text="🔍 查询", width=100,
                                command=self.query_users,
                                font=self.font_normal)
        query_btn.pack(side="right", padx=5)

        # 第二行：用户名搜索
        row2 = ctk.CTkFrame(filter_frame, fg_color="transparent")
        row2.pack(fill="x", pady=5)

        search_label = ctk.CTkLabel(row2, text="用户名:", font=self.font_normal)
        search_label.pack(side="left", padx=5)

        self.search_entry = ctk.CTkEntry(row2, placeholder_text="输入用户名模糊搜索...",
                                        width=250, font=self.font_normal)
        self.search_entry.pack(side="left", padx=5)
        self.search_entry.bind("<KeyRelease>", lambda e: self.filter_results())

        clear_btn = ctk.CTkButton(row2, text="✖ 清除", width=60,
                                command=self.clear_search)
        clear_btn.pack(side="left", padx=2)

        # 统计信息
        self.stats_label = ctk.CTkLabel(row2, text="", font=self.font_normal)
        self.stats_label.pack(side="right", padx=10)

    def create_summary_section(self, parent):
        """创建汇总区域"""
        summary_frame = ctk.CTkFrame(parent)
        summary_frame.pack(fill="x", padx=10, pady=5)

        summary_title = ctk.CTkLabel(summary_frame, text="📈 每日汇总",
                                    font=self.font_large)
        summary_title.pack(pady=5)

        # 汇总信息显示
        self.summary_text = ctk.CTkTextbox(summary_frame, height=140,
                                          font=("Courier New", 12))
        self.summary_text.pack(fill="x", padx=10, pady=5)

    def create_users_section(self, parent):
        """创建用户列表区域"""
        users_frame = ctk.CTkFrame(parent)
        users_frame.pack(fill="both", expand=True, padx=10, pady=5)

        users_title = ctk.CTkLabel(users_frame, text="👥 用户磨损详情",
                                  font=self.font_large)
        users_title.pack(pady=5)

        # 创建表格
        self.create_users_table(users_frame)

    def create_users_table(self, parent):
        """创建用户磨损表格"""
        table_container = ctk.CTkFrame(parent)
        table_container.pack(fill="both", expand=True, padx=10, pady=5)

        # 创建Treeview - 支持树形展示（用户→日期）
        columns = (
            "日期/用户", "买入成本", "卖出收入", "剩余价值",
            "磨损金额", "磨损率", "交易量", "周期数"
        )

        self.users_tree = ttk.Treeview(table_container, columns=columns,
                                      show="tree headings", height=15)

        # 设置列标题和宽度
        column_widths = {
            "日期/用户": 200,
            "买入成本": 120,
            "卖出收入": 120,
            "剩余价值": 120,
            "磨损金额": 120,
            "磨损率": 100,
            "交易量": 120,
            "周期数": 80
        }

        for col in columns:
            self.users_tree.heading(col, text=col, command=lambda c=col: self.sort_by_column(c))
            self.users_tree.column(col, width=column_widths.get(col, 80), anchor="center")

        # 添加滚动条
        scrollbar_y = ttk.Scrollbar(table_container, orient="vertical",
                                   command=self.users_tree.yview)
        scrollbar_x = ttk.Scrollbar(table_container, orient="horizontal",
                                   command=self.users_tree.xview)

        self.users_tree.configure(yscrollcommand=scrollbar_y.set,
                                 xscrollcommand=scrollbar_x.set)

        # 布局
        self.users_tree.grid(row=0, column=0, sticky="nsew")
        scrollbar_y.grid(row=0, column=1, sticky="ns")
        scrollbar_x.grid(row=1, column=0, sticky="ew")

        table_container.grid_rowconfigure(0, weight=1)
        table_container.grid_columnconfigure(0, weight=1)

        # 配置行颜色
        self.users_tree.tag_configure("profit", background="#d4edda")
        self.users_tree.tag_configure("loss", background="#f8d7da")
        self.users_tree.tag_configure("trading", background="#fff3cd")

    def create_pagination_section(self, parent):
        """创建分页控制"""
        pagination_frame = ctk.CTkFrame(parent)
        pagination_frame.pack(fill="x", padx=10, pady=5)

        # 上一页按钮
        prev_btn = ctk.CTkButton(pagination_frame, text="◀ 上一页", width=100,
                                command=self.prev_page)
        prev_btn.pack(side="left", padx=5)

        # 页码信息
        self.page_label = ctk.CTkLabel(pagination_frame, text="第 1 页 / 共 1 页",
                                      font=self.font_normal)
        self.page_label.pack(side="left", padx=20)

        # 下一页按钮
        next_btn = ctk.CTkButton(pagination_frame, text="下一页 ▶", width=100,
                                command=self.next_page)
        next_btn.pack(side="left", padx=5)

        # 页面大小选择
        size_label = ctk.CTkLabel(pagination_frame, text="每页显示:",
                                 font=self.font_normal)
        size_label.pack(side="left", padx=(20, 5))

        self.page_size_var = ctk.StringVar(value="20")
        page_size_menu = ctk.CTkOptionMenu(
            pagination_frame,
            variable=self.page_size_var,
            values=["10", "20", "50", "100"],
            width=80,
            command=self.change_page_size
        )
        page_size_menu.pack(side="left", padx=5)

    def select_quick_range(self, range_type: str):
        """快速选择日期范围"""
        end = datetime.now()

        if range_type == "today":
            start = end
        elif range_type == "yesterday":
            start = end - timedelta(days=1)
            end = start
        elif range_type == "week":
            start = end - timedelta(days=6)  # 最近7天
        elif range_type == "month":
            start = end - timedelta(days=29)  # 最近30天
        else:
            start = end

        self.start_date_entry.set_date(start)
        self.end_date_entry.set_date(end)

    def clear_search(self):
        """清除搜索"""
        self.search_entry.delete(0, "end")
        self.filter_results()

    def filter_results(self):
        """根据搜索框筛选结果"""
        search_text = self.search_entry.get().strip().lower()

        if not search_text:
            # 没有搜索条件，显示全部
            self.filtered_results = self.wear_results.copy()
        else:
            # 模糊搜索用户名
            self.filtered_results = {
                username: data
                for username, data in self.wear_results.items()
                if search_text in username.lower()
            }

        # 重置到第一页
        self.current_page = 1
        self.display_current_page()
        self.update_stats()

    def sort_by_column(self, col):
        """按列排序"""
        # TODO: 实现排序功能
        pass

    def query_users(self):
        """查询选中用户的磨损数据（日期范围）"""
        if self.is_querying:
            messagebox.showwarning("提示", "正在查询中，请稍候...")
            return

        # 检查是否选择了用户
        if not self.selected_users:
            messagebox.showwarning("提示", "请先从左侧选择要查询的用户")
            return

        # 获取选择的日期范围
        self.start_date = self.start_date_entry.get_date().strftime("%Y-%m-%d")
        self.end_date = self.end_date_entry.get_date().strftime("%Y-%m-%d")

        # 获取选中用户的绑定信息
        all_bindings = self.config_manager.get_all_bindings()
        selected_bindings = {
            username: binding
            for username, binding in all_bindings.items()
            if username in self.selected_users
        }

        if not selected_bindings:
            messagebox.showinfo("提示", "选中的用户没有绑定服务器，无法查询磨损数据")
            return

        self.is_querying = True
        self.wear_results = {}
        self.filtered_results = {}
        self.current_page = 1
        self.update_status("正在查询...")

        # 清空表格和汇总
        for item in self.users_tree.get_children():
            self.users_tree.delete(item)
        self.summary_text.delete("1.0", "end")

        # 创建查询线程
        thread = threading.Thread(target=self._query_thread, args=(selected_bindings,))
        thread.daemon = True
        thread.start()

    def _query_thread(self, bindings_dict: dict):
        """查询线程 - 并发查询日期范围"""
        from concurrent.futures import ThreadPoolExecutor, as_completed

        try:
            total = len(bindings_dict)
            success_count = 0
            completed_count = 0

            # 使用线程池并发查询（最多20个并发）
            max_workers = min(20, total)

            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                # 提交所有查询任务 - 改为范围查询
                future_to_user = {
                    executor.submit(self._query_user_wear_range_ssh, username, user_binding.server_info.ip): username
                    for username, user_binding in bindings_dict.items()
                }

                # 处理完成的任务
                for future in as_completed(future_to_user):
                    username = future_to_user[future]
                    completed_count += 1

                    try:
                        result = future.result()
                        if result and result.get('summary'):
                            self.wear_results[username] = result
                            success_count += 1
                            days = len(result.get('daily_records', {}))
                            logger.info(f"✓ {username} 查询成功 ({days}天)")
                    except Exception as e:
                        logger.error(f"✗ {username} 查询失败: {e}")

                    # 更新进度
                    self.update_status(f"正在查询... ({completed_count}/{total})")

            # 应用筛选
            self.parent.after(0, self.filter_results)

            # 计算汇总
            self.parent.after(0, self.display_summary)
            self.update_status(f"查询完成，成功 {success_count}/{total}")

        except Exception as e:
            logger.error(f"查询线程异常: {e}")
            self.update_status(f"查询失败: {e}")
        finally:
            self.is_querying = False

    def _query_user_wear_range_ssh(self, username: str, server_ip: str) -> Optional[Dict]:
        """通过SSH查询用户日期范围磨损数据"""
        try:
            # 获取服务器信息对象
            server_info = None
            for server in self.config_manager.available_servers:
                if server.ip == server_ip:
                    server_info = server
                    break

            if not server_info:
                logger.error(f"未找到服务器 {server_ip} 的配置信息")
                return None

            # Python代码：调用wear_manager的get_user_wear_range方法（改为单行避免转义问题）
            python_code = (
                f"from wear_manager import get_wear_manager; "
                f"import json; "
                f"wear_mgr = get_wear_manager(); "
                f"result = wear_mgr.get_user_wear_range('{username}', '{self.start_date}', '{self.end_date}'); "
                f"[result['daily_records'].__setitem__(date, record.to_dict()) for date, record in result.get('daily_records', {{}}).items()] if result else None; "
                f"print(json.dumps(result, ensure_ascii=False))"
            )

            # 执行查询命令
            command = f'cd /root && python3 -c "{python_code}"'
            success, output, error = self.server_manager.execute_command(
                server_info,
                command
            )

            if not success:
                logger.debug(f"用户 {username} 在 {self.start_date}~{self.end_date} 查询失败")
                return None

            # 解析JSON输出
            try:
                result = json.loads(output.strip())
                return result if result.get('summary') else None
            except json.JSONDecodeError as e:
                logger.error(f"解析JSON失败: {e}\n输出: {output}")
                return None

        except Exception as e:
            logger.error(f"SSH范围查询 {username} 失败: {e}")
            return None

    def _query_user_wear_ssh(self, username: str, server_ip: str) -> Optional[Dict]:
        """通过SSH查询用户单日磨损数据（已废弃，保留兼容）"""
        # 该方法已被 _query_user_wear_range_ssh 替代
        return None

    def _parse_wear_output(self, username: str, output: str) -> Optional[Dict]:
        """解析磨损查询输出"""
        try:
            lines = output.strip().split('\n')
            record = {"username": username}

            for line in lines:
                line = line.strip()
                if not line:
                    continue

                if "交易日期:" in line:
                    record["trading_date"] = line.split(":")[-1].strip()
                elif "开始时间:" in line:
                    record["start_time"] = line.split(":", 1)[-1].strip()
                elif "结束时间:" in line:
                    record["end_time"] = line.split(":", 1)[-1].strip()
                elif "买入总成本:" in line:
                    parts = line.split(":")[-1].strip().split()
                    record["buy_total_cost"] = float(parts[0])
                    # 提取买单数
                    if "(" in line and "笔)" in line:
                        buy_count = line.split("(")[1].split("笔")[0]
                        record["buy_count"] = int(buy_count)
                elif "卖出总收入:" in line:
                    parts = line.split(":")[-1].strip().split()
                    record["sell_total_income"] = float(parts[0])
                    # 提取卖单数
                    if "(" in line and "笔)" in line:
                        sell_count = line.split("(")[1].split("笔")[0]
                        record["sell_count"] = int(sell_count)
                elif "剩余持仓:" in line:
                    # 格式: "剩余持仓: 123.45 (67.89 USDT)"
                    parts = line.split("(")
                    if len(parts) > 1:
                        remaining_value = parts[1].split()[0]
                        record["remaining_value"] = float(remaining_value)
                elif "磨损:" in line and "买入总成本" not in line:
                    parts = line.split(":")[-1].strip().split()
                    record["wear_amount"] = float(parts[0])
                    if len(parts) > 2:
                        record["wear_percentage"] = float(parts[2].strip("()%"))
                elif "交易量:" in line:
                    record["total_volume"] = float(line.split(":")[1].strip().split()[0])
                elif "周期数:" in line:
                    record["trade_cycles"] = int(line.split(":")[-1].strip())
                elif "状态:" in line:
                    record["status"] = line.split(":")[-1].strip()
                elif "币种:" in line:
                    record["trade_symbol"] = line.split(":")[-1].strip()
                # 兼容旧格式
                elif "初始余额:" in line and "买入总成本" not in record:
                    record["initial_balance"] = float(line.split(":")[1].strip().split()[0])
                elif "最终余额:" in line:
                    record["final_balance"] = float(line.split(":")[1].strip().split()[0])

            # 补充缺失字段的默认值
            record.setdefault("buy_total_cost", 0.0)
            record.setdefault("sell_total_income", 0.0)
            record.setdefault("remaining_value", 0.0)
            record.setdefault("buy_count", 0)
            record.setdefault("sell_count", 0)
            record.setdefault("wear_amount", 0.0)
            record.setdefault("wear_percentage", 0.0)

            return record

        except Exception as e:
            logger.error(f"解析磨损输出失败: {e}\n输出: {output}")
            return None

    def display_current_page(self):
        """显示当前页 - 树形结构（用户→日期）"""
        # 清空表格
        for item in self.users_tree.get_children():
            self.users_tree.delete(item)

        if not self.filtered_results:
            self.page_label.configure(text="第 0 页 / 共 0 页")
            return

        # 计算总页数
        total_records = len(self.filtered_results)
        self.total_pages = (total_records + self.page_size - 1) // self.page_size

        # 确保当前页在有效范围内
        if self.current_page > self.total_pages:
            self.current_page = self.total_pages
        if self.current_page < 1:
            self.current_page = 1

        # 计算当前页的数据范围
        start_idx = (self.current_page - 1) * self.page_size
        end_idx = start_idx + self.page_size

        # 获取当前页的数据
        users_data = list(self.filtered_results.items())[start_idx:end_idx]

        # 添加到表格 - 树形结构
        for username, user_data in users_data:
            self.add_user_tree_record(username, user_data)

        # 更新页码显示
        self.page_label.configure(text=f"第 {self.current_page} 页 / 共 {self.total_pages} 页")

    def add_user_tree_record(self, username: str, user_data: Dict):
        """添加用户树形记录（用户→每日记录）"""
        try:
            summary = user_data.get('summary')
            if not summary:
                return

            # 汇总行的颜色标签
            total_wear = summary.get('total_wear_amount', 0)
            if total_wear >= 0:
                summary_tag = "profit"
            else:
                summary_tag = "loss"

            # 插入用户汇总行（父节点）
            summary_values = (
                f"👤 {username} (总计)",
                f"{summary.get('total_buy_cost', 0):.2f}",
                f"{summary.get('total_sell_income', 0):.2f}",
                f"{summary.get('total_remaining_value', 0):.2f}",
                f"{total_wear:+.2f}",
                f"{summary.get('total_wear_percentage', 0):+.2f}%",
                f"{summary.get('total_volume', 0):.2f}",
                summary.get('total_cycles', 0)
            )

            parent_node = self.users_tree.insert("", "end", text=username,
                                                 values=summary_values, tags=(summary_tag,))

            # 插入每日记录（子节点）
            daily_records = user_data.get('daily_records', {})
            for date in sorted(daily_records.keys()):
                record = daily_records[date]

                wear_amount = record.get('wear_amount', 0)
                wear_percentage = record.get('wear_percentage', 0)

                # 每日记录的颜色标签
                if wear_amount >= 0:
                    daily_tag = "profit"
                else:
                    daily_tag = "loss"

                daily_values = (
                    f"  📅 {date}",
                    f"{record.get('buy_total_cost', 0):.2f}",
                    f"{record.get('sell_total_income', 0):.2f}",
                    f"{record.get('remaining_value', 0):.2f}",
                    f"{wear_amount:+.2f}",
                    f"{wear_percentage:+.2f}%",
                    f"{record.get('total_volume', 0):.2f}",
                    record.get('trade_cycles', 0)
                )

                self.users_tree.insert(parent_node, "end", values=daily_values, tags=(daily_tag,))

        except Exception as e:
            logger.error(f"添加用户树形记录失败: {e}")

    def display_summary(self):
        """显示日期范围汇总"""
        try:
            if not self.wear_results:
                self.summary_text.delete("1.0", "end")
                self.summary_text.insert("1.0", f"{self.start_date} ~ {self.end_date} 暂无数据")
                return

            # 计算全局汇总
            total_users = len(self.wear_results)
            total_buy_cost = 0
            total_sell_income = 0
            total_remaining = 0
            total_wear = 0
            total_volume = 0
            total_cycles = 0

            for user_data in self.wear_results.values():
                summary = user_data.get('summary', {})
                total_buy_cost += summary.get('total_buy_cost', 0)
                total_sell_income += summary.get('total_sell_income', 0)
                total_remaining += summary.get('total_remaining_value', 0)
                total_wear += summary.get('total_wear_amount', 0)
                total_volume += summary.get('total_volume', 0)
                total_cycles += summary.get('total_cycles', 0)

            avg_wear_percentage = (total_wear / total_buy_cost * 100) if total_buy_cost > 0 else 0

            wear_status = "💰 盈利" if total_wear >= 0 else "💸 亏损"

            summary_info = f"""
日期范围: {self.start_date} ~ {self.end_date}
总用户数: {total_users} 人
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
买入总成本: {total_buy_cost:.2f} USDT
卖出总收入: {total_sell_income:.2f} USDT
剩余持仓价值: {total_remaining:.2f} USDT
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
总磨损: {wear_status} {total_wear:+.2f} USDT
平均磨损率: {avg_wear_percentage:+.2f}%
总交易量: {total_volume:.2f} USDT
总周期数: {total_cycles}
"""

            self.summary_text.delete("1.0", "end")
            self.summary_text.insert("1.0", summary_info.strip())

        except Exception as e:
            logger.error(f"显示汇总失败: {e}")

    def update_stats(self):
        """更新统计信息"""
        total = len(self.wear_results)
        filtered = len(self.filtered_results)

        if total == filtered:
            stats_text = f"共 {total} 条记录"
        else:
            stats_text = f"筛选后 {filtered} 条 / 共 {total} 条"

        self.stats_label.configure(text=stats_text)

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

    def change_page_size(self, new_size: str):
        """改变每页显示数量"""
        self.page_size = int(new_size)
        self.current_page = 1
        self.display_current_page()

    def update_status(self, message: str):
        """更新状态栏"""
        try:
            self.status_label.configure(text=message)
        except Exception as e:
            logger.error(f"更新状态失败: {e}")
