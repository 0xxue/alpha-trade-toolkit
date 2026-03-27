# -*- coding: utf-8 -*-
"""
Alpha代币交易面板 - 支持双模式交易
基于源系统的交易逻辑，适配分布式架构
"""
import customtkinter as ctk
from tkinter import messagebox, ttk
import tkinter as tk
import threading
import logging
import json
import time
from datetime import datetime
from typing import Dict, List, Optional
from dataclasses import dataclass, asdict

logger = logging.getLogger(__name__)

# 字体大小配置
FONT_SIZE_SMALL = 11
FONT_SIZE_NORMAL = 13
FONT_SIZE_LARGE = 15
FONT_SIZE_TITLE = 17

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

@dataclass
class AlphaTradingConfig:
    """Alpha代币交易配置 - 照搬源系统TradingConfig"""
    symbol: str = "ZENT"                    # Alpha代币符号
    quantity: float = 100.0                 # 交易数量（固定模式使用）
    use_random_quantity: bool = False       # 是否使用随机数量范围
    min_quantity: float = 100.0             # 最小交易数量（随机模式使用）
    max_quantity: float = 200.0             # 最大交易数量（随机模式使用）
    slippage_level: str = "万一"            # 滑点级别
    pricing_strategy: str = "buy_price_based"  # 定价策略
    target_volume: float = 16400.0          # 目标交易量

    # 源系统的高级参数
    order_timeout: int = 3
    price_check_interval: float = 0.3
    order_status_check_interval: float = 0.5
    emergency_check_interval: float = 0.6
    volatility_window: int = 10
    auto_start: bool = False

