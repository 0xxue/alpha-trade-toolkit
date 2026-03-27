# -*- coding: utf-8 -*-
"""
账户交易管理面板 - 本地直接调用币安API
支持余额查询、现货交易、合约交易、订单历史查询
"""
import customtkinter as ctk
from tkinter import messagebox, ttk
import tkinter as tk
import threading
import logging
import json
from datetime import datetime, timedelta
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

# 字体配置
FONT_SIZE_SMALL = 11
FONT_SIZE_NORMAL = 13
FONT_SIZE_LARGE = 15
FONT_SIZE_TITLE = 17

# 配色
COLORS = {
    "primary": "#2E86DE",
    "success": "#00D2D3",
    "warning": "#FFB142",
    "danger": "#FF3838",
    "buy": "#26a69a",
    "sell": "#ef5350",
}


class AccountTradingPanel:
    """账户交易管理面板"""

    def __init__(self, parent, config_manager, user_manager, server_manager):
        self.parent = parent
        self.config_manager = config_manager
        self.user_manager = user_manager
        self.server_manager = server_manager

        # 用户数据
        self.all_usernames = []
        self.filtered_usernames = []  # 筛选后的用户名列表
        self.username_filter_keyword = ""  # 用户名筛选关键词
        self.user_checked = {}  # 存储选中状态 {username: bool}
        self.user_balance_data = {}  # 存储每个用户的余额数据
        self.persistent_selected_users = set()  # 持久化保存选中的用户

        # 保存字体对象，防止被垃圾回收
        self.font_title = ctk.CTkFont(size=FONT_SIZE_TITLE, weight="bold")
        self.font_large = ctk.CTkFont(size=FONT_SIZE_LARGE, weight="bold")
        self.font_normal = ctk.CTkFont(size=FONT_SIZE_NORMAL, weight="bold")
        self.font_small = ctk.CTkFont(size=FONT_SIZE_SMALL)

        # 创建主界面
        self.create_main_interface()
        self.load_users()

        logger.info("账户交易管理面板初始化完成")

    def create_main_interface(self):
        """创建主界面"""
        # 主容器
        self.main_frame = ctk.CTkScrollableFrame(self.parent, label_text="")
        self.main_frame.pack(fill="both", expand=True, padx=5, pady=5)

        # 标题
        title_frame = ctk.CTkFrame(self.main_frame)
        title_frame.pack(fill="x", padx=10, pady=(10, 5))

        title_label = ctk.CTkLabel(
            title_frame,
            text="📊 账户交易管理",
            font=self.font_title
        )
        title_label.pack(pady=10)

        # 功能选项卡
        self.tab_view = ctk.CTkTabview(self.main_frame)
        self.tab_view.pack(fill="both", expand=True, padx=10, pady=5)

        # 创建各个选项卡
        self.tab_balance = self.tab_view.add("💰 余额查询")
        self.tab_spot = self.tab_view.add("📈 现货交易")
        self.tab_futures = self.tab_view.add("📊 合约交易")
        self.tab_orders = self.tab_view.add("📜 订单历史")

        # 初始化各个选项卡
        self.create_balance_tab()
        self.create_spot_trading_tab()
        self.create_futures_trading_tab()
        self.create_orders_tab()

    def create_balance_tab(self):
        """创建余额查询选项卡"""
        # 用户选择区域
        user_frame = ctk.CTkFrame(self.tab_balance)
        user_frame.pack(fill="both", expand=True, padx=10, pady=10)
        user_frame.configure(height=500)

        # 用户选择标题
        user_title = ctk.CTkLabel(user_frame, text="👥 用户选择与余额显示",
                                font=self.font_large)
        user_title.pack(pady=(10, 5))

        # 筛选和控制行
        filter_frame = ctk.CTkFrame(user_frame)
        filter_frame.pack(fill="x", padx=10, pady=5)

        # 用户名筛选
        ctk.CTkLabel(filter_frame, text="🔍 用户名:",
                   font=self.font_normal).pack(side="left", padx=(5, 5))

        self.username_filter_entry = ctk.CTkEntry(filter_frame,
                                                 placeholder_text="输入关键词筛选用户",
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

        # 操作按钮行
        btn_frame = ctk.CTkFrame(user_frame)
        btn_frame.pack(fill="x", padx=10, pady=5)

        # 全选按钮
        select_all_btn = ctk.CTkButton(btn_frame, text="全选",
                                     command=self.select_all_users,
                                     font=self.font_normal,
                                     width=80, height=30)
        select_all_btn.pack(side="left", padx=5)

        # 全不选按钮
        deselect_all_btn = ctk.CTkButton(btn_frame, text="全不选",
                                       command=self.deselect_all_users,
                                       font=self.font_normal,
                                       width=80, height=30)
        deselect_all_btn.pack(side="left", padx=5)

        # 刷新按钮
        refresh_btn = ctk.CTkButton(btn_frame, text="刷新",
                                  command=self.load_users,
                                  font=self.font_normal,
                                  width=80, height=30)
        refresh_btn.pack(side="left", padx=5)

        # 查询余额按钮
        self.query_balance_btn = ctk.CTkButton(
            btn_frame,
            text="查询余额",
            command=self.query_balances,
            fg_color=COLORS["primary"],
            font=self.font_normal,
            width=100, height=30
        )
        self.query_balance_btn.pack(side="left", padx=5)

        # 导出按钮
        export_btn = ctk.CTkButton(
            btn_frame,
            text="导出余额",
            command=self.export_balances,
            font=self.font_normal,
            width=100, height=30
        )
        export_btn.pack(side="left", padx=5)

        # 选中数量标签
        self.balance_selected_count_label = ctk.CTkLabel(btn_frame, text="已选择: 0 个",
                                               font=self.font_normal)
        self.balance_selected_count_label.pack(side="right", padx=5)

        # 使用Treeview创建用户列表（高性能）
        tree_container = tk.Frame(user_frame, bg="#2B2B2B")
        tree_container.pack(fill="both", expand=True, padx=10, pady=10)

        # 创建Treeview
        columns = ("username", "spot", "spot_assets", "funding", "futures", "total")
        self.balance_tree = ttk.Treeview(tree_container, columns=columns, show="tree headings",
                                     selectmode="none", height=20)

        # 定义列
        self.balance_tree.heading("#0", text="☑")
        self.balance_tree.heading("username", text="用户名")
        self.balance_tree.heading("spot", text="现货余额(USDT)")
        self.balance_tree.heading("spot_assets", text="现货持仓(>3U)")
        self.balance_tree.heading("funding", text="资金余额(USDT)")
        self.balance_tree.heading("futures", text="合约余额(USDT)")
        self.balance_tree.heading("total", text="总余额(USDT)")

        self.balance_tree.column("#0", width=40, anchor="center")
        self.balance_tree.column("username", width=120, anchor="w")
        self.balance_tree.column("spot", width=120, anchor="e")
        self.balance_tree.column("spot_assets", width=300, anchor="w")
        self.balance_tree.column("funding", width=120, anchor="e")
        self.balance_tree.column("futures", width=120, anchor="e")
        self.balance_tree.column("total", width=120, anchor="e")

        # 滚动条
        scrollbar = ttk.Scrollbar(tree_container, orient="vertical", command=self.balance_tree.yview)
        self.balance_tree.configure(yscrollcommand=scrollbar.set)

        self.balance_tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # 绑定点击事件
        self.balance_tree.bind("<Button-1>", lambda e: self.on_balance_tree_click(e))

        # 配置样式
        style = ttk.Style()
        style.theme_use('default')
        style.configure("Treeview",
                       background="#2B2B2B",
                       foreground="white",
                       fieldbackground="#2B2B2B",
                       borderwidth=0,
                       font=('Microsoft YaHei UI', 10))
        style.configure("Treeview.Heading",
                       background="#1E1E1E",
                       foreground="white",
                       borderwidth=1,
                       font=('Microsoft YaHei UI', 10, 'bold'))
        style.map('Treeview', background=[('selected', '#2E86DE')])

    def create_spot_trading_tab(self):
        """创建现货交易选项卡"""
        # 交易配置区域
        config_frame = ctk.CTkFrame(self.tab_spot)
        config_frame.pack(fill="x", padx=10, pady=10)

        config_title = ctk.CTkLabel(config_frame, text="📊 现货交易配置",
                                  font=self.font_large)
        config_title.pack(pady=(10, 5))

        # 配置参数行
        params_frame = ctk.CTkFrame(config_frame)
        params_frame.pack(fill="x", padx=10, pady=10)

        # 第一行：交易对和方向
        row1 = ctk.CTkFrame(params_frame)
        row1.pack(fill="x", pady=3)

        ctk.CTkLabel(row1, text="🪙 交易对:",
                   font=self.font_normal).pack(side="left", padx=(10, 5))

        self.spot_symbol_var = tk.StringVar(value="BTCUSDT")
        self.spot_symbol_entry = ctk.CTkEntry(row1, textvariable=self.spot_symbol_var,
                                            placeholder_text="BTCUSDT",
                                            font=self.font_normal,
                                            width=150)
        self.spot_symbol_entry.pack(side="left", padx=(0, 20))

        ctk.CTkLabel(row1, text="📈 方向:",
                   font=self.font_normal).pack(side="left", padx=(20, 5))

        self.spot_side_var = tk.StringVar(value="BUY")
        buy_radio = ctk.CTkRadioButton(row1, text="买入", variable=self.spot_side_var, value="BUY",
                                      font=self.font_normal)
        buy_radio.pack(side="left", padx=5)
        sell_radio = ctk.CTkRadioButton(row1, text="卖出", variable=self.spot_side_var, value="SELL",
                                       font=self.font_normal)
        sell_radio.pack(side="left", padx=5)

        # 第二行：交易金额/数量模式
        row2 = ctk.CTkFrame(params_frame)
        row2.pack(fill="x", pady=3)

        ctk.CTkLabel(row2, text="💰 金额模式:",
                   font=self.font_normal).pack(side="left", padx=(10, 5))

        self.spot_amount_mode_var = tk.StringVar(value="usdt")
        usdt_radio = ctk.CTkRadioButton(row2, text="USDT金额", variable=self.spot_amount_mode_var, value="usdt",
                                       font=self.font_normal, command=self.on_spot_amount_mode_change)
        usdt_radio.pack(side="left", padx=5)
        qty_radio = ctk.CTkRadioButton(row2, text="币种数量", variable=self.spot_amount_mode_var, value="quantity",
                                      font=self.font_normal, command=self.on_spot_amount_mode_change)
        qty_radio.pack(side="left", padx=5)
        sell_all_radio = ctk.CTkRadioButton(row2, text="全部卖出", variable=self.spot_amount_mode_var, value="sell_all",
                                           font=self.font_normal, command=self.on_spot_amount_mode_change)
        sell_all_radio.pack(side="left", padx=5)

        # 第三行：固定/随机
        row3 = ctk.CTkFrame(params_frame)
        row3.pack(fill="x", pady=3)

        ctk.CTkLabel(row3, text="🎲 数值模式:",
                   font=self.font_normal).pack(side="left", padx=(10, 5))

        self.spot_value_mode_var = tk.StringVar(value="fixed")
        fixed_radio = ctk.CTkRadioButton(row3, text="固定值", variable=self.spot_value_mode_var, value="fixed",
                                        font=self.font_normal, command=self.on_spot_value_mode_change)
        fixed_radio.pack(side="left", padx=5)
        random_radio = ctk.CTkRadioButton(row3, text="随机范围", variable=self.spot_value_mode_var, value="random",
                                         font=self.font_normal, command=self.on_spot_value_mode_change)
        random_radio.pack(side="left", padx=5)

        # 第四行：固定值输入
        row4 = ctk.CTkFrame(params_frame)
        row4.pack(fill="x", pady=3)

        self.spot_fixed_label = ctk.CTkLabel(row4, text="固定USDT金额:",
                                           font=self.font_normal)
        self.spot_fixed_label.pack(side="left", padx=(10, 5))

        self.spot_fixed_value_var = tk.StringVar(value="10")
        self.spot_fixed_value_entry = ctk.CTkEntry(row4, textvariable=self.spot_fixed_value_var,
                                                  placeholder_text="10",
                                                  font=self.font_normal,
                                                  width=150)
        self.spot_fixed_value_entry.pack(side="left", padx=(0, 20))

        # 第五行：随机范围输入
        row5 = ctk.CTkFrame(params_frame)
        row5.pack(fill="x", pady=3)

        self.spot_random_label = ctk.CTkLabel(row5, text="随机USDT范围:",
                                            font=self.font_normal)
        self.spot_random_label.pack(side="left", padx=(10, 5))

        self.spot_min_value_var = tk.StringVar(value="5")
        self.spot_min_value_entry = ctk.CTkEntry(row5, textvariable=self.spot_min_value_var,
                                                placeholder_text="最小值",
                                                font=self.font_normal,
                                                width=100)
        self.spot_min_value_entry.pack(side="left", padx=(0, 5))

        ctk.CTkLabel(row5, text="~", font=self.font_normal).pack(side="left", padx=5)

        self.spot_max_value_var = tk.StringVar(value="20")
        self.spot_max_value_entry = ctk.CTkEntry(row5, textvariable=self.spot_max_value_var,
                                                placeholder_text="最大值",
                                                font=self.font_normal,
                                                width=100)
        self.spot_max_value_entry.pack(side="left", padx=(5, 0))

        # 保存row4和row5的引用
        self.spot_fixed_row = row4
        self.spot_random_row = row5

        # 初始隐藏随机范围输入（固定值是默认显示的）
        row5.pack_forget()

        # 用户选择区域
        user_frame = ctk.CTkFrame(self.tab_spot)
        user_frame.pack(fill="both", expand=True, padx=10, pady=10)
        user_frame.configure(height=300)

        user_title = ctk.CTkLabel(user_frame, text="👥 用户选择",
                                font=self.font_large)
        user_title.pack(pady=(10, 5))

        # 筛选和控制行
        filter_frame = ctk.CTkFrame(user_frame)
        filter_frame.pack(fill="x", padx=10, pady=5)

        # 用户名筛选
        ctk.CTkLabel(filter_frame, text="🔍 用户名:",
                   font=self.font_normal).pack(side="left", padx=(5, 5))

        self.spot_username_filter_entry = ctk.CTkEntry(filter_frame,
                                                      placeholder_text="输入关键词筛选用户",
                                                      font=self.font_normal,
                                                      width=200)
        self.spot_username_filter_entry.pack(side="left", padx=(0, 10))

        # 应用筛选按钮
        apply_filter_btn = ctk.CTkButton(filter_frame, text="应用",
                                       command=lambda: self.apply_spot_user_filter(),
                                       font=self.font_normal,
                                       width=80, height=30)
        apply_filter_btn.pack(side="left", padx=5)

        # 清除筛选按钮
        clear_filter_btn = ctk.CTkButton(filter_frame, text="清除",
                                       command=lambda: self.clear_spot_user_filter(),
                                       font=self.font_normal,
                                       width=80, height=30,
                                       fg_color="gray")
        clear_filter_btn.pack(side="left", padx=5)

        # 操作按钮行
        btn_frame = ctk.CTkFrame(user_frame)
        btn_frame.pack(fill="x", padx=10, pady=5)

        # 全选按钮
        select_all_btn = ctk.CTkButton(btn_frame, text="全选",
                                     command=lambda: self.select_all_spot_users(),
                                     font=self.font_normal,
                                     width=80, height=30)
        select_all_btn.pack(side="left", padx=5)

        # 全不选按钮
        deselect_all_btn = ctk.CTkButton(btn_frame, text="全不选",
                                       command=lambda: self.deselect_all_spot_users(),
                                       font=self.font_normal,
                                       width=80, height=30)
        deselect_all_btn.pack(side="left", padx=5)

        # 执行交易按钮
        self.execute_spot_btn = ctk.CTkButton(
            btn_frame,
            text="🚀 执行现货交易",
            command=self.execute_spot_trading,
            fg_color=COLORS["success"],
            font=self.font_large,
            width=150, height=35
        )
        self.execute_spot_btn.pack(side="left", padx=20)

        # 选中数量标签
        self.spot_selected_count_label = ctk.CTkLabel(btn_frame, text="已选择: 0 个",
                                                    font=self.font_normal)
        self.spot_selected_count_label.pack(side="right", padx=5)

        # 使用Treeview创建用户列表
        tree_container = tk.Frame(user_frame, bg="#2B2B2B")
        tree_container.pack(fill="both", expand=True, padx=10, pady=10)

        # 创建Treeview
        columns = ("username", "status")
        self.spot_user_tree = ttk.Treeview(tree_container, columns=columns, show="tree headings",
                                          selectmode="none", height=10)

        # 定义列
        self.spot_user_tree.heading("#0", text="☑")
        self.spot_user_tree.heading("username", text="用户名")
        self.spot_user_tree.heading("status", text="交易状态")

        self.spot_user_tree.column("#0", width=40, anchor="center")
        self.spot_user_tree.column("username", width=200, anchor="w")
        self.spot_user_tree.column("status", width=400, anchor="w")

        # 滚动条
        scrollbar = ttk.Scrollbar(tree_container, orient="vertical", command=self.spot_user_tree.yview)
        self.spot_user_tree.configure(yscrollcommand=scrollbar.set)

        self.spot_user_tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # 绑定点击事件
        self.spot_user_tree.bind("<Button-1>", lambda e: self.on_spot_user_tree_click(e))

        # 初始化数据
        self.spot_user_checked = {}
        self.spot_user_filter_keyword = ""
        self.spot_all_usernames = []
        self.load_spot_users()

    def create_futures_trading_tab(self):
        """创建合约交易选项卡"""
        # 交易配置区域
        config_frame = ctk.CTkFrame(self.tab_futures)
        config_frame.pack(fill="x", padx=10, pady=10)

        config_title = ctk.CTkLabel(config_frame, text="📊 合约交易配置",
                                  font=self.font_large)
        config_title.pack(pady=(10, 5))

        # 配置参数行
        params_frame = ctk.CTkFrame(config_frame)
        params_frame.pack(fill="x", padx=10, pady=10)

        # 第一行：交易对和方向
        row1 = ctk.CTkFrame(params_frame)
        row1.pack(fill="x", pady=3)

        ctk.CTkLabel(row1, text="🪙 交易对:",
                   font=self.font_normal).pack(side="left", padx=(10, 5))

        self.futures_symbol_var = tk.StringVar(value="BTCUSDT")
        self.futures_symbol_entry = ctk.CTkEntry(row1, textvariable=self.futures_symbol_var,
                                                placeholder_text="BTCUSDT",
                                                font=self.font_normal,
                                                width=150)
        self.futures_symbol_entry.pack(side="left", padx=(0, 20))

        ctk.CTkLabel(row1, text="📈 方向:",
                   font=self.font_normal).pack(side="left", padx=(20, 5))

        self.futures_side_var = tk.StringVar(value="BUY")
        buy_long_radio = ctk.CTkRadioButton(row1, text="开多", variable=self.futures_side_var, value="BUY",
                                           font=self.font_normal)
        buy_long_radio.pack(side="left", padx=5)
        sell_short_radio = ctk.CTkRadioButton(row1, text="开空", variable=self.futures_side_var, value="SELL",
                                             font=self.font_normal)
        sell_short_radio.pack(side="left", padx=5)

        # 第二行：USDT金额模式（固定/随机）
        row2 = ctk.CTkFrame(params_frame)
        row2.pack(fill="x", pady=3)

        ctk.CTkLabel(row2, text="🎲 数值模式:",
                   font=self.font_normal).pack(side="left", padx=(10, 5))

        self.futures_value_mode_var = tk.StringVar(value="fixed")
        fixed_radio = ctk.CTkRadioButton(row2, text="固定值", variable=self.futures_value_mode_var, value="fixed",
                                        font=self.font_normal, command=self.on_futures_value_mode_change)
        fixed_radio.pack(side="left", padx=5)
        random_radio = ctk.CTkRadioButton(row2, text="随机范围", variable=self.futures_value_mode_var, value="random",
                                         font=self.font_normal, command=self.on_futures_value_mode_change)
        random_radio.pack(side="left", padx=5)

        # 第三行：固定值输入
        row3 = ctk.CTkFrame(params_frame)
        row3.pack(fill="x", pady=3)

        ctk.CTkLabel(row3, text="固定仓位价值(USDT):",
                   font=self.font_normal).pack(side="left", padx=(10, 5))

        self.futures_fixed_value_var = tk.StringVar(value="10")
        self.futures_fixed_value_entry = ctk.CTkEntry(row3, textvariable=self.futures_fixed_value_var,
                                                     placeholder_text="10",
                                                     font=self.font_normal,
                                                     width=150)
        self.futures_fixed_value_entry.pack(side="left", padx=(0, 20))

        # 第四行：随机范围输入
        row4 = ctk.CTkFrame(params_frame)
        row4.pack(fill="x", pady=3)

        ctk.CTkLabel(row4, text="随机仓位范围(USDT):",
                   font=self.font_normal).pack(side="left", padx=(10, 5))

        self.futures_min_value_var = tk.StringVar(value="5")
        self.futures_min_value_entry = ctk.CTkEntry(row4, textvariable=self.futures_min_value_var,
                                                   placeholder_text="最小值",
                                                   font=self.font_normal,
                                                   width=100)
        self.futures_min_value_entry.pack(side="left", padx=(0, 5))

        ctk.CTkLabel(row4, text="~", font=self.font_normal).pack(side="left", padx=5)

        self.futures_max_value_var = tk.StringVar(value="20")
        self.futures_max_value_entry = ctk.CTkEntry(row4, textvariable=self.futures_max_value_var,
                                                   placeholder_text="最大值",
                                                   font=self.font_normal,
                                                   width=100)
        self.futures_max_value_entry.pack(side="left", padx=(5, 0))

        # 保存row3和row4的引用
        self.futures_fixed_row = row3
        self.futures_random_row = row4

        # 初始隐藏随机范围输入
        row4.pack_forget()

        # 用户选择区域
        user_frame = ctk.CTkFrame(self.tab_futures)
        user_frame.pack(fill="both", expand=True, padx=10, pady=10)

        user_title = ctk.CTkLabel(user_frame, text="👥 用户选择",
                                font=self.font_large)
        user_title.pack(pady=(10, 5))

        # 筛选和控制行
        filter_frame = ctk.CTkFrame(user_frame)
        filter_frame.pack(fill="x", padx=10, pady=5)

        # 用户名筛选
        ctk.CTkLabel(filter_frame, text="🔍 用户名:",
                   font=self.font_normal).pack(side="left", padx=(5, 5))

        self.futures_username_filter_entry = ctk.CTkEntry(filter_frame,
                                                         placeholder_text="输入关键词筛选用户",
                                                         font=self.font_normal,
                                                         width=200)
        self.futures_username_filter_entry.pack(side="left", padx=(0, 10))

        # 应用筛选按钮
        apply_filter_btn = ctk.CTkButton(filter_frame, text="应用",
                                       command=lambda: self.apply_futures_user_filter(),
                                       font=self.font_normal,
                                       width=80, height=30)
        apply_filter_btn.pack(side="left", padx=5)

        # 清除筛选按钮
        clear_filter_btn = ctk.CTkButton(filter_frame, text="清除",
                                       command=lambda: self.clear_futures_user_filter(),
                                       font=self.font_normal,
                                       width=80, height=30,
                                       fg_color="gray")
        clear_filter_btn.pack(side="left", padx=5)

        # 操作按钮行
        btn_frame = ctk.CTkFrame(user_frame)
        btn_frame.pack(fill="x", padx=10, pady=5)

        # 全选按钮
        select_all_btn = ctk.CTkButton(btn_frame, text="全选",
                                     command=lambda: self.select_all_futures_users(),
                                     font=self.font_normal,
                                     width=80, height=30)
        select_all_btn.pack(side="left", padx=5)

        # 全不选按钮
        deselect_all_btn = ctk.CTkButton(btn_frame, text="全不选",
                                       command=lambda: self.deselect_all_futures_users(),
                                       font=self.font_normal,
                                       width=80, height=30)
        deselect_all_btn.pack(side="left", padx=5)

        # 查询持仓按钮
        self.query_positions_btn = ctk.CTkButton(
            btn_frame,
            text="🔍 查询持仓",
            command=self.query_futures_positions,
            fg_color=COLORS["primary"],
            font=self.font_normal,
            width=100, height=30
        )
        self.query_positions_btn.pack(side="left", padx=5)

        # 执行开仓按钮
        self.execute_futures_btn = ctk.CTkButton(
            btn_frame,
            text="🚀 执行开仓",
            command=self.execute_futures_trading,
            fg_color=COLORS["success"],
            font=self.font_large,
            width=120, height=35
        )
        self.execute_futures_btn.pack(side="left", padx=10)

        # 一键平仓按钮
        self.close_positions_btn = ctk.CTkButton(
            btn_frame,
            text="🔴 一键平仓",
            command=self.close_all_futures_positions,
            fg_color=COLORS["danger"],
            font=self.font_large,
            width=120, height=35
        )
        self.close_positions_btn.pack(side="left", padx=5)

        # 选中数量标签
        self.futures_selected_count_label = ctk.CTkLabel(btn_frame, text="已选择: 0 个",
                                                        font=self.font_normal)
        self.futures_selected_count_label.pack(side="right", padx=5)

        # 使用Treeview创建用户列表（包含持仓信息）
        tree_container = tk.Frame(user_frame, bg="#2B2B2B")
        tree_container.pack(fill="both", expand=True, padx=10, pady=10)

        # 创建Treeview
        columns = ("username", "positions", "status")
        self.futures_user_tree = ttk.Treeview(tree_container, columns=columns, show="tree headings",
                                             selectmode="none", height=10)

        # 定义列
        self.futures_user_tree.heading("#0", text="☑")
        self.futures_user_tree.heading("username", text="用户名")
        self.futures_user_tree.heading("positions", text="当前持仓")
        self.futures_user_tree.heading("status", text="交易状态")

        self.futures_user_tree.column("#0", width=40, anchor="center")
        self.futures_user_tree.column("username", width=150, anchor="w")
        self.futures_user_tree.column("positions", width=300, anchor="w")
        self.futures_user_tree.column("status", width=250, anchor="w")

        # 滚动条
        scrollbar = ttk.Scrollbar(tree_container, orient="vertical", command=self.futures_user_tree.yview)
        self.futures_user_tree.configure(yscrollcommand=scrollbar.set)

        self.futures_user_tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # 绑定点击事件
        self.futures_user_tree.bind("<Button-1>", lambda e: self.on_futures_user_tree_click(e))

        # 初始化数据
        self.futures_user_checked = {}
        self.futures_user_filter_keyword = ""
        self.futures_all_usernames = []
        self.futures_user_positions = {}  # 存储每个用户的持仓信息（格式化字符串）
        self.futures_user_positions_data = {}  # 存储每个用户的完整持仓数据（JSON对象）
        self.load_futures_users()

    def create_orders_tab(self):
        """创建订单历史选项卡"""
        # 配置区域
        config_frame = ctk.CTkFrame(self.tab_orders)
        config_frame.pack(fill="x", padx=10, pady=10)

        config_title = ctk.CTkLabel(config_frame, text="⚙️ 查询配置",
                                  font=self.font_large)
        config_title.pack(pady=(10, 5))

        # 配置参数行
        params_frame = ctk.CTkFrame(config_frame)
        params_frame.pack(fill="x", padx=10, pady=10)

        # 时间范围选择
        ctk.CTkLabel(params_frame, text="时间范围:",
                   font=self.font_normal).pack(side="left", padx=(10, 5))

        self.order_history_days_var = tk.StringVar(value="7")
        days_combo = ctk.CTkComboBox(
            params_frame,
            variable=self.order_history_days_var,
            values=["1", "3", "7", "15", "30"],
            font=self.font_normal,
            width=100
        )
        days_combo.pack(side="left", padx=(0, 5))

        ctk.CTkLabel(params_frame, text="天",
                   font=self.font_normal).pack(side="left", padx=(0, 20))

        # 用户选择区域
        user_frame = ctk.CTkFrame(self.tab_orders)
        user_frame.pack(fill="both", expand=True, padx=10, pady=10)

        user_title = ctk.CTkLabel(user_frame, text="👥 用户选择",
                                font=self.font_large)
        user_title.pack(pady=(10, 5))

        # 筛选和控制行
        filter_frame = ctk.CTkFrame(user_frame)
        filter_frame.pack(fill="x", padx=10, pady=5)

        # 用户名筛选
        ctk.CTkLabel(filter_frame, text="🔍 用户名:",
                   font=self.font_normal).pack(side="left", padx=(5, 5))

        self.order_username_filter_entry = ctk.CTkEntry(filter_frame,
                                                       placeholder_text="输入关键词筛选用户",
                                                       font=self.font_normal,
                                                       width=200)
        self.order_username_filter_entry.pack(side="left", padx=(0, 10))

        # 应用筛选按钮
        apply_filter_btn = ctk.CTkButton(filter_frame, text="应用",
                                       command=self.apply_order_user_filter,
                                       font=self.font_normal,
                                       width=80, height=30)
        apply_filter_btn.pack(side="left", padx=5)

        # 清除筛选按钮
        clear_filter_btn = ctk.CTkButton(filter_frame, text="清除",
                                       command=self.clear_order_user_filter,
                                       font=self.font_normal,
                                       width=80, height=30,
                                       fg_color="gray")
        clear_filter_btn.pack(side="left", padx=5)

        # 操作按钮行
        btn_frame = ctk.CTkFrame(user_frame)
        btn_frame.pack(fill="x", padx=10, pady=5)

        # 全选按钮
        select_all_btn = ctk.CTkButton(btn_frame, text="全选",
                                     command=self.select_all_order_users,
                                     font=self.font_normal,
                                     width=80, height=30)
        select_all_btn.pack(side="left", padx=5)

        # 全不选按钮
        deselect_all_btn = ctk.CTkButton(btn_frame, text="全不选",
                                       command=self.deselect_all_order_users,
                                       font=self.font_normal,
                                       width=80, height=30)
        deselect_all_btn.pack(side="left", padx=5)

        # 查询订单按钮
        self.query_orders_btn = ctk.CTkButton(
            btn_frame,
            text="🔍 查询订单",
            command=self.query_order_history,
            fg_color=COLORS["primary"],
            font=self.font_large,
            width=120, height=35
        )
        self.query_orders_btn.pack(side="left", padx=20)

        # 选中数量标签
        self.order_selected_count_label = ctk.CTkLabel(btn_frame, text="已选择: 0 个",
                                                      font=self.font_normal)
        self.order_selected_count_label.pack(side="right", padx=5)

        # 使用Treeview创建用户列表
        tree_container = tk.Frame(user_frame, bg="#2B2B2B")
        tree_container.pack(fill="both", expand=True, padx=10, pady=10)

        # 创建Treeview
        columns = ("username", "status")
        self.order_user_tree = ttk.Treeview(tree_container, columns=columns, show="tree headings",
                                           selectmode="none", height=10)

        # 定义列
        self.order_user_tree.heading("#0", text="☑")
        self.order_user_tree.heading("username", text="用户名")
        self.order_user_tree.heading("status", text="查询状态")

        self.order_user_tree.column("#0", width=40, anchor="center")
        self.order_user_tree.column("username", width=200, anchor="w")
        self.order_user_tree.column("status", width=400, anchor="w")

        # 滚动条
        scrollbar = ttk.Scrollbar(tree_container, orient="vertical", command=self.order_user_tree.yview)
        self.order_user_tree.configure(yscrollcommand=scrollbar.set)

        self.order_user_tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # 绑定点击事件
        self.order_user_tree.bind("<Button-1>", lambda e: self.on_order_user_tree_click(e))

        # 初始化数据
        self.order_user_checked = {}
        self.order_user_filter_keyword = ""
        self.order_all_usernames = []
        self.order_user_orders = {}  # 存储每个用户的订单数据
        self.load_order_history_users()

    def load_users(self):
        """加载用户列表 - 使用Treeview高性能加载"""
        try:
            # 更新持久化的选中用户集合（从当前UI状态）
            current_selected = self.get_selected_users()
            self.persistent_selected_users.update(current_selected)
            logger.info(f"重新加载前已选中 {len(self.persistent_selected_users)} 个用户")

            # 清空现有列表
            for item in self.balance_tree.get_children():
                self.balance_tree.delete(item)

            users = self.user_manager.get_all_users()

            if not users:
                logger.warning("暂无用户数据")
                return

            # 保存所有用户名
            all_user_list = sorted(users.keys())

            # 应用累积筛选：显示匹配关键词的用户 + 已勾选的用户
            if self.username_filter_keyword:
                # 匹配关键词的用户
                matched_users = [
                    username for username in all_user_list
                    if self.username_filter_keyword.lower() in username.lower()
                ]
                # 已勾选的用户（即使不匹配关键词也要显示）
                checked_users = [
                    username for username in all_user_list
                    if self.user_checked.get(username, False) or username in self.persistent_selected_users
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
                    self.user_checked[username] = username in self.persistent_selected_users

                # 更新显示
                self.refresh_user_in_tree(username)

            # 更新选中数量
            self.update_selected_count()

            logger.info(f"用户列表加载完成，共 {len(self.all_usernames)} 个用户")

        except Exception as e:
            logger.error(f"加载用户列表失败: {e}")
            import traceback
            logger.error(traceback.format_exc())

    def refresh_user_in_tree(self, username: str):
        """刷新树中的单个用户显示"""
        # 查找是否已存在
        for item in self.balance_tree.get_children():
            if self.balance_tree.item(item, "values")[0] == username:
                self.balance_tree.delete(item)
                break

        # 获取选中状态
        checked = self.user_checked.get(username, False)
        checkbox = "☑" if checked else "☐"

        # 如果有余额数据，显示余额；否则显示"-"
        if username in self.user_balance_data:
            data = self.user_balance_data[username]

            # 格式化现货持仓（>3U的代币）
            spot_assets_str = "-"
            if 'spot_assets' in data and data['spot_assets']:
                assets_list = [f"{asset['asset']}:{asset['value']:.2f}U" for asset in data['spot_assets']]
                spot_assets_str = ", ".join(assets_list) if assets_list else "-"

            values = (
                username,
                f"{data['spot']:.2f}" if data['spot'] is not None else "-",
                spot_assets_str,
                f"{data['funding']:.2f}" if data['funding'] is not None else "-",
                f"{data['futures']:.2f}" if data['futures'] is not None else "-",
                f"{data['total']:.2f}" if data['total'] is not None else "-"
            )
            tag = 'success' if data.get('success', False) else 'error'
        else:
            values = (username, "-", "-", "-", "-", "-")
            tag = 'normal'

        self.balance_tree.insert("", "end", text=checkbox, values=values, tags=(tag,))

        # 配置tag颜色
        self.balance_tree.tag_configure('success', foreground='#00D2D3')
        self.balance_tree.tag_configure('error', foreground='#FF3838')
        self.balance_tree.tag_configure('normal', foreground='white')

    def on_balance_tree_click(self, event):
        """处理余额树点击事件"""
        region = self.balance_tree.identify("region", event.x, event.y)
        if region == "tree":
            item = self.balance_tree.identify_row(event.y)
            if item:
                # 获取用户名
                values = self.balance_tree.item(item, "values")
                username = values[0]

                # 切换选中状态
                self.user_checked[username] = not self.user_checked.get(username, False)

                # 更新持久化集合
                if self.user_checked[username]:
                    self.persistent_selected_users.add(username)
                else:
                    self.persistent_selected_users.discard(username)

                # 更新复选框显示
                checkbox = "☑" if self.user_checked[username] else "☐"
                self.balance_tree.item(item, text=checkbox)

                # 更新选中数量
                self.update_selected_count()

    def select_all_users(self):
        """全选用户"""
        for item in self.balance_tree.get_children():
            username = self.balance_tree.item(item, "values")[0]
            self.user_checked[username] = True
            self.persistent_selected_users.add(username)
            self.balance_tree.item(item, text="☑")
        self.update_selected_count()

    def deselect_all_users(self):
        """全不选用户"""
        for item in self.balance_tree.get_children():
            username = self.balance_tree.item(item, "values")[0]
            self.user_checked[username] = False
            self.persistent_selected_users.discard(username)
            self.balance_tree.item(item, text="☐")
        self.update_selected_count()

    def update_selected_count(self):
        """更新已选择用户数量"""
        selected_count = sum(1 for checked in self.user_checked.values() if checked)
        self.balance_selected_count_label.configure(text=f"已选择: {selected_count} 个")

    def apply_user_filter(self):
        """应用用户筛选"""
        try:
            # 获取筛选关键词
            keyword = self.username_filter_entry.get().strip().lower()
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

    def get_selected_users(self) -> List[str]:
        """获取选中的用户列表"""
        return [username for username, checked in self.user_checked.items() if checked]

    def query_balances(self):
        """查询余额"""
        selected_users = self.get_selected_users()

        if not selected_users:
            messagebox.showwarning("提示", "请选择至少一个用户")
            return

        # 在后台线程执行
        threading.Thread(target=self._query_balances_thread, args=(selected_users,), daemon=True).start()

    def _query_balances_thread(self, usernames: List[str]):
        """查询余额的后台线程 - 使用服务器上的trading_agent.py"""
        from concurrent.futures import ThreadPoolExecutor, as_completed
        import threading

        self.query_balance_btn.configure(state="disabled", text="查询中...")

        # 清空现有余额数据
        for username in usernames:
            self.user_balance_data[username] = {
                'spot': None,
                'funding': None,
                'futures': None,
                'total': None,
                'success': False
            }

        success_count = 0
        fail_count = 0
        lock = threading.Lock()
        bindings = self.config_manager.get_all_bindings()

        def query_single_user(username):
            """查询单个用户余额"""
            nonlocal success_count, fail_count
            try:
                # 获取用户的服务器绑定信息
                if username not in bindings:
                    with lock:
                        self.user_balance_data[username] = {
                            'spot': None,
                            'funding': None,
                            'futures': None,
                            'total': None,
                            'success': False,
                            'error': '未绑定服务器'
                        }
                        fail_count += 1
                        self.refresh_user_in_tree(username)
                    return

                binding = bindings[username]
                server_info = binding.server_info

                # 执行余额查询命令
                command = f'python3 trading_agent.py balance "{username}"'
                logger.info(f"查询用户 {username} 余额: {command}")

                success, output, error = self.server_manager.execute_command(server_info, command)

                if success:
                    # 解析输出
                    try:
                        # 查找JSON结果
                        lines = output.strip().split('\n')
                        result_line = None

                        for line in lines:
                            if '余额查询结果:' in line:
                                result_line = line.split('余额查询结果:', 1)[1].strip()
                                break

                        if result_line:
                            # 解析JSON
                            try:
                                result_data = json.loads(result_line)
                            except json.JSONDecodeError:
                                result_data = eval(result_line)

                            if result_data.get('success'):
                                balance_info = result_data['balance']
                                usdt_info = balance_info.get('usdt', {})
                                usdt_balances = usdt_info.get('balances', {})

                                spot_balance = usdt_balances.get('MAIN', 0.0)
                                funding_balance = usdt_balances.get('CARD', 0.0)
                                futures_balance = usdt_balances.get('FUTURE', 0.0)
                                total_balance = sum(usdt_balances.values())

                                # 提取现货持仓详情（transferBtc > 3的资产）
                                spot_assets = usdt_info.get('spot_assets', [])

                                with lock:
                                    self.user_balance_data[username] = {
                                        'spot': spot_balance,
                                        'funding': funding_balance,
                                        'futures': futures_balance,
                                        'total': total_balance,
                                        'spot_assets': spot_assets,
                                        'success': True
                                    }
                                    success_count += 1
                                    self.refresh_user_in_tree(username)
                            else:
                                with lock:
                                    self.user_balance_data[username] = {
                                        'spot': None,
                                        'funding': None,
                                        'futures': None,
                                        'total': None,
                                        'success': False,
                                        'error': result_data.get('error', '查询失败')
                                    }
                                    fail_count += 1
                                    self.refresh_user_in_tree(username)
                        else:
                            with lock:
                                self.user_balance_data[username] = {
                                    'spot': None,
                                    'funding': None,
                                    'futures': None,
                                    'total': None,
                                    'success': False,
                                    'error': '无法解析结果'
                                }
                                fail_count += 1
                                self.refresh_user_in_tree(username)

                    except Exception as e:
                        logger.error(f"解析结果失败: {e}")
                        with lock:
                            self.user_balance_data[username] = {
                                'spot': None,
                                'funding': None,
                                'futures': None,
                                'total': None,
                                'success': False,
                                'error': f'解析失败: {str(e)[:20]}'
                            }
                            fail_count += 1
                            self.refresh_user_in_tree(username)
                else:
                    with lock:
                        self.user_balance_data[username] = {
                            'spot': None,
                            'funding': None,
                            'futures': None,
                            'total': None,
                            'success': False,
                            'error': f'命令失败: {error[:30]}'
                        }
                        fail_count += 1
                        self.refresh_user_in_tree(username)

            except Exception as e:
                logger.error(f"查询用户 {username} 余额失败: {e}")
                import traceback
                logger.error(traceback.format_exc())
                with lock:
                    self.user_balance_data[username] = {
                        'spot': None,
                        'funding': None,
                        'futures': None,
                        'total': None,
                        'success': False,
                        'error': f'异常: {str(e)[:20]}'
                    }
                    fail_count += 1
                    self.refresh_user_in_tree(username)

        # 使用线程池并发查询（最多20个并发）
        max_workers = min(20, len(usernames))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {executor.submit(query_single_user, username): username for username in usernames}
            for future in as_completed(futures):
                pass  # 结果已在回调中处理

        self.query_balance_btn.configure(state="normal", text="查询余额")
        messagebox.showinfo("完成", f"查询完成\n成功: {success_count}\n失败: {fail_count}")

    def export_balances(self):
        """导出余额数据"""
        messagebox.showinfo("提示", "导出功能开发中...")

    # ==================== 现货交易辅助方法 ====================

    def on_spot_amount_mode_change(self):
        """切换金额模式时更新标签"""
        mode = self.spot_amount_mode_var.get()

        if mode == "sell_all":
            # 全部卖出模式：自动切换到卖出，隐藏所有数值输入
            self.spot_side_var.set("SELL")
            # 隐藏固定值和随机范围输入
            self.spot_fixed_row.pack_forget()
            self.spot_random_row.pack_forget()
        else:
            # 显示数值输入框
            if mode == "usdt":
                self.spot_fixed_label.configure(text="固定USDT金额:")
                self.spot_random_label.configure(text="随机USDT范围:")
            else:
                self.spot_fixed_label.configure(text="固定币种数量:")
                self.spot_random_label.configure(text="随机币种范围:")

            # 重新应用数值模式的显示/隐藏逻辑
            self.on_spot_value_mode_change()

    def on_spot_value_mode_change(self):
        """切换数值模式时显示/隐藏输入框"""
        # 如果是全部卖出模式，不显示任何输入框
        if self.spot_amount_mode_var.get() == "sell_all":
            return

        mode = self.spot_value_mode_var.get()
        if mode == "fixed":
            # 显示固定值输入框，隐藏随机范围
            self.spot_fixed_row.pack(fill="x", pady=3, before=self.spot_random_row)
            self.spot_random_row.pack_forget()
        else:
            # 显示随机范围输入框，隐藏固定值
            self.spot_fixed_row.pack_forget()
            self.spot_random_row.pack(fill="x", pady=3)

    def load_spot_users(self):
        """加载现货交易的用户列表"""
        try:
            # 清空现有列表
            for item in self.spot_user_tree.get_children():
                self.spot_user_tree.delete(item)

            users = self.user_manager.get_all_users()
            if not users:
                logger.warning("暂无用户数据")
                return

            # 保存所有用户名
            all_user_list = sorted(users.keys())

            # 应用累积筛选：显示匹配关键词的用户 + 已勾选的用户
            if self.spot_user_filter_keyword:
                # 匹配关键词的用户
                matched_users = [
                    username for username in all_user_list
                    if self.spot_user_filter_keyword.lower() in username.lower()
                ]
                # 已勾选的用户（即使不匹配关键词也要显示）
                checked_users = [
                    username for username in all_user_list
                    if self.spot_user_checked.get(username, False)
                ]
                # 合并并去重
                self.spot_all_usernames = sorted(list(set(matched_users + checked_users)))
                logger.info(f"现货交易筛选关键词 '{self.spot_user_filter_keyword}': 匹配 {len(matched_users)} 个，已选 {len(checked_users)} 个，总显示 {len(self.spot_all_usernames)} 个用户")
            else:
                self.spot_all_usernames = all_user_list

            # 加载用户到树
            for username in self.spot_all_usernames:
                if username not in self.spot_user_checked:
                    self.spot_user_checked[username] = False

                checked = self.spot_user_checked.get(username, False)
                checkbox = "☑" if checked else "☐"

                self.spot_user_tree.insert("", "end", text=checkbox, values=(username, "待执行"), tags=('normal',))

            # 配置tag颜色
            self.spot_user_tree.tag_configure('success', foreground='#00D2D3')
            self.spot_user_tree.tag_configure('error', foreground='#FF3838')
            self.spot_user_tree.tag_configure('normal', foreground='white')

            # 更新选中数量
            self.update_spot_selected_count()

            logger.info(f"现货交易用户列表加载完成，共 {len(self.spot_all_usernames)} 个用户")

        except Exception as e:
            logger.error(f"加载现货交易用户列表失败: {e}")
            import traceback
            logger.error(traceback.format_exc())

    def on_spot_user_tree_click(self, event):
        """处理现货用户树点击事件"""
        region = self.spot_user_tree.identify("region", event.x, event.y)
        if region == "tree":
            item = self.spot_user_tree.identify_row(event.y)
            if item:
                values = self.spot_user_tree.item(item, "values")
                username = values[0]

                # 切换选中状态
                self.spot_user_checked[username] = not self.spot_user_checked.get(username, False)

                # 更新复选框显示
                checkbox = "☑" if self.spot_user_checked[username] else "☐"
                self.spot_user_tree.item(item, text=checkbox)

                # 更新选中数量
                self.update_spot_selected_count()

    def select_all_spot_users(self):
        """全选现货交易用户"""
        for item in self.spot_user_tree.get_children():
            username = self.spot_user_tree.item(item, "values")[0]
            self.spot_user_checked[username] = True
            self.spot_user_tree.item(item, text="☑")
        self.update_spot_selected_count()

    def deselect_all_spot_users(self):
        """全不选现货交易用户"""
        for item in self.spot_user_tree.get_children():
            username = self.spot_user_tree.item(item, "values")[0]
            self.spot_user_checked[username] = False
            self.spot_user_tree.item(item, text="☐")
        self.update_spot_selected_count()

    def update_spot_selected_count(self):
        """更新现货已选择用户数量"""
        selected_count = sum(1 for checked in self.spot_user_checked.values() if checked)
        self.spot_selected_count_label.configure(text=f"已选择: {selected_count} 个")

    def apply_spot_user_filter(self):
        """应用现货用户筛选"""
        try:
            keyword = self.spot_username_filter_entry.get().strip().lower()
            self.spot_user_filter_keyword = keyword
            self.load_spot_users()
            logger.info(f"应用现货用户筛选: 关键词='{keyword}'")
        except Exception as e:
            logger.error(f"应用筛选失败: {e}")
            messagebox.showwarning("提示", f"筛选失败: {e}")

    def clear_spot_user_filter(self):
        """清除现货用户筛选"""
        self.spot_username_filter_entry.delete(0, 'end')
        self.spot_user_filter_keyword = ""
        self.load_spot_users()
        logger.info("已清除现货用户筛选")

    def get_selected_spot_users(self) -> List[str]:
        """获取选中的现货交易用户列表"""
        return [username for username, checked in self.spot_user_checked.items() if checked]

    def execute_spot_trading(self):
        """执行现货交易"""
        selected_users = self.get_selected_spot_users()

        if not selected_users:
            messagebox.showwarning("提示", "请选择至少一个用户")
            return

        # 获取交易参数
        symbol = self.spot_symbol_var.get().strip().upper()
        if not symbol:
            messagebox.showwarning("提示", "请输入交易对")
            return

        side = self.spot_side_var.get()
        amount_mode = self.spot_amount_mode_var.get()
        value_mode = self.spot_value_mode_var.get()

        # 验证参数（全部卖出模式跳过）
        if amount_mode != "sell_all":
            try:
                if value_mode == "fixed":
                    fixed_value = float(self.spot_fixed_value_var.get())
                    if fixed_value <= 0:
                        messagebox.showwarning("提示", "数值必须大于0")
                        return
                else:
                    min_value = float(self.spot_min_value_var.get())
                    max_value = float(self.spot_max_value_var.get())
                    if min_value <= 0 or max_value <= 0:
                        messagebox.showwarning("提示", "数值必须大于0")
                        return
                    if min_value >= max_value:
                        messagebox.showwarning("提示", "最小值必须小于最大值")
                        return
            except ValueError:
                messagebox.showwarning("提示", "请输入有效的数值")
                return

        # 确认对话框
        side_text = "买入" if side == "BUY" else "卖出"

        if amount_mode == "sell_all":
            value_text = f"全部卖出 {symbol.replace('USDT', '').replace('USDC', '').replace('BUSD', '')} 现货持仓"
        else:
            mode_text = "USDT金额" if amount_mode == "usdt" else "币种数量"
            if value_mode == "fixed":
                value_text = f"固定{mode_text}: {self.spot_fixed_value_var.get()}"
            else:
                value_text = f"随机{mode_text}: {self.spot_min_value_var.get()} ~ {self.spot_max_value_var.get()}"

        confirm_msg = f"确定要为 {len(selected_users)} 个用户执行现货交易吗？\n\n" \
                     f"交易对: {symbol}\n" \
                     f"方向: {side_text}\n" \
                     f"{value_text}"

        if not messagebox.askyesno("确认交易", confirm_msg):
            return

        # 在后台线程执行
        threading.Thread(target=self._execute_spot_trading_thread,
                        args=(selected_users, symbol, side, amount_mode, value_mode),
                        daemon=True).start()

    def _execute_spot_trading_thread(self, usernames: List[str], symbol: str, side: str,
                                     amount_mode: str, value_mode: str):
        """执行现货交易的后台线程"""
        from concurrent.futures import ThreadPoolExecutor, as_completed
        import threading
        import random

        self.execute_spot_btn.configure(state="disabled", text="交易中...")

        success_count = 0
        fail_count = 0
        lock = threading.Lock()
        bindings = self.config_manager.get_all_bindings()

        # 获取交易参数
        if value_mode == "fixed":
            fixed_value = float(self.spot_fixed_value_var.get())
        else:
            min_value = float(self.spot_min_value_var.get())
            max_value = float(self.spot_max_value_var.get())

        def trade_single_user(username):
            """为单个用户执行现货交易"""
            nonlocal success_count, fail_count

            # 更新状态：交易中
            self.update_spot_user_status(username, "⏳ 交易中...", 'normal')

            try:
                # 获取用户的服务器绑定信息
                if username not in bindings:
                    with lock:
                        fail_count += 1
                        self.update_spot_user_status(username, "❌ 未绑定服务器", 'error')
                    return

                binding = bindings[username]
                server_info = binding.server_info

                # 处理"全部卖出"模式
                if amount_mode == "sell_all":
                    self.update_spot_user_status(username, "⏳ 查询持仓...", 'normal')

                    # 先查询余额获取持仓
                    balance_cmd = f'python3 trading_agent.py balance "{username}"'
                    success_bal, output_bal, error_bal = self.server_manager.execute_command(server_info, balance_cmd)

                    if not success_bal:
                        with lock:
                            fail_count += 1
                            self.update_spot_user_status(username, f"❌ 查询余额失败: {error_bal[:30]}", 'error')
                        return

                    # 解析余额数据，提取对应币种的持仓
                    try:
                        lines_bal = output_bal.strip().split('\n')
                        result_line_bal = None

                        for line in lines_bal:
                            if '余额查询结果:' in line:
                                result_line_bal = line.split('余额查询结果:', 1)[1].strip()
                                break

                        if not result_line_bal:
                            with lock:
                                fail_count += 1
                                self.update_spot_user_status(username, "❌ 无法解析余额", 'error')
                            return

                        # 解析JSON
                        try:
                            balance_data = json.loads(result_line_bal)
                        except json.JSONDecodeError:
                            balance_data = eval(result_line_bal)

                        if not balance_data.get('success'):
                            with lock:
                                fail_count += 1
                                self.update_spot_user_status(username, "❌ 余额查询失败", 'error')
                            return

                        # 提取币种持仓
                        spot_assets = balance_data.get('balance', {}).get('usdt', {}).get('spot_assets', [])

                        # 从交易对中提取币种符号 (如 SUIUSDT -> SUI)
                        base_symbol = symbol.replace('USDT', '').replace('USDC', '').replace('BUSD', '')

                        # 查找对应币种
                        trade_value = None
                        for asset in spot_assets:
                            if asset.get('asset') == base_symbol:
                                trade_value = asset.get('free', 0)
                                break

                        if not trade_value or trade_value <= 0:
                            with lock:
                                fail_count += 1
                                self.update_spot_user_status(username, f"❌ 无{base_symbol}持仓", 'error')
                            return

                        logger.info(f"[{username}] 查询到{base_symbol}持仓: {trade_value}个")
                        self.update_spot_user_status(username, f"⏳ 卖出{trade_value}个{base_symbol}...", 'normal')

                    except Exception as e:
                        logger.error(f"[{username}] 解析余额失败: {e}")
                        with lock:
                            fail_count += 1
                            self.update_spot_user_status(username, f"❌ 解析失败: {str(e)[:30]}", 'error')
                        return

                    # 使用查询到的数量构建卖出命令
                    command = f'python3 trading_agent.py spot_trade "{username}" "{symbol}" "SELL" --quantity {trade_value}'

                else:
                    # 计算交易数值
                    if value_mode == "fixed":
                        trade_value = fixed_value
                    else:
                        trade_value = random.uniform(min_value, max_value)
                        trade_value = round(trade_value, 8)  # 保留8位小数

                    # 构建交易命令
                    if amount_mode == "usdt":
                        # 使用USDT金额交易
                        command = f'python3 trading_agent.py spot_trade "{username}" "{symbol}" "{side}" --usdt {trade_value}'
                    else:
                        # 使用币种数量交易
                        command = f'python3 trading_agent.py spot_trade "{username}" "{symbol}" "{side}" --quantity {trade_value}'

                logger.info(f"执行现货交易 [{username}]: {command}")

                # 执行交易命令
                success, output, error = self.server_manager.execute_command(server_info, command)

                if success:
                    # 解析输出
                    try:
                        # 尝试多种方式解析JSON输出
                        result_data = None

                        # 方法1: 尝试从末尾向前查找完整的JSON
                        lines = output.strip().split('\n')
                        for line in reversed(lines):
                            line = line.strip()
                            if line.startswith('{'):
                                try:
                                    result_data = json.loads(line)
                                    logger.info(f"[{username}] 成功解析JSON (方法1)")
                                    break
                                except json.JSONDecodeError:
                                    continue

                        # 方法2: 如果方法1失败，尝试查找所有包含success的JSON片段
                        if not result_data:
                            for line in lines:
                                if '"success"' in line and line.strip().startswith('{'):
                                    try:
                                        result_data = json.loads(line.strip())
                                        logger.info(f"[{username}] 成功解析JSON (方法2)")
                                        break
                                    except json.JSONDecodeError:
                                        continue

                        # 方法3: 尝试组合多行（处理被分割的JSON）
                        if not result_data:
                            full_output = ''.join([l.strip() for l in lines if l.strip()])
                            # 查找第一个 { 到最后一个 }
                            start = full_output.find('{')
                            end = full_output.rfind('}')
                            if start != -1 and end != -1 and end > start:
                                try:
                                    json_str = full_output[start:end+1]
                                    result_data = json.loads(json_str)
                                    logger.info(f"[{username}] 成功解析JSON (方法3)")
                                except json.JSONDecodeError as e:
                                    logger.error(f"[{username}] JSON解析失败 (方法3): {e}")
                                    logger.error(f"[{username}] 尝试解析的字符串: {json_str[:200]}...")

                        if result_data and result_data.get('success'):
                            order_data = result_data.get('data', {})
                            filled_qty = order_data.get('executedQty', 0)
                            filled_quote = order_data.get('executedQuoteQty', 0)

                            status_text = f"✅ 成功 - 数量:{filled_qty}, 金额:{filled_quote:.2f} USDT"

                            with lock:
                                success_count += 1
                                self.update_spot_user_status(username, status_text, 'success')
                        elif result_data:
                            error_msg = result_data.get('error', '交易失败')
                            with lock:
                                fail_count += 1
                                self.update_spot_user_status(username, f"❌ {error_msg}", 'error')
                        else:
                            logger.error(f"[{username}] 无法解析输出，原始输出前200字符: {output[:200]}")
                            with lock:
                                fail_count += 1
                                self.update_spot_user_status(username, "❌ 无法解析结果", 'error')

                    except Exception as e:
                        logger.error(f"解析交易结果失败: {e}")
                        with lock:
                            fail_count += 1
                            self.update_spot_user_status(username, f"❌ 解析失败: {str(e)[:30]}", 'error')
                else:
                    with lock:
                        fail_count += 1
                        self.update_spot_user_status(username, f"❌ 命令失败: {error[:50]}", 'error')

            except Exception as e:
                logger.error(f"用户 {username} 现货交易失败: {e}")
                import traceback
                logger.error(traceback.format_exc())
                with lock:
                    fail_count += 1
                    self.update_spot_user_status(username, f"❌ 异常: {str(e)[:30]}", 'error')

        # 使用线程池并发交易（最多10个并发，避免过载）
        max_workers = min(10, len(usernames))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {executor.submit(trade_single_user, username): username for username in usernames}
            for future in as_completed(futures):
                pass  # 结果已在回调中处理

        self.execute_spot_btn.configure(state="normal", text="🚀 执行现货交易")
        messagebox.showinfo("完成", f"现货交易完成\n成功: {success_count}\n失败: {fail_count}")

    def update_spot_user_status(self, username: str, status: str, tag: str):
        """更新现货用户交易状态"""
        try:
            for item in self.spot_user_tree.get_children():
                values = self.spot_user_tree.item(item, "values")
                if values[0] == username:
                    # 更新状态列
                    self.spot_user_tree.item(item, values=(username, status), tags=(tag,))
                    break
        except Exception as e:
            logger.error(f"更新用户状态失败: {e}")

    # ==================== 合约交易辅助方法 ====================

    def on_futures_value_mode_change(self):
        """切换合约数值模式时显示/隐藏输入框"""
        mode = self.futures_value_mode_var.get()
        if mode == "fixed":
            # 显示固定值输入框，隐藏随机范围
            self.futures_fixed_row.pack(fill="x", pady=3, before=self.futures_random_row)
            self.futures_random_row.pack_forget()
        else:
            # 显示随机范围输入框，隐藏固定值
            self.futures_fixed_row.pack_forget()
            self.futures_random_row.pack(fill="x", pady=3)

    def load_futures_users(self):
        """加载合约交易的用户列表"""
        try:
            # 清空现有列表
            for item in self.futures_user_tree.get_children():
                self.futures_user_tree.delete(item)

            users = self.user_manager.get_all_users()
            if not users:
                logger.warning("暂无用户数据")
                return

            # 保存所有用户名
            all_user_list = sorted(users.keys())

            # 应用累积筛选：显示匹配关键词的用户 + 已勾选的用户
            if self.futures_user_filter_keyword:
                # 匹配关键词的用户
                matched_users = [
                    username for username in all_user_list
                    if self.futures_user_filter_keyword.lower() in username.lower()
                ]
                # 已勾选的用户（即使不匹配关键词也要显示）
                checked_users = [
                    username for username in all_user_list
                    if self.futures_user_checked.get(username, False)
                ]
                # 合并并去重
                self.futures_all_usernames = sorted(list(set(matched_users + checked_users)))
                logger.info(f"合约交易筛选关键词 '{self.futures_user_filter_keyword}': 匹配 {len(matched_users)} 个，已选 {len(checked_users)} 个，总显示 {len(self.futures_all_usernames)} 个用户")
            else:
                self.futures_all_usernames = all_user_list

            # 加载用户到树
            for username in self.futures_all_usernames:
                if username not in self.futures_user_checked:
                    self.futures_user_checked[username] = False

                checked = self.futures_user_checked.get(username, False)
                checkbox = "☑" if checked else "☐"

                # 获取持仓信息（如果已查询过）
                position_text = self.futures_user_positions.get(username, "-")

                self.futures_user_tree.insert("", "end", text=checkbox, values=(username, position_text, "待执行"), tags=('normal',))

            # 配置tag颜色
            self.futures_user_tree.tag_configure('success', foreground='#00D2D3')
            self.futures_user_tree.tag_configure('error', foreground='#FF3838')
            self.futures_user_tree.tag_configure('normal', foreground='white')

            # 更新选中数量
            self.update_futures_selected_count()

            logger.info(f"合约交易用户列表加载完成，共 {len(self.futures_all_usernames)} 个用户")

        except Exception as e:
            logger.error(f"加载合约交易用户列表失败: {e}")
            import traceback
            logger.error(traceback.format_exc())

    def on_futures_user_tree_click(self, event):
        """处理合约用户树点击事件"""
        region = self.futures_user_tree.identify("region", event.x, event.y)
        if region == "tree":
            item = self.futures_user_tree.identify_row(event.y)
            if item:
                values = self.futures_user_tree.item(item, "values")
                username = values[0]

                # 切换选中状态
                self.futures_user_checked[username] = not self.futures_user_checked.get(username, False)

                # 更新复选框显示
                checkbox = "☑" if self.futures_user_checked[username] else "☐"
                self.futures_user_tree.item(item, text=checkbox)

                # 更新选中数量
                self.update_futures_selected_count()

    def select_all_futures_users(self):
        """全选合约交易用户"""
        for item in self.futures_user_tree.get_children():
            username = self.futures_user_tree.item(item, "values")[0]
            self.futures_user_checked[username] = True
            self.futures_user_tree.item(item, text="☑")
        self.update_futures_selected_count()

    def deselect_all_futures_users(self):
        """全不选合约交易用户"""
        for item in self.futures_user_tree.get_children():
            username = self.futures_user_tree.item(item, "values")[0]
            self.futures_user_checked[username] = False
            self.futures_user_tree.item(item, text="☐")
        self.update_futures_selected_count()

    def update_futures_selected_count(self):
        """更新合约已选择用户数量"""
        selected_count = sum(1 for checked in self.futures_user_checked.values() if checked)
        self.futures_selected_count_label.configure(text=f"已选择: {selected_count} 个")

    def apply_futures_user_filter(self):
        """应用合约用户筛选"""
        try:
            keyword = self.futures_username_filter_entry.get().strip().lower()
            self.futures_user_filter_keyword = keyword
            self.load_futures_users()
            logger.info(f"应用合约用户筛选: 关键词='{keyword}'")
        except Exception as e:
            logger.error(f"应用筛选失败: {e}")
            messagebox.showwarning("提示", f"筛选失败: {e}")

    def clear_futures_user_filter(self):
        """清除合约用户筛选"""
        self.futures_username_filter_entry.delete(0, 'end')
        self.futures_user_filter_keyword = ""
        self.load_futures_users()
        logger.info("已清除合约用户筛选")

    def get_selected_futures_users(self) -> List[str]:
        """获取选中的合约交易用户列表"""
        return [username for username, checked in self.futures_user_checked.items() if checked]

    def query_futures_positions(self):
        """查询合约持仓"""
        selected_users = self.get_selected_futures_users()

        if not selected_users:
            messagebox.showwarning("提示", "请选择至少一个用户")
            return

        # 在后台线程执行
        threading.Thread(target=self._query_futures_positions_thread, args=(selected_users,), daemon=True).start()

    def _query_futures_positions_thread(self, usernames: List[str]):
        """查询合约持仓的后台线程"""
        from concurrent.futures import ThreadPoolExecutor, as_completed
        import threading

        self.query_positions_btn.configure(state="disabled", text="查询中...")

        success_count = 0
        fail_count = 0
        lock = threading.Lock()
        bindings = self.config_manager.get_all_bindings()

        def query_single_user(username):
            """查询单个用户的合约持仓"""
            nonlocal success_count, fail_count

            # 更新状态：查询中
            self.update_futures_user_info(username, "-", "⏳ 查询中...", 'normal')

            try:
                # 获取用户的服务器绑定信息
                if username not in bindings:
                    with lock:
                        fail_count += 1
                        self.update_futures_user_info(username, "-", "❌ 未绑定服务器", 'error')
                    return

                binding = bindings[username]
                server_info = binding.server_info

                # 执行查询持仓命令
                command = f'python3 trading_agent.py futures_positions "{username}"'
                logger.info(f"查询用户 {username} 合约持仓: {command}")

                success, output, error = self.server_manager.execute_command(server_info, command)

                if success:
                    # 解析输出
                    try:
                        # 查找JSON结果
                        lines = output.strip().split('\n')
                        result_data = None

                        for line in reversed(lines):
                            line = line.strip()
                            if line.startswith('{'):
                                try:
                                    result_data = json.loads(line)
                                    break
                                except json.JSONDecodeError:
                                    continue

                        if result_data and result_data.get('success'):
                            positions = result_data.get('positions', [])
                            total_count = result_data.get('total_count', 0)

                            if total_count > 0:
                                # 保存完整的持仓数据
                                with lock:
                                    self.futures_user_positions_data[username] = positions

                                # 格式化持仓信息
                                position_texts = []
                                for pos in positions[:3]:  # 最多显示3个持仓
                                    symbol = pos.get('symbol', '')
                                    amount = float(pos.get('positionAmount', 0))
                                    direction = "多" if amount > 0 else "空"
                                    position_texts.append(f"{symbol}({direction}:{abs(amount)})")

                                if total_count > 3:
                                    position_texts.append(f"等{total_count}个")

                                position_str = ", ".join(position_texts)

                                # 保存持仓信息
                                with lock:
                                    self.futures_user_positions[username] = position_str
                                    success_count += 1
                                    self.update_futures_user_info(username, position_str, "✅ 查询成功", 'success')
                            else:
                                with lock:
                                    self.futures_user_positions[username] = "无持仓"
                                    self.futures_user_positions_data[username] = []
                                    success_count += 1
                                    self.update_futures_user_info(username, "无持仓", "✅ 无持仓", 'success')
                        else:
                            error_msg = result_data.get('error', '查询失败') if result_data else '无法解析结果'
                            with lock:
                                fail_count += 1
                                self.update_futures_user_info(username, "-", f"❌ {error_msg}", 'error')

                    except Exception as e:
                        logger.error(f"解析持仓结果失败: {e}")
                        with lock:
                            fail_count += 1
                            self.update_futures_user_info(username, "-", f"❌ 解析失败: {str(e)[:30]}", 'error')
                else:
                    with lock:
                        fail_count += 1
                        self.update_futures_user_info(username, "-", f"❌ 命令失败: {error[:50]}", 'error')

            except Exception as e:
                logger.error(f"查询用户 {username} 合约持仓失败: {e}")
                import traceback
                logger.error(traceback.format_exc())
                with lock:
                    fail_count += 1
                    self.update_futures_user_info(username, "-", f"❌ 异常: {str(e)[:30]}", 'error')

        # 使用线程池并发查询（最多20个并发）
        max_workers = min(20, len(usernames))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {executor.submit(query_single_user, username): username for username in usernames}
            for future in as_completed(futures):
                pass  # 结果已在回调中处理

        self.query_positions_btn.configure(state="normal", text="🔍 查询持仓")
        messagebox.showinfo("完成", f"持仓查询完成\n成功: {success_count}\n失败: {fail_count}")

    def execute_futures_trading(self):
        """执行合约开仓"""
        selected_users = self.get_selected_futures_users()

        if not selected_users:
            messagebox.showwarning("提示", "请选择至少一个用户")
            return

        # 获取交易参数
        symbol = self.futures_symbol_var.get().strip().upper()
        if not symbol:
            messagebox.showwarning("提示", "请输入交易对")
            return

        side = self.futures_side_var.get()
        value_mode = self.futures_value_mode_var.get()

        # 验证参数
        try:
            if value_mode == "fixed":
                fixed_value = float(self.futures_fixed_value_var.get())
                if fixed_value <= 0:
                    messagebox.showwarning("提示", "USDT金额必须大于0")
                    return
            else:
                min_value = float(self.futures_min_value_var.get())
                max_value = float(self.futures_max_value_var.get())
                if min_value <= 0 or max_value <= 0:
                    messagebox.showwarning("提示", "USDT金额必须大于0")
                    return
                if min_value >= max_value:
                    messagebox.showwarning("提示", "最小值必须小于最大值")
                    return
        except ValueError:
            messagebox.showwarning("提示", "请输入有效的数值")
            return

        # 确认对话框
        side_text = "开多" if side == "BUY" else "开空"

        if value_mode == "fixed":
            value_text = f"固定仓位价值: {self.futures_fixed_value_var.get()} USDT"
        else:
            value_text = f"随机仓位价值: {self.futures_min_value_var.get()} ~ {self.futures_max_value_var.get()} USDT"

        confirm_msg = f"确定要为 {len(selected_users)} 个用户执行合约开仓吗？\n\n" \
                     f"交易对: {symbol}\n" \
                     f"方向: {side_text}\n" \
                     f"{value_text}\n" \
                     f"实际保证金将根据账户杠杆设置自动计算"

        if not messagebox.askyesno("确认交易", confirm_msg):
            return

        # 在后台线程执行
        threading.Thread(target=self._execute_futures_trading_thread,
                        args=(selected_users, symbol, side, value_mode),
                        daemon=True).start()

    def _execute_futures_trading_thread(self, usernames: List[str], symbol: str, side: str, value_mode: str):
        """执行合约交易的后台线程"""
        from concurrent.futures import ThreadPoolExecutor, as_completed
        import threading
        import random

        self.execute_futures_btn.configure(state="disabled", text="开仓中...")

        success_count = 0
        fail_count = 0
        lock = threading.Lock()
        bindings = self.config_manager.get_all_bindings()

        # 获取交易参数
        if value_mode == "fixed":
            fixed_value = float(self.futures_fixed_value_var.get())
        else:
            min_value = float(self.futures_min_value_var.get())
            max_value = float(self.futures_max_value_var.get())

        def trade_single_user(username):
            """为单个用户执行合约开仓"""
            nonlocal success_count, fail_count

            # 计算交易金额
            if value_mode == "fixed":
                usdt_amount = fixed_value
            else:
                usdt_amount = random.uniform(min_value, max_value)
                usdt_amount = round(usdt_amount, 2)

            # 更新状态：交易中
            position_text = self.futures_user_positions.get(username, "-")
            self.update_futures_user_info(username, position_text, f"⏳ 开仓中({usdt_amount}U)...", 'normal')

            try:
                # 获取用户的服务器绑定信息
                if username not in bindings:
                    with lock:
                        fail_count += 1
                        self.update_futures_user_info(username, position_text, "❌ 未绑定服务器", 'error')
                    return

                binding = bindings[username]
                server_info = binding.server_info

                # 根据开多/开空确定positionSide（使用双向持仓模式）
                # 开多: BUY + LONG
                # 开空: SELL + SHORT
                position_side = "LONG" if side == "BUY" else "SHORT"

                # 构建交易命令
                command = f'python3 trading_agent.py futures_trade "{username}" "{symbol}" "{side}" "{position_side}" --usdt {usdt_amount}'
                logger.info(f"执行合约开仓 [{username}]: {command}")

                # 执行交易命令
                success, output, error = self.server_manager.execute_command(server_info, command)

                if success:
                    # 解析输出
                    try:
                        result_data = None

                        # 尝试多种方式解析JSON输出
                        lines = output.strip().split('\n')
                        for line in reversed(lines):
                            line = line.strip()
                            if line.startswith('{'):
                                try:
                                    result_data = json.loads(line)
                                    break
                                except json.JSONDecodeError:
                                    continue

                        if result_data and result_data.get('success'):
                            order_data = result_data.get('data', {})
                            filled_qty = order_data.get('executedQty', 0)
                            avg_price = order_data.get('avgPrice', 0)

                            status_text = f"✅ 成功 - 数量:{filled_qty}, 价格:{avg_price}"

                            with lock:
                                success_count += 1
                                self.update_futures_user_info(username, position_text, status_text, 'success')
                        elif result_data:
                            error_msg = result_data.get('error', '交易失败')
                            with lock:
                                fail_count += 1
                                self.update_futures_user_info(username, position_text, f"❌ {error_msg}", 'error')
                        else:
                            logger.error(f"[{username}] 无法解析输出")
                            with lock:
                                fail_count += 1
                                self.update_futures_user_info(username, position_text, "❌ 无法解析结果", 'error')

                    except Exception as e:
                        logger.error(f"解析交易结果失败: {e}")
                        with lock:
                            fail_count += 1
                            self.update_futures_user_info(username, position_text, f"❌ 解析失败: {str(e)[:30]}", 'error')
                else:
                    with lock:
                        fail_count += 1
                        self.update_futures_user_info(username, position_text, f"❌ 命令失败: {error[:50]}", 'error')

            except Exception as e:
                logger.error(f"用户 {username} 合约开仓失败: {e}")
                import traceback
                logger.error(traceback.format_exc())
                with lock:
                    fail_count += 1
                    self.update_futures_user_info(username, position_text, f"❌ 异常: {str(e)[:30]}", 'error')

        # 使用线程池并发交易（最多10个并发）
        max_workers = min(10, len(usernames))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {executor.submit(trade_single_user, username): username for username in usernames}
            for future in as_completed(futures):
                pass  # 结果已在回调中处理

        self.execute_futures_btn.configure(state="normal", text="🚀 执行开仓")
        messagebox.showinfo("完成", f"合约开仓完成\n成功: {success_count}\n失败: {fail_count}")

    def close_all_futures_positions(self):
        """选择持仓平仓"""
        selected_users = self.get_selected_futures_users()

        if not selected_users:
            messagebox.showwarning("提示", "请选择至少一个用户")
            return

        # 检查是否已经查询过持仓
        if not any(username in self.futures_user_positions and
                  self.futures_user_positions[username] not in ["-", "无持仓"]
                  for username in selected_users):
            messagebox.showwarning("提示", "请先查询持仓！\n\n点击【查询持仓】按钮获取用户的当前持仓信息")
            return

        # 收集所有持仓信息
        all_positions = {}  # {username: [position_data, ...]}

        for username in selected_users:
            # 从查询结果中获取持仓数据
            # 这里需要存储完整的持仓数据，不只是格式化的字符串
            if hasattr(self, 'futures_user_positions_data') and username in self.futures_user_positions_data:
                positions = self.futures_user_positions_data[username]
                if positions:
                    all_positions[username] = positions

        if not all_positions:
            messagebox.showwarning("提示", "所选用户暂无持仓")
            return

        # 显示持仓选择对话框
        self.show_position_selection_dialog(all_positions)

    def _close_all_futures_positions_thread(self, usernames: List[str], symbol: str):
        """一键平仓的后台线程"""
        from concurrent.futures import ThreadPoolExecutor, as_completed
        import threading

        self.close_positions_btn.configure(state="disabled", text="平仓中...")

        success_count = 0
        fail_count = 0
        lock = threading.Lock()
        bindings = self.config_manager.get_all_bindings()

        def close_single_user(username):
            """为单个用户平仓"""
            nonlocal success_count, fail_count

            # 更新状态：平仓中
            position_text = self.futures_user_positions.get(username, "-")
            self.update_futures_user_info(username, position_text, "⏳ 平仓中...", 'normal')

            try:
                # 获取用户的服务器绑定信息
                if username not in bindings:
                    with lock:
                        fail_count += 1
                        self.update_futures_user_info(username, position_text, "❌ 未绑定服务器", 'error')
                    return

                binding = bindings[username]
                server_info = binding.server_info

                # 构建平仓命令
                command = f'python3 trading_agent.py close_futures "{username}" "{symbol}" "BOTH"'
                logger.info(f"执行平仓 [{username}]: {command}")

                # 执行平仓命令
                success, output, error = self.server_manager.execute_command(server_info, command)

                if success:
                    # 解析输出
                    try:
                        result_data = None

                        lines = output.strip().split('\n')
                        for line in reversed(lines):
                            line = line.strip()
                            if line.startswith('{'):
                                try:
                                    result_data = json.loads(line)
                                    break
                                except json.JSONDecodeError:
                                    continue

                        if result_data and result_data.get('success'):
                            order_data = result_data.get('data', {})
                            filled_qty = order_data.get('executedQty', 0)
                            avg_price = order_data.get('avgPrice', 0)

                            status_text = f"✅ 平仓成功 - 数量:{filled_qty}, 价格:{avg_price}"

                            with lock:
                                success_count += 1
                                self.futures_user_positions[username] = "无持仓"
                                self.update_futures_user_info(username, "无持仓", status_text, 'success')
                        elif result_data:
                            error_msg = result_data.get('error', '平仓失败')
                            with lock:
                                fail_count += 1
                                self.update_futures_user_info(username, position_text, f"❌ {error_msg}", 'error')
                        else:
                            logger.error(f"[{username}] 无法解析输出")
                            with lock:
                                fail_count += 1
                                self.update_futures_user_info(username, position_text, "❌ 无法解析结果", 'error')

                    except Exception as e:
                        logger.error(f"解析平仓结果失败: {e}")
                        with lock:
                            fail_count += 1
                            self.update_futures_user_info(username, position_text, f"❌ 解析失败: {str(e)[:30]}", 'error')
                else:
                    with lock:
                        fail_count += 1
                        self.update_futures_user_info(username, position_text, f"❌ 命令失败: {error[:50]}", 'error')

            except Exception as e:
                logger.error(f"用户 {username} 平仓失败: {e}")
                import traceback
                logger.error(traceback.format_exc())
                with lock:
                    fail_count += 1
                    self.update_futures_user_info(username, position_text, f"❌ 异常: {str(e)[:30]}", 'error')

        # 使用线程池并发平仓（最多10个并发）
        max_workers = min(10, len(usernames))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {executor.submit(close_single_user, username): username for username in usernames}
            for future in as_completed(futures):
                pass  # 结果已在回调中处理

        self.close_positions_btn.configure(state="normal", text="🔴 一键平仓")
        messagebox.showinfo("完成", f"平仓完成\n成功: {success_count}\n失败: {fail_count}")

    def update_futures_user_info(self, username: str, position: str, status: str, tag: str):
        """更新合约用户持仓和状态"""
        try:
            for item in self.futures_user_tree.get_children():
                values = self.futures_user_tree.item(item, "values")
                if values[0] == username:
                    # 更新持仓和状态列
                    self.futures_user_tree.item(item, values=(username, position, status), tags=(tag,))
                    break
        except Exception as e:
            logger.error(f"更新合约用户信息失败: {e}")

    def show_position_selection_dialog(self, all_positions: Dict[str, List[Dict]]):
        """显示持仓选择对话框"""
        # 创建对话框
        dialog = ctk.CTkToplevel(self.parent)
        dialog.title("选择要平仓的持仓")
        dialog.geometry("900x600")

        # 让对话框模态
        dialog.transient(self.parent)
        dialog.grab_set()

        # 标题
        title_label = ctk.CTkLabel(dialog, text="📋 选择要平仓的持仓", font=self.font_title)
        title_label.pack(pady=10)

        # 说明
        info_label = ctk.CTkLabel(
            dialog,
            text="勾选要平仓的持仓，支持多选。平仓将按市价立即执行。",
            font=self.font_normal
        )
        info_label.pack(pady=5)

        # 创建Treeview显示持仓列表
        tree_frame = ctk.CTkFrame(dialog)
        tree_frame.pack(fill="both", expand=True, padx=20, pady=10)

        tree_container = tk.Frame(tree_frame, bg="#2B2B2B")
        tree_container.pack(fill="both", expand=True, padx=5, pady=5)

        columns = ("username", "symbol", "direction", "amount", "entry_price", "mark_price", "pnl")
        position_tree = ttk.Treeview(tree_container, columns=columns, show="tree headings",
                                    selectmode="none", height=15)

        # 定义列
        position_tree.heading("#0", text="☑")
        position_tree.heading("username", text="用户名")
        position_tree.heading("symbol", text="交易对")
        position_tree.heading("direction", text="方向")
        position_tree.heading("amount", text="数量")
        position_tree.heading("entry_price", text="开仓价格")
        position_tree.heading("mark_price", text="标记价格")
        position_tree.heading("pnl", text="未实现盈亏")

        position_tree.column("#0", width=40, anchor="center")
        position_tree.column("username", width=120, anchor="w")
        position_tree.column("symbol", width=100, anchor="center")
        position_tree.column("direction", width=60, anchor="center")
        position_tree.column("amount", width=100, anchor="e")
        position_tree.column("entry_price", width=100, anchor="e")
        position_tree.column("mark_price", width=100, anchor="e")
        position_tree.column("pnl", width=120, anchor="e")

        # 滚动条
        scrollbar = ttk.Scrollbar(tree_container, orient="vertical", command=position_tree.yview)
        position_tree.configure(yscrollcommand=scrollbar.set)

        position_tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # 存储选中状态和持仓数据
        position_checked = {}  # {tree_item_id: bool}
        position_data_map = {}  # {tree_item_id: (username, position_obj)}

        # 填充数据
        for username, positions in all_positions.items():
            for pos in positions:
                symbol = pos.get('symbol', '')
                amount = float(pos.get('positionAmount', 0))
                direction = "多单" if amount > 0 else "空单"
                entry_price = float(pos.get('entryPrice', 0))
                mark_price = float(pos.get('markPrice', 0))
                pnl = float(pos.get('unrealizedProfit', 0))

                # 根据盈亏设置颜色标签
                if pnl > 0:
                    tag = 'profit'
                elif pnl < 0:
                    tag = 'loss'
                else:
                    tag = 'neutral'

                values = (
                    username,
                    symbol,
                    direction,
                    f"{abs(amount):.4f}",
                    f"{entry_price:.6f}",
                    f"{mark_price:.6f}",
                    f"{pnl:+.4f} USDT"
                )

                item = position_tree.insert("", "end", text="☐", values=values, tags=(tag,))
                position_checked[item] = False
                position_data_map[item] = (username, pos)

        # 配置tag颜色
        position_tree.tag_configure('profit', foreground='#00D2D3')
        position_tree.tag_configure('loss', foreground='#FF3838')
        position_tree.tag_configure('neutral', foreground='white')

        # 点击事件
        def on_tree_click(event):
            region = position_tree.identify("region", event.x, event.y)
            if region == "tree":
                item = position_tree.identify_row(event.y)
                if item:
                    # 切换选中状态
                    position_checked[item] = not position_checked.get(item, False)
                    checkbox = "☑" if position_checked[item] else "☐"
                    position_tree.item(item, text=checkbox)
                    update_selection_count()

        position_tree.bind("<Button-1>", on_tree_click)

        # 按钮区域
        btn_frame = ctk.CTkFrame(dialog)
        btn_frame.pack(fill="x", padx=20, pady=10)

        # 选中数量标签
        selection_count_label = ctk.CTkLabel(btn_frame, text="已选择: 0 个持仓", font=self.font_normal)
        selection_count_label.pack(side="left", padx=10)

        def update_selection_count():
            count = sum(1 for checked in position_checked.values() if checked)
            selection_count_label.configure(text=f"已选择: {count} 个持仓")

        # 全选按钮
        def select_all():
            for item in position_checked.keys():
                position_checked[item] = True
                position_tree.item(item, text="☑")
            update_selection_count()

        select_all_btn = ctk.CTkButton(btn_frame, text="全选", command=select_all,
                                      font=self.font_normal, width=80, height=30)
        select_all_btn.pack(side="left", padx=5)

        # 全不选按钮
        def deselect_all():
            for item in position_checked.keys():
                position_checked[item] = False
                position_tree.item(item, text="☐")
            update_selection_count()

        deselect_all_btn = ctk.CTkButton(btn_frame, text="全不选", command=deselect_all,
                                        font=self.font_normal, width=80, height=30)
        deselect_all_btn.pack(side="left", padx=5)

        # 执行平仓按钮
        def execute_close():
            # 收集选中的持仓
            selected_positions = []
            for item, checked in position_checked.items():
                if checked:
                    username, pos = position_data_map[item]
                    selected_positions.append((username, pos))

            if not selected_positions:
                messagebox.showwarning("提示", "请至少选择一个持仓")
                return

            # 确认
            confirm_msg = f"确定要平掉选中的 {len(selected_positions)} 个持仓吗？\n\n" \
                         f"此操作不可撤销，将按市价立即执行。"

            if messagebox.askyesno("确认平仓", confirm_msg):
                dialog.destroy()
                # 执行平仓
                threading.Thread(target=self._close_selected_positions_thread,
                               args=(selected_positions,),
                               daemon=True).start()

        execute_btn = ctk.CTkButton(btn_frame, text="🔴 执行平仓", command=execute_close,
                                   fg_color=COLORS["danger"],
                                   font=self.font_large, width=120, height=35)
        execute_btn.pack(side="right", padx=10)

        # 取消按钮
        cancel_btn = ctk.CTkButton(btn_frame, text="取消", command=dialog.destroy,
                                  font=self.font_normal, width=80, height=30,
                                  fg_color="gray")
        cancel_btn.pack(side="right", padx=5)

    def _close_selected_positions_thread(self, positions: List[tuple]):
        """平仓选中持仓的后台线程"""
        from concurrent.futures import ThreadPoolExecutor, as_completed
        import threading

        self.close_positions_btn.configure(state="disabled", text="平仓中...")

        success_count = 0
        fail_count = 0
        lock = threading.Lock()
        bindings = self.config_manager.get_all_bindings()

        def close_single_position(username, position):
            """平掉单个持仓"""
            nonlocal success_count, fail_count

            symbol = position.get('symbol', '')
            amount = float(position.get('positionAmount', 0))
            position_side = position.get('positionSide', 'BOTH')

            # 更新状态
            position_text = self.futures_user_positions.get(username, "-")
            self.update_futures_user_info(username, position_text, f"⏳ 平仓{symbol}中...", 'normal')

            try:
                # 获取用户的服务器绑定信息
                if username not in bindings:
                    with lock:
                        fail_count += 1
                        self.update_futures_user_info(username, position_text, "❌ 未绑定服务器", 'error')
                    return

                binding = bindings[username]
                server_info = binding.server_info

                # 构建平仓命令
                command = f'python3 trading_agent.py close_futures "{username}" "{symbol}" "{position_side}"'
                logger.info(f"执行平仓 [{username}] {symbol}: {command}")

                # 执行平仓命令
                success, output, error = self.server_manager.execute_command(server_info, command)

                if success:
                    # 解析输出
                    try:
                        result_data = None

                        lines = output.strip().split('\n')
                        for line in reversed(lines):
                            line = line.strip()
                            if line.startswith('{'):
                                try:
                                    result_data = json.loads(line)
                                    break
                                except json.JSONDecodeError:
                                    continue

                        if result_data and result_data.get('success'):
                            order_data = result_data.get('data', {})
                            filled_qty = order_data.get('executedQty', 0)
                            avg_price = order_data.get('avgPrice', 0)

                            status_text = f"✅ {symbol}平仓成功 - 数量:{filled_qty}, 价格:{avg_price}"

                            with lock:
                                success_count += 1
                                # 更新持仓显示（需要重新查询才能准确）
                                self.update_futures_user_info(username, "需重新查询", status_text, 'success')
                        elif result_data:
                            error_msg = result_data.get('error', '平仓失败')
                            with lock:
                                fail_count += 1
                                self.update_futures_user_info(username, position_text, f"❌ {symbol}:{error_msg}", 'error')
                        else:
                            logger.error(f"[{username}] 无法解析输出")
                            with lock:
                                fail_count += 1
                                self.update_futures_user_info(username, position_text, f"❌ {symbol}:无法解析结果", 'error')

                    except Exception as e:
                        logger.error(f"解析平仓结果失败: {e}")
                        with lock:
                            fail_count += 1
                            self.update_futures_user_info(username, position_text, f"❌ {symbol}:解析失败", 'error')
                else:
                    with lock:
                        fail_count += 1
                        self.update_futures_user_info(username, position_text, f"❌ {symbol}:命令失败", 'error')

            except Exception as e:
                logger.error(f"用户 {username} 平仓 {symbol} 失败: {e}")
                import traceback
                logger.error(traceback.format_exc())
                with lock:
                    fail_count += 1
                    self.update_futures_user_info(username, position_text, f"❌ {symbol}:异常", 'error')

        # 使用线程池并发平仓（最多10个并发）
        max_workers = min(10, len(positions))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {executor.submit(close_single_position, username, pos): (username, pos)
                      for username, pos in positions}
            for future in as_completed(futures):
                pass  # 结果已在回调中处理

        self.close_positions_btn.configure(state="normal", text="🔴 一键平仓")
        messagebox.showinfo("完成", f"平仓完成\n成功: {success_count}\n失败: {fail_count}")

    # ==================== 订单历史辅助方法 ====================

    def load_order_history_users(self):
        """加载订单历史的用户列表"""
        try:
            # 清空现有列表
            for item in self.order_user_tree.get_children():
                self.order_user_tree.delete(item)

            users = self.user_manager.get_all_users()
            if not users:
                logger.warning("暂无用户数据")
                return

            # 保存所有用户名
            all_user_list = sorted(users.keys())

            # 应用累积筛选
            if self.order_user_filter_keyword:
                matched_users = [
                    username for username in all_user_list
                    if self.order_user_filter_keyword.lower() in username.lower()
                ]
                checked_users = [
                    username for username in all_user_list
                    if self.order_user_checked.get(username, False)
                ]
                self.order_all_usernames = sorted(list(set(matched_users + checked_users)))
            else:
                self.order_all_usernames = all_user_list

            # 加载用户到树
            for username in self.order_all_usernames:
                if username not in self.order_user_checked:
                    self.order_user_checked[username] = False

                checked = self.order_user_checked.get(username, False)
                checkbox = "☑" if checked else "☐"

                self.order_user_tree.insert("", "end", text=checkbox, values=(username, "待查询"), tags=('normal',))

            # 配置tag颜色
            self.order_user_tree.tag_configure('success', foreground='#00D2D3')
            self.order_user_tree.tag_configure('error', foreground='#FF3838')
            self.order_user_tree.tag_configure('normal', foreground='white')

            # 更新选中数量
            self.update_order_selected_count()

            logger.info(f"订单历史用户列表加载完成，共 {len(self.order_all_usernames)} 个用户")

        except Exception as e:
            logger.error(f"加载订单历史用户列表失败: {e}")
            import traceback
            logger.error(traceback.format_exc())

    def on_order_user_tree_click(self, event):
        """处理订单用户树点击事件"""
        region = self.order_user_tree.identify("region", event.x, event.y)
        if region == "tree":
            item = self.order_user_tree.identify_row(event.y)
            if item:
                values = self.order_user_tree.item(item, "values")
                username = values[0]

                # 切换选中状态
                self.order_user_checked[username] = not self.order_user_checked.get(username, False)

                # 更新复选框显示
                checkbox = "☑" if self.order_user_checked[username] else "☐"
                self.order_user_tree.item(item, text=checkbox)

                # 更新选中数量
                self.update_order_selected_count()

    def select_all_order_users(self):
        """全选订单用户"""
        for item in self.order_user_tree.get_children():
            username = self.order_user_tree.item(item, "values")[0]
            self.order_user_checked[username] = True
            self.order_user_tree.item(item, text="☑")
        self.update_order_selected_count()

    def deselect_all_order_users(self):
        """全不选订单用户"""
        for item in self.order_user_tree.get_children():
            username = self.order_user_tree.item(item, "values")[0]
            self.order_user_checked[username] = False
            self.order_user_tree.item(item, text="☐")
        self.update_order_selected_count()

    def update_order_selected_count(self):
        """更新订单已选择用户数量"""
        selected_count = sum(1 for checked in self.order_user_checked.values() if checked)
        self.order_selected_count_label.configure(text=f"已选择: {selected_count} 个")

    def apply_order_user_filter(self):
        """应用订单用户筛选"""
        try:
            keyword = self.order_username_filter_entry.get().strip().lower()
            self.order_user_filter_keyword = keyword
            self.load_order_history_users()
            logger.info(f"应用订单用户筛选: 关键词='{keyword}'")
        except Exception as e:
            logger.error(f"应用筛选失败: {e}")
            messagebox.showwarning("提示", f"筛选失败: {e}")

    def clear_order_user_filter(self):
        """清除订单用户筛选"""
        self.order_username_filter_entry.delete(0, 'end')
        self.order_user_filter_keyword = ""
        self.load_order_history_users()
        logger.info("已清除订单用户筛选")

    def get_selected_order_users(self) -> List[str]:
        """获取选中的订单用户列表"""
        return [username for username, checked in self.order_user_checked.items() if checked]

    def query_order_history(self):
        """查询订单历史"""
        selected_users = self.get_selected_order_users()

        if not selected_users:
            messagebox.showwarning("提示", "请选择至少一个用户")
            return

        days = int(self.order_history_days_var.get())

        # 在后台线程执行
        threading.Thread(target=self._query_order_history_thread,
                        args=(selected_users, days),
                        daemon=True).start()

    def _query_order_history_thread(self, usernames: List[str], days: int):
        """查询订单历史的后台线程"""
        from concurrent.futures import ThreadPoolExecutor, as_completed
        import threading

        self.query_orders_btn.configure(state="disabled", text="查询中...")

        success_count = 0
        fail_count = 0
        lock = threading.Lock()
        bindings = self.config_manager.get_all_bindings()

        # 存储所有订单
        all_orders = []

        def query_single_user(username):
            """查询单个用户的订单历史"""
            nonlocal success_count, fail_count

            # 更新状态
            self.update_order_user_status(username, "⏳ 查询中...", 'normal')

            try:
                # 获取用户的服务器绑定信息
                if username not in bindings:
                    with lock:
                        fail_count += 1
                        self.update_order_user_status(username, "❌ 未绑定服务器", 'error')
                    return

                binding = bindings[username]
                server_info = binding.server_info

                # 执行查询命令
                command = f'python3 trading_agent.py futures_order_history "{username}" --days {days}'
                logger.info(f"查询订单历史 [{username}]: {command}")

                success, output, error = self.server_manager.execute_command(server_info, command)

                if success:
                    # 解析输出
                    try:
                        lines = output.strip().split('\n')
                        result_data = None

                        for line in reversed(lines):
                            line = line.strip()
                            if line.startswith('{'):
                                try:
                                    result_data = json.loads(line)
                                    break
                                except json.JSONDecodeError:
                                    continue

                        if result_data and result_data.get('success'):
                            orders = result_data.get('orders', [])
                            total = result_data.get('total', 0)

                            # 为每个订单添加用户名
                            for order in orders:
                                order['username'] = username

                            with lock:
                                all_orders.extend(orders)
                                success_count += 1
                                self.update_order_user_status(username, f"✅ 查询到 {total} 条订单", 'success')
                        else:
                            error_msg = result_data.get('error', '查询失败') if result_data else '无法解析结果'
                            with lock:
                                fail_count += 1
                                self.update_order_user_status(username, f"❌ {error_msg}", 'error')

                    except Exception as e:
                        logger.error(f"解析订单历史失败: {e}")
                        with lock:
                            fail_count += 1
                            self.update_order_user_status(username, f"❌ 解析失败", 'error')
                else:
                    with lock:
                        fail_count += 1
                        self.update_order_user_status(username, f"❌ 命令失败", 'error')

            except Exception as e:
                logger.error(f"查询用户 {username} 订单历史异常: {e}")
                import traceback
                logger.error(traceback.format_exc())
                with lock:
                    fail_count += 1
                    self.update_order_user_status(username, f"❌ 异常", 'error')

        # 使用线程池并发查询（最多20个并发）
        max_workers = min(20, len(usernames))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {executor.submit(query_single_user, username): username for username in usernames}
            for future in as_completed(futures):
                pass  # 结果已在回调中处理

        self.query_orders_btn.configure(state="normal", text="🔍 查询订单")

        # 显示所有订单
        if all_orders:
            self.show_orders_dialog(all_orders, days)
        else:
            messagebox.showinfo("完成", f"查询完成\n成功: {success_count}\n失败: {fail_count}\n未查询到订单")

    def update_order_user_status(self, username: str, status: str, tag: str):
        """更新订单用户状态"""
        try:
            for item in self.order_user_tree.get_children():
                values = self.order_user_tree.item(item, "values")
                if values[0] == username:
                    self.order_user_tree.item(item, values=(username, status), tags=(tag,))
                    break
        except Exception as e:
            logger.error(f"更新用户状态失败: {e}")

    def show_orders_dialog(self, orders: List[Dict], days: int):
        """显示订单列表对话框"""
        # 创建对话框
        dialog = ctk.CTkToplevel(self.parent)
        dialog.title(f"订单历史 - 最近{days}天")
        dialog.geometry("1200x700")

        # 让对话框模态
        dialog.transient(self.parent)
        dialog.grab_set()

        # 标题
        title_label = ctk.CTkLabel(dialog, text=f"📜 订单历史 (最近{days}天)", font=self.font_title)
        title_label.pack(pady=10)

        # 统计数据
        filled_count = sum(1 for o in orders if o.get('status') == 'FILLED')
        canceled_count = sum(1 for o in orders if o.get('status') in ['CANCELED', 'EXPIRED'])

        stats_label = ctk.CTkLabel(
            dialog,
            text=f"总订单: {len(orders)} | 已成交: {filled_count} | 已取消: {canceled_count}",
            font=self.font_large
        )
        stats_label.pack(pady=5)

        # 创建Treeview显示订单列表
        tree_frame = ctk.CTkFrame(dialog)
        tree_frame.pack(fill="both", expand=True, padx=20, pady=10)

        tree_container = tk.Frame(tree_frame, bg="#2B2B2B")
        tree_container.pack(fill="both", expand=True, padx=5, pady=5)

        columns = ("username", "time", "symbol", "side", "type", "quantity", "price", "status", "amount")
        orders_tree = ttk.Treeview(tree_container, columns=columns, show="headings",
                                   selectmode="browse", height=20)

        # 定义列
        orders_tree.heading("username", text="用户名")
        orders_tree.heading("time", text="时间")
        orders_tree.heading("symbol", text="交易对")
        orders_tree.heading("side", text="方向")
        orders_tree.heading("type", text="类型")
        orders_tree.heading("quantity", text="数量")
        orders_tree.heading("price", text="价格")
        orders_tree.heading("status", text="状态")
        orders_tree.heading("amount", text="成交额(USDT)")

        orders_tree.column("username", width=120, anchor="w")
        orders_tree.column("time", width=150, anchor="center")
        orders_tree.column("symbol", width=100, anchor="center")
        orders_tree.column("side", width=60, anchor="center")
        orders_tree.column("type", width=80, anchor="center")
        orders_tree.column("quantity", width=100, anchor="e")
        orders_tree.column("price", width=100, anchor="e")
        orders_tree.column("status", width=80, anchor="center")
        orders_tree.column("amount", width=120, anchor="e")

        # 滚动条
        scrollbar = ttk.Scrollbar(tree_container, orient="vertical", command=orders_tree.yview)
        orders_tree.configure(yscrollcommand=scrollbar.set)

        orders_tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # 配置tag颜色
        orders_tree.tag_configure('buy', foreground='#26a69a')
        orders_tree.tag_configure('sell', foreground='#ef5350')
        orders_tree.tag_configure('filled', foreground='#00D2D3')
        orders_tree.tag_configure('canceled', foreground='#FF3838')

        # 按时间排序（最新的在前）
        orders_sorted = sorted(orders, key=lambda x: x.get('insertTime', 0), reverse=True)

        # 填充数据
        for order in orders_sorted:
            username = order.get('username', '')
            timestamp = order.get('insertTime', 0) / 1000
            time_str = datetime.fromtimestamp(timestamp).strftime('%Y-%m-%d %H:%M:%S')

            symbol = order.get('symbol', '')
            side = order.get('side', '')
            order_type = order.get('type', '')
            quantity = float(order.get('executedQty', 0))
            price = float(order.get('avgPrice', 0))
            status = order.get('status', '')
            executed_quote = float(order.get('executedQuoteQty', 0))

            # 确定标签
            tags = []
            if side == 'BUY':
                tags.append('buy')
            elif side == 'SELL':
                tags.append('sell')

            if status == 'FILLED':
                tags.append('filled')
            elif status in ['CANCELED', 'EXPIRED']:
                tags.append('canceled')

            # 格式化状态
            status_map = {
                'FILLED': '已成交',
                'CANCELED': '已取消',
                'EXPIRED': '已过期',
                'PARTIALLY_FILLED': '部分成交'
            }
            status_text = status_map.get(status, status)

            # 格式化方向
            side_text = '买' if side == 'BUY' else '卖'

            values = (
                username,
                time_str,
                symbol,
                side_text,
                order_type,
                f"{quantity:.4f}",
                f"{price:.6f}",
                status_text,
                f"{executed_quote:.2f}"
            )

            orders_tree.insert("", "end", values=values, tags=tuple(tags))

        # 关闭按钮
        close_btn = ctk.CTkButton(dialog, text="关闭", command=dialog.destroy,
                                  font=self.font_normal, width=100, height=30)
        close_btn.pack(pady=10)

    def cleanup(self):
        """清理资源"""
        logger.info("账户交易管理面板清理完成")
