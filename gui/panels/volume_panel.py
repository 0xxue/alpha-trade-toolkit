# -*- coding: utf-8 -*-
"""
每日交易量查询面板
"""
import customtkinter as ctk
import tkinter as tk
from tkinter import ttk, messagebox
import logging
from typing import Dict, List, Optional
import json
from datetime import datetime, timedelta
import threading

logger = logging.getLogger(__name__)

# 字体大小配置
FONT_SIZE_SMALL = 12
FONT_SIZE_NORMAL = 14
FONT_SIZE_LARGE = 16
FONT_SIZE_TITLE = 18

# 现代化配色方案
COLORS = {
    "primary": "#2E86DE",      # 主要蓝色
    "success": "#00D2D3",      # 成功绿色
    "warning": "#FFB142",      # 警告橙色
    "danger": "#FF3838",       # 危险红色
    "dark": "#2C3E50",         # 深色
    "light": "#ECF0F1",        # 浅色
    "card_bg": "#34495E",      # 卡片背景
    "text_primary": "#FFFFFF", # 主要文字
    "text_secondary": "#BDC3C7", # 次要文字
}

class VolumePanel:
    """每日交易量查询面板"""

    def __init__(self, parent, config_manager, user_manager, server_manager):
        self.parent = parent
        self.config_manager = config_manager
        self.user_manager = user_manager
        self.server_manager = server_manager

        # 查询状态
        self.is_querying = False
        self.selected_users = []
        self.volume_results = {}

        # 分页和筛选参数
        self.current_page = 0
        self.page_size = 60
        self.filtered_results = {}  # 筛选后的结果
        self.filter_min_volume = None  # 最小交易量筛选
        self.filter_max_volume = None  # 最大交易量筛选
        self.filter_username = None  # 用户名筛选关键词

        # 用户筛选
        self.username_filter_keyword = ""  # 用户名筛选关键词
        self.all_usernames = []  # 所有用户列表
        self.filtered_usernames = []  # 筛选后的用户列表
        self.user_checked = {}  # 用户选中状态

        # 保存字体对象，防止被垃圾回收
        self.font_title = ctk.CTkFont(size=FONT_SIZE_TITLE, weight="bold")
        self.font_large = ctk.CTkFont(size=FONT_SIZE_LARGE, weight="bold")
        self.font_normal = ctk.CTkFont(size=FONT_SIZE_NORMAL, weight="bold")
        self.font_normal_plain = ctk.CTkFont(size=FONT_SIZE_NORMAL)
        self.font_small = ctk.CTkFont(size=FONT_SIZE_SMALL)

        # 创建主界面
        self.create_main_interface()

        # 加载用户列表
        self.load_users()

        logger.info("每日交易量面板初始化完成")

    def create_main_interface(self):
        """创建主界面"""
        # 主框架
        self.main_frame = ctk.CTkFrame(self.parent)
        self.main_frame.pack(fill="both", expand=True, padx=5, pady=5)

        # 标题框架
        title_frame = ctk.CTkFrame(self.main_frame)
        title_frame.pack(fill="x", padx=10, pady=(10, 5))

        title_label = ctk.CTkLabel(title_frame, text="📊 每日交易量查询",
                                 font=self.font_title)
        title_label.pack(pady=10)

        # 创建上下布局
        content_frame = ctk.CTkFrame(self.main_frame)
        content_frame.pack(fill="both", expand=True, padx=10, pady=5)

        # 左侧用户选择区域
        self.create_user_selection_area(content_frame)

        # 右侧查询控制和结果显示区域
        self.create_query_area(content_frame)

    def create_user_selection_area(self, parent):
        """创建用户选择区域 - 使用Treeview优化性能"""
        # 左侧框架 (40%宽度)
        left_frame = ctk.CTkFrame(parent)
        left_frame.pack(side="left", fill="both", expand=False, padx=(0, 5))
        left_frame.configure(width=480)  # 固定宽度

        # 用户选择标题
        user_title = ctk.CTkLabel(left_frame, text="👥 选择用户",
                                font=self.font_large)
        user_title.pack(pady=(10, 5))

        # 筛选框架
        filter_frame = ctk.CTkFrame(left_frame)
        filter_frame.pack(fill="x", padx=10, pady=5)

        # 用户名筛选
        ctk.CTkLabel(filter_frame, text="🔍 用户名:",
                   font=self.font_normal).pack(side="left", padx=(5, 5))

        self.username_filter_entry = ctk.CTkEntry(filter_frame,
                                                 placeholder_text="输入关键词...",
                                                 font=self.font_normal,
                                                 width=200)
        self.username_filter_entry.pack(side="left", padx=(0, 10))

        # 应用筛选按钮
        apply_filter_btn = ctk.CTkButton(filter_frame, text="应用",
                                       command=self.apply_user_filter,
                                       font=self.font_normal,
                                       width=80, height=30)
        apply_filter_btn.pack(side="left", padx=5)

        # 清除筛选按钮
        clear_filter_btn = ctk.CTkButton(filter_frame, text="清除",
                                       command=self.clear_user_filter,
                                       font=self.font_normal,
                                       width=80, height=30,
                                       fg_color="gray")
        clear_filter_btn.pack(side="left", padx=5)

        # 操作按钮框架
        btn_frame = ctk.CTkFrame(left_frame)
        btn_frame.pack(fill="x", padx=10, pady=5)

        # 全选按钮
        select_all_btn = ctk.CTkButton(btn_frame, text="全选",
                                     command=self.select_all_users,
                                     font=self.font_normal_plain,
                                     width=80, height=30)
        select_all_btn.pack(side="left", padx=5)

        # 全不选按钮
        deselect_all_btn = ctk.CTkButton(btn_frame, text="全不选",
                                       command=self.deselect_all_users,
                                       font=self.font_normal_plain,
                                       width=80, height=30)
        deselect_all_btn.pack(side="left", padx=5)

        # 已选择数量标签
        self.selected_count_label = ctk.CTkLabel(btn_frame, text="已选择: 0 个",
                                               font=self.font_normal_plain)
        self.selected_count_label.pack(side="right", padx=5)

        # 使用Treeview创建用户列表（高性能）
        tree_container = tk.Frame(left_frame, bg="#2B2B2B")
        tree_container.pack(fill="both", expand=True, padx=10, pady=10)

        # 创建Treeview
        columns = ("username",)
        self.user_tree = ttk.Treeview(tree_container, columns=columns, show="tree headings",
                                     selectmode="none", height=20)

        # 定义列
        self.user_tree.heading("#0", text="☑")
        self.user_tree.heading("username", text="用户名")

        # 设置列宽
        self.user_tree.column("#0", width=40, minwidth=40, stretch=False)
        self.user_tree.column("username", width=400, minwidth=200)

        # 滚动条
        scrollbar = ttk.Scrollbar(tree_container, orient="vertical", command=self.user_tree.yview)
        self.user_tree.configure(yscrollcommand=scrollbar.set)

        # 布局
        self.user_tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # 绑定点击事件切换选中状态
        self.user_tree.bind("<Button-1>", self.on_tree_click)

        # 存储选中状态
        self.user_checked = {}  # {username: bool}

    def create_query_area(self, parent):
        """创建查询区域"""
        # 右侧框架 (60%宽度)
        right_frame = ctk.CTkFrame(parent)
        right_frame.pack(side="right", fill="both", expand=True, padx=(5, 0))

        # 查询控制区域
        self.create_query_controls(right_frame)

        # 结果显示区域
        self.create_results_area(right_frame)

    def create_query_controls(self, parent):
        """创建查询控制区域"""
        controls_frame = ctk.CTkFrame(parent)
        controls_frame.pack(fill="x", padx=10, pady=(10, 5))

        # 查询参数框架
        params_frame = ctk.CTkFrame(controls_frame)
        params_frame.pack(fill="x", padx=10, pady=10)

        # 查询参数行：日期选择
        params_row = ctk.CTkFrame(params_frame)
        params_row.pack(fill="x", pady=10)

        # 日期选择
        ctk.CTkLabel(params_row, text="📅 查询日期:",
                   font=self.font_normal).pack(side="left", padx=(10, 10))

        self.date_entry = ctk.CTkEntry(params_row, placeholder_text="2024-03-15",
                                     font=self.font_normal_plain,
                                     width=150)
        self.date_entry.pack(side="left", padx=(0, 20))

        # 设置默认日期为今天
        today = datetime.now().strftime("%Y-%m-%d")
        self.date_entry.insert(0, today)

        # 说明文字
        ctk.CTkLabel(params_row, text="💡 将查询用户所有币种的交易量",
                   font=self.font_small,
                   text_color="gray").pack(side="left", padx=(20, 10))

        # 用户名筛选已移到左侧用户选择区，这里不再需要

        # 筛选参数行：交易量筛选
        filter_row = ctk.CTkFrame(params_frame)
        filter_row.pack(fill="x", pady=10)

        ctk.CTkLabel(filter_row, text="🔍 交易量筛选:",
                   font=self.font_normal).pack(side="left", padx=(10, 10))

        # 最小交易量
        ctk.CTkLabel(filter_row, text="最小值:",
                   font=self.font_normal_plain).pack(side="left", padx=(0, 5))

        self.min_volume_entry = ctk.CTkEntry(filter_row, placeholder_text="如: 1000",
                                           font=self.font_normal_plain,
                                           width=100)
        self.min_volume_entry.pack(side="left", padx=(0, 20))

        # 最大交易量
        ctk.CTkLabel(filter_row, text="最大值:",
                   font=self.font_normal_plain).pack(side="left", padx=(0, 5))

        self.max_volume_entry = ctk.CTkEntry(filter_row, placeholder_text="如: 20000",
                                           font=self.font_normal_plain,
                                           width=100)
        self.max_volume_entry.pack(side="left", padx=(0, 20))

        # 分页设置行
        pagination_row = ctk.CTkFrame(params_frame)
        pagination_row.pack(fill="x", pady=10)

        ctk.CTkLabel(pagination_row, text="📄 每页显示:",
                   font=self.font_normal).pack(side="left", padx=(10, 10))

        self.page_size_var = tk.StringVar(value="60")
        self.page_size_entry = ctk.CTkEntry(pagination_row,
                                           textvariable=self.page_size_var,
                                           font=self.font_normal_plain,
                                           width=80)
        self.page_size_entry.pack(side="left", padx=(0, 10))

        ctk.CTkLabel(pagination_row, text="个用户",
                   font=self.font_normal_plain).pack(side="left", padx=(0, 20))

        # 应用筛选按钮
        apply_filter_btn = ctk.CTkButton(pagination_row, text="应用筛选",
                                       command=self.apply_filter,
                                       font=self.font_normal_plain,
                                       width=100, height=30)
        apply_filter_btn.pack(side="left", padx=5)

        # 清除筛选按钮
        clear_filter_btn = ctk.CTkButton(pagination_row, text="清除筛选",
                                       command=self.clear_filter,
                                       font=self.font_normal_plain,
                                       width=100, height=30,
                                       fg_color="gray")
        clear_filter_btn.pack(side="left", padx=5)

        # 按钮框架
        buttons_frame = ctk.CTkFrame(controls_frame)
        buttons_frame.pack(pady=10)

        # 查询按钮
        self.query_btn = ctk.CTkButton(buttons_frame, text="🔍 开始查询",
                                     command=self.start_volume_query,
                                     font=self.font_normal,
                                     height=40, width=150)
        self.query_btn.pack(side="left", padx=5)

        # 导出低交易量用户按钮（默认16400）
        self.export_btn = ctk.CTkButton(buttons_frame, text="📤 导出低交易量用户(默认<16400)",
                                      command=self.export_low_volume_users,
                                      font=self.font_normal,
                                      height=40, width=220,
                                      fg_color="#FF9500")
        self.export_btn.pack(side="left", padx=5)

        # 进度信息
        self.progress_label = ctk.CTkLabel(controls_frame, text="",
                                         font=self.font_normal_plain)
        self.progress_label.pack(pady=5)

    def create_results_area(self, parent):
        """创建结果显示区域"""
        # 结果区域标题
        results_title = ctk.CTkLabel(parent, text="📋 查询结果",
                                   font=self.font_large)
        results_title.pack(pady=(20, 10))

        # 统计信息框架
        self.stats_frame = ctk.CTkFrame(parent)
        self.stats_frame.pack(fill="x", padx=10, pady=5)

        self.stats_label = ctk.CTkLabel(self.stats_frame, text="",
                                      font=self.font_normal_plain)
        self.stats_label.pack(pady=10)

        # 分页导航框架
        self.pagination_frame = ctk.CTkFrame(parent)
        self.pagination_frame.pack(fill="x", padx=10, pady=5)

        # 上一页按钮
        self.prev_page_btn = ctk.CTkButton(self.pagination_frame, text="◀ 上一页",
                                         command=self.prev_page,
                                         font=self.font_normal_plain,
                                         width=100, height=30)
        self.prev_page_btn.pack(side="left", padx=10)

        # 页码显示
        self.page_label = ctk.CTkLabel(self.pagination_frame, text="",
                                      font=self.font_normal_plain)
        self.page_label.pack(side="left", expand=True)

        # 下一页按钮
        self.next_page_btn = ctk.CTkButton(self.pagination_frame, text="下一页 ▶",
                                         command=self.next_page,
                                         font=self.font_normal_plain,
                                         width=100, height=30)
        self.next_page_btn.pack(side="right", padx=10)

        # 初始隐藏分页导航
        self.pagination_frame.pack_forget()

        # 创建Treeview容器（替代 CTkScrollableFrame）
        tree_frame = ctk.CTkFrame(parent)
        tree_frame.pack(fill="both", expand=True, padx=10, pady=10)

        # 创建Treeview - 显示查询结果
        columns = ("username", "status", "total_volume", "total_count", "date")
        self.results_tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=20)

        # 定义列
        self.results_tree.heading("username", text="用户名")
        self.results_tree.heading("status", text="状态")
        self.results_tree.heading("total_volume", text="总交易量 (USDT)")
        self.results_tree.heading("total_count", text="币种数")
        self.results_tree.heading("date", text="查询日期")

        # 设置列宽
        self.results_tree.column("username", width=150, anchor="center")
        self.results_tree.column("status", width=80, anchor="center")
        self.results_tree.column("total_volume", width=150, anchor="center")
        self.results_tree.column("total_count", width=100, anchor="center")
        self.results_tree.column("date", width=120, anchor="center")

        # 滚动条
        scrollbar_y = ttk.Scrollbar(tree_frame, orient="vertical", command=self.results_tree.yview)
        scrollbar_x = ttk.Scrollbar(tree_frame, orient="horizontal", command=self.results_tree.xview)
        self.results_tree.configure(yscrollcommand=scrollbar_y.set, xscrollcommand=scrollbar_x.set)

        # 布局
        self.results_tree.pack(side="left", fill="both", expand=True)
        scrollbar_y.pack(side="right", fill="y")
        scrollbar_x.pack(side="bottom", fill="x")

        # 双击查看详情
        self.results_tree.bind("<Double-Button-1>", self.on_result_double_click)

    def load_users(self):
        """加载用户列表 - 使用Treeview高性能加载，支持筛选"""
        try:
            # 清空现有列表
            for item in self.user_tree.get_children():
                self.user_tree.delete(item)

            users = self.user_manager.get_all_users()

            if not users:
                logger.warning("暂无用户数据")
                return

            all_user_list = sorted(users.keys())

            # 应用筛选
            if self.username_filter_keyword:
                # 匹配关键词的用户
                matched_users = [
                    username for username in all_user_list
                    if self.username_filter_keyword.lower() in username.lower()
                ]
                # 已勾选的用户（即使不匹配关键词也要显示）
                checked_users = [
                    username for username in all_user_list
                    if self.user_checked.get(username, False)
                ]
                # 合并并去重
                self.all_usernames = sorted(list(set(matched_users + checked_users)))
                self.filtered_usernames = matched_users
                logger.info(f"筛选关键词 '{self.username_filter_keyword}': 匹配 {len(matched_users)} 个，已选 {len(checked_users)} 个，总显示 {len(self.all_usernames)} 个用户")
            else:
                self.all_usernames = all_user_list
                self.filtered_usernames = []

            # 一次性加载所有用户（Treeview性能高）
            for username in self.all_usernames:
                # 初始化用户数据
                if username not in self.user_checked:
                    self.user_checked[username] = False

                # 插入到树中
                checked_symbol = "☑" if self.user_checked[username] else "☐"
                self.user_tree.insert("", "end", text=checked_symbol, values=(f"👤 {username}",))

            self.update_selected_count()
            logger.info(f"已加载 {len(self.all_usernames)} 个用户")

        except Exception as e:
            logger.error(f"加载用户列表失败: {e}")

    def on_tree_click(self, event):
        """处理树点击事件 - 切换选中状态"""
        region = self.user_tree.identify("region", event.x, event.y)
        if region == "tree" or region == "cell":
            item = self.user_tree.identify_row(event.y)
            if item:
                # 获取用户名（去掉emoji前缀）
                username_display = self.user_tree.item(item, "values")[0]
                username = username_display.replace("👤 ", "")

                # 切换选中状态
                current_state = self.user_checked.get(username, False)
                new_state = not current_state
                self.user_checked[username] = new_state

                # 更新显示
                self.user_tree.item(item, text="☑" if new_state else "☐")

                # 更新计数
                self.update_selected_count()

    def select_all_users(self):
        """全选用户"""
        for item in self.user_tree.get_children():
            username_display = self.user_tree.item(item, "values")[0]
            username = username_display.replace("👤 ", "")
            self.user_checked[username] = True
            self.user_tree.item(item, text="☑")
        self.update_selected_count()

    def deselect_all_users(self):
        """全不选用户"""
        for item in self.user_tree.get_children():
            username_display = self.user_tree.item(item, "values")[0]
            username = username_display.replace("👤 ", "")
            self.user_checked[username] = False
            self.user_tree.item(item, text="☐")
        self.update_selected_count()

    def update_selected_count(self):
        """更新已选择用户数量"""
        selected_count = sum(1 for checked in self.user_checked.values() if checked)
        self.selected_count_label.configure(text=f"已选择: {selected_count} 个")

    def apply_user_filter(self):
        """应用用户筛选"""
        try:
            # 强制更新输入框，确保获取实际内容
            self.username_filter_entry.focus()
            self.parent.update_idletasks()

            # 获取筛选关键词
            keyword = self.username_filter_entry.get().strip().lower()

            # 如果还是空的，尝试直接从tkinter变量获取
            if not keyword:
                try:
                    # 尝试从内部变量获取
                    if hasattr(self.username_filter_entry, '_entry'):
                        keyword = self.username_filter_entry._entry.get().strip().lower()
                except:
                    pass

            self.username_filter_keyword = keyword

            # 重新加载用户列表
            self.load_users()

            logger.info(f"应用筛选: 关键词='{keyword}'")

        except Exception as e:
            logger.error(f"应用筛选失败: {e}")
            messagebox.showwarning("提示", f"筛选失败: {e}")

    def clear_user_filter(self):
        """清除用户筛选"""
        # 清空筛选输入框
        self.username_filter_entry.delete(0, 'end')

        # 清除筛选参数
        self.username_filter_keyword = ""

        # 重新加载用户列表
        self.load_users()

        logger.info("已清除筛选")

    def apply_filter(self):
        """应用筛选"""
        try:
            # 获取筛选参数
            min_volume_str = self.min_volume_entry.get().strip()
            max_volume_str = self.max_volume_entry.get().strip()
            username_keyword = self.username_filter_entry.get().strip()
            page_size_str = self.page_size_var.get().strip()

            # 解析筛选值
            self.filter_min_volume = float(min_volume_str) if min_volume_str else None
            self.filter_max_volume = float(max_volume_str) if max_volume_str else None
            self.filter_username = username_keyword.lower() if username_keyword else None

            # 解析分页大小
            if page_size_str:
                new_page_size = int(page_size_str)
                if new_page_size < 1:
                    messagebox.showwarning("提示", "每页显示数量必须大于0")
                    return
                if new_page_size > 500:
                    messagebox.showwarning("提示", "每页显示数量不能超过500")
                    return
                self.page_size = new_page_size
            else:
                self.page_size = 60  # 默认值

            # 验证筛选范围
            if self.filter_min_volume is not None and self.filter_max_volume is not None:
                if self.filter_min_volume > self.filter_max_volume:
                    messagebox.showwarning("提示", "最小值不能大于最大值")
                    return

            # 重置到第一页
            self.current_page = 0

            # 重新显示结果
            self.display_volume_results()

            logger.info(f"应用筛选: 用户名={self.filter_username}, 最小值={self.filter_min_volume}, 最大值={self.filter_max_volume}, 每页={self.page_size}")

        except ValueError:
            messagebox.showwarning("提示", "请输入有效的数值")

    def clear_filter(self):
        """清除筛选"""
        # 清空筛选输入框
        self.username_filter_entry.delete(0, 'end')
        self.min_volume_entry.delete(0, 'end')
        self.max_volume_entry.delete(0, 'end')
        self.page_size_var.set("60")

        # 清除筛选参数
        self.filter_username = None
        self.filter_min_volume = None
        self.filter_max_volume = None
        self.page_size = 60

        # 重置到第一页
        self.current_page = 0

        # 重新显示结果
        if self.volume_results:
            self.display_volume_results()

        logger.info("已清除筛选")

    def prev_page(self):
        """上一页"""
        if self.current_page > 0:
            self.current_page -= 1
            self.display_volume_results()

    def next_page(self):
        """下一页"""
        # 计算总页数
        total_items = len(self.filtered_results)
        total_pages = (total_items + self.page_size - 1) // self.page_size

        if self.current_page < total_pages - 1:
            self.current_page += 1
            self.display_volume_results()

    def on_result_double_click(self, event):
        """双击查看详情"""
        try:
            selection = self.results_tree.selection()
            if not selection:
                return

            item = selection[0]
            values = self.results_tree.item(item)['values']
            username = values[0]

            # 获取完整结果
            result = self.volume_results.get(username)
            if not result:
                return

            if not result.get('success'):
                # 失败的查询，显示错误详情
                error_msg = result.get('error', '未知错误')
                messagebox.showerror("查询失败", f"用户: {username}\n\n错误信息:\n{error_msg}")
                return

            # 成功的查询，显示详细信息
            volume_info = result.get('volume', {})

            detail_msg = f"用户: {username}\n\n"
            detail_msg += f"查询日期: {result.get('date', '-')}\n\n"
            detail_msg += f"总买单交易量: {volume_info.get('total_buy_volume', 0):.2f} USDT\n"
            detail_msg += f"交易币种数: {volume_info.get('total_symbols', 0)} 个\n\n"

            # 显示每个币种的详情
            symbols_volume = volume_info.get('symbols_volume', {})
            if symbols_volume:
                detail_msg += "各币种交易量:\n"
                detail_msg += "-" * 50 + "\n"
                sorted_symbols = sorted(symbols_volume.items(),
                                      key=lambda x: x[1].get('buy_volume', 0),
                                      reverse=True)

                for symbol, info in sorted_symbols[:20]:  # 最多显示前20个
                    buy_vol = info.get('buy_volume', 0)
                    buy_orders = info.get('buy_orders', 0)
                    token_name = info.get('token_name', '')

                    # 显示格式：token_name (symbol) 或 symbol
                    if token_name:
                        detail_msg += f"{token_name} ({symbol}): {buy_vol:.2f} U ({buy_orders}单)\n"
                    else:
                        detail_msg += f"{symbol}: {buy_vol:.2f} U ({buy_orders}单)\n"

                if len(sorted_symbols) > 20:
                    detail_msg += f"\n... 还有 {len(sorted_symbols) - 20} 个币种"

            messagebox.showinfo("交易量详情", detail_msg)

        except Exception as e:
            logger.error(f"显示详情失败: {e}")
            messagebox.showerror("错误", f"显示详情失败: {e}")

    # 已弃用 - 使用Treeview后不再需要
    # def show_welcome_message(self):
    #     """显示欢迎信息"""
    #     # 清空结果区域
    #     for widget in self.results_scroll_frame.winfo_children():
    #         widget.destroy()
    #
    #     welcome_frame = ctk.CTkFrame(self.results_scroll_frame)
    #     welcome_frame.pack(fill="both", expand=True, padx=20, pady=50)
    #
    #     # 欢迎图标
    #     welcome_icon = ctk.CTkLabel(welcome_frame, text="📊",
    #                               font=ctk.CTkFont(size=64))
    #     welcome_icon.pack(pady=30)
    #
    #     # 欢迎文字
    #     welcome_title = ctk.CTkLabel(welcome_frame, text="交易量查询系统",
    #                                font=self.font_title)
    #     welcome_title.pack()
    #
    #     # 使用说明
    #     instructions = [
    #         "1. 在左侧选择要查询的用户",
    #         "2. 设置交易对和查询日期",
    #         "3. 点击开始查询按钮获取交易量数据"
    #     ]
    #
    #     for instruction in instructions:
    #         instruction_label = ctk.CTkLabel(welcome_frame, text=instruction,
    #                                        font=self.font_normal_plain)
    #         instruction_label.pack(pady=5)

    def start_volume_query(self):
        """开始交易量查询"""
        try:
            # 检查是否选择了用户
            selected_users = [username for username, checked in self.user_checked.items() if checked]

            if not selected_users:
                messagebox.showwarning("提示", "请至少选择一个用户进行查询")
                return

            # 获取查询参数
            date = self.date_entry.get().strip()

            if not date:
                messagebox.showwarning("提示", "请输入查询日期")
                return

            # 禁用查询按钮
            self.query_btn.configure(state="disabled", text="查询中...")
            self.is_querying = True

            # 显示进度
            self.progress_label.configure(text=f"正在查询 {len(selected_users)} 个用户的交易量...")

            # 清空Treeview
            for item in self.results_tree.get_children():
                self.results_tree.delete(item)

            # 在后台线程中执行查询 - 并发版本
            def query_thread():
                from concurrent.futures import ThreadPoolExecutor, as_completed
                import threading

                try:
                    self.volume_results = {}
                    completed_count = 0
                    progress_lock = threading.Lock()

                    # 并发查询，最多10个并发
                    max_workers = min(10, len(selected_users))

                    def query_single_user(username):
                        """查询单个用户"""
                        try:
                            result = self.query_user_volume(username, date)
                            return username, result
                        except Exception as e:
                            logger.error(f"查询用户 {username} 异常: {e}")
                            return username, {"success": False, "error": str(e)}

                    # 使用线程池并发执行
                    with ThreadPoolExecutor(max_workers=max_workers) as executor:
                        # 提交所有任务
                        future_to_user = {
                            executor.submit(query_single_user, username): username
                            for username in selected_users
                        }

                        # 收集结果
                        for future in as_completed(future_to_user):
                            if not self.is_querying:  # 检查是否取消查询
                                break

                            username, result = future.result()
                            self.volume_results[username] = result

                            # 更新进度
                            with progress_lock:
                                completed_count += 1
                                self.parent.after(0, lambda c=completed_count, t=len(selected_users):
                                                self.progress_label.configure(
                                                    text=f"正在查询... ({c}/{t})"))

                    # 查询完成，更新界面
                    self.parent.after(0, self.query_completed)

                except Exception as e:
                    logger.error(f"查询线程异常: {e}")
                    self.parent.after(0, lambda: self.query_error(str(e)))

            # 启动查询线程
            threading.Thread(target=query_thread, daemon=True).start()

        except Exception as e:
            logger.error(f"启动查询失败: {e}")
            self.query_error(str(e))

    def query_user_volume(self, username: str, date: str) -> dict:
        """查询单个用户的交易量"""
        try:
            # 获取用户绑定信息
            user_binding = self.config_manager.get_user_binding(username)
            if not user_binding:
                return {"success": False, "error": "用户未绑定服务器"}

            # 获取最新的服务器信息（而不是使用绑定中保存的旧信息）
            current_server_info = None
            for server in self.config_manager.available_servers:
                if server.ip == user_binding.server_info.ip:
                    current_server_info = server
                    break

            if not current_server_info:
                logger.error(f"未找到服务器 {user_binding.server_info.ip} 的当前配置")
                return {"success": False, "error": "未找到服务器配置"}

            # 调试信息：显示查询参数
            logger.info(f"[调试] 交易量查询 - 用户: '{username}', 服务器: '{current_server_info.ip}', 日期: '{date}'")
            logger.info(f"[调试] 服务器信息 - IP: '{current_server_info.ip}', SSH用户: '{current_server_info.ssh_user}', 密码长度: {len(current_server_info.ssh_password)}")

            # 🚨 根据用户部署模式选择交易代理（Alpha/Web）
            deployment_mode = self._get_user_deployment_mode(username)

            if deployment_mode == "web":
                # Web交易模式
                agent_script = "web_trading_agent.py"
                logger.info(f"[{username}] 使用Web交易代理查询交易量")
            else:
                # Alpha交易模式（默认）
                agent_script = "trading_agent.py"
                logger.info(f"[{username}] 使用Alpha交易代理查询交易量")

            # 为用户名添加引号，防止中文或特殊字符问题
            command = f'python3 {agent_script} volume "{username}" {date}' if date else f'python3 {agent_script} volume "{username}"'
            logger.info(f"[调试] 执行命令: {command}")

            # 在绑定的服务器上执行交易量查询（增加超时时间）
            # 临时修改超时时间为120秒，因为交易量查询可能需要更长时间
            original_timeout = self.server_manager.command_timeout
            self.server_manager.command_timeout = 120

            try:
                success, output, error = self.server_manager.execute_command(
                    current_server_info,
                    command
                )
            finally:
                # 恢复原始超时时间
                self.server_manager.command_timeout = original_timeout

            if success:
                try:
                    # 解析命令输出
                    import json
                    # 查找输出中的JSON部分
                    lines = output.strip().split('\n')
                    result_line = None

                    for line in lines:
                        if '交易量查询结果:' in line:
                            result_line = line.split('交易量查询结果:', 1)[1].strip()
                            break

                    if result_line:
                        # 处理Python字典格式（单引号）转换为JSON格式（双引号）
                        try:
                            # 首先尝试直接解析JSON
                            volume_data = json.loads(result_line)
                            return volume_data
                        except json.JSONDecodeError:
                            # 如果失败，尝试使用eval解析Python字典格式
                            try:
                                volume_data = eval(result_line)
                                return volume_data
                            except Exception as eval_error:
                                logger.error(f"解析结果失败: {eval_error}, 原始结果: {result_line}")
                                return {"success": False, "error": f"无法解析返回结果: {result_line}"}
                    else:
                        logger.error(f"未找到查询结果标记，完整输出: {output}")
                        return {"success": False, "error": f"意外的输出格式: {output}"}

                except Exception as parse_error:
                    logger.error(f"解析命令输出失败: {parse_error}")
                    return {"success": False, "error": f"解析输出失败: {str(parse_error)}"}
            else:
                logger.error(f"命令执行失败: {error}")
                if not error.strip():
                    # 错误信息为空，通常表示文件不存在或命令不支持
                    return {"success": False, "error": f"服务器上可能没有最新的{agent_script}文件，或该文件不支持volume命令。请检查是否需要重新部署。"}
                else:
                    return {"success": False, "error": error}

        except Exception as e:
            logger.error(f"查询用户 {username} 交易量失败: {e}")
            return {"success": False, "error": str(e)}

    def _get_user_deployment_mode(self, username: str) -> str:
        """获取用户的部署模式（web/alpha）"""
        try:
            import json
            import os
            deployment_file = "config/deployment_mode.json"

            if not os.path.exists(deployment_file):
                logger.warning(f"部署模式配置文件不存在: {deployment_file}，默认使用Alpha模式")
                return "alpha"

            with open(deployment_file, 'r', encoding='utf-8') as f:
                deployment_config = json.load(f)

            user_config = deployment_config.get(username, {})
            mode = user_config.get('mode', 'alpha')

            logger.debug(f"[{username}] 部署模式: {mode}")
            return mode

        except Exception as e:
            logger.error(f"读取用户部署模式失败: {e}，默认使用Alpha模式")
            return "alpha"

    # 已弃用 - 使用Treeview后不再需要
    # def show_loading(self):
    #     """显示加载动画"""
    #     loading_frame = ctk.CTkFrame(self.results_scroll_frame)
    #     loading_frame.pack(fill="x", padx=20, pady=50)
    #
    #     loading_label = ctk.CTkLabel(loading_frame, text="⏳ 正在查询交易量数据...",
    #                                font=ctk.CTkFont(size=FONT_SIZE_LARGE))
    #     loading_label.pack(pady=30)

    def query_completed(self):
        """查询完成"""
        try:
            # 恢复查询按钮
            self.query_btn.configure(state="normal", text="🔍 开始查询")
            self.is_querying = False
            self.progress_label.configure(text="")

            # 重置到第一页
            self.current_page = 0

            # 调试日志
            logger.info(f"[调试] 查询完成，准备显示结果，共 {len(self.volume_results)} 个用户")

            # 显示查询结果
            self.display_volume_results()

        except Exception as e:
            import traceback
            logger.error(f"处理查询完成事件失败: {e}")
            logger.error(f"详细错误: {traceback.format_exc()}")
            # 显示错误给用户
            self.query_error(f"显示结果失败: {str(e)}")

    def query_error(self, error_msg: str):
        """查询错误处理"""
        # 恢复查询按钮
        self.query_btn.configure(state="normal", text="🔍 开始查询")
        self.is_querying = False
        self.progress_label.configure(text="")

        # 清空Treeview
        for item in self.results_tree.get_children():
            self.results_tree.delete(item)

        # 更新统计标签显示错误
        self.stats_label.configure(text=f"❌ 查询失败: {error_msg}")

        # 弹窗提示错误
        messagebox.showerror("查询失败", f"查询失败:\n\n{error_msg}")

    def display_volume_results(self):
        """显示交易量查询结果 - 使用Treeview"""
        try:
            logger.info(f"[调试] 开始显示结果，volume_results 内容: {list(self.volume_results.keys())}")

            # 清空Treeview
            for item in self.results_tree.get_children():
                self.results_tree.delete(item)

            if not self.volume_results:
                logger.warning("[调试] volume_results 为空")
                self.stats_label.configure(text="暂无查询结果")
                self.pagination_frame.pack_forget()
                return

            # 统计信息
            total_users = len(self.volume_results)
            successful_queries = sum(1 for result in self.volume_results.values() if result.get('success'))
            failed_queries = total_users - successful_queries

            # 获取成功查询的结果并应用筛选
            self.filtered_results = {}
            for username, result in self.volume_results.items():
                if not result.get('success'):
                    continue

                volume = result.get('volume', {}).get('total_buy_volume', 0)

                # 检查用户名筛选
                if self.filter_username is not None:
                    if self.filter_username not in username.lower():
                        continue

                # 检查交易量筛选
                if self.filter_min_volume is not None and volume < self.filter_min_volume:
                    continue
                if self.filter_max_volume is not None and volume > self.filter_max_volume:
                    continue

                self.filtered_results[username] = result

            # 按交易量排序
            sorted_results = sorted(self.filtered_results.items(),
                                  key=lambda x: x[1].get('volume', {}).get('total_buy_volume', 0),
                                  reverse=True)

            # 计算分页
            total_filtered = len(sorted_results)
            total_pages = max(1, (total_filtered + self.page_size - 1) // self.page_size)

            # 确保当前页不超出范围
            if self.current_page >= total_pages:
                self.current_page = max(0, total_pages - 1)

            # 计算当前页的数据范围
            start_idx = self.current_page * self.page_size
            end_idx = min(start_idx + self.page_size, total_filtered)
            current_page_results = sorted_results[start_idx:end_idx]

            # 添加成功的结果到Treeview
            for username, result in current_page_results:
                volume_info = result.get('volume', {})
                total_buy_volume = volume_info.get('total_buy_volume', 0)
                total_symbols = volume_info.get('total_symbols', 0)
                date_str = result.get('date', '-')

                self.results_tree.insert("", "end", values=(
                    username,
                    "✓ 成功",
                    f"{total_buy_volume:.2f}",
                    total_symbols,
                    date_str
                ), tags=('success',))

            # 添加失败的结果到Treeview（不分页）
            failed_results = {k: v for k, v in self.volume_results.items() if not v.get('success')}
            for username, result in failed_results.items():
                error_msg = result.get('error', '未知错误')
                self.results_tree.insert("", "end", values=(
                    username,
                    "✗ 失败",
                    "-",
                    "-",
                    error_msg[:30]  # 显示部分错误信息
                ), tags=('error',))

            # 设置行颜色
            self.results_tree.tag_configure('success', background='#e8f5e9')
            self.results_tree.tag_configure('error', background='#ffebee')

            # 更新统计标签
            filter_parts = []
            if self.filter_username:
                filter_parts.append(f"用户名含'{self.filter_username}'")
            if self.filter_min_volume is not None or self.filter_max_volume is not None:
                if self.filter_min_volume is not None and self.filter_max_volume is not None:
                    filter_parts.append(f"{self.filter_min_volume:.0f}-{self.filter_max_volume:.0f}U")
                elif self.filter_min_volume is not None:
                    filter_parts.append(f"≥{self.filter_min_volume:.0f}U")
                else:
                    filter_parts.append(f"≤{self.filter_max_volume:.0f}U")

            filter_text = f" | 筛选: {', '.join(filter_parts)}" if filter_parts else ""
            stats_text = f"总查询: {total_users} | 成功: {successful_queries} | 失败: {failed_queries} | 筛选后: {total_filtered}{filter_text}"
            self.stats_label.configure(text=stats_text)

            # 更新分页导航
            if total_filtered > 0:
                self.pagination_frame.pack(fill="x", padx=10, pady=5)
                page_text = f"第 {self.current_page + 1} / {total_pages} 页 (显示 {start_idx + 1}-{end_idx} / 共 {total_filtered} 个)"
                self.page_label.configure(text=page_text)
                self.prev_page_btn.configure(state="normal" if self.current_page > 0 else "disabled")
                self.next_page_btn.configure(state="normal" if self.current_page < total_pages - 1 else "disabled")
            else:
                self.pagination_frame.pack_forget()

        except Exception as e:
            import traceback
            logger.error(f"显示查询结果失败: {e}")
            logger.error(f"详细错误: {traceback.format_exc()}")

    # 已弃用 - 使用Treeview后不再需要
    # def create_volume_result_card(self, username: str, result: dict):
    #     """创建交易量结果卡片"""
    #     # 卡片框架
    #     card = ctk.CTkFrame(self.results_scroll_frame)
    #     card.pack(fill="x", padx=10, pady=5)
    #
    #     # 卡片头部
    #     header_frame = ctk.CTkFrame(card)
    #     header_frame.pack(fill="x", padx=10, pady=10)
    #
    #     # 用户名
    #     username_label = ctk.CTkLabel(header_frame, text=f"👤 {username}",
    #                                 font=self.font_large)
    #     username_label.pack(side="left")
    #
    #     # 状态标签
    #     status_label = ctk.CTkLabel(header_frame, text="✓ 查询成功",
    #                               font=self.font_normal_plain,
    #                               text_color="green")
    #     status_label.pack(side="right")
    #
    #     # 交易量信息
    #     volume_info = result.get('volume', {})
    #
    #     if volume_info:
    #         info_frame = ctk.CTkFrame(card)
    #         info_frame.pack(fill="x", padx=10, pady=(0, 10))
    #
    #         # 总买单交易量
    #         total_buy_volume = volume_info.get('total_buy_volume', 0)
    #         volume_label = ctk.CTkLabel(info_frame, text=f"💰 总买单交易量: {total_buy_volume:.2f} USDT",
    #                                   font=self.font_normal,
    #                                   text_color="green")
    #         volume_label.pack(pady=5)
    #
    #         # 币种数量
    #         total_symbols = volume_info.get('total_symbols', 0)
    #         symbols_label = ctk.CTkLabel(info_frame, text=f"🪙 交易币种数: {total_symbols} 个",
    #                                    font=self.font_normal_plain)
    #         symbols_label.pack(pady=2)
    #
    #         # 显示前几个币种的详情
    #         symbols_volume = volume_info.get('symbols_volume', {})
    #         if symbols_volume:
    #             # 按买单交易量排序，显示前3个
    #             sorted_symbols = sorted(symbols_volume.items(),
    #                                   key=lambda x: x[1].get('buy_volume', 0),
    #                                   reverse=True)[:3]
    #
    #             details_frame = ctk.CTkFrame(info_frame)
    #             details_frame.pack(fill="x", pady=5)
    #
    #             ctk.CTkLabel(details_frame, text="🔥 主要交易币种:",
    #                        font=ctk.CTkFont(size=FONT_SIZE_SMALL, weight="bold")).pack(pady=2)
    #
    #             for symbol, data in sorted_symbols:
    #                 if data.get('buy_volume', 0) > 0:
    #                     token_name = data.get('token_name', symbol)
    #                     buy_volume = data.get('buy_volume', 0)
    #                     buy_orders = data.get('buy_orders', 0)
    #
    #                     symbol_text = f"  • {token_name}: {buy_volume:.2f}U ({buy_orders}单)"
    #                     symbol_label = ctk.CTkLabel(details_frame, text=symbol_text,
    #                                                font=self.font_small,
    #                                                anchor="w")
    #                     symbol_label.pack(fill="x", padx=10, pady=1)
    #
    #             if len(symbols_volume) > 3:
    #                 more_label = ctk.CTkLabel(details_frame,
    #                                         text=f"  ... 还有 {len(symbols_volume) - 3} 个币种",
    #                                         font=self.font_small,
    #                                         text_color="gray")
    #                 more_label.pack(pady=1)
    #
    #         # 查询时间
    #         query_time = volume_info.get('query_time', '')
    #         if query_time:
    #             try:
    #                 from datetime import datetime
    #                 dt = datetime.fromisoformat(query_time.replace('Z', '+00:00'))
    #                 time_str = dt.strftime('%H:%M:%S')
    #             except:
    #                 time_str = query_time
    #
    #             time_label = ctk.CTkLabel(info_frame, text=f"⏰ 查询时间: {time_str}",
    #                                     font=self.font_small,
    #                                     text_color="gray")
    #             time_label.pack(pady=2)
    #     else:
    #         # 无交易数据
    #         no_data_label = ctk.CTkLabel(card, text="该用户当日无交易数据",
    #                                    font=self.font_normal_plain,
    #                                    text_color="gray")
    #         no_data_label.pack(pady=10)

    # 已弃用 - 使用Treeview后不再需要
    # def create_error_result_card(self, username: str, result: dict):
    #     """创建错误结果卡片"""
    #     # 卡片框架
    #     card = ctk.CTkFrame(self.results_scroll_frame)
    #     card.pack(fill="x", padx=10, pady=5)
    #
    #     # 卡片头部
    #     header_frame = ctk.CTkFrame(card)
    #     header_frame.pack(fill="x", padx=10, pady=10)
    #
    #     # 用户名
    #     username_label = ctk.CTkLabel(header_frame, text=f"👤 {username}",
    #                                 font=self.font_large)
    #     username_label.pack(side="left")
    #
    #     # 状态标签
    #     status_label = ctk.CTkLabel(header_frame, text="✗ 查询失败",
    #                               font=self.font_normal_plain,
    #                               text_color="red")
    #     status_label.pack(side="right")
    #
    #     # 错误信息
    #     error_msg = result.get('error', '未知错误')
    #     error_label = ctk.CTkLabel(card, text=f"❌ 错误: {error_msg}",
    #                              font=self.font_normal_plain,
    #                              text_color="red",
    #                              wraplength=600)
    #     error_label.pack(padx=10, pady=(0, 10))

    # 已弃用 - 使用Treeview后不再需要
    # def show_no_results(self):
    #     """显示无结果信息"""
    #     no_results_frame = ctk.CTkFrame(self.results_scroll_frame)
    #     no_results_frame.pack(fill="x", padx=20, pady=50)
    #
    #     no_results_icon = ctk.CTkLabel(no_results_frame, text="📭",
    #                                  font=ctk.CTkFont(size=48))
    #     no_results_icon.pack(pady=20)
    #
    #     no_results_label = ctk.CTkLabel(no_results_frame, text="暂无查询结果",
    #                                   font=ctk.CTkFont(size=FONT_SIZE_LARGE))
    #     no_results_label.pack(pady=20)

    def export_low_volume_users(self):
        """导出交易量低于阈值的用户"""
        try:
            # 检查是否有查询结果
            if not self.volume_results:
                messagebox.showwarning("提示", "请先执行交易量查询")
                return

            # 弹出对话框让用户输入阈值，默认 16400
            dialog = ctk.CTkInputDialog(
                text="请输入交易量阈值（USDT，默认16400）:",
                title="导出低交易量用户"
            )
            threshold_str = dialog.get_input()

            if threshold_str is None:
                return  # 用户取消

            # 如果用户输入为空，使用默认值 16400
            threshold_str = threshold_str.strip() if threshold_str else ""
            if not threshold_str:
                threshold = 16400.0
            else:
                try:
                    threshold = float(threshold_str)
                    if threshold <= 0:
                        messagebox.showerror("错误", "阈值必须大于0")
                        return
                except ValueError:
                    messagebox.showerror("错误", "请输入有效的数值")
                    return

            # 准备数据：分为成功查询和失败查询两类
            success_users = {}  # {username: volume}
            failed_users = {}   # {username: error_msg}

            for username, result in self.volume_results.items():
                if result.get('success'):
                    volume = result.get('volume', {}).get('total_buy_volume', 0)
                    success_users[username] = volume
                else:
                    error_msg = result.get('error', '未知错误')
                    failed_users[username] = error_msg

            if not success_users and not failed_users:
                messagebox.showinfo("提示", "没有可导出的用户数据")
                return

            # 导入 trading_agent 模块
            import sys
            import os
            sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
            from trading_agent import TradingAgent

            # 调用导出函数（传递成功和失败两类数据）
            filepath = TradingAgent.export_low_volume_users(success_users, threshold, failed_users)

            if filepath:
                low_volume_count = sum(1 for v in success_users.values() if v < threshold)
                messagebox.showinfo("导出成功",
                                  f"用户数据已导出到:\n{filepath}\n\n"
                                  f"交易量不足: {low_volume_count} 个\n"
                                  f"Token失效: {len(failed_users)} 个")
                logger.info(f"成功导出用户数据到: {filepath}")
            else:
                messagebox.showinfo("提示", f"没有需要导出的数据")

        except Exception as e:
            logger.error(f"导出低交易量用户失败: {e}")
            messagebox.showerror("错误", f"导出失败: {str(e)}")