class AdvancedTradingPanel:
    """Alpha代币交易面板"""

    def __init__(self, parent, config_manager, user_manager, server_manager, mode_manager):
        self.parent = parent
        self.config_manager = config_manager
        self.user_manager = user_manager
        self.server_manager = server_manager
        self.mode_manager = mode_manager

        # 交易状态管理
        self.trading_mode = "unified"  # "unified" 或 "independent"
        self.is_trading = False
        self.selected_users = set()
        self.persistent_selected_users = set()  # 持久化保存选中的用户，不会因重新加载而丢失
        self.user_configs = {}  # 存储用户独立配置
        self.monitoring_thread = None
        self.is_monitoring = False
        self.completed_users = set()  # 跟踪已完成的用户，避免重复查询

        # 用户数据
        self.all_usernames = []
        self.filtered_usernames = []  # 筛选后的用户名列表
        self.username_filter_keyword = ""  # 用户名筛选关键词
        self.user_checked = {}  # 存储选中状态 {username: bool}
        self.user_targets = {}  # 存储目标交易量 {username: float}
        self.user_progress = {}  # 存储进度信息 {username: {"current": float, "status": str}}

        # 2FA认证记录管理
        self.auth_record_manager = None
        self.last_2fa_check_time = {}  # 记录每个用户上次检查2FA的时间 {username: timestamp}

        # 保存字体对象，防止被垃圾回收
        self.font_title = ctk.CTkFont(size=FONT_SIZE_TITLE, weight="bold")
        self.font_large = ctk.CTkFont(size=FONT_SIZE_LARGE, weight="bold")
        self.font_normal = ctk.CTkFont(size=FONT_SIZE_NORMAL, weight="bold")
        self.font_small = ctk.CTkFont(size=FONT_SIZE_SMALL)

        # 创建主界面
        self.create_main_interface()
        self.load_users()

        logger.info("Alpha代币交易面板初始化完成")

    def create_main_interface(self):
        """创建主界面"""
        # 主框架 - 改为可滚动框架以适应小屏幕
        self.main_frame = ctk.CTkScrollableFrame(self.parent, label_text="")
        self.main_frame.pack(fill="both", expand=True, padx=5, pady=5)

        # 标题框架
        title_frame = ctk.CTkFrame(self.main_frame)
        title_frame.pack(fill="x", padx=10, pady=(10, 5))

        title_label = ctk.CTkLabel(title_frame, text="🚀 Alpha代币交易中心",
                                 font=self.font_title)
        title_label.pack(pady=10)

        # 模式选择框架
        self.create_mode_selection()

        # 交易配置框架
        self.create_trading_config()

        # 用户选择和进度显示框架
        self.create_user_management()

        # 控制按钮框架
        self.create_control_buttons()

        # 磨损查询框架
        self.create_wear_query_section()

        # 状态显示框架
        self.create_status_display()

    def create_mode_selection(self):
        """创建交易模式选择"""
        mode_frame = ctk.CTkFrame(self.main_frame)
        mode_frame.pack(fill="x", padx=10, pady=5)

        mode_title = ctk.CTkLabel(mode_frame, text="🎯 交易模式选择",
                                font=self.font_large)
        mode_title.pack(pady=(10, 5))

        # 模式选择按钮
        mode_buttons_frame = ctk.CTkFrame(mode_frame)
        mode_buttons_frame.pack(fill="x", padx=10, pady=10)

        self.mode_var = tk.StringVar(value="unified")

        # 统一模式
        unified_radio = ctk.CTkRadioButton(
            mode_buttons_frame,
            text="📊 统一模式 (所有用户相同币种和策略，只设置不同交易量)",
            variable=self.mode_var,
            value="unified",
            command=self.on_mode_changed,
            font=self.font_normal
        )
        unified_radio.pack(anchor="w", padx=10, pady=5)

        # 独立模式
        independent_radio = ctk.CTkRadioButton(
            mode_buttons_frame,
            text="🎯 独立模式 (每个用户独立设置币种、策略和交易量)",
            variable=self.mode_var,
            value="independent",
            command=self.on_mode_changed,
            font=self.font_normal
        )
        independent_radio.pack(anchor="w", padx=10, pady=5)

    def create_trading_config(self):
        """创建交易配置区域"""
        self.config_frame = ctk.CTkFrame(self.main_frame)
        self.config_frame.pack(fill="x", padx=10, pady=5)

        # 统一模式配置
        self.unified_config_frame = ctk.CTkFrame(self.config_frame)

        config_title = ctk.CTkLabel(self.unified_config_frame, text="📊 统一Alpha代币交易配置",
                                  font=self.font_large)
        config_title.pack(pady=(10, 5))

        # 配置参数行
        params_frame = ctk.CTkFrame(self.unified_config_frame)
        params_frame.pack(fill="x", padx=10, pady=10)

        # 第一行：代币和数量
        row1 = ctk.CTkFrame(params_frame)
        row1.pack(fill="x", pady=3)

        ctk.CTkLabel(row1, text="🪙 Alpha代币:",
                   font=self.font_normal).pack(side="left", padx=(10, 5))

        self.symbol_var = tk.StringVar(value="ZENT")
        self.symbol_entry = ctk.CTkEntry(row1, textvariable=self.symbol_var,
                                       placeholder_text="ZENT",
                                       font=self.font_normal,
                                       width=100)
        self.symbol_entry.pack(side="left", padx=(0, 20))

        ctk.CTkLabel(row1, text="🔢 交易数量:",
                   font=self.font_normal).pack(side="left", padx=(20, 5))

        # 随机数量开关
        self.use_random_var = tk.BooleanVar(value=False)
        self.random_checkbox = ctk.CTkCheckBox(
            row1,
            text="随机",
            variable=self.use_random_var,
            command=self.toggle_quantity_mode,
            font=self.font_small,
            width=60
        )
        self.random_checkbox.pack(side="left", padx=(0, 5))

        # 固定数量输入（默认显示）
        self.quantity_var = tk.StringVar(value="100")
        self.quantity_entry = ctk.CTkEntry(row1, textvariable=self.quantity_var,
                                         placeholder_text="100",
                                         font=self.font_normal,
                                         width=100)
        self.quantity_entry.pack(side="left", padx=(0, 10))

        # 随机范围输入（默认隐藏）
        self.min_quantity_var = tk.StringVar(value="100")
        self.min_quantity_entry = ctk.CTkEntry(row1, textvariable=self.min_quantity_var,
                                              placeholder_text="最小",
                                              font=self.font_normal,
                                              width=70)

        self.range_label = ctk.CTkLabel(row1, text="-", font=self.font_normal)

        self.max_quantity_var = tk.StringVar(value="200")
        self.max_quantity_entry = ctk.CTkEntry(row1, textvariable=self.max_quantity_var,
                                              placeholder_text="最大",
                                              font=self.font_normal,
                                              width=70)

        # 第二行：策略和滑点
        row2 = ctk.CTkFrame(params_frame)
        row2.pack(fill="x", pady=3)

        ctk.CTkLabel(row2, text="📈 交易策略:",
                   font=self.font_normal).pack(side="left", padx=(10, 5))

        self.strategy_var = tk.StringVar(value="基于买入价策略")
        self.strategy_combo = ctk.CTkComboBox(
            row2,
            values=[
                "基于市价策略 - 市价+滑点买，市价+滑点卖",
                "基于买入价策略 - 市价+滑点买，买入价+滑点卖",
                "上涨趋势快速策略 - 市价-万5买，买入价+万1.5卖",
                "趋势自适应策略 - 同买入价策略",
                "快速刷单策略 - 市价-万1买，买入价+万1卖",
                "市价差价策略 - 市价+1%买，市价-0.3%卖",
                "市价同价买卖 - 市价买，市价卖(刷量)",
                "固定价格买卖 - 市价买，买入价卖(同价刷量)",
                "市价高买市价卖 - 市价+滑点买，市价卖",
                "订单簿做市策略 - 中间价买，买入价+万1卖",
                "胜率策略 - 中间价买，止盈万2/止损万3",
                "混合策略 - 订单簿+胜率，低磨损",
                "快速低磨损策略 - 中间价买，万1卖，智能风控",
                "OTO快速刷分 - 反向订单，一次下单买卖同时挂"
            ],
            variable=self.strategy_var,
            width=350,
            font=self.font_normal
        )
        self.strategy_combo.pack(side="left", padx=(0, 20))

        ctk.CTkLabel(row2, text="📊 滑点级别:",
                   font=self.font_normal).pack(side="left", padx=(20, 5))

        self.slippage_var = tk.StringVar(value="万一")
        self.slippage_combo = ctk.CTkComboBox(
            row2,
            values=["万一", "万二", "万三", "万四", "万五", "万十"],
            variable=self.slippage_var,
            width=100,
            font=self.font_normal
        )
        self.slippage_combo.pack(side="left", padx=(0, 10))

        # 批量设置目标交易量按钮
        batch_frame = ctk.CTkFrame(params_frame)
        batch_frame.pack(fill="x", pady=5)

        self.batch_target_btn = ctk.CTkButton(
            batch_frame,
            text="🎯 批量设置目标交易量",
            command=self.show_batch_target_dialog,
            font=self.font_normal,
            fg_color=COLORS["warning"],
            width=200
        )
        self.batch_target_btn.pack(side="left", padx=10)

        # 导入文件按钮
        self.import_file_btn = ctk.CTkButton(
            batch_frame,
            text="📂 导入文件",
            command=self.import_volume_file,
            font=self.font_normal,
            fg_color=COLORS["success"],
            width=120
        )
        self.import_file_btn.pack(side="left", padx=5)

        # 快速预设按钮
        presets = [("16400U", 16400), ("32800U", 32800), ("49200U", 49200), ("65600U", 65600)]
        for text, value in presets:
            btn = ctk.CTkButton(
                batch_frame,
                text=text,
                command=lambda v=value: self.quick_set_target(v),
                width=80,
                font=self.font_small
            )
            btn.pack(side="left", padx=2)

        # 独立模式配置 (初始隐藏)
        self.independent_config_frame = ctk.CTkFrame(self.config_frame)

        independent_title = ctk.CTkLabel(self.independent_config_frame, text="🎯 独立Alpha代币配置",
                                       font=self.font_large)
        independent_title.pack(pady=(10, 5))

        independent_info = ctk.CTkLabel(self.independent_config_frame,
                                      text="在下方用户列表中，每个用户都有独立的配置选项",
                                      font=self.font_normal,
                                      text_color="gray")
        independent_info.pack(pady=5)

        # 默认显示统一模式
        self.show_unified_config()

    def create_user_management(self):
        """创建用户管理和进度显示区域"""
        user_frame = ctk.CTkFrame(self.main_frame)
        user_frame.pack(fill="both", expand=True, padx=10, pady=5)

        # 设置最小高度，确保用户区域有足够的显示空间
        user_frame.configure(height=500)

        # 用户选择标题
        user_title = ctk.CTkLabel(user_frame, text="👥 用户选择与交易进度",
                                font=self.font_large)
        user_title.pack(pady=(10, 5))

        # 筛选和分页控制行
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

        # 每页显示数量
        ctk.CTkLabel(filter_frame, text="📄 每页:",
                   font=self.font_normal).pack(side="left", padx=(10, 5))

        self.page_size_var = tk.StringVar(value="50")
        self.page_size_entry = ctk.CTkEntry(filter_frame,
                                           textvariable=self.page_size_var,
                                           font=self.font_normal,
                                           width=60)
        self.page_size_entry.pack(side="left", padx=(0, 5))

        ctk.CTkLabel(filter_frame, text="个",
                   font=self.font_normal).pack(side="left", padx=(0, 10))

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

        # 选中数量标签
        self.selected_count_label = ctk.CTkLabel(btn_frame, text="已选择: 0 个",
                                               font=self.font_normal)
        self.selected_count_label.pack(side="right", padx=5)

        # 使用Treeview创建用户列表（高性能）
        tree_container = tk.Frame(user_frame, bg="#2B2B2B")
        tree_container.pack(fill="both", expand=True, padx=10, pady=10)

        # 创建Treeview - 根据模式显示不同的列
        if self.trading_mode == "unified":
            columns = ("username", "target", "progress", "status")
            self.user_tree = ttk.Treeview(tree_container, columns=columns, show="tree headings",
                                         selectmode="none", height=20)

            # 定义列
            self.user_tree.heading("#0", text="☑")
            self.user_tree.heading("username", text="用户名")
            self.user_tree.heading("target", text="目标交易量")
            self.user_tree.heading("progress", text="当前进度")
            self.user_tree.heading("status", text="状态")

            # 设置列宽
            self.user_tree.column("#0", width=40, minwidth=40, stretch=False)
            self.user_tree.column("username", width=200, minwidth=150)
            self.user_tree.column("target", width=120, minwidth=100)
            self.user_tree.column("progress", width=120, minwidth=100)
            self.user_tree.column("status", width=150, minwidth=100)
        else:  # independent mode
            columns = ("username", "symbol", "quantity", "target", "progress", "status")
            self.user_tree = ttk.Treeview(tree_container, columns=columns, show="tree headings",
                                         selectmode="none", height=20)

            # 定义列
            self.user_tree.heading("#0", text="☑")
            self.user_tree.heading("username", text="用户名")
            self.user_tree.heading("symbol", text="代币")
            self.user_tree.heading("quantity", text="数量")
            self.user_tree.heading("target", text="目标")
            self.user_tree.heading("progress", text="进度")
            self.user_tree.heading("status", text="状态")

            # 设置列宽
            self.user_tree.column("#0", width=40, minwidth=40, stretch=False)
            self.user_tree.column("username", width=150, minwidth=120)
            self.user_tree.column("symbol", width=80, minwidth=60)
            self.user_tree.column("quantity", width=80, minwidth=60)
            self.user_tree.column("target", width=100, minwidth=80)
            self.user_tree.column("progress", width=100, minwidth=80)
            self.user_tree.column("status", width=120, minwidth=100)

        # 滚动条
        scrollbar = ttk.Scrollbar(tree_container, orient="vertical", command=self.user_tree.yview)
        self.user_tree.configure(yscrollcommand=scrollbar.set)

        # 布局
        self.user_tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # 绑定点击事件
        self.user_tree.bind("<Button-1>", self.on_user_tree_click)
        self.user_tree.bind("<Double-Button-1>", self.on_user_tree_double_click)

    def create_control_buttons(self):
        """创建控制按钮"""
        control_frame = ctk.CTkFrame(self.main_frame)
        control_frame.pack(fill="x", padx=10, pady=5)

        control_title = ctk.CTkLabel(control_frame, text="🎮 交易控制",
                                   font=self.font_large)
        control_title.pack(pady=(10, 5))

        # 按钮行
        buttons_frame = ctk.CTkFrame(control_frame)
        buttons_frame.pack(fill="x", padx=10, pady=10)

        # 启动交易按钮
        self.start_trading_btn = ctk.CTkButton(
            buttons_frame,
            text="🚀 启动Alpha交易",
            command=self.start_alpha_trading,
            font=self.font_normal,
            fg_color=COLORS["success"],
            width=150,
            height=40
        )
        self.start_trading_btn.pack(side="left", padx=5)

        # 停止交易按钮
        self.stop_trading_btn = ctk.CTkButton(
            buttons_frame,
            text="🛑 停止交易",
            command=self.stop_alpha_trading,
            font=self.font_normal,
            fg_color=COLORS["danger"],
            width=150,
            height=40,
            state="disabled"
        )
        self.stop_trading_btn.pack(side="left", padx=5)

        # 限价卖出按钮
        self.limit_sell_btn = ctk.CTkButton(
            buttons_frame,
            text="💰 限价卖出",
            command=self.open_limit_sell_dialog,
            font=self.font_normal,
            fg_color="#E67E22",  # 橙色
            width=150,
            height=40
        )
        self.limit_sell_btn.pack(side="left", padx=5)

        # 取消订单按钮
        self.cancel_orders_btn = ctk.CTkButton(
            buttons_frame,
            text="🚫 取消订单",
            command=self.open_cancel_orders_dialog,
            font=self.font_normal,
            fg_color="#95A5A6",  # 灰色
            width=150,
            height=40
        )
        self.cancel_orders_btn.pack(side="left", padx=5)

        # 暂停交易按钮
        self.pause_trading_btn = ctk.CTkButton(
            buttons_frame,
            text="⏸️ 暂停交易",
            command=self.pause_alpha_trading,
            font=self.font_normal,
            fg_color=COLORS["warning"],
            width=140,
            height=40,
            state="disabled"
        )
        self.pause_trading_btn.pack(side="left", padx=5)

        # 继续交易按钮
        self.resume_trading_btn = ctk.CTkButton(
            buttons_frame,
            text="▶️ 继续交易",
            command=self.resume_alpha_trading,
            font=self.font_normal,
            fg_color=COLORS["success"],
            width=140,
            height=40,
            state="disabled"
        )
        self.resume_trading_btn.pack(side="left", padx=5)

        # 查询状态按钮
        self.query_status_btn = ctk.CTkButton(
            buttons_frame,
            text="📊 查询状态",
            command=self.query_trading_status,
            font=self.font_normal,
            fg_color=COLORS["primary"],
            width=140,
            height=40
        )
        self.query_status_btn.pack(side="left", padx=5)

        # 验证Token按钮
        self.verify_token_btn = ctk.CTkButton(
            buttons_frame,
            text="🔍 验证Token",
            command=self.verify_tokens,
            font=self.font_normal,
            fg_color="#9c27b0",  # 紫色
            width=140,
            height=40
        )
        self.verify_token_btn.pack(side="left", padx=5)

        # 查看日志按钮
        self.view_logs_btn = ctk.CTkButton(
            buttons_frame,
            text="📋 查看日志",
            command=self.view_logs,
            font=self.font_normal,
            fg_color="#ff9800",  # 橙色
            width=140,
            height=40
        )
        self.view_logs_btn.pack(side="left", padx=5)

    def create_wear_query_section(self):
        """创建查询磨损功能区域"""
        wear_frame = ctk.CTkFrame(self.main_frame)
        wear_frame.pack(fill="x", padx=10, pady=10)

        # 标题
        wear_title = ctk.CTkLabel(wear_frame, text="📊 查询磨损与胜率",
                                    font=self.font_large)
        wear_title.pack(pady=(10, 5))

        # 按钮行
        button_frame = ctk.CTkFrame(wear_frame)
        button_frame.pack(fill="x", padx=10, pady=5)

        # 查询磨损按钮
        self.query_wear_btn = ctk.CTkButton(
            button_frame,
            text="📈 查询选中用户磨损",
            command=self.query_selected_users_wear,
            font=self.font_normal,
            fg_color="#9C27B0",
            hover_color="#7B1FA2",
            width=180,
            height=35
        )
        self.query_wear_btn.pack(side="left", padx=5)

        # 进度条
        self.wear_progress = ctk.CTkProgressBar(button_frame)
        self.wear_progress.pack(side="right", padx=5, fill="x", expand=True)
        self.wear_progress.set(0)

        # 状态标签
        self.wear_status_label = ctk.CTkLabel(wear_frame, text="",
                                                font=self.font_normal)
        self.wear_status_label.pack(pady=2)

        # 结果显示区域
        self.wear_result_text = ctk.CTkTextbox(wear_frame, height=150, font=("Courier New", 12))
        self.wear_result_text.pack(fill="x", padx=10, pady=5)

    def query_selected_users_wear(self):
        """查询选中用户的磨损数据"""
        selected = self.get_selected_users()
        if not selected:
            messagebox.showwarning("提示", "请先选择要查询的用户")
            return

        # 保存选中用户供线程使用
        self._wear_query_users = selected

        # 在新线程中执行查询
        thread = threading.Thread(target=self._query_wear_thread)
        thread.daemon = True
        thread.start()

    def _query_wear_thread(self):
        """磨损查询线程"""
        try:
            self.parent.after(0, lambda: self.wear_status_label.configure(text="正在查询..."))
            self.parent.after(0, lambda: self.wear_result_text.delete("1.0", "end"))
            self.parent.after(0, lambda: self.wear_progress.set(0))

            # 获取今天日期
            today = datetime.now().strftime("%Y-%m-%d")

            results = []
            selected_users = self._wear_query_users
            total = len(selected_users)
            completed = 0

            for username in selected_users:
                try:
                    # 获取用户绑定信息
                    binding = self.config_manager.get_user_binding(username)
                    if not binding or not binding.server_info:
                        results.append(f"❌ {username}: 未绑定服务器")
                        completed += 1
                        continue

                    server_ip = binding.server_info.ip
                    server_info = None
                    for server in self.config_manager.available_servers:
                        if server.ip == server_ip:
                            server_info = server
                            break

                    if not server_info:
                        results.append(f"❌ {username}: 服务器配置不存在")
                        completed += 1
                        continue

                    # SSH查询磨损数据
                    python_code = (
                        f"from wear_manager import get_wear_manager; "
                        f"import json; "
                        f"wear_mgr = get_wear_manager(); "
                        f"record = wear_mgr.get_user_wear_record('{username}', '{today}'); "
                        f"print(json.dumps(record.to_dict(), ensure_ascii=False)) if record else print('null')"
                    )

                    command = f'cd /root && python3 -c "{python_code}"'
                    success, output, error = self.server_manager.execute_command(server_info, command)

                    if success and output.strip() and output.strip() != 'null':
                        data = json.loads(output.strip())
                        wear_amount = data.get('wear_amount', 0)
                        wear_pct = data.get('wear_percentage', 0)
                        win_stats = data.get('win_stats', {})
                        wins = win_stats.get('wins', 0)
                        losses = win_stats.get('losses', 0)
                        win_rate = win_stats.get('win_rate', 0)
                        total_volume = data.get('total_volume', 0)

                        wear_emoji = "📈" if wear_amount >= 0 else "📉"
                        result_line = (
                            f"{wear_emoji} {username}: "
                            f"磨损={wear_amount:+.2f}U ({wear_pct:+.2f}%) | "
                            f"胜率={win_rate:.1f}% ({wins}胜/{losses}负) | "
                            f"交易量={total_volume:.0f}U"
                        )
                        results.append(result_line)
                    else:
                        results.append(f"⚪ {username}: 今日无交易记录")

                except Exception as e:
                    results.append(f"❌ {username}: 查询失败 - {str(e)}")

                completed += 1
                progress = completed / total
                self.parent.after(0, lambda p=progress: self.wear_progress.set(p))

            # 显示结果
            result_text = "\n".join(results)
            self.parent.after(0, lambda: self.wear_result_text.insert("1.0", result_text))
            self.parent.after(0, lambda: self.wear_status_label.configure(text=f"查询完成 ({completed}/{total})"))
            self.parent.after(0, lambda: self.wear_progress.set(1))

        except Exception as e:
            logger.error(f"磨损查询失败: {e}")
            self.parent.after(0, lambda: self.wear_status_label.configure(text=f"查询失败: {str(e)}"))

    def create_status_display(self):
        """创建状态显示区域"""
        status_frame = ctk.CTkFrame(self.main_frame)
        status_frame.pack(fill="x", padx=10, pady=5)

        status_title = ctk.CTkLabel(status_frame, text="📈 交易状态监控",
                                  font=self.font_large)
        status_title.pack(pady=(10, 5))

        # 状态信息
        info_frame = ctk.CTkFrame(status_frame)
        info_frame.pack(fill="x", padx=10, pady=10)

        self.status_label = ctk.CTkLabel(info_frame, text="状态: 未启动",
                                       font=self.font_normal)
        self.status_label.pack(anchor="w", padx=10, pady=2)

        self.active_users_label = ctk.CTkLabel(info_frame, text="活跃用户: 0",
                                             font=self.font_normal)
        self.active_users_label.pack(anchor="w", padx=10, pady=2)

        self.total_volume_label = ctk.CTkLabel(info_frame, text="总交易量: 0 USDT",
                                             font=self.font_normal)
        self.total_volume_label.pack(anchor="w", padx=10, pady=2)

    def on_mode_changed(self):
        """交易模式改变时的处理"""
        mode = self.mode_var.get()
        self.trading_mode = mode

        if mode == "unified":
            self.show_unified_config()
        else:
            self.show_independent_config()

        # 刷新用户列表以适应新模式
        self.load_users()

        logger.info(f"交易模式切换到: {mode}")

    def show_unified_config(self):
        """显示统一模式配置"""
        self.independent_config_frame.pack_forget()
        self.unified_config_frame.pack(fill="x", padx=10, pady=10)

    def show_independent_config(self):
        """显示独立模式配置"""
        self.unified_config_frame.pack_forget()
        self.independent_config_frame.pack(fill="x", padx=10, pady=10)

    def toggle_quantity_mode(self):
        """切换固定数量/随机范围模式"""
        use_random = self.use_random_var.get()

        if use_random:
            # 隐藏固定数量输入
            self.quantity_entry.pack_forget()

            # 显示随机范围输入
            self.min_quantity_entry.pack(side="left", padx=(0, 2))
            self.range_label.pack(side="left", padx=2)
            self.max_quantity_entry.pack(side="left", padx=(2, 10))
        else:
            # 隐藏随机范围输入
            self.min_quantity_entry.pack_forget()
            self.range_label.pack_forget()
            self.max_quantity_entry.pack_forget()

            # 显示固定数量输入
            self.quantity_entry.pack(side="left", padx=(0, 10))

    def load_users(self):
        """加载用户列表 - 使用Treeview高性能加载"""
        try:
            # 更新持久化的选中用户集合（从当前UI状态）
            current_selected = self.get_selected_users()
            self.persistent_selected_users.update(current_selected)
            logger.info(f"重新加载前已选中 {len(self.persistent_selected_users)} 个用户")

            # 清空现有列表
            for item in self.user_tree.get_children():
                self.user_tree.delete(item)

            users = self.user_manager.get_all_users()

            if not users:
                logger.warning("暂无用户数据")
                return

            # 过滤掉Web模式的用户（只显示API模式或未部署的用户）
            api_users = []
            for username in users.keys():
                mode_info = self.mode_manager.get_mode_info(username)
                # 只显示API模式或未部署的用户，排除Web模式
                if mode_info is None or mode_info.get('mode') != 'web':
                    api_users.append(username)

            # 保存所有用户名（仅API模式和未部署的用户）
            all_user_list = sorted(api_users)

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
                if username not in self.user_targets:
                    self.user_targets[username] = 16400.0  # 默认目标
                if username not in self.user_progress:
                    self.user_progress[username] = {"current": 0.0, "status": "待启动"}

                # 根据模式插入不同的列
                checked_symbol = "☑" if self.user_checked[username] else "☐"
                target = self.user_targets[username]
                progress_data = self.user_progress[username]
                current = progress_data.get("current", 0.0)
                status = progress_data.get("status", "待启动")

                if self.trading_mode == "unified":
                    self.user_tree.insert("", "end", text=checked_symbol,
                                        values=(f"👤 {username}",
                                               f"{target:.0f} USDT",
                                               f"{current:.0f} USDT",
                                               status))
                else:  # independent mode
                    config = self.user_configs.get(username, {})
                    symbol = config.get("symbol", "ZENT")
                    quantity = config.get("quantity", 100.0)
                    self.user_tree.insert("", "end", text=checked_symbol,
                                        values=(f"👤 {username}",
                                               symbol,
                                               f"{quantity:.0f}",
                                               f"{target:.0f}U",
                                               f"{current:.0f}U",
                                               status))

            self.update_selected_count()
            logger.info(f"已加载 {len(self.all_usernames)} 个用户，模式: {self.trading_mode}")

        except Exception as e:
            logger.error(f"加载用户列表失败: {e}")

    def on_user_tree_click(self, event):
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
                self.persistent_selected_users.add(username) if new_state else self.persistent_selected_users.discard(username)

                # 更新显示
                self.user_tree.item(item, text="☑" if new_state else "☐")

                # 更新计数
                self.update_selected_count()

    def on_user_tree_double_click(self, event):
        """处理树双击事件 - 编辑目标交易量"""
        region = self.user_tree.identify("region", event.x, event.y)
        column = self.user_tree.identify_column(event.x)

        # 只有点击目标列时才编辑
        if (region == "cell" and ((self.trading_mode == "unified" and column == "#2") or
                                  (self.trading_mode == "independent" and column == "#4"))):
            item = self.user_tree.identify_row(event.y)
            if item:
                username_display = self.user_tree.item(item, "values")[0]
                username = username_display.replace("👤 ", "")

                # 弹出对话框编辑目标交易量
                self.edit_user_target(username)

    def edit_user_target(self, username: str):
        """编辑用户目标交易量"""
        dialog = ctk.CTkInputDialog(
            text=f"设置 {username} 的目标交易量:",
            title="编辑目标交易量"
        )
        result = dialog.get_input()

        if result:
            try:
                new_target = float(result)
                if new_target > 0:
                    self.user_targets[username] = new_target
                    # 更新树中的显示
                    self.refresh_user_in_tree(username)
                    logger.info(f"已更新 {username} 的目标交易量为 {new_target} USDT")
                else:
                    messagebox.showwarning("提示", "目标交易量必须大于0")
            except ValueError:
                messagebox.showwarning("提示", "请输入有效的数字")

    def refresh_user_in_tree(self, username: str):
        """刷新树中某个用户的显示"""
        for item in self.user_tree.get_children():
            username_display = self.user_tree.item(item, "values")[0]
            if username_display.replace("👤 ", "") == username:
                # 更新数据
                target = self.user_targets.get(username, 16400.0)
                progress_data = self.user_progress.get(username, {"current": 0.0, "status": "待启动"})
                current = progress_data.get("current", 0.0)
                status = progress_data.get("status", "待启动")

                if self.trading_mode == "unified":
                    self.user_tree.item(item, values=(f"👤 {username}",
                                                     f"{target:.0f} USDT",
                                                     f"{current:.0f} USDT",
                                                     status))
                else:
                    config = self.user_configs.get(username, {})
                    symbol = config.get("symbol", "ZENT")
                    quantity = config.get("quantity", 100.0)
                    self.user_tree.item(item, values=(f"👤 {username}",
                                                     symbol,
                                                     f"{quantity:.0f}",
                                                     f"{target:.0f}U",
                                                     f"{current:.0f}U",
                                                     status))
                break

    def load_more_users(self):
        """加载更多用户卡片 - 已废弃，使用Treeview"""
        pass

    def create_unified_user_card(self, username: str):
        """创建统一模式的用户卡片 - 已废弃，使用Treeview"""
        pass

    def create_independent_user_card(self, username: str):
        """创建独立模式的用户卡片 - 已废弃，使用Treeview"""
        pass

    def select_all_users(self):
        """全选用户"""
        for item in self.user_tree.get_children():
            username_display = self.user_tree.item(item, "values")[0]
            username = username_display.replace("👤 ", "")
            self.user_checked[username] = True
            self.persistent_selected_users.add(username)
            self.user_tree.item(item, text="☑")
        self.update_selected_count()

    def deselect_all_users(self):
        """全不选用户"""
        for item in self.user_tree.get_children():
            username_display = self.user_tree.item(item, "values")[0]
            username = username_display.replace("👤 ", "")
            self.user_checked[username] = False
            self.persistent_selected_users.discard(username)
            self.user_tree.item(item, text="☐")
        self.update_selected_count()

    def update_selected_count(self):
        """更新已选择用户数量"""
        selected_count = sum(1 for checked in self.user_checked.values() if checked)
        self.selected_count_label.configure(text=f"已选择: {selected_count} 个")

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

    def show_batch_target_dialog(self):
        """显示批量设置目标交易量对话框"""
        try:
            from gui.dialogs.batch_target_dialog import BatchTargetDialog
            dialog = BatchTargetDialog(self.parent, self.apply_batch_target)
        except Exception as e:
            logger.error(f"打开批量设置对话框失败: {e}")
            messagebox.showerror("错误", f"无法打开设置对话框: {e}")

    def apply_batch_target(self, target_volume: float):
        """应用批量目标交易量"""
        try:
            count = 0
            for username, checked in self.user_checked.items():
                if checked:  # 只设置选中的用户
                    self.user_targets[username] = target_volume
                    self.refresh_user_in_tree(username)
                    count += 1

            logger.info(f"批量设置目标交易量: {target_volume} USDT，共 {count} 个用户")
            messagebox.showinfo("成功", f"已为 {count} 个选中用户设置目标交易量: {target_volume} USDT")
        except Exception as e:
            logger.error(f"批量设置失败: {e}")
            messagebox.showerror("错误", f"批量设置失败: {e}")

    def import_volume_file(self):
        """导入交易量文件并批量设置"""
        try:
            from tkinter import filedialog
            import re

            # 选择文件
            file_path = filedialog.askopenfilename(
                title="选择交易量导出文件",
                filetypes=[("文本文件", "*.txt"), ("所有文件", "*.*")],
                initialdir="D:\\code-program\\oneserver-binance\\每日查询交易量记录"
            )

            if not file_path:
                return

            # 解析文件
            user_data = self.parse_volume_file(file_path)

            if not user_data:
                messagebox.showwarning("提示", "文件中没有找到交易量不足的用户")
                return

            # 显示导入对话框让用户选择
            self.show_import_dialog(user_data)

        except Exception as e:
            logger.error(f"导入文件失败: {e}")
            messagebox.showerror("错误", f"导入文件失败: {e}")

    def parse_volume_file(self, file_path: str) -> List[Dict]:
        """解析交易量文件"""
        import re

        user_data = []
        current_user = None

        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                lines = f.readlines()

            # 找到"交易量不足的用户"部分
            in_volume_section = False

            for line in lines:
                line = line.strip()

                # 检测开始标记
                if '【一】交易量不足的用户' in line:
                    in_volume_section = True
                    continue

                # 检测结束标记
                if '【二】Token失效' in line:
                    break

                if not in_volume_section:
                    continue

                # 解析用户名（格式：数字. 用户名）
                user_match = re.match(r'^\d+\.\s+(.+)$', line)
                if user_match:
                    current_user = user_match.group(1).strip()
                    continue

                # 解析当前交易量
                current_match = re.match(r'当前交易量:\s*([\d.]+)\s*USDT', line)
                if current_match and current_user:
                    current_volume = float(current_match.group(1))
                    continue

                # 解析距离目标
                target_match = re.match(r'距离目标:\s*还差\s*([\d.]+)\s*USDT', line)
                if target_match and current_user:
                    need_volume = float(target_match.group(1))
                    user_data.append({
                        'username': current_user,
                        'current_volume': current_volume,
                        'need_volume': need_volume
                    })
                    current_user = None  # 重置

            logger.info(f"解析文件成功，找到 {len(user_data)} 个交易量不足的用户")
            return user_data

        except Exception as e:
            logger.error(f"解析文件失败: {e}")
            raise

    def show_import_dialog(self, user_data: List[Dict]):
        """显示导入对话框，让用户勾选需要的用户"""
        dialog = ctk.CTkToplevel(self.parent)
        dialog.title("导入交易量数据")
        dialog.geometry("800x600")
        dialog.transient(self.parent)
        dialog.grab_set()

        # 标题
        title_label = ctk.CTkLabel(
            dialog,
            text=f"📂 找到 {len(user_data)} 个交易量不足的用户",
            font=ctk.CTkFont(size=16, weight="bold")
        )
        title_label.pack(pady=10)

        info_label = ctk.CTkLabel(
            dialog,
            text="勾选需要设置的用户，将自动填入「距离目标」的交易量",
            font=ctk.CTkFont(size=12),
            text_color="gray"
        )
        info_label.pack(pady=5)

        # 创建用户列表框架
        list_frame = ctk.CTkScrollableFrame(dialog)
        list_frame.pack(fill="both", expand=True, padx=20, pady=10)

        # 存储复选框变量
        check_vars = {}

        # 创建用户复选框列表
        for data in user_data:
            username = data['username']
            current_vol = data['current_volume']
            need_vol = data['need_volume']

            # 检查用户是否在系统中
            exists = username in self.user_checked

            user_frame = ctk.CTkFrame(list_frame)
            user_frame.pack(fill="x", pady=2)

            # 复选框
            var = ctk.BooleanVar(value=exists)  # 默认勾选存在的用户
            check_vars[username] = var

            checkbox = ctk.CTkCheckBox(
                user_frame,
                text="",
                variable=var,
                width=30
            )
            checkbox.pack(side="left", padx=5)

            # 用户信息
            user_label = ctk.CTkLabel(
                user_frame,
                text=f"{username}",
                font=ctk.CTkFont(size=13, weight="bold"),
                width=200,
                anchor="w"
            )
            user_label.pack(side="left", padx=5)

            # 当前交易量
            current_label = ctk.CTkLabel(
                user_frame,
                text=f"当前: {current_vol:.2f} U",
                font=ctk.CTkFont(size=12),
                text_color="gray",
                width=150,
                anchor="w"
            )
            current_label.pack(side="left", padx=5)

            # 需要交易量
            need_label = ctk.CTkLabel(
                user_frame,
                text=f"还差: {need_vol:.2f} U",
                font=ctk.CTkFont(size=12, weight="bold"),
                text_color=COLORS["danger"] if need_vol > 10000 else COLORS["warning"],
                width=150,
                anchor="w"
            )
            need_label.pack(side="left", padx=5)

            # 状态标记
            if not exists:
                status_label = ctk.CTkLabel(
                    user_frame,
                    text="⚠️ 用户不存在",
                    font=ctk.CTkFont(size=11),
                    text_color=COLORS["danger"]
                )
                status_label.pack(side="left", padx=5)

        # 按钮框架
        btn_frame = ctk.CTkFrame(dialog)
        btn_frame.pack(fill="x", padx=20, pady=10)

        # 全选/取消按钮
        def select_all():
            for var in check_vars.values():
                var.set(True)

        def deselect_all():
            for var in check_vars.values():
                var.set(False)

        select_all_btn = ctk.CTkButton(
            btn_frame,
            text="✓ 全选",
            command=select_all,
            width=100
        )
        select_all_btn.pack(side="left", padx=5)

        deselect_all_btn = ctk.CTkButton(
            btn_frame,
            text="✗ 取消全选",
            command=deselect_all,
            width=100
        )
        deselect_all_btn.pack(side="left", padx=5)

        # 确认按钮
        def confirm_import():
            count = 0
            not_exist_count = 0

            for data in user_data:
                username = data['username']
                need_vol = data['need_volume']

                if check_vars[username].get():
                    if username in self.user_checked:
                        # 勾选用户
                        self.user_checked[username] = True
                        # 设置目标交易量
                        self.user_targets[username] = need_vol
                        # 刷新显示
                        self.refresh_user_in_tree(username)
                        count += 1
                    else:
                        not_exist_count += 1

            dialog.destroy()

            msg = f"成功导入 {count} 个用户的交易量设置"
            if not_exist_count > 0:
                msg += f"\n\n注意: {not_exist_count} 个用户在系统中不存在，已跳过"

            messagebox.showinfo("导入完成", msg)
            logger.info(f"导入文件完成: {count} 个用户, {not_exist_count} 个不存在")

        confirm_btn = ctk.CTkButton(
            btn_frame,
            text="✓ 确认导入",
            command=confirm_import,
            fg_color=COLORS["success"],
            width=150
        )
        confirm_btn.pack(side="right", padx=5)

        cancel_btn = ctk.CTkButton(
            btn_frame,
            text="✗ 取消",
            command=dialog.destroy,
            fg_color=COLORS["danger"],
            width=100
        )
        cancel_btn.pack(side="right", padx=5)

    def quick_set_target(self, target_volume: float):
        """快速设置目标交易量"""
        selected_users = self.get_selected_users()
        if not selected_users:
            messagebox.showwarning("提示", "请先选择要设置的用户")
            return

        self.apply_batch_target(target_volume)

    def start_alpha_trading(self):
        """启动Alpha代币交易"""
        try:
            selected_users = self.get_selected_users()
            if not selected_users:
                messagebox.showwarning("提示", "请至少选择一个用户进行交易")
                return

            # 验证配置
            if not self.validate_trading_config(selected_users):
                return

            # 构建交易配置
            trading_configs = self.build_trading_configs(selected_users)

            # 显示确认对话框
            config_summary = self.get_config_summary(trading_configs)
            if not messagebox.askyesno("确认启动",
                                     f"确定要启动 {len(selected_users)} 个用户的Alpha代币交易吗？\n\n"
                                     f"{config_summary}"):
                return

            # 启动交易
            self.execute_trading_start(trading_configs)

        except Exception as e:
            logger.error(f"启动交易失败: {e}")
            messagebox.showerror("错误", f"启动交易失败: {e}")

    def validate_trading_config(self, selected_users: List[str]) -> bool:
        """验证交易配置"""
        try:
            for username in selected_users:
                # 验证目标交易量
                target_volume = self.user_targets.get(username, 0)
                if target_volume <= 0:
                    messagebox.showerror("配置错误", f"用户 {username} 的目标交易量必须大于0")
                    return False

                # 独立模式下验证更多参数
                if self.trading_mode == "independent":
                    config = self.user_configs.get(username, {})
                    symbol = config.get('symbol', '').strip()
                    if not symbol:
                        messagebox.showerror("配置错误", f"用户 {username} 的Alpha代币不能为空")
                        return False

                    quantity = config.get('quantity', 0)
                    if quantity <= 0:
                        messagebox.showerror("配置错误", f"用户 {username} 的交易数量必须大于0")
                        return False

            # 统一模式下验证全局参数
            if self.trading_mode == "unified":
                symbol = self.symbol_var.get().strip()
                if not symbol:
                    messagebox.showerror("配置错误", "Alpha代币不能为空")
                    return False

                try:
                    quantity = float(self.quantity_var.get())
                    if quantity <= 0:
                        messagebox.showerror("配置错误", "交易数量必须大于0")
                        return False
                except ValueError:
                    messagebox.showerror("配置错误", "交易数量格式错误")
                    return False

            return True

        except Exception as e:
            logger.error(f"验证配置失败: {e}")
            messagebox.showerror("错误", f"验证配置失败: {e}")
            return False

    def build_trading_configs(self, selected_users: List[str]) -> Dict[str, AlphaTradingConfig]:
        """构建交易配置"""
        configs = {}

        # 策略映射
        strategy_mapping = {
            # 统一模式（带说明）
            "基于市价策略 - 市价+滑点买，市价+滑点卖": "market_based",
            "基于买入价策略 - 市价+滑点买，买入价+滑点卖": "buy_price_based",
            "上涨趋势快速策略 - 市价-万5买，买入价+万1.5卖": "uptrend_fast",
            "趋势自适应策略 - 同买入价策略": "adaptive_trend",
            "快速刷单策略 - 市价-万1买，买入价+万1卖": "fast_scalping",
            "市价差价策略 - 市价+1%买，市价-0.3%卖": "market_spread",
            "市价同价买卖 - 市价买，市价卖(刷量)": "market_neutral",
            "固定价格买卖 - 市价买，买入价卖(同价刷量)": "fixed_price",
            "市价高买市价卖 - 市价+滑点买，市价卖": "market_high_buy",
            "订单簿做市策略 - 中间价买，买入价+万1卖": "orderbook_maker",
            "胜率策略 - 中间价买，止盈万2/止损万3": "win_rate",
            "混合策略 - 订单簿+胜率，低磨损": "hybrid",
            "快速低磨损策略 - 中间价买，万1卖，智能风控": "fast_low_wear",
            "OTO快速刷分 - 反向订单，一次下单买卖同时挂": "oto_fast",
            # 独立模式（短名称）
            "基于市价策略": "market_based",
            "基于买入价策略": "buy_price_based",
            "上涨趋势快速": "uptrend_fast",
            "趋势自适应": "adaptive_trend",
            "快速刷单": "fast_scalping",
            "市价差价": "market_spread",
            "市价同价": "market_neutral",
            "固定价格": "fixed_price",
            "市价高买": "market_high_buy",
            "订单簿做市": "orderbook_maker",
            "胜率策略": "win_rate",
            "混合策略": "hybrid",
            "快速低磨损": "fast_low_wear",
            "OTO快速刷分": "oto_fast"
        }

        for username in selected_users:
            if self.trading_mode == "unified":
                # 统一模式：所有用户使用相同配置，只有目标交易量不同
                config = AlphaTradingConfig(
                    symbol=self.symbol_var.get().strip().upper(),
                    quantity=float(self.quantity_var.get()),
                    use_random_quantity=self.use_random_var.get(),
                    min_quantity=float(self.min_quantity_var.get()) if self.use_random_var.get() else 100.0,
                    max_quantity=float(self.max_quantity_var.get()) if self.use_random_var.get() else 200.0,
                    slippage_level=self.slippage_var.get(),
                    pricing_strategy=strategy_mapping.get(self.strategy_var.get(), "buy_price_based"),
                    target_volume=self.user_targets.get(username, 16400.0)
                )
            else:
                # 独立模式：每个用户独立配置
                user_config = self.user_configs.get(username, {})
                config = AlphaTradingConfig(
                    symbol=user_config.get('symbol', 'ZENT').strip().upper(),
                    quantity=user_config.get('quantity', 100.0),
                    use_random_quantity=user_config.get('use_random_quantity', False),
                    min_quantity=user_config.get('min_quantity', 100.0),
                    max_quantity=user_config.get('max_quantity', 200.0),
                    slippage_level=user_config.get('slippage', '万一'),
                    pricing_strategy=strategy_mapping.get(user_config.get('strategy', '基于买入价策略'), "buy_price_based"),
                    target_volume=self.user_targets.get(username, 16400.0)
                )

            configs[username] = config

        return configs

    def get_config_summary(self, configs: Dict[str, AlphaTradingConfig]) -> str:
        """获取配置摘要"""
        if self.trading_mode == "unified":
            # 统一模式摘要
            first_config = next(iter(configs.values()))
            total_volume = sum(config.target_volume for config in configs.values())

            return f"""交易模式: 统一模式
Alpha代币: {first_config.symbol}
交易数量: {first_config.quantity}
交易策略: {first_config.pricing_strategy}
滑点级别: {first_config.slippage_level}
总目标交易量: {total_volume:.0f} USDT"""
        else:
            # 独立模式摘要
            symbols = set(config.symbol for config in configs.values())
            strategies = set(config.pricing_strategy for config in configs.values())
            total_volume = sum(config.target_volume for config in configs.values())

            return f"""交易模式: 独立模式
涉及代币: {', '.join(symbols)}
使用策略: {len(strategies)} 种
总目标交易量: {total_volume:.0f} USDT"""

    def execute_trading_start(self, configs: Dict[str, AlphaTradingConfig]):
        """执行交易启动 - 并发版本，启动前验证Token"""
        from concurrent.futures import ThreadPoolExecutor, as_completed
        import os
        from datetime import datetime
        from auth_record_manager import get_auth_record_manager

        # 清空已完成用户集合，开始新一轮交易
        self.completed_users.clear()
        self.last_2fa_check_time.clear()  # 清空2FA检查时间记录
        logger.info("已清空已完成用户列表，开始新交易")

        # 初始化2FA认证记录管理器
        self.auth_record_manager = get_auth_record_manager()
        self.auth_record_manager.start_batch()
        logger.info("已初始化2FA认证记录管理器")

        def start_thread():
            try:
                # 第一步：批量验证Token
                logger.info(f"🔍 开始验证 {len(configs)} 个用户的Token...")
                self.parent.after(0, lambda: self.status_label.configure(
                    text=f"状态: 正在验证Token... 0/{len(configs)}"
                ))

                valid_users = {}  # Token有效的用户
                invalid_users = []  # Token失效的用户
                token_check_count = 0

                # 并发验证Token
                max_workers = min(20, len(configs))

                def verify_single_token(username):
                    """验证单个用户Token"""
                    try:
                        is_valid, message = self.verify_user_token(username)
                        return username, is_valid, message
                    except Exception as e:
                        logger.error(f"验证用户 {username} Token异常: {e}")
                        return username, False, f"验证异常: {str(e)}"

                with ThreadPoolExecutor(max_workers=max_workers) as executor:
                    future_to_user = {
                        executor.submit(verify_single_token, username): username
                        for username in configs.keys()
                    }

                    for future in as_completed(future_to_user):
                        username, is_valid, message = future.result()
                        token_check_count += 1
                        # 更新进度显示
                        count = token_check_count
                        total = len(configs)
                        self.parent.after(0, lambda c=count, t=total: self.status_label.configure(
                            text=f"状态: 正在验证Token... {c}/{t}"
                        ))

                        if is_valid:
                            valid_users[username] = configs[username]
                            logger.info(f"✅ {username}: Token有效")
                        else:
                            invalid_users.append({"username": username, "reason": message})
                            logger.warning(f"❌ {username}: {message}")
                            # 更新Token失效用户的状态
                            self.update_user_status(username, "Token失效")

                # 如果有Token失效的用户，生成记录文件
                if invalid_users:
                    try:
                        # 创建目录结构：token每日记录/2025-10-02/
                        today = datetime.now().strftime("%Y-%m-%d")
                        record_dir = os.path.join("token每日记录", today)
                        os.makedirs(record_dir, exist_ok=True)

                        # 生成文件名：失效token记录_06-10-25.txt
                        current_time = datetime.now().strftime("%H-%M-%S")
                        record_file = os.path.join(record_dir, f"失效token记录_{current_time}.txt")

                        # 写入记录
                        with open(record_file, 'w', encoding='utf-8') as f:
                            f.write(f"Token失效记录 - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                            f.write("=" * 60 + "\n\n")
                            f.write(f"共检查: {len(configs)} 个用户\n")
                            f.write(f"Token有效: {len(valid_users)} 个\n")
                            f.write(f"Token失效: {len(invalid_users)} 个\n\n")
                            f.write("=" * 60 + "\n")
                            f.write("失效用户列表:\n")
                            f.write("=" * 60 + "\n\n")

                            for idx, user_info in enumerate(invalid_users, 1):
                                f.write(f"{idx}. {user_info['username']}\n")
                                f.write(f"   原因: {user_info['reason']}\n\n")

                        logger.info(f"📝 Token失效记录已保存: {record_file}")

                        # 弹窗提示
                        self.parent.after(0, lambda: messagebox.showwarning(
                            "Token验证结果",
                            f"Token验证完成！\n\n"
                            f"✅ 有效: {len(valid_users)} 个\n"
                            f"❌ 失效: {len(invalid_users)} 个\n\n"
                            f"失效用户将不会启动交易。\n"
                            f"详细记录已保存到:\n{record_file}"
                        ))
                    except Exception as e:
                        logger.error(f"保存Token失效记录失败: {e}")

                # 如果没有有效用户，直接返回
                if not valid_users:
                    self.parent.after(0, lambda: self.status_label.configure(
                        text="状态: 所有用户Token均已失效"
                    ))
                    self.parent.after(0, lambda: messagebox.showerror(
                        "错误",
                        "所有用户的Token均已失效！\n请更新Token后重试。"
                    ))
                    return

                # 第二步：启动有效用户的交易
                logger.info(f"🚀 开始启动 {len(valid_users)} 个有效用户的交易...")
                success_count = 0
                failed_users = []

                # 使用线程池并发启动，最多20个并发
                max_workers = min(20, len(valid_users))

                def start_single_user(username, config):
                    """启动单个用户的交易"""
                    try:
                        # 更新状态
                        self.update_user_status(username, "启动中...")

                        # 执行SSH命令启动交易
                        if self.start_user_trading(username, config):
                            self.update_user_status(username, "交易中")
                            logger.info(f"✅ 用户 {username} 交易启动成功")
                            return True, username
                        else:
                            self.update_user_status(username, "启动失败")
                            logger.error(f"❌ 用户 {username} 交易启动失败")
                            return False, username
                    except Exception as e:
                        self.update_user_status(username, "启动失败")
                        logger.error(f"❌ 用户 {username} 交易启动异常: {e}")
                        return False, username

                # 并发执行
                with ThreadPoolExecutor(max_workers=max_workers) as executor:
                    # 提交所有任务
                    future_to_user = {
                        executor.submit(start_single_user, username, config): username
                        for username, config in valid_users.items()
                    }

                    # 收集结果
                    for future in as_completed(future_to_user):
                        success, username = future.result()
                        if success:
                            success_count += 1
                        else:
                            failed_users.append(username)

                # 更新UI状态
                invalid_count = len(invalid_users)
                self.parent.after(0, lambda: self.on_trading_started(
                    success_count, failed_users, invalid_count
                ))

            except Exception as e:
                error_msg = str(e)
                logger.error(f"交易启动线程异常: {error_msg}")
                self.parent.after(0, lambda msg=error_msg: messagebox.showerror("错误", f"交易启动失败: {msg}"))

        # 启动后台线程
        threading.Thread(target=start_thread, daemon=True).start()

    def start_user_trading(self, username: str, config: AlphaTradingConfig) -> bool:
        """启动单个用户的交易"""
        try:
            # 获取用户绑定信息
            user_binding = self.config_manager.get_user_binding(username)
            if not user_binding:
                logger.error(f"用户 {username} 未绑定服务器")
                return False

            # 获取最新的服务器信息
            current_server_info = None
            for server in self.config_manager.available_servers:
                if server.ip == user_binding.server_info.ip:
                    current_server_info = server
                    break

            if not current_server_info:
                logger.error(f"未找到服务器 {user_binding.server_info.ip} 的当前配置")
                return False

            # 检查服务器上是否有必要的文件
            check_cmd = "ls /root/auth_record_manager.py /root/trading_agent.py 2>&1"
            success, output, error = self.server_manager.execute_command(
                current_server_info,
                check_cmd
            )
            if "No such file" in output or "No such file" in error:
                logger.error(f"❌ 服务器 {current_server_info.ip} 缺少必要文件，请先部署！")
                logger.error(f"文件检查结果: {output}")
                return False
            logger.debug(f"✅ 服务器文件检查通过: {output.strip()}")

            # 清理该用户的历史记录（日志、状态文件、认证记录）
            logger.info(f"🧹 清理用户 {username} 的历史记录...")
            cleanup_cmd = (
                f"rm -f /root/trading_{username}.log "
                f"/root/trading_{username}_*.log "  # 清理所有带日期的日志文件
                f"/root/trading_status_{username}.json "
                f"/root/stop_signal_{username}.flag && "
                f"rm -rf /root/认证记录 2>/dev/null; "
                f"echo '清理完成'"
            )
            cleanup_success, cleanup_output, cleanup_error = self.server_manager.execute_command(
                current_server_info,
                cleanup_cmd
            )
            if cleanup_success:
                logger.info(f"✅ 用户 {username} 历史记录清理完成")
            else:
                logger.warning(f"⚠️ 清理历史记录失败（可能文件不存在）: {cleanup_error}")

            # 构建配置JSON
            config_dict = asdict(config)
            config_json = json.dumps(config_dict)

            # 构建SSH命令 - 使用screen在后台运行，避免nohup的问题
            # screen -dmS 创建detached session，命令立即返回
            # 注意：不能用f-string，因为config_json包含大括号会被误解释
            command = f'cd /root && screen -dmS trading_{username} python3 trading_agent.py start "{username}" ' + f"'{config_json}'"
            logger.info(f"[调试] 启动交易命令（config部分略）: cd /root && screen -dmS trading_{username} python3 trading_agent.py start \"{username}\" '<config>'")

            # 执行SSH命令
            success, output, error = self.server_manager.execute_command(
                current_server_info,
                command
            )

            # screen -dmS 命令会立即返回，只要没有错误就认为成功
            if success or "screen" not in error.lower():
                logger.info(f"用户 {username} 交易启动命令执行成功")
                # 等待1秒让进程启动
                import time
                time.sleep(1)
                return True
            else:
                logger.error(f"用户 {username} 交易启动命令执行失败: {error}")
                return False

        except Exception as e:
            logger.error(f"启动用户 {username} 交易失败: {e}")
            return False

    def update_user_status(self, username: str, status: str):
        """更新用户状态"""
        # 更新内存中的状态
        if username not in self.user_progress:
            self.user_progress[username] = {"current": 0.0, "status": status}
        else:
            self.user_progress[username]["status"] = status

        # 更新Treeview显示
        self.parent.after(0, lambda: self.refresh_user_in_tree(username))

    def on_trading_started(self, success_count: int, failed_users: List[str], invalid_token_count: int = 0):
        """交易启动完成后的处理"""
        try:
            # 无论启动是否"成功"，都检查是否有进程在运行
            # 因为即使SSH超时返回失败，进程可能已经在后台运行了

            # 更新按钮状态 - 只要尝试启动过，就启用停止和暂停按钮
            self.start_trading_btn.configure(state="disabled")
            self.stop_trading_btn.configure(state="normal")
            self.pause_trading_btn.configure(state="normal")
            self.resume_trading_btn.configure(state="disabled")

            # 更新状态
            self.is_trading = True

            if success_count > 0:
                self.status_label.configure(text=f"状态: 交易中 ({success_count} 个用户)")
                self.active_users_label.configure(text=f"活跃用户: {success_count}")

                # 启动监控
                self.start_trading_monitor()

                # 显示结果
                result_message = f"✅ 成功启动 {success_count} 个用户的交易\n"

                if invalid_token_count > 0:
                    result_message += f"⚠️ Token失效跳过: {invalid_token_count} 个\n"

                if failed_users:
                    result_message += f"❌ 启动失败: {len(failed_users)} 个\n"
                    result_message += f"失败用户: {', '.join(failed_users)}\n\n"
                    result_message += "注意：即使显示失败，进程可能已在后台运行\n"
                    result_message += "请查看监控状态或使用停止按钮"
                    messagebox.showwarning("部分成功", result_message)
                else:
                    if invalid_token_count > 0:
                        messagebox.showinfo("成功", result_message)
                    else:
                        messagebox.showinfo("成功", f"✅ 成功启动 {success_count} 个用户的Alpha代币交易")
            else:
                # 即使都失败，也启用停止按钮和监控，因为进程可能在运行
                self.status_label.configure(text=f"状态: 启动失败（请检查监控）")
                self.start_trading_monitor()

                messagebox.showwarning("启动失败",
                                     f"所有用户交易启动命令返回失败\n"
                                     f"失败用户: {', '.join(failed_users)}\n\n"
                                     f"⚠️ 注意：即使SSH命令超时，进程可能已在后台运行\n"
                                     f"请查看下方监控面板确认状态\n"
                                     f"如需停止，请点击停止按钮")

        except Exception as e:
            logger.error(f"处理交易启动结果失败: {e}")

    def start_trading_monitor(self):
        """启动交易监控 - 并发优化版本"""
        if self.is_monitoring:
            logger.warning("监控已在运行，跳过重复启动")
            return

        # 确保旧线程已停止
        if self.monitoring_thread and self.monitoring_thread.is_alive():
            logger.info("等待旧监控线程停止...")
            self.is_monitoring = False
            time.sleep(2)  # 等待旧线程退出

        self.is_monitoring = True

        def monitor_loop():
            from concurrent.futures import ThreadPoolExecutor, as_completed

            while self.is_monitoring and self.is_trading:
                try:
                    # 并发查询所有用户的交易状态（跳过已完成的用户）
                    selected_users = [u for u in self.get_selected_users()
                                    if u not in self.completed_users]

                    if selected_users:
                        logger.debug(f"监控查询: {len(selected_users)} 个用户 (已完成: {len(self.completed_users)} 个)")

                        # 使用线程池并发查询，限制为5个并发避免卡顿
                        max_workers = min(5, len(selected_users))
                        with ThreadPoolExecutor(max_workers=max_workers) as executor:
                            futures = {executor.submit(self.query_user_progress, username): username
                                      for username in selected_users}

                            # 等待所有查询完成
                            for future in as_completed(futures):
                                try:
                                    future.result()
                                except Exception as e:
                                    username = futures[future]
                                    logger.debug(f"查询用户 {username} 失败: {e}")
                    elif len(self.completed_users) == len(self.get_selected_users()):
                        # 所有用户都已完成，停止监控并触发完成流程
                        logger.info("🎉 检测到所有用户都已完成，触发完成流程")
                        self.is_monitoring = False
                        self.is_trading = False

                        logger.info("🔧 [调试-监控线程] 开始更新UI按钮...")
                        # 立即更新UI和弹窗（不等待后台任务）
                        self.parent.after(0, lambda: self.start_trading_btn.configure(state="normal"))
                        self.parent.after(0, lambda: self.stop_trading_btn.configure(state="disabled"))
                        self.parent.after(0, lambda: self.pause_trading_btn.configure(state="disabled"))
                        self.parent.after(0, lambda: self.resume_trading_btn.configure(state="disabled"))
                        self.parent.after(0, lambda: self.status_label.configure(text="状态: 全部完成"))
                        logger.info("✅ [调试-监控线程] UI按钮更新已调度")

                        # 立即弹窗提示（不等待后台保存完成）
                        logger.info("🔧 [调试-监控线程] 准备弹出完成提示...")
                        self.parent.after(0, lambda: messagebox.showinfo("交易完成", "所有用户的交易已完成！"))
                        logger.info("✅ [调试-监控线程] 弹窗已调度")

                        # 在后台线程中保存记录（不阻塞UI）
                        logger.info("🔧 [调试-监控线程] 准备启动后台保存线程...")
                        def save_records_async():
                            try:
                                logger.info("📊 [后台-监控] 开始保存记录...")
                                # 保存交易量记录
                                self.save_volume_record("自然完成")
                                logger.info("✅ [后台-监控] 交易量记录已保存")

                                # 收集所有用户的错误信息
                                self.collect_user_errors()
                                logger.info("✅ [后台-监控] 错误信息收集完成")

                                # 保存2FA认证记录（包含从日志中提取的错误）
                                if self.auth_record_manager and self.auth_record_manager.get_batch_count() > 0:
                                    filepath = self.auth_record_manager.save_batch_record()
                                    if filepath:
                                        logger.info(f"📝 已保存2FA认证记录到: {filepath}")

                                # 保存余额不足记录
                                if self.auth_record_manager and self.auth_record_manager.get_balance_insufficient_count() > 0:
                                    filepath = self.auth_record_manager.save_balance_insufficient_record()
                                    if filepath:
                                        logger.info(f"📝 已保存余额不足记录到: {filepath}")

                                # 保存手机验证记录
                                if self.auth_record_manager and self.auth_record_manager.get_phone_verification_count() > 0:
                                    filepath = self.auth_record_manager.save_phone_verification_record()
                                    if filepath:
                                        logger.info(f"📝 已保存手机验证记录到: {filepath}")

                                # 🆕 检查并记录剩余持仓
                                token_symbol = self.symbol_var.get().strip().upper()
                                if token_symbol:
                                    logger.info(f"📦 [后台-监控] 开始检查 {token_symbol} 持仓...")
                                    position_file = self.collect_position_records(token_symbol)
                                    if position_file:
                                        logger.info(f"📝 已保存持仓记录到: {position_file}")
                                        # GUI提示有剩余持仓
                                        self.parent.after(0, lambda: messagebox.showwarning(
                                            "持仓提醒",
                                            f"⚠️ 部分用户有 {token_symbol} 剩余持仓未清空！\n\n"
                                            f"详情请查看:\n{position_file}"
                                        ))
                                    else:
                                        logger.info(f"✅ 所有用户 {token_symbol} 持仓已清空")

                                # 清空批次
                                if self.auth_record_manager:
                                    self.auth_record_manager.clear_batch()

                                logger.info("✅ [后台-监控] 所有记录保存完成")
                            except Exception as e:
                                logger.error(f"❌ [后台-监控] 保存记录失败: {e}")
                                import traceback
                                logger.error(f"❌ [后台-监控] 异常详情: {traceback.format_exc()}")

                        # 启动后台保存线程
                        import threading
                        threading.Thread(target=save_records_async, daemon=True).start()
                        logger.info("✅ [调试-监控线程] 后台保存线程已启动")

                        break

                    # 降低更新频率，每10秒更新一次（原来5秒）
                    time.sleep(10)

                except Exception as e:
                    logger.error(f"监控线程异常: {e}")
                    time.sleep(10)  # 发生异常时延长间隔

        self.monitoring_thread = threading.Thread(target=monitor_loop, daemon=True)
        self.monitoring_thread.start()
        logger.info("交易监控已启动（并发模式，10秒间隔）")
        logger.info("💡 提示：监控详细日志已降级为DEBUG级别，减少日志累积")

    def query_user_progress(self, username: str):
        """查询用户交易进度"""
        try:
            # 获取用户绑定信息
            user_binding = self.config_manager.get_user_binding(username)
            if not user_binding:
                return

            # 获取服务器信息
            current_server_info = None
            for server in self.config_manager.available_servers:
                if server.ip == user_binding.server_info.ip:
                    current_server_info = server
                    break

            if not current_server_info:
                return

            # 查询状态命令
            command = f'python3 trading_agent.py status "{username}"'

            success, output, error = self.server_manager.execute_command(
                current_server_info,
                command
            )

            if success and output:
                # 解析状态输出
                self.parse_and_update_progress(username, output)

                # 🚫 禁用监控期间的2FA检查，避免误判
                # 2FA错误会在交易结束时通过 collect_user_errors() 统一收集
                # trading_agent.py 检测到2FA后会自动停止并记录到日志

        except Exception as e:
            logger.debug(f"查询用户 {username} 进度失败: {e}")

    def parse_and_update_progress(self, username: str, output: str):
        """解析并更新用户进度"""
        try:
            # 查找状态结果
            if "交易状态查询结果:" in output:
                result_line = output.split("交易状态查询结果:", 1)[1].strip()

                try:
                    # 尝试解析JSON
                    status_data = json.loads(result_line)
                except json.JSONDecodeError:
                    # 尝试使用eval解析Python字典格式
                    try:
                        status_data = eval(result_line)
                    except:
                        return

                if status_data.get('success'):
                    status_info = status_data.get('status')

                    # 检查状态信息是否有效
                    if status_info is None or not isinstance(status_info, dict):
                        # 交易没有运行或状态文件不存在
                        logger.debug(f"[{username}] 交易未运行或状态文件不存在")

                        # 将用户标记为完成(停止对该用户的循环查询)
                        if username not in self.completed_users:
                            self.completed_users.add(username)
                            logger.info(f"[{username}] 交易未运行,停止监控该用户")

                        # 更新UI显示为未运行状态
                        self.parent.after(0, lambda u=username:
                                         self.update_progress_display(u, 0, 0, '未运行', False))
                        return

                    # 提取进度信息和运行状态
                    # 重要: is_running应该从status_info中读取,而不是外层的status_data
                    current_volume = status_info.get('current_volume', 0)
                    target_volume = status_info.get('target_volume', 0)
                    trading_status = status_info.get('status', '未知')
                    is_running = status_info.get('running', False)  # 从内层status中读取真实的运行状态
                    is_completed = status_info.get('completed', False)  # 检查完成标记

                    # 如果已标记为completed,强制设置is_running为False
                    if is_completed:
                        is_running = False
                        logger.debug(f"[{username}] 检测到completed=True,设置is_running=False")

                    # 更新UI - 使用默认参数捕获变量，避免闭包问题
                    self.parent.after(0, lambda u=username, cv=current_volume, tv=target_volume,
                                     st=trading_status, ir=is_running:
                                     self.update_progress_display(u, cv, tv, st, ir))

        except Exception as e:
            logger.debug(f"解析用户 {username} 进度失败: {e}")

    def check_2fa_required(self, username: str, server_info):
        """检查用户是否需要2FA认证（通过读取日志判断）
        Args:
            username: 用户名
            server_info: 服务器信息
        """
        try:
            # 读取该用户的交易日志，查找2FA认证失败的错误
            # 优先查找带日期的日志文件
            from datetime import datetime
            current_date = datetime.now().strftime('%Y-%m-%d')
            log_file = f"/root/trading_{username}_{current_date}.log"

            # 先检查带日期的日志文件是否存在
            check_log_exists = f"[ -f {log_file} ] && echo 'exists' || echo 'not_exists'"
            exists_success, exists_output, _ = self.server_manager.execute_command(
                server_info,
                check_log_exists
            )

            if not (exists_success and 'exists' in exists_output):
                # 带日期的文件不存在，使用旧格式
                log_file = f"/root/trading_{username}.log"

            check_cmd = f"tail -100 {log_file} 2>/dev/null | grep '补充认证失败'"

            success, output, error = self.server_manager.execute_command(
                server_info,
                check_cmd
            )

            # 如果日志中有"补充认证失败"，说明该用户需要2FA认证
            if success and output and output.strip():
                # 该用户需要2FA认证，标记为已完成
                if username not in self.completed_users:
                    self.completed_users.add(username)

                    # 更新状态
                    self.user_progress[username] = {
                        "current": self.user_progress.get(username, {}).get("current", 0.0),
                        "status": "需要2FA认证"
                    }

                    # 添加到本地认证记录管理器
                    if self.auth_record_manager:
                        self.auth_record_manager.add_user(
                            username=username,
                            error_msg='补充认证失败，您必须完成此认证才能进入下一步',
                            biz_no=None,
                            server_ip=server_info.ip if hasattr(server_info, 'ip') else str(server_info)
                        )
                        logger.info(f"📝 已添加 {username} 到本地2FA认证记录（从日志检测）")

                    # 更新UI显示
                    self.parent.after(0, lambda u=username: self.refresh_user_in_tree(u))

                    logger.warning(f"⚠️ 用户 {username} 需要2FA认证（从日志检测），已标记为完成")
                    logger.info(f"已完成用户数: {len(self.completed_users)}/{len(self.get_selected_users())}")

                    # 检查是否所有用户都完成了
                    self.check_all_users_completed()

                return True

            return False

        except Exception as e:
            logger.debug(f"检查用户 {username} 2FA状态失败: {e}")
            return False

    def update_progress_display(self, username: str, current_volume: float,
                              target_volume: float, status: str, is_running: bool = True):
        """更新进度显示"""
        try:
            # 更新内存中的进度数据
            self.user_progress[username] = {
                "current": current_volume,
                "status": status
            }

            # 更新Treeview显示
            self.refresh_user_in_tree(username)

            # 只有当服务器明确返回不在运行时才标记为已完成
            # 注意：即使进度达到100%，服务器可能还在进行最终清理，需要等待 running: False
            progress = min(current_volume / target_volume, 1.0) if target_volume > 0 else 0
            if not is_running:
                # 添加到已完成集合，避免后续重复查询
                if username not in self.completed_users:
                    self.completed_users.add(username)
                    logger.info(f"用户 {username} 交易已完成 (进度: {progress*100:.1f}%, 运行状态: {is_running})")
                    logger.info(f"已完成用户数: {len(self.completed_users)}/{len(self.get_selected_users())}")

                # 检查是否所有用户都完成了
                self.check_all_users_completed()

            # 更新顶部统计信息
            self.update_overall_statistics()

        except Exception as e:
            logger.error(f"更新用户 {username} 进度显示失败: {e}")

    def update_overall_statistics(self):
        """更新顶部的整体统计信息"""
        try:
            selected_users = self.get_selected_users()
            if not selected_users:
                return

            active_count = 0
            total_volume = 0.0

            # 遍历所有选中的用户，统计活跃用户数和总交易量
            for username in selected_users:
                progress_data = self.user_progress.get(username, {})
                current_volume = progress_data.get("current", 0.0)

                # 如果交易量>0，认为是活跃用户
                if current_volume > 0:
                    active_count += 1
                    total_volume += current_volume

            # 更新UI标签
            self.active_users_label.configure(text=f"活跃用户: {active_count}")
            self.total_volume_label.configure(text=f"总交易量: {total_volume:.2f} USDT")

        except Exception as e:
            logger.debug(f"更新整体统计失败: {e}")

    def check_all_users_completed(self):
        """检查是否所有用户都完成交易"""
        try:
            selected_users = self.get_selected_users()
            if not selected_users:
                logger.debug("没有选中的用户，跳过完成检查")
                return

            # 通过查询状态文件检查是否所有用户都完成
            all_completed = True
            for username in selected_users:
                user_binding = self.config_manager.get_user_binding(username)
                if not user_binding:
                    continue

                # 获取服务器信息
                current_server_info = None
                for server in self.config_manager.available_servers:
                    if server.ip == user_binding.server_info.ip:
                        current_server_info = server
                        break

                if not current_server_info:
                    continue

                # 快速检查是否还在运行
                check_cmd = f'ps aux | grep "trading_agent.py.*{username}" | grep -v grep'
                success, output, error = self.server_manager.execute_command(
                    current_server_info,
                    check_cmd
                )

                # 注意：grep没找到匹配时返回exit code 1，这是正常的
                if output.strip():  # 进程还在运行
                    all_completed = False
                    logger.debug(f"用户 {username} 进程仍在运行")
                    break
                else:
                    logger.debug(f"用户 {username} 进程已退出")

            # 如果所有用户都完成，自动停止监控
            if all_completed and self.is_monitoring:
                logger.info("所有用户交易已完成，停止监控")
                self.is_monitoring = False
                self.is_trading = False

                logger.info("🔧 [调试] 开始更新UI按钮...")
                # 立即更新UI和弹窗（不等待后台任务）
                self.parent.after(0, lambda: self.start_trading_btn.configure(state="normal"))
                self.parent.after(0, lambda: self.stop_trading_btn.configure(state="disabled"))
                self.parent.after(0, lambda: self.pause_trading_btn.configure(state="disabled"))
                self.parent.after(0, lambda: self.resume_trading_btn.configure(state="disabled"))
                self.parent.after(0, lambda: self.status_label.configure(text="状态: 全部完成"))
                logger.info("✅ [调试] UI按钮更新已调度")

                # 立即弹窗提示（不等待后台保存完成）
                logger.info("🔧 [调试] 准备弹出完成提示...")
                self.parent.after(0, lambda: messagebox.showinfo("交易完成", "所有用户的交易已完成！"))
                logger.info("✅ [调试] 弹窗已调度")

                # 在后台线程中保存记录（不阻塞UI）
                logger.info("🔧 [调试] 准备启动后台保存线程...")
                def save_records_async():
                    try:
                        logger.info("📊 [后台] 开始保存记录...")
                        # 保存交易量记录
                        self.save_volume_record("自然完成")
                        logger.info("✅ [后台] 交易量记录已保存")

                        # 收集所有用户的错误信息
                        self.collect_user_errors()
                        logger.info("✅ [后台] 错误信息收集完成")

                        # 保存2FA认证记录（包含从日志中提取的错误）
                        if self.auth_record_manager and self.auth_record_manager.get_batch_count() > 0:
                            filepath = self.auth_record_manager.save_batch_record()
                            if filepath:
                                logger.info(f"📝 已保存2FA认证记录到: {filepath}")

                        # 保存余额不足记录
                        if self.auth_record_manager and self.auth_record_manager.get_balance_insufficient_count() > 0:
                            filepath = self.auth_record_manager.save_balance_insufficient_record()
                            if filepath:
                                logger.info(f"📝 已保存余额不足记录到: {filepath}")

                        # 保存手机验证记录
                        if self.auth_record_manager and self.auth_record_manager.get_phone_verification_count() > 0:
                            filepath = self.auth_record_manager.save_phone_verification_record()
                            if filepath:
                                logger.info(f"📝 已保存手机验证记录到: {filepath}")

                        # 清空批次
                        if self.auth_record_manager:
                            self.auth_record_manager.clear_batch()

                        logger.info("✅ [后台] 所有记录保存完成")
                    except Exception as e:
                        logger.error(f"❌ [后台] 保存记录失败: {e}")
                        import traceback
                        logger.error(f"❌ [后台] 异常详情: {traceback.format_exc()}")

                # 启动后台保存线程
                import threading
                threading.Thread(target=save_records_async, daemon=True).start()
                logger.info("✅ [调试] 后台保存线程已启动")

        except Exception as e:
            logger.error(f"检查交易完成状态失败: {e}")

    def stop_alpha_trading(self):
        """停止Alpha代币交易"""
        try:
            if not messagebox.askyesno("确认停止", "确定要停止所有用户的Alpha代币交易吗？"):
                return

            selected_users = self.get_selected_users()
            if not selected_users:
                messagebox.showwarning("提示", "没有选中的用户")
                return

            # 停止监控
            self.is_monitoring = False

            def stop_thread():
                from concurrent.futures import ThreadPoolExecutor, as_completed

                try:
                    success_count = 0
                    failed_users = []

                    # 使用线程池并发停止，最多20个并发
                    max_workers = min(20, len(selected_users))

                    def stop_single_user(username):
                        """停止单个用户的交易"""
                        try:
                            # 更新状态
                            self.update_user_status(username, "停止中...")

                            # 执行SSH命令停止交易
                            if self.stop_user_trading(username):
                                self.update_user_status(username, "已停止")
                                logger.info(f"✅ 用户 {username} 交易停止成功")
                                return True, username
                            else:
                                self.update_user_status(username, "停止失败")
                                logger.error(f"❌ 用户 {username} 交易停止失败")
                                return False, username
                        except Exception as e:
                            self.update_user_status(username, "停止失败")
                            logger.error(f"❌ 用户 {username} 交易停止异常: {e}")
                            return False, username

                    # 并发执行
                    with ThreadPoolExecutor(max_workers=max_workers) as executor:
                        # 提交所有任务
                        future_to_user = {
                            executor.submit(stop_single_user, username): username
                            for username in selected_users
                        }

                        # 收集结果
                        for future in as_completed(future_to_user):
                            success, username = future.result()
                            if success:
                                success_count += 1
                            else:
                                failed_users.append(username)

                    # 更新UI状态
                    self.parent.after(0, lambda: self.on_trading_stopped(success_count, failed_users))

                except Exception as e:
                    logger.error(f"交易停止线程异常: {e}")
                    self.parent.after(0, lambda: messagebox.showerror("错误", f"交易停止失败: {e}"))

            # 启动后台线程
            threading.Thread(target=stop_thread, daemon=True).start()

        except Exception as e:
            logger.error(f"停止交易失败: {e}")
            messagebox.showerror("错误", f"停止交易失败: {e}")

    def stop_user_trading(self, username: str) -> bool:
        """停止单个用户的交易 - 强制停止+清仓策略"""
        try:
            # 获取用户绑定信息
            user_binding = self.config_manager.get_user_binding(username)
            if not user_binding:
                logger.error(f"用户 {username} 未绑定服务器")
                return False

            # 获取服务器信息
            current_server_info = None
            for server in self.config_manager.available_servers:
                if server.ip == user_binding.server_info.ip:
                    current_server_info = server
                    break

            if not current_server_info:
                logger.error(f"未找到服务器 {user_binding.server_info.ip} 的当前配置")
                return False

            # 🚨 策略：直接强制杀死交易进程，然后调用emergency清仓命令
            logger.info(f"🛑 开始强制停止用户 {username} 的交易...")

            # 步骤1：强制杀死交易进程
            kill_command = f'pkill -9 -f "trading_agent.py start.*{username}"'
            logger.info(f"[调试] 强制停止命令: {kill_command}")

            kill_success, kill_output, kill_error = self.server_manager.execute_command(
                current_server_info,
                kill_command
            )

            # pkill返回1表示没找到进程（可能已经停止了），这也算成功
            if kill_success or "no process found" in kill_error.lower() or kill_error.strip() == "":
                logger.info(f"✅ 用户 {username} 交易进程已强制停止")
            else:
                logger.warning(f"⚠️ 强制停止进程时出现问题: {kill_error}")

            # 步骤2：等待2秒确保进程完全退出
            import time
            time.sleep(2)

            # 步骤3：调用紧急清仓命令（使用emergency而不是stop）
            logger.info(f"⚡ 执行紧急清仓...")
            emergency_command = f'cd /root && python3 trading_agent.py emergency "{username}"'
            logger.info(f"[调试] 紧急清仓命令: {emergency_command}")

            em_success, em_output, em_error = self.server_manager.execute_command(
                current_server_info,
                emergency_command
            )

            if em_success:
                logger.info(f"✅ 用户 {username} 紧急清仓完成")
                logger.info(f"清仓结果: {em_output}")
            else:
                logger.warning(f"⚠️ 紧急清仓执行失败（可能无持仓需要清空）: {em_error}")

            # 步骤4：删除状态文件
            cleanup_command = f'cd /root && rm -f trading_status_{username}.json stop_signal_{username}.flag'
            self.server_manager.execute_command(current_server_info, cleanup_command)
            logger.info(f"✅ 已清理用户 {username} 的状态文件")

            return True

        except Exception as e:
            logger.error(f"停止用户 {username} 交易失败: {e}")
            return False

    def on_trading_stopped(self, success_count: int, failed_users: List[str]):
        """交易停止完成后的处理"""
        try:
            # 保存交易量记录
            self.save_volume_record("手动停止")

            # 收集所有用户的错误信息
            self.collect_user_errors()

            # 保存2FA认证记录（包含从日志中提取的错误）
            if self.auth_record_manager and self.auth_record_manager.get_batch_count() > 0:
                filepath = self.auth_record_manager.save_batch_record()
                if filepath:
                    logger.info(f"📝 已保存2FA认证记录到: {filepath}")

            # 保存余额不足记录
            if self.auth_record_manager and self.auth_record_manager.get_balance_insufficient_count() > 0:
                filepath = self.auth_record_manager.save_balance_insufficient_record()
                if filepath:
                    logger.info(f"📝 已保存余额不足记录到: {filepath}")

            # 保存手机验证记录
            if self.auth_record_manager and self.auth_record_manager.get_phone_verification_count() > 0:
                filepath = self.auth_record_manager.save_phone_verification_record()
                if filepath:
                    logger.info(f"📝 已保存手机验证记录到: {filepath}")

            # 清空批次
            if self.auth_record_manager:
                self.auth_record_manager.clear_batch()

            # 更新按钮状态
            self.start_trading_btn.configure(state="normal")
            self.stop_trading_btn.configure(state="disabled")
            self.pause_trading_btn.configure(state="disabled")
            self.resume_trading_btn.configure(state="disabled")

            # 更新状态
            self.is_trading = False
            self.status_label.configure(text="状态: 已停止")
            self.active_users_label.configure(text="活跃用户: 0")

            # 显示结果
            if failed_users:
                messagebox.showwarning("部分成功",
                                     f"✅ 成功停止 {success_count} 个用户的交易\n"
                                     f"❌ 失败用户: {', '.join(failed_users)}")
            else:
                messagebox.showinfo("成功", f"✅ 成功停止 {success_count} 个用户的Alpha代币交易")

        except Exception as e:
            logger.error(f"处理交易停止结果失败: {e}")

    def collect_user_errors(self):
        """从服务器日志中收集所有用户的错误信息并记录到2FA认证管理器"""
        try:
            from concurrent.futures import ThreadPoolExecutor, as_completed

            selected_users = self.get_selected_users()
            if not selected_users or not self.auth_record_manager:
                return

            logger.info(f"📊 开始收集 {len(selected_users)} 个用户的错误日志...")

            def collect_single_user_error(username):
                """收集单个用户的错误信息"""
                try:
                    # 获取用户绑定信息
                    user_binding = self.config_manager.get_user_binding(username)
                    if not user_binding:
                        return None

                    # 获取服务器信息
                    current_server_info = None
                    for server in self.config_manager.available_servers:
                        if server.ip == user_binding.server_info.ip:
                            current_server_info = server
                            break

                    if not current_server_info:
                        return None

                    # 获取用户的交易进度
                    user_progress = self.user_progress.get(username, {})
                    current_volume = user_progress.get("current", 0.0)

                    # 读取交易日志的最后100行，查找错误
                    # 优先查找带日期的日志文件，如果不存在则查找旧格式
                    from datetime import datetime
                    current_date = datetime.now().strftime('%Y-%m-%d')
                    log_file = f"/root/trading_{username}_{current_date}.log"

                    # 先检查带日期的日志文件是否存在，不存在则使用旧格式
                    check_log_exists = f"[ -f {log_file} ] && echo 'exists' || echo 'not_exists'"
                    exists_success, exists_output, _ = self.server_manager.execute_command(
                        current_server_info,
                        check_log_exists
                    )

                    if not (exists_success and 'exists' in exists_output):
                        # 带日期的文件不存在，使用旧格式
                        log_file = f"/root/trading_{username}.log"

                    check_cmd = f"tail -100 {log_file} 2>/dev/null | grep -E '(补充认证失败|401|余额不足|检测到需要额外验证步骤|OTO连续.*遇到2FA认证|ERROR)'"

                    success, output, error = self.server_manager.execute_command(
                        current_server_info,
                        check_cmd
                    )

                    has_error_logs = success and output and output.strip()
                    error_lines = output.strip().split('\n') if has_error_logs else []

                    # 优先级1: 余额不足 - 最高优先级，明确的失败标记
                    if has_error_logs and any('买单连续失败6次' in line for line in error_lines):
                        return {
                            'username': username,
                            'error_type': '余额不足',
                            'error_msg': '买单连续失败6次，可能余额不足或账户异常',
                            'server_ip': current_server_info.ip,
                            'current_volume': current_volume
                        }

                    # 优先级2: 手机验证/人脸识别
                    if has_error_logs and any('检测到需要额外验证步骤' in line for line in error_lines):
                        return {
                            'username': username,
                            'error_type': '手机验证',
                            'error_msg': '检测到需要手机验证/人脸识别，需要完成额外验证步骤',
                            'server_ip': current_server_info.ip,
                            'current_volume': current_volume
                        }

                    # 优先级3: 检查是否需要2FA认证（查找连续多次的标记）
                    if has_error_logs and (any('买单连续3次遇到2FA认证' in line for line in error_lines) or
                                          any('卖单连续3次遇到2FA认证' in line for line in error_lines) or
                                          any('动态降价连续10次遇到2FA认证' in line for line in error_lines) or
                                          any('OTO连续' in line and '遇到2FA认证' in line for line in error_lines)):
                        return {
                            'username': username,
                            'error_type': '2FA认证',
                            'error_msg': '连续多次遇到2FA认证，需要完成双因素认证',
                            'server_ip': current_server_info.ip,
                            'current_volume': current_volume
                        }

                    # 优先级4: 检查401错误（Token失效）
                    if has_error_logs and any('401' in line for line in error_lines):
                        return {
                            'username': username,
                            'error_type': 'Token失效',
                            'error_msg': 'Token已失效，需要重新获取',
                            'server_ip': current_server_info.ip,
                            'current_volume': current_volume
                        }

                    return None

                except Exception as e:
                    logger.debug(f"收集用户 {username} 错误信息失败: {e}")
                    return None

            # 并发收集错误信息
            errors_found = []
            max_workers = min(10, len(selected_users))

            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                future_to_user = {
                    executor.submit(collect_single_user_error, username): username
                    for username in selected_users
                }

                for future in as_completed(future_to_user):
                    error_info = future.result()
                    if error_info:
                        errors_found.append(error_info)

                        # 如果是2FA错误，添加到认证记录管理器
                        if error_info['error_type'] == '2FA认证':
                            self.auth_record_manager.add_user(
                                username=error_info['username'],
                                error_msg=error_info['error_msg'],
                                biz_no=None,
                                server_ip=error_info['server_ip']
                            )
                            logger.info(f"📝 已添加 {error_info['username']} 到2FA认证记录（从日志提取）")

                        # 如果是手机验证错误，添加到手机验证记录
                        elif error_info['error_type'] == '手机验证':
                            self.auth_record_manager.add_phone_verification_user(
                                username=error_info['username'],
                                server_ip=error_info['server_ip'],
                                error_msg=error_info['error_msg']
                            )
                            logger.info(f"📝 已添加 {error_info['username']} 到手机验证记录（从日志提取）")

                        # 如果是余额不足错误，添加到余额不足记录
                        elif error_info['error_type'] == '余额不足':
                            self.auth_record_manager.add_balance_insufficient_user(
                                username=error_info['username'],
                                error_msg=error_info['error_msg'],
                                server_ip=error_info['server_ip'],
                                current_volume=error_info.get('current_volume', 0.0)
                            )
                            logger.info(f"📝 已添加 {error_info['username']} 到余额不足记录（从日志提取）")

            if errors_found:
                logger.info(f"📊 发现 {len(errors_found)} 个用户有错误:")
                for error in errors_found:
                    logger.info(f"  - {error['username']}: {error['error_type']}")
            else:
                logger.info("✅ 未发现用户错误日志")

        except Exception as e:
            logger.error(f"收集用户错误信息失败: {e}")

    def collect_position_records(self, token_symbol: str) -> str:
        """
        检查并记录所有用户的剩余持仓

        Args:
            token_symbol: 代币符号

        Returns:
            保存的文件路径，失败返回空字符串
        """
        try:
            from concurrent.futures import ThreadPoolExecutor, as_completed
            from datetime import datetime
            import os
            import json

            selected_users = self.get_selected_users()
            if not selected_users:
                logger.warning("没有选中的用户，跳过持仓检查")
                return ""

            logger.info(f"📊 开始检查 {len(selected_users)} 个用户的 {token_symbol} 持仓...")

            def check_single_user_position(username):
                """检查单个用户的持仓"""
                try:
                    # 获取用户绑定信息
                    user_binding = self.config_manager.get_user_binding(username)
                    if not user_binding:
                        return None

                    # 获取服务器信息
                    current_server_info = None
                    for server in self.config_manager.available_servers:
                        if server.ip == user_binding.server_info.ip:
                            current_server_info = server
                            break

                    if not current_server_info:
                        return None

                    # 查询用户余额（使用trading_agent.py的query_token_balance命令）
                    query_cmd = f'cd /root && python3 trading_agent.py query_token_balance "{username}" "{token_symbol}"'
                    success, output, error = self.server_manager.execute_command(
                        current_server_info,
                        query_cmd,
                        timeout=30
                    )

                    if not success:
                        logger.debug(f"查询 {username} 余额失败")
                        return None

                    # 解析JSON输出
                    balance = 0.0
                    price = 0.0
                    value = 0.0

                    try:
                        result = json.loads(output.strip())
                        if result.get('success'):
                            data = result.get('data', {})
                            balance = float(data.get('balance', 0))
                            price = float(data.get('price', 0))
                            value = float(data.get('value_usd', 0))
                    except (json.JSONDecodeError, ValueError) as e:
                        logger.debug(f"解析 {username} 余额输出失败: {e}")
                        return None

                    # 如果余额 > 0.01，认为有剩余持仓
                    if balance > 0.01:
                        # 获取用户错误信息（关联原因）
                        user_error = None
                        if hasattr(self, 'auth_record_manager') and self.auth_record_manager:
                            # 从2FA记录中查找
                            for user in self.auth_record_manager.users:
                                if user['username'] == username:
                                    user_error = '2FA认证需求'
                                    break
                            # 从余额不足记录中查找
                            if not user_error:
                                for user in self.auth_record_manager.balance_insufficient_users:
                                    if user['username'] == username:
                                        user_error = '余额不足'
                                        break

                        # 如果没有明确的错误记录，尝试从日志推断
                        if not user_error:
                            # 读取日志最后50行
                            current_date = datetime.now().strftime('%Y-%m-%d')
                            log_file = f"/root/trading_{username}_{current_date}.log"
                            check_log = f"[ -f {log_file} ] && tail -50 {log_file} || tail -50 /root/trading_{username}.log 2>/dev/null"

                            log_success, log_output, _ = self.server_manager.execute_command(
                                current_server_info,
                                check_log
                            )

                            if log_success and log_output:
                                if '2FA' in log_output or '补充认证' in log_output:
                                    user_error = '清仓失败 - 2FA验证问题'
                                elif '余额不足' in log_output:
                                    user_error = '清仓失败 - 余额不足'
                                elif '401' in log_output:
                                    user_error = '清仓失败 - Token失效'
                                else:
                                    user_error = '清仓未完成 - 原因未知'
                            else:
                                user_error = '清仓未完成'

                        return {
                            'username': username,
                            'balance': balance,
                            'price': price,
                            'value': value,
                            'server_ip': current_server_info.ip,
                            'reason': user_error
                        }

                    return None

                except Exception as e:
                    logger.debug(f"检查 {username} 持仓失败: {e}")
                    return None

            # 并发检查所有用户持仓
            positions = []
            max_workers = min(10, len(selected_users))

            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                future_to_user = {
                    executor.submit(check_single_user_position, username): username
                    for username in selected_users
                }

                for future in as_completed(future_to_user):
                    position_info = future.result()
                    if position_info:
                        positions.append(position_info)
                        logger.info(f"📦 发现 {position_info['username']} 有持仓: {position_info['balance']:.6f} {token_symbol} (${position_info['value']:.2f})")

            if not positions:
                logger.info(f"✅ 所有用户 {token_symbol} 持仓已清空")
                return ""

            # 创建目录结构：持仓记录/日期/
            now = datetime.now()
            date_str = now.strftime('%Y-%m-%d')
            time_str = now.strftime('%H-%M-%S')

            record_dir = os.path.join('持仓记录', date_str)
            os.makedirs(record_dir, exist_ok=True)

            # 文件名：持仓未清空_代币_时间
            base_filename = f'持仓未清空_{token_symbol}_{time_str}'
            json_path = os.path.join(record_dir, f'{base_filename}.json')
            txt_path = os.path.join(record_dir, f'{base_filename}.txt')

            # 计算总持仓价值
            total_value = sum(p['value'] for p in positions)

            # 保存JSON格式
            record_data = {
                '检查时间': now.strftime('%Y-%m-%d %H:%M:%S'),
                '代币': token_symbol,
                '持仓用户数': len(positions),
                '总持仓价值': f'${total_value:.2f}',
                '持仓用户': [
                    {
                        '用户名': p['username'],
                        '持仓数量': p['balance'],
                        '当前价格': f'${p["price"]:.6f}',
                        '持仓价值': f'${p["value"]:.2f}',
                        '服务器': p['server_ip'],
                        '原因': p['reason']
                    }
                    for p in positions
                ]
            }

            with open(json_path, 'w', encoding='utf-8') as f:
                json.dump(record_data, f, ensure_ascii=False, indent=2)

            # 保存TXT格式（方便快速查看）
            with open(txt_path, 'w', encoding='utf-8') as f:
                f.write(f'{token_symbol} 持仓未清空记录\n')
                f.write(f'检查时间: {now.strftime("%Y-%m-%d %H:%M:%S")}\n')
                f.write('=' * 80 + '\n\n')

                f.write(f'统计汇总:\n')
                f.write(f'  持仓用户数: {len(positions)}\n')
                f.write(f'  总持仓价值: ${total_value:.2f}\n')
                f.write('\n' + '=' * 80 + '\n')
                f.write('用户明细:\n')
                f.write('=' * 80 + '\n\n')

                # 按持仓价值排序
                positions.sort(key=lambda x: x['value'], reverse=True)

                for idx, pos in enumerate(positions, 1):
                    f.write(f'{idx}. {pos["username"]}\n')
                    f.write(f'   持仓数量: {pos["balance"]:.6f} {token_symbol}\n')
                    f.write(f'   当前价格: ${pos["price"]:.6f}\n')
                    f.write(f'   持仓价值: ${pos["value"]:.2f}\n')
                    f.write(f'   服务器: {pos["server_ip"]}\n')
                    f.write(f'   原因: {pos["reason"]}\n')
                    f.write('\n')

                f.write('=' * 80 + '\n')
                f.write(f'\n💡 提示: 详细JSON数据请查看 {base_filename}.json\n')

            logger.info(f"📝 持仓记录已保存到: {txt_path}")
            return txt_path

        except Exception as e:
            logger.error(f"收集持仓记录失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return ""

    def save_volume_record(self, completion_type: str):
        """保存交易量记录
        Args:
            completion_type: 完成类型，"自然完成" 或 "手动停止"
        """
        try:
            import os
            from datetime import datetime

            # 创建目录结构：交易量记录/日期/
            now = datetime.now()
            date_str = now.strftime('%Y-%m-%d')
            time_str = now.strftime('%H-%M-%S')

            record_dir = os.path.join('交易量记录', date_str)
            os.makedirs(record_dir, exist_ok=True)

            # 文件名：批次交易记录_时间_类型.txt
            filename = f'批次交易记录_{time_str}_{completion_type}.txt'
            filepath = os.path.join(record_dir, filename)

            # 获取选中的用户
            selected_users = self.get_selected_users()
            if not selected_users:
                logger.warning("没有选中的用户，跳过保存交易记录")
                return

            # 收集每个用户的交易数据
            total_volume = 0.0
            completed_users = 0
            user_records = []

            for username in selected_users:
                progress_data = self.user_progress.get(username, {})
                current_volume = progress_data.get("current", 0.0)
                target_volume = self.user_targets.get(username, 0.0)
                status = progress_data.get("status", "未知")

                # 计算完成度
                completion = (current_volume / target_volume * 100) if target_volume > 0 else 0

                user_records.append({
                    'username': username,
                    'target': target_volume,
                    'current': current_volume,
                    'completion': completion,
                    'status': status
                })

                total_volume += current_volume
                if completion >= 100:
                    completed_users += 1

            # 写入记录文件
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(f'Alpha代币批次交易记录\n')
                f.write(f'记录时间: {now.strftime("%Y-%m-%d %H:%M:%S")}\n')
                f.write(f'完成方式: {completion_type}\n')
                f.write('=' * 80 + '\n\n')

                f.write(f'批次统计:\n')
                f.write(f'  总用户数: {len(selected_users)}\n')
                f.write(f'  达标用户: {completed_users}\n')
                f.write(f'  总交易量: {total_volume:.2f} USDT\n')
                f.write(f'  平均交易量: {total_volume/len(selected_users):.2f} USDT\n')
                f.write('\n' + '=' * 80 + '\n')
                f.write('用户明细:\n')
                f.write('=' * 80 + '\n\n')

                # 按完成度排序
                user_records.sort(key=lambda x: x['completion'], reverse=True)

                for idx, record in enumerate(user_records, 1):
                    f.write(f'{idx}. {record["username"]}\n')
                    f.write(f'   目标交易量: {record["target"]:.2f} USDT\n')
                    f.write(f'   实际交易量: {record["current"]:.2f} USDT\n')
                    f.write(f'   完成度: {record["completion"]:.1f}%\n')
                    f.write(f'   状态: {record["status"]}\n')
                    f.write('\n')

                f.write('=' * 80 + '\n')
                f.write('备注:\n')
                f.write(f'1. 本次交易于 {now.strftime("%H:%M:%S")} {completion_type}\n')
                f.write(f'2. 交易模式: {self.trading_mode}\n')
                if self.trading_mode == "unified":
                    f.write(f'3. 统一配置: {self.symbol_var.get()} / {self.quantity_var.get()} / {self.slippage_var.get()}\n')
                f.write('=' * 80 + '\n')

            # 同时保存JSON格式
            import json
            json_filepath = filepath.replace('.txt', '.json')

            # 构建上传数据
            upload_data = {
                'record_time': now.strftime('%Y-%m-%d %H:%M:%S'),
                'completion_type': completion_type,
                'trading_mode': self.trading_mode,
                'total_users': len(selected_users),
                'completed_users': completed_users,
                'total_volume': total_volume,
                'average_volume': total_volume / len(selected_users) if selected_users else 0,
                'users': user_records
            }

            with open(json_filepath, 'w', encoding='utf-8') as f:
                json.dump(upload_data, f, ensure_ascii=False, indent=2)

            logger.info(f"✅ 交易量记录已保存: {filepath}")
            logger.info(f"   批次统计: {len(selected_users)}个用户, 总交易量{total_volume:.2f}U, 达标{completed_users}人")

            # 自动上传交易记录到服务器
            self.upload_trading_record_to_server(upload_data)

        except Exception as e:
            logger.error(f"保存交易量记录失败: {e}")

    def upload_trading_record_to_server(self, record_data):
        """上传交易记录到服务器
        Args:
            record_data: 交易记录数据字典
        """
        try:
            import requests

            # 获取服务器绑定配置
            bindings_file = Path('config/server_bindings.json')
            if not bindings_file.exists():
                logger.warning("⚠️ 服务器绑定配置不存在，跳过上传")
                return

            with open(bindings_file, 'r', encoding='utf-8') as f:
                bindings_data = json.load(f)
                server_bindings = bindings_data.get('bindings', {})

            if not server_bindings:
                logger.warning("⚠️ 没有服务器绑定，跳过上传")
                return

            # 获取第一个用户的服务器IP（假设所有用户都在同一个服务器上，或使用主服务器）
            # 实际上，这里应该上传到中央服务器，暂时使用第一个用户的服务器
            first_username = record_data.get('users', [{}])[0].get('username', '')

            if not first_username or first_username not in server_bindings:
                logger.warning("⚠️ 无法确定上传服务器，跳过上传")
                return

            server_ip = server_bindings[first_username].get('server_ip')
            if not server_ip:
                logger.warning("⚠️ 服务器IP不存在，跳过上传")
                return

            # 上传到服务器
            upload_url = f"http://{server_ip}:5001/api/upload_trading_record"

            logger.info(f"📤 开始上传交易记录到服务器 {server_ip}...")

            response = requests.post(
                upload_url,
                json=record_data,
                timeout=30
            )

            if response.status_code == 200:
                result = response.json()
                if result.get('success'):
                    logger.info(f"✅ 交易记录上传成功")
                    logger.info(f"   - 服务器: {server_ip}")
                    logger.info(f"   - 日期: {result.get('date')}")
                    logger.info(f"   - 用户数: {result.get('users_count')}")
                else:
                    logger.error(f"❌ 上传失败: {result.get('error')}")
            else:
                logger.error(f"❌ 上传失败: HTTP {response.status_code}")

        except requests.exceptions.Timeout:
            logger.error("❌ 上传超时")
        except requests.exceptions.ConnectionError:
            logger.error("❌ 无法连接服务器")
        except Exception as e:
            logger.error(f"❌ 上传交易记录失败: {e}")

    def pause_alpha_trading(self):
        """暂停Alpha代币交易"""
        try:
            selected_users = self.get_selected_users()
            if not selected_users:
                messagebox.showwarning("警告", "请先选择要暂停的用户")
                return

            # 确认操作
            confirm = messagebox.askyesno(
                "确认暂停",
                f"确定要暂停以下用户的交易吗？\n\n{', '.join(selected_users)}\n\n"
                f"⚠️ 注意：\n"
                f"1. 如果当前有买单已成交，会先完成卖出\n"
                f"2. 卖出完成后才会暂停\n"
                f"3. 可以随时点击'继续交易'恢复"
            )

            if not confirm:
                return

            # 暂停交易
            logger.info(f"开始暂停用户交易: {selected_users}")

            def pause_thread():
                from concurrent.futures import ThreadPoolExecutor, as_completed

                success_count = 0
                failed_users = []

                # 使用线程池并发暂停，最多20个并发
                max_workers = min(20, len(selected_users))

                def pause_single_user(username):
                    """暂停单个用户的交易"""
                    try:
                        if self.pause_user_trading(username):
                            return True, username
                        else:
                            return False, username
                    except Exception as e:
                        logger.error(f"暂停用户 {username} 交易失败: {e}")
                        return False, username

                # 并发执行
                with ThreadPoolExecutor(max_workers=max_workers) as executor:
                    # 提交所有任务
                    future_to_user = {
                        executor.submit(pause_single_user, username): username
                        for username in selected_users
                    }

                    # 收集结果
                    for future in as_completed(future_to_user):
                        success, username = future.result()
                        if success:
                            success_count += 1
                        else:
                            failed_users.append(username)

                # 在主线程中显示结果
                self.parent.after(0, self.on_trading_paused, success_count, failed_users)

            # 启动后台线程
            threading.Thread(target=pause_thread, daemon=True).start()

        except Exception as e:
            logger.error(f"暂停交易失败: {e}")
            messagebox.showerror("错误", f"暂停交易失败: {e}")

    def pause_user_trading(self, username: str) -> bool:
        """暂停单个用户的交易"""
        try:
            # 获取用户绑定信息
            user_binding = self.config_manager.get_user_binding(username)
            if not user_binding:
                logger.error(f"用户 {username} 未绑定服务器")
                return False

            # 获取服务器信息
            current_server_info = None
            for server in self.config_manager.available_servers:
                if server.ip == user_binding.server_info.ip:
                    current_server_info = server
                    break

            if not current_server_info:
                logger.error(f"未找到服务器 {user_binding.server_info.ip} 的当前配置")
                return False

            # 发送暂停命令
            command = f'cd /root && python3 trading_agent.py pause "{username}"'
            logger.info(f"[调试] 暂停交易命令: {command}")

            success, output, error = self.server_manager.execute_command(
                current_server_info,
                command
            )

            if success:
                logger.info(f"✅ 用户 {username} 暂停命令执行成功")
                logger.info(f"暂停结果: {output}")
                return True
            else:
                logger.error(f"❌ 用户 {username} 暂停命令执行失败: {error}")
                return False

        except Exception as e:
            logger.error(f"暂停用户 {username} 交易失败: {e}")
            return False

    def on_trading_paused(self, success_count: int, failed_users: List[str]):
        """交易暂停完成后的处理"""
        try:
            # 更新按钮状态 - 暂停后可以继续或停止
            self.pause_trading_btn.configure(state="disabled")
            self.resume_trading_btn.configure(state="normal")
            self.stop_trading_btn.configure(state="normal")

            # 更新状态
            self.status_label.configure(text="状态: 已暂停")

            # 显示结果
            if failed_users:
                messagebox.showwarning("部分成功",
                                     f"✅ 成功暂停 {success_count} 个用户的交易\n"
                                     f"❌ 失败用户: {', '.join(failed_users)}\n\n"
                                     f"💡 提示：点击'继续交易'可以恢复")
            else:
                messagebox.showinfo("成功",
                                  f"✅ 成功暂停 {success_count} 个用户的交易\n\n"
                                  f"💡 提示：点击'继续交易'可以恢复")

        except Exception as e:
            logger.error(f"处理暂停结果失败: {e}")

    def resume_alpha_trading(self):
        """继续Alpha代币交易"""
        try:
            selected_users = self.get_selected_users()
            if not selected_users:
                messagebox.showwarning("警告", "请先选择要继续的用户")
                return

            # 继续交易
            logger.info(f"开始继续用户交易: {selected_users}")

            def resume_thread():
                from concurrent.futures import ThreadPoolExecutor, as_completed

                success_count = 0
                failed_users = []

                # 使用线程池并发继续，最多20个并发
                max_workers = min(20, len(selected_users))

                def resume_single_user(username):
                    """继续单个用户的交易"""
                    try:
                        if self.resume_user_trading(username):
                            return True, username
                        else:
                            return False, username
                    except Exception as e:
                        logger.error(f"继续用户 {username} 交易失败: {e}")
                        return False, username

                # 并发执行
                with ThreadPoolExecutor(max_workers=max_workers) as executor:
                    # 提交所有任务
                    future_to_user = {
                        executor.submit(resume_single_user, username): username
                        for username in selected_users
                    }

                    # 收集结果
                    for future in as_completed(future_to_user):
                        success, username = future.result()
                        if success:
                            success_count += 1
                        else:
                            failed_users.append(username)

                # 在主线程中显示结果
                self.parent.after(0, self.on_trading_resumed, success_count, failed_users)

            # 启动后台线程
            threading.Thread(target=resume_thread, daemon=True).start()

        except Exception as e:
            logger.error(f"继续交易失败: {e}")
            messagebox.showerror("错误", f"继续交易失败: {e}")

    def resume_user_trading(self, username: str) -> bool:
        """继续单个用户的交易"""
        try:
            # 获取用户绑定信息
            user_binding = self.config_manager.get_user_binding(username)
            if not user_binding:
                logger.error(f"用户 {username} 未绑定服务器")
                return False

            # 获取服务器信息
            current_server_info = None
            for server in self.config_manager.available_servers:
                if server.ip == user_binding.server_info.ip:
                    current_server_info = server
                    break

            if not current_server_info:
                logger.error(f"未找到服务器 {user_binding.server_info.ip} 的当前配置")
                return False

            # 发送继续命令
            command = f'cd /root && python3 trading_agent.py resume "{username}"'
            logger.info(f"[调试] 继续交易命令: {command}")

            success, output, error = self.server_manager.execute_command(
                current_server_info,
                command
            )

            if success:
                logger.info(f"✅ 用户 {username} 继续命令执行成功")
                logger.info(f"继续结果: {output}")
                return True
            else:
                logger.error(f"❌ 用户 {username} 继续命令执行失败: {error}")
                return False

        except Exception as e:
            logger.error(f"继续用户 {username} 交易失败: {e}")
            return False

    def on_trading_resumed(self, success_count: int, failed_users: List[str]):
        """交易继续完成后的处理"""
        try:
            # 更新按钮状态 - 继续后恢复到交易中状态
            self.pause_trading_btn.configure(state="normal")
            self.resume_trading_btn.configure(state="disabled")

            # 更新状态
            self.status_label.configure(text="状态: 交易中")

            # 显示结果
            if failed_users:
                messagebox.showwarning("部分成功",
                                     f"✅ 成功继续 {success_count} 个用户的交易\n"
                                     f"❌ 失败用户: {', '.join(failed_users)}")
            else:
                messagebox.showinfo("成功",
                                  f"✅ 成功继续 {success_count} 个用户的交易")

        except Exception as e:
            logger.error(f"处理继续结果失败: {e}")

    def query_trading_status(self):
        """查询交易状态"""
        try:
            selected_users = self.get_selected_users()
            if not selected_users:
                messagebox.showwarning("提示", "请先选择要查询的用户")
                return

            # 立即查询所有选中用户的状态
            for username in selected_users:
                if username in self.user_progress_cards:
                    self.query_user_progress(username)

            messagebox.showinfo("成功", f"已刷新 {len(selected_users)} 个用户的交易状态")

        except Exception as e:
            logger.error(f"查询交易状态失败: {e}")
            messagebox.showerror("错误", f"查询交易状态失败: {e}")

    def verify_tokens(self):
        """验证选中用户的Token有效性 - 并发版本"""
        from concurrent.futures import ThreadPoolExecutor, as_completed

        try:
            selected_users = self.get_selected_users()
            if not selected_users:
                messagebox.showwarning("提示", "请先选择要验证的用户")
                return

            # 确认操作
            if not messagebox.askyesno("确认验证",
                                     f"确定要验证 {len(selected_users)} 个用户的Token吗？"):
                return

            # 在后台线程执行并发验证
            def verify_thread():
                try:
                    valid_users = []
                    invalid_users = []
                    error_users = []
                    verify_count = 0

                    # 更新状态
                    total = len(selected_users)
                    self.parent.after(0, lambda: self.status_label.configure(
                        text=f"状态: 正在验证Token... 0/{total}"
                    ))

                    # 并发验证，最多20个并发
                    max_workers = min(20, len(selected_users))

                    def verify_single_user(username):
                        """验证单个用户Token"""
                        try:
                            # 更新状态
                            self.update_user_status(username, "验证中...")

                            # 验证token
                            is_valid, message = self.verify_user_token(username)
                            return username, is_valid, message, None

                        except Exception as e:
                            logger.error(f"验证用户 {username} Token失败: {e}")
                            return username, False, None, str(e)

                    with ThreadPoolExecutor(max_workers=max_workers) as executor:
                        # 提交所有验证任务
                        future_to_user = {
                            executor.submit(verify_single_user, username): username
                            for username in selected_users
                        }

                        # 收集结果
                        for future in as_completed(future_to_user):
                            username, is_valid, message, error = future.result()
                            verify_count += 1

                            # 更新进度
                            count = verify_count
                            self.parent.after(0, lambda c=count, t=total: self.status_label.configure(
                                text=f"状态: 正在验证Token... {c}/{t}"
                            ))

                            # 分类结果
                            if error:
                                error_users.append((username, error))
                                self.update_user_status(username, "❌ 验证失败")
                            elif is_valid:
                                valid_users.append(username)
                                self.update_user_status(username, "✅ Token有效")
                            else:
                                invalid_users.append((username, message))
                                self.update_user_status(username, f"❌ {message}")

                    # 如果有失效或错误的用户，生成记录文件
                    if invalid_users or error_users:
                        try:
                            from datetime import datetime
                            import os

                            # 创建目录结构：token每日记录/2025-10-02/
                            today = datetime.now().strftime("%Y-%m-%d")
                            record_dir = os.path.join("token每日记录", today)
                            os.makedirs(record_dir, exist_ok=True)

                            # 生成文件名：失效token记录_14-39-57.txt
                            current_time = datetime.now().strftime("%H-%M-%S")
                            record_file = os.path.join(record_dir, f"失效token记录_{current_time}.txt")

                            # 写入记录
                            with open(record_file, 'w', encoding='utf-8') as f:
                                f.write(f"Token验证记录 - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                                f.write("=" * 60 + "\n\n")
                                f.write(f"共验证: {len(selected_users)} 个用户\n")
                                f.write(f"Token有效: {len(valid_users)} 个\n")
                                f.write(f"Token失效: {len(invalid_users)} 个\n")
                                f.write(f"验证错误: {len(error_users)} 个\n\n")

                                if invalid_users:
                                    f.write("=" * 60 + "\n")
                                    f.write("失效用户列表:\n")
                                    f.write("=" * 60 + "\n\n")

                                    for idx, (username, reason) in enumerate(invalid_users, 1):
                                        f.write(f"{idx}. {username}\n")
                                        f.write(f"   原因: {reason}\n\n")

                                if error_users:
                                    f.write("=" * 60 + "\n")
                                    f.write("验证错误列表:\n")
                                    f.write("=" * 60 + "\n\n")

                                    for idx, (username, error) in enumerate(error_users, 1):
                                        f.write(f"{idx}. {username}\n")
                                        f.write(f"   错误: {error}\n\n")

                            logger.info(f"📝 Token验证记录已保存: {record_file}")

                            # 保存文件路径供结果显示使用
                            saved_file = record_file

                        except Exception as e:
                            logger.error(f"保存Token验证记录失败: {e}")
                            saved_file = None
                    else:
                        saved_file = None

                    # 显示结果
                    self.parent.after(0, lambda file=saved_file: self.show_verify_result(
                        valid_users, invalid_users, error_users, file))

                    # 重置状态
                    self.parent.after(0, lambda: self.status_label.configure(
                        text="状态: Token验证完成"
                    ))

                except Exception as e:
                    error_msg = str(e)
                    logger.error(f"验证Token线程异常: {error_msg}")
                    self.parent.after(0, lambda msg=error_msg: messagebox.showerror("错误", f"验证失败: {msg}"))

            # 启动验证线程
            threading.Thread(target=verify_thread, daemon=True).start()

        except Exception as e:
            logger.error(f"启动Token验证失败: {e}")
            messagebox.showerror("错误", f"启动验证失败: {e}")

    def verify_user_token(self, username: str) -> tuple:
        """验证单个用户的Token - 返回(是否有效, 消息)"""
        try:
            # 获取用户绑定信息
            user_binding = self.config_manager.get_user_binding(username)
            if not user_binding:
                return False, "未绑定服务器"

            # 获取服务器信息
            current_server_info = None
            for server in self.config_manager.available_servers:
                if server.ip == user_binding.server_info.ip:
                    current_server_info = server
                    break

            if not current_server_info:
                return False, "服务器未找到"

            # 执行验证命令 - 调用trading_agent.py的verify_token命令
            command = f'cd /root && python3 trading_agent.py verify_token "{username}"'

            success, output, error = self.server_manager.execute_command(
                current_server_info,
                command
            )

            if not success:
                logger.error(f"验证Token命令执行失败: {error}")
                return False, "命令执行失败"

            # 解析输出
            if "Token有效" in output or "success" in output.lower():
                return True, "Token有效"
            elif "401" in output or "unauthorized" in output.lower():
                return False, "Token已过期"
            elif "token有效" in output.lower():
                return True, "Token有效"
            elif "token" in output.lower() and "过期" in output:
                return False, "Token已过期"
            else:
                return False, f"验证失败: {output[:50]}"

        except Exception as e:
            logger.error(f"验证用户 {username} Token异常: {e}")
            return False, f"异常: {str(e)[:30]}"

    def show_verify_result(self, valid_users: list, invalid_users: list, error_users: list, saved_file: str = None):
        """显示验证结果"""
        result_text = f"Token验证完成!\n\n"
        result_text += f"✅ 有效: {len(valid_users)} 个\n"
        result_text += f"❌ 失效: {len(invalid_users)} 个\n"
        result_text += f"⚠️ 错误: {len(error_users)} 个\n\n"

        if invalid_users:
            result_text += "失效用户:\n"
            for username, message in invalid_users[:5]:  # 最多显示5个
                result_text += f"  • {username}: {message}\n"
            if len(invalid_users) > 5:
                result_text += f"  ... 还有 {len(invalid_users) - 5} 个\n"

        if error_users:
            result_text += "\n错误用户:\n"
            for username, message in error_users[:3]:  # 最多显示3个
                result_text += f"  • {username}: {message}\n"
            if len(error_users) > 3:
                result_text += f"  ... 还有 {len(error_users) - 3} 个\n"

        # 如果保存了文件，添加文件路径提示
        if saved_file:
            result_text += f"\n📝 详细记录已保存到:\n{saved_file}"

        messagebox.showinfo("验证结果", result_text)

    def view_logs(self):
        """查看实时日志"""
        try:
            selected_users = self.get_selected_users()
            if not selected_users:
                messagebox.showwarning("提示", "请先选择要查看日志的用户")
                return

            # 限制最多选择10个用户
            if len(selected_users) > 10:
                messagebox.showwarning("提示", f"最多同时查看10个用户的日志\n当前选择了{len(selected_users)}个用户")
                return

            # 创建日志查看窗口
            LogViewerDialog(self.parent, selected_users, self.config_manager, self.server_manager)

        except Exception as e:
            logger.error(f"打开日志查看器失败: {e}")
            messagebox.showerror("错误", f"打开日志查看器失败: {e}")

    def open_limit_sell_dialog(self):
        """打开限价卖出对话框"""
        try:
            # 获取选中的用户
            selected_users = self.get_selected_users()
            if not selected_users:
                messagebox.showwarning("提示", "请先选择要执行限价卖出的用户")
                return

            # 创建对话框
            dialog = ctk.CTkToplevel(self.parent)
            dialog.title("💰 限价卖出")
            dialog.geometry("500x500")
            dialog.transient(self.parent)
            dialog.grab_set()

            # 主框架
            main_frame = ctk.CTkFrame(dialog)
            main_frame.pack(fill="both", expand=True, padx=20, pady=20)

            # 标题
            title_label = ctk.CTkLabel(
                main_frame,
                text=f"选中 {len(selected_users)} 个用户进行限价卖出",
                font=self.font_large
            )
            title_label.pack(pady=(0, 20))

            # 币种输入
            symbol_frame = ctk.CTkFrame(main_frame)
            symbol_frame.pack(fill="x", pady=10)

            ctk.CTkLabel(symbol_frame, text="币种符号:", width=100).pack(side="left", padx=5)
            symbol_entry = ctk.CTkEntry(symbol_frame, placeholder_text="例如: ZENT")
            symbol_entry.pack(side="left", fill="x", expand=True, padx=5)

            # 数量输入
            quantity_frame = ctk.CTkFrame(main_frame)
            quantity_frame.pack(fill="x", pady=10)

            ctk.CTkLabel(quantity_frame, text="卖出数量:", width=100).pack(side="left", padx=5)
            quantity_entry = ctk.CTkEntry(quantity_frame, placeholder_text="例如: 100")
            quantity_entry.pack(side="left", fill="x", expand=True, padx=5)

            # 价格输入
            price_frame = ctk.CTkFrame(main_frame)
            price_frame.pack(fill="x", pady=10)

            ctk.CTkLabel(price_frame, text="卖出价格:", width=100).pack(side="left", padx=5)
            price_entry = ctk.CTkEntry(price_frame, placeholder_text="例如: 0.01234")
            price_entry.pack(side="left", fill="x", expand=True, padx=5)

            # 提示信息
            tip_label = ctk.CTkLabel(
                main_frame,
                text="⚠️ 限价卖单将在指定价格挂单，不会立即成交",
                text_color="orange",
                font=self.font_small
            )
            tip_label.pack(pady=10)

            # 执行结果文本框
            result_frame = ctk.CTkFrame(main_frame)
            result_frame.pack(fill="both", expand=True, pady=10)

            result_text = ctk.CTkTextbox(result_frame, height=100)
            result_text.pack(fill="both", expand=True)

            # 按钮框架
            button_frame = ctk.CTkFrame(main_frame)
            button_frame.pack(fill="x", pady=(10, 0))

            def execute_limit_sell():
                """执行限价卖出"""
                try:
                    # 获取输入参数
                    symbol = symbol_entry.get().strip().upper()
                    quantity_str = quantity_entry.get().strip()
                    price_str = price_entry.get().strip()

                    # 参数验证
                    if not symbol:
                        messagebox.showerror("错误", "请输入币种符号")
                        return
                    if not quantity_str:
                        messagebox.showerror("错误", "请输入卖出数量")
                        return
                    if not price_str:
                        messagebox.showerror("错误", "请输入卖出价格")
                        return

                    try:
                        quantity = float(quantity_str)
                        price = float(price_str)
                    except ValueError:
                        messagebox.showerror("错误", "数量和价格必须是有效数字")
                        return

                    if quantity <= 0 or price <= 0:
                        messagebox.showerror("错误", "数量和价格必须大于0")
                        return

                    # 确认执行
                    confirm = messagebox.askyesno(
                        "确认",
                        f"确定要为 {len(selected_users)} 个用户执行限价卖出吗？\n\n"
                        f"币种: {symbol}\n"
                        f"数量: {quantity}\n"
                        f"价格: {price}"
                    )
                    if not confirm:
                        return

                    # 清空结果
                    result_text.delete("1.0", "end")
                    result_text.insert("1.0", "开始执行限价卖出...\n\n")

                    # 并发执行
                    from concurrent.futures import ThreadPoolExecutor, as_completed

                    def sell_for_user(username):
                        """为单个用户执行限价卖出"""
                        try:
                            # 获取用户服务器信息
                            user_binding = self.config_manager.get_user_binding(username)
                            if not user_binding:
                                return username, False, "未绑定服务器", None

                            server_info = None
                            for server in self.config_manager.available_servers:
                                if server.ip == user_binding.server_info.ip:
                                    server_info = server
                                    break

                            if not server_info:
                                return username, False, "服务器未找到", None

                            # 执行限价卖出命令
                            sell_command = (
                                f'cd /root && python3 trading_agent.py limit_sell '
                                f'"{username}" {symbol} {quantity} {price}'
                            )

                            success, output, error = self.server_manager.execute_command(
                                server_info,
                                sell_command
                            )

                            # 检查是否需要2FA验证
                            needs_2fa = False
                            if "需要2FA验证" in output or "需要2FA验证" in error:
                                needs_2fa = True

                            if success and "成功" in output:
                                return username, True, output.strip(), None
                            else:
                                error_msg = error.strip() if error else output.strip()
                                return username, False, error_msg, needs_2fa

                        except Exception as e:
                            return username, False, str(e), None

                    # 使用线程池执行
                    success_count = 0
                    failed_count = 0
                    needs_2fa_users = []  # 需要2FA验证的用户列表

                    with ThreadPoolExecutor(max_workers=10) as executor:
                        futures = {
                            executor.submit(sell_for_user, username): username
                            for username in selected_users
                        }

                        for future in as_completed(futures):
                            username, success, message, needs_2fa = future.result()

                            if success:
                                success_count += 1
                                result_text.insert("end", f"✅ {username}: {message}\n")
                            else:
                                failed_count += 1
                                result_text.insert("end", f"❌ {username}: {message}\n")

                                # 如果需要2FA验证，添加到认证记录管理器
                                if needs_2fa:
                                    needs_2fa_users.append(username)
                                    if self.auth_record_manager:
                                        try:
                                            self.auth_record_manager.add_to_batch({
                                                'username': username,
                                                'error_type': '2FA认证',
                                                'error_msg': '限价卖出时需要2FA验证',
                                                'status': '需要2FA认证'
                                            })
                                            logger.info(f"📝 已添加 {username} 到2FA认证记录（限价卖出）")
                                        except Exception as e:
                                            logger.error(f"添加2FA认证记录失败: {e}")

                            result_text.see("end")

                    # 保存2FA认证记录
                    if self.auth_record_manager and self.auth_record_manager.get_batch_count() > 0:
                        try:
                            filepath = self.auth_record_manager.save_batch_record()
                            if filepath:
                                logger.info(f"📝 已保存2FA认证记录到: {filepath}")
                                result_text.insert("end", f"\n📝 已保存2FA认证记录到: {filepath}\n")
                        except Exception as e:
                            logger.error(f"保存2FA认证记录失败: {e}")

                    # 保存余额不足记录
                    if self.auth_record_manager and self.auth_record_manager.get_balance_insufficient_count() > 0:
                        try:
                            filepath = self.auth_record_manager.save_balance_insufficient_record()
                            if filepath:
                                logger.info(f"📝 已保存余额不足记录到: {filepath}")
                                result_text.insert("end", f"📝 已保存余额不足记录到: {filepath}\n")
                        except Exception as e:
                            logger.error(f"保存余额不足记录失败: {e}")

                    # 保存手机验证记录
                    if self.auth_record_manager and self.auth_record_manager.get_phone_verification_count() > 0:
                        try:
                            filepath = self.auth_record_manager.save_phone_verification_record()
                            if filepath:
                                logger.info(f"📝 已保存手机验证记录到: {filepath}")
                                result_text.insert("end", f"📝 已保存手机验证记录到: {filepath}\n")
                        except Exception as e:
                            logger.error(f"保存手机验证记录失败: {e}")

                    # 清空批次
                    if self.auth_record_manager:
                        self.auth_record_manager.clear_batch()

                    # 显示汇总
                    result_text.insert("end", f"\n{'='*50}\n")
                    result_text.insert("end", f"执行完成！成功: {success_count}, 失败: {failed_count}\n")
                    if needs_2fa_users:
                        result_text.insert("end", f"需要2FA验证: {len(needs_2fa_users)} 个用户\n")
                        result_text.insert("end", f"用户列表: {', '.join(needs_2fa_users)}\n")

                    summary_msg = f"限价卖出执行完成\n\n成功: {success_count}\n失败: {failed_count}"
                    if needs_2fa_users:
                        summary_msg += f"\n需要2FA验证: {len(needs_2fa_users)} 个用户"

                    messagebox.showinfo("完成", summary_msg)

                except Exception as e:
                    logger.error(f"执行限价卖出失败: {e}")
                    messagebox.showerror("错误", f"执行失败: {e}")

            # 执行按钮
            execute_btn = ctk.CTkButton(
                button_frame,
                text="🚀 执行限价卖出",
                command=execute_limit_sell,
                fg_color=COLORS["success"],
                font=self.font_normal,
                width=150
            )
            execute_btn.pack(side="left", padx=5)

            # 取消按钮
            cancel_btn = ctk.CTkButton(
                button_frame,
                text="❌ 取消",
                command=dialog.destroy,
                fg_color=COLORS["danger"],
                font=self.font_normal,
                width=100
            )
            cancel_btn.pack(side="right", padx=5)

        except Exception as e:
            logger.error(f"打开限价卖出对话框失败: {e}")
            messagebox.showerror("错误", f"打开对话框失败: {e}")

    def open_cancel_orders_dialog(self):
        """打开取消订单对话框"""
        try:
            # 获取选中的用户
            selected_users = self.get_selected_users()
            if not selected_users:
                messagebox.showwarning("提示", "请先选择要取消订单的用户")
                return

            # 创建对话框
            dialog = ctk.CTkToplevel(self.parent)
            dialog.title("🚫 取消订单")
            dialog.geometry("600x600")
            dialog.transient(self.parent)
            dialog.grab_set()

            # 主框架
            main_frame = ctk.CTkFrame(dialog)
            main_frame.pack(fill="both", expand=True, padx=20, pady=20)

            # 标题
            title_label = ctk.CTkLabel(
                main_frame,
                text=f"选中 {len(selected_users)} 个用户取消订单",
                font=self.font_large
            )
            title_label.pack(pady=(0, 20))

            # 币种输入（可选）
            symbol_frame = ctk.CTkFrame(main_frame)
            symbol_frame.pack(fill="x", pady=10)

            ctk.CTkLabel(symbol_frame, text="币种符号:", width=100).pack(side="left", padx=5)
            symbol_entry = ctk.CTkEntry(symbol_frame, placeholder_text="留空表示取消所有币种订单")
            symbol_entry.pack(side="left", fill="x", expand=True, padx=5)

            # 取消类型选择
            type_frame = ctk.CTkFrame(main_frame)
            type_frame.pack(fill="x", pady=10)

            ctk.CTkLabel(type_frame, text="订单类型:", width=100).pack(side="left", padx=5)

            cancel_type_var = tk.StringVar(value="all")

            type_options_frame = ctk.CTkFrame(type_frame)
            type_options_frame.pack(side="left", fill="x", expand=True, padx=5)

            ctk.CTkRadioButton(
                type_options_frame,
                text="所有订单",
                variable=cancel_type_var,
                value="all"
            ).pack(side="left", padx=10)

            ctk.CTkRadioButton(
                type_options_frame,
                text="仅买单",
                variable=cancel_type_var,
                value="buy"
            ).pack(side="left", padx=10)

            ctk.CTkRadioButton(
                type_options_frame,
                text="仅卖单",
                variable=cancel_type_var,
                value="sell"
            ).pack(side="left", padx=10)

            # 提示信息
            tip_label = ctk.CTkLabel(
                main_frame,
                text="⚠️ 此操作将取消用户所有未成交的挂单，请谨慎操作！",
                text_color="red",
                font=self.font_small
            )
            tip_label.pack(pady=10)

            # 执行结果文本框
            result_frame = ctk.CTkFrame(main_frame)
            result_frame.pack(fill="both", expand=True, pady=10)

            result_text = ctk.CTkTextbox(result_frame, height=200)
            result_text.pack(fill="both", expand=True)

            # 按钮框架
            button_frame = ctk.CTkFrame(main_frame)
            button_frame.pack(fill="x", pady=(10, 0))

            def execute_cancel_orders():
                """执行取消订单"""
                try:
                    # 获取输入参数
                    symbol = symbol_entry.get().strip().upper() or None
                    cancel_type = cancel_type_var.get()

                    # 确认提示
                    confirm_msg = f"确定要为 {len(selected_users)} 个用户取消订单吗？\n\n"
                    if symbol:
                        confirm_msg += f"币种: {symbol}\n"
                    else:
                        confirm_msg += "币种: 全部\n"

                    type_text = {"all": "所有订单", "buy": "仅买单", "sell": "仅卖单"}
                    confirm_msg += f"类型: {type_text[cancel_type]}"

                    confirm = messagebox.askyesno("确认", confirm_msg)
                    if not confirm:
                        return

                    # 清空结果
                    result_text.delete("1.0", "end")
                    result_text.insert("1.0", "开始取消订单...\n\n")

                    # 并发执行
                    from concurrent.futures import ThreadPoolExecutor, as_completed

                    def cancel_for_user(username):
                        """为单个用户取消订单"""
                        try:
                            # 获取用户服务器信息
                            user_binding = self.config_manager.get_user_binding(username)
                            if not user_binding:
                                return username, False, "未绑定服务器"

                            server_info = None
                            for server in self.config_manager.available_servers:
                                if server.ip == user_binding.server_info.ip:
                                    server_info = server
                                    break

                            if not server_info:
                                return username, False, "服务器未找到"

                            # 构建取消订单命令
                            if symbol:
                                cancel_command = (
                                    f'cd /root && python3 trading_agent.py cancel_orders '
                                    f'"{username}" {symbol} {cancel_type}'
                                )
                            else:
                                cancel_command = (
                                    f'cd /root && python3 trading_agent.py cancel_orders '
                                    f'"{username}" all {cancel_type}'
                                )

                            success, output, error = self.server_manager.execute_command(
                                server_info,
                                cancel_command
                            )

                            if success:
                                # 解析输出，提取取消数量
                                return username, True, output.strip()
                            else:
                                error_msg = error.strip() if error else output.strip()
                                return username, False, error_msg

                        except Exception as e:
                            return username, False, str(e)

                    # 使用线程池执行
                    success_count = 0
                    failed_count = 0
                    total_cancelled = 0

                    with ThreadPoolExecutor(max_workers=10) as executor:
                        futures = {
                            executor.submit(cancel_for_user, username): username
                            for username in selected_users
                        }

                        for future in as_completed(futures):
                            username, success, message = future.result()

                            if success:
                                success_count += 1
                                result_text.insert("end", f"✅ {username}: {message}\n")

                                # 尝试提取取消数量
                                import re
                                match = re.search(r'取消了?\s*(\d+)\s*个?订单', message)
                                if match:
                                    total_cancelled += int(match.group(1))
                            else:
                                failed_count += 1
                                result_text.insert("end", f"❌ {username}: {message}\n")

                            result_text.see("end")

                    # 显示汇总
                    result_text.insert("end", f"\n{'='*50}\n")
                    result_text.insert("end", f"执行完成！\n")
                    result_text.insert("end", f"成功: {success_count} 个用户\n")
                    result_text.insert("end", f"失败: {failed_count} 个用户\n")
                    result_text.insert("end", f"共取消: {total_cancelled} 个订单\n")

                    messagebox.showinfo(
                        "完成",
                        f"取消订单执行完成\n\n"
                        f"成功: {success_count}\n"
                        f"失败: {failed_count}\n"
                        f"共取消: {total_cancelled} 个订单"
                    )

                except Exception as e:
                    logger.error(f"执行取消订单失败: {e}")
                    messagebox.showerror("错误", f"执行失败: {e}")

            # 执行按钮
            execute_btn = ctk.CTkButton(
                button_frame,
                text="🚀 执行取消",
                command=execute_cancel_orders,
                fg_color=COLORS["danger"],
                font=self.font_normal,
                width=150
            )
            execute_btn.pack(side="left", padx=5)

            # 取消按钮
            cancel_btn = ctk.CTkButton(
                button_frame,
                text="❌ 关闭",
                command=dialog.destroy,
                fg_color=COLORS["dark"],
                font=self.font_normal,
                width=100
            )
            cancel_btn.pack(side="right", padx=5)

        except Exception as e:
            logger.error(f"打开取消订单对话框失败: {e}")
            messagebox.showerror("错误", f"打开对话框失败: {e}")


class LogViewerDialog:
    """实时日志查看对话框"""

    def __init__(self, parent, usernames: List[str], config_manager, server_manager):
        self.usernames = usernames
        self.config_manager = config_manager
        self.server_manager = server_manager
        self.is_running = True
        self.log_data = {username: [] for username in usernames}

        # 创建顶层窗口
        self.window = ctk.CTkToplevel(parent)
        self.window.title(f"📋 实时日志查看 - {len(usernames)}个用户")
        self.window.geometry("1200x700")

        # 窗口关闭事件
        self.window.protocol("WM_DELETE_WINDOW", self.on_closing)

        self.create_ui()
        self.start_log_fetching()

    def create_ui(self):
        """创建UI"""
        # 顶部控制栏
        control_frame = ctk.CTkFrame(self.window)
        control_frame.pack(fill="x", padx=10, pady=10)

        # 用户列表
        users_text = f"正在监控: {', '.join(self.usernames[:5])}"
        if len(self.usernames) > 5:
            users_text += f" ... 等{len(self.usernames)}个用户"

        ctk.CTkLabel(control_frame, text=users_text, font=("Microsoft YaHei", 12)).pack(side="left", padx=10)

        # 刷新按钮
        ctk.CTkButton(
            control_frame,
            text="🔄 刷新",
            command=self.refresh_logs,
            width=100
        ).pack(side="right", padx=5)

        # 清空按钮
        ctk.CTkButton(
            control_frame,
            text="🗑️ 清空",
            command=self.clear_logs,
            width=100
        ).pack(side="right", padx=5)

        # 自动滚动开关
        self.auto_scroll_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            control_frame,
            text="自动滚动",
            variable=self.auto_scroll_var
        ).pack(side="right", padx=10)

        # 日志显示区域
        log_frame = ctk.CTkFrame(self.window)
        log_frame.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        # 使用Text widget显示日志（CTkTextbox性能更好）
        self.log_text = ctk.CTkTextbox(
            log_frame,
            font=("Consolas", 10),
            wrap="none"
        )
        self.log_text.pack(fill="both", expand=True, padx=5, pady=5)

    def start_log_fetching(self):
        """启动日志获取线程"""
        def fetch_loop():
            while self.is_running:
                try:
                    for username in self.usernames:
                        if not self.is_running:
                            break
                        self.fetch_user_log(username)

                    # 每2秒刷新一次
                    import time
                    time.sleep(2)

                except Exception as e:
                    logger.error(f"获取日志失败: {e}")

        import threading
        self.fetch_thread = threading.Thread(target=fetch_loop, daemon=True)
        self.fetch_thread.start()

    def fetch_user_log(self, username: str):
        """获取单个用户的日志"""
        try:
            # 获取用户绑定的服务器
            user_binding = self.config_manager.get_user_binding(username)
            if not user_binding:
                return

            # 获取服务器信息
            server_info = None
            for server in self.config_manager.available_servers:
                if server.ip == user_binding.server_info.ip:
                    server_info = server
                    break

            if not server_info:
                return

            # 获取用户专属日志文件的最新50行
            # 优先查找带日期的日志文件
            from datetime import datetime
            current_date = datetime.now().strftime('%Y-%m-%d')
            log_file = f"trading_{username}_{current_date}.log"

            # 先检查带日期的日志文件是否存在
            check_exists_cmd = f'cd /root && [ -f {log_file} ] && echo "exists" || echo "not_exists"'
            exists_success, exists_output, _ = self.server_manager.execute_command(server_info, check_exists_cmd)

            if not (exists_success and 'exists' in exists_output):
                # 带日期的文件不存在，使用旧格式
                log_file = f"trading_{username}.log"

            command = f'cd /root && tail -n 50 {log_file} 2>/dev/null || echo "日志文件不存在或交易未启动"'

            success, output, error = self.server_manager.execute_command(server_info, command)

            if success and output:
                # 添加用户标识
                lines = output.strip().split('\n')
                formatted_lines = [f"[{username}] {line}" for line in lines if line.strip()]

                # 更新日志数据
                self.log_data[username] = formatted_lines[-50:]  # 保留最新50行

                # 更新UI
                self.window.after(0, self.update_log_display)

        except Exception as e:
            logger.error(f"获取用户 {username} 日志失败: {e}")

    def update_log_display(self):
        """更新日志显示"""
        try:
            # 收集所有用户的日志
            all_logs = []
            for username in self.usernames:
                if username in self.log_data:
                    all_logs.extend(self.log_data[username])

            # 清空并重新显示
            self.log_text.delete("1.0", "end")

            if all_logs:
                # 显示最新的500行
                display_logs = all_logs[-500:]
                self.log_text.insert("1.0", '\n'.join(display_logs))

                # 自动滚动到底部
                if self.auto_scroll_var.get():
                    self.log_text.see("end")
            else:
                self.log_text.insert("1.0", "暂无日志数据...\n")

        except Exception as e:
            logger.error(f"更新日志显示失败: {e}")

    def refresh_logs(self):
        """手动刷新日志"""
        for username in self.usernames:
            self.fetch_user_log(username)

    def clear_logs(self):
        """清空日志显示"""
        self.log_text.delete("1.0", "end")
        self.log_data = {username: [] for username in self.usernames}

    def on_closing(self):
        """窗口关闭"""
        self.is_running = False
        self.window.destroy()