# -*- coding: utf-8 -*-
"""
Web Alpha代币交易面板 - 支持双模式交易（基于Playwright DOM操作）
GUI界面与advanced_trading_panel.py完全一致，但使用Web交互方式
"""
import customtkinter as ctk
from tkinter import messagebox, ttk
import tkinter as tk
import threading
import logging
import json
import time
import os
import requests
from datetime import datetime
from typing import Dict, List, Optional
from dataclasses import dataclass, asdict
from concurrent.futures import ThreadPoolExecutor, as_completed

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
class WebAlphaTradingConfig:
    """Web Alpha代币交易配置"""
    symbol: str = "ZENT"                    # Alpha代币符号
    quantity: float = 100.0                 # 交易数量（固定模式使用）
    use_random_quantity: bool = False       # 是否使用随机数量范围
    min_quantity: float = 100.0             # 最小交易数量（随机模式使用）
    max_quantity: float = 200.0             # 最大交易数量（随机模式使用）
    slippage_level: str = "万一"            # 滑点级别
    pricing_strategy: str = "buy_price_based"  # 定价策略
    target_volume: float = 16400.0          # 目标交易量

    # 高级参数
    order_timeout: int = 3
    price_check_interval: float = 0.3
    order_status_check_interval: float = 0.5
    emergency_check_interval: float = 0.6
    volatility_window: int = 10
    auto_start: bool = False

class WebTradingPanel:
    """Web Alpha代币交易面板"""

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
        self.persistent_selected_users = set()  # 持久化保存选中的用户
        self.user_configs = {}  # 存储用户独立配置
        self.monitoring_thread = None
        self.is_monitoring = False
        self.completed_users = set()  # 跟踪已完成的用户

        # 用户数据
        self.all_usernames = []
        self.filtered_usernames = []  # 筛选后的用户名列表
        self.username_filter_keyword = ""  # 用户名筛选关键词
        self.user_checked = {}  # 存储选中状态 {username: bool}
        self.user_targets = {}  # 存储目标交易量 {username: float}
        self.user_progress = {}  # 存储进度信息 {username: {"current": float, "status": str}}

        # 认证记录管理
        self.auth_record_manager = None
        self.recorded_errors = {}  # 记录已经记录过的错误 {username: {error_type: True}}

        # 保存字体对象
        self.font_title = ctk.CTkFont(size=FONT_SIZE_TITLE, weight="bold")
        self.font_large = ctk.CTkFont(size=FONT_SIZE_LARGE, weight="bold")
        self.font_normal = ctk.CTkFont(size=FONT_SIZE_NORMAL, weight="bold")
        self.font_small = ctk.CTkFont(size=FONT_SIZE_SMALL)

        # 创建主界面
        self.create_main_interface()
        self.load_users()

        logger.info("Web Alpha代币交易面板初始化完成")

    def create_main_interface(self):
        """创建主界面"""
        # 主框架 - 改为可滚动框架
        self.main_frame = ctk.CTkScrollableFrame(self.parent, label_text="")
        self.main_frame.pack(fill="both", expand=True, padx=5, pady=5)

        # 标题框架
        title_frame = ctk.CTkFrame(self.main_frame)
        title_frame.pack(fill="x", padx=10, pady=(10, 5))

        title_label = ctk.CTkLabel(title_frame, text="🌐 Web Alpha代币交易中心",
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

        # 清仓功能框架
        self.create_clear_position_section()

        # 查询余额功能框架
        self.create_balance_query_section()

        # 查询磨损功能框架
        self.create_wear_query_section()

        # 开通合约功能框架
        self.create_futures_account_section()

        # 测试手机验证功能框架
        self.create_phone_verify_test_section()

        # 开通现货功能框架
        self.create_spot_account_section()

        # 资金划转功能框架
        self.create_transfer_section()

        # 合约交易功能框架
        self.create_futures_trading_section()

        # 现货交易功能框架
        self.create_spot_trading_section()

        # 查询功能框架
        self.create_query_section()

        # 广场刷活跃度功能框架
        self.create_square_browsing_section()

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

        config_title = ctk.CTkLabel(self.unified_config_frame, text="📊 统一Alpha代币交易配置 (Web模式)",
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
                "市价高买市价卖 - 市价+滑点买，市价卖"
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

        # 第三行：反向订单配置
        row3 = ctk.CTkFrame(params_frame)
        row3.pack(fill="x", pady=3)

        self.enable_reverse_order_var = tk.BooleanVar(value=False)
        reverse_checkbox = ctk.CTkCheckBox(
            row3,
            text="启用反向订单（买入后自动挂卖单，无需等待成交）",
            variable=self.enable_reverse_order_var,
            font=self.font_normal
        )
        reverse_checkbox.pack(anchor="w", padx=10, pady=5)

        # 提示信息
        reverse_info = ctk.CTkLabel(
            row3,
            text="注意：启用反向订单后，买单会同时挂上卖单，卖出价格根据策略自动计算",
            font=self.font_small,
            text_color="gray"
        )
        reverse_info.pack(anchor="w", padx=30, pady=2)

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

        independent_title = ctk.CTkLabel(self.independent_config_frame, text="🎯 独立Alpha代币配置 (Web模式)",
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

        # 用户选择标题
        user_title = ctk.CTkLabel(user_frame, text="👥 用户选择与交易进度 (仅显示Web模式用户)",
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

        # 导入用户列表按钮
        import_btn = ctk.CTkButton(btn_frame, text="📥 导入用户列表",
                                  command=self.import_user_list,
                                  font=self.font_normal,
                                  width=120, height=30)
        import_btn.pack(side="left", padx=5)

        # 清理失效用户按钮
        cleanup_btn = ctk.CTkButton(btn_frame, text="🧹 清理失效用户",
                                   command=self.cleanup_orphaned_users,
                                   font=self.font_normal,
                                   width=120, height=30,
                                   fg_color=COLORS["warning"])
        cleanup_btn.pack(side="left", padx=5)

        # 选中数量标签
        self.selected_count_label = ctk.CTkLabel(btn_frame, text="已选择: 0 个",
                                               font=self.font_normal)
        self.selected_count_label.pack(side="right", padx=5)

        # 使用Treeview创建用户列表
        tree_container = tk.Frame(user_frame, bg="#2B2B2B")
        tree_container.pack(fill="both", expand=True, padx=10, pady=10)

        # 创建Treeview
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
            text="🚀 启动Web交易",
            command=self.start_web_trading,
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
            command=self.stop_web_trading,
            font=self.font_normal,
            fg_color=COLORS["danger"],
            width=150,
            height=40,
            state="disabled"
        )
        self.stop_trading_btn.pack(side="left", padx=5)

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

        # 快捷查询交易量按钮
        self.quick_volume_btn = ctk.CTkButton(
            buttons_frame,
            text="📈 快捷查询",
            command=self.quick_query_volume,
            font=self.font_normal,
            fg_color="#ff9800",  # 橙色
            width=140,
            height=40
        )
        self.quick_volume_btn.pack(side="left", padx=5)

        # 导入用户按钮
        self.import_users_btn = ctk.CTkButton(
            buttons_frame,
            text="📥 导入用户",
            command=self.import_users_from_file,
            font=self.font_normal,
            fg_color="#4caf50",  # 绿色
            width=140,
            height=40
        )
        self.import_users_btn.pack(side="left", padx=5)

    def create_clear_position_section(self):
        """创建清仓功能区域"""
        clear_frame = ctk.CTkFrame(self.main_frame)
        clear_frame.pack(fill="x", padx=10, pady=10)

        # 标题
        clear_title = ctk.CTkLabel(clear_frame, text="🧹 清仓指定代币",
                                  font=self.font_large)
        clear_title.pack(pady=(10, 5))

        # 输入和按钮行
        input_frame = ctk.CTkFrame(clear_frame)
        input_frame.pack(fill="x", padx=10, pady=5)

        # 代币符号输入
        token_label = ctk.CTkLabel(input_frame, text="代币符号:",
                                  font=self.font_normal)
        token_label.pack(side="left", padx=5)

        self.clear_token_entry = ctk.CTkEntry(
            input_frame,
            placeholder_text="例如: NUMI",
            width=150,
            font=self.font_normal
        )
        self.clear_token_entry.pack(side="left", padx=5)

        # 清仓按钮
        self.clear_position_btn = ctk.CTkButton(
            input_frame,
            text="清仓选中用户的该代币",
            command=self.clear_selected_users_position,
            font=self.font_normal,
            fg_color=COLORS["danger"],
            hover_color="#CC0000",
            width=180,
            height=35
        )
        self.clear_position_btn.pack(side="left", padx=5)

        # 进度条
        self.clear_progress = ctk.CTkProgressBar(input_frame)
        self.clear_progress.pack(side="right", padx=5, fill="x", expand=True)
        self.clear_progress.set(0)

        # 状态标签
        self.clear_status_label = ctk.CTkLabel(clear_frame, text="",
                                              font=self.font_normal)
        self.clear_status_label.pack(pady=2)

    def create_balance_query_section(self):
        """创建查询余额功能区域"""
        balance_frame = ctk.CTkFrame(self.main_frame)
        balance_frame.pack(fill="x", padx=10, pady=10)

        # 标题
        balance_title = ctk.CTkLabel(balance_frame, text="💰 查询账户余额",
                                    font=self.font_large)
        balance_title.pack(pady=(10, 5))

        # 按钮和进度条行
        button_frame = ctk.CTkFrame(balance_frame)
        button_frame.pack(fill="x", padx=10, pady=5)

        # 查询余额按钮
        self.query_balance_btn = ctk.CTkButton(
            button_frame,
            text="📊 查询选中用户余额",
            command=self.query_selected_users_balance,
            font=self.font_normal,
            fg_color="#2196F3",
            hover_color="#1976D2",
            width=180,
            height=35
        )
        self.query_balance_btn.pack(side="left", padx=5)

        # 进度条
        self.balance_progress = ctk.CTkProgressBar(button_frame)
        self.balance_progress.pack(side="right", padx=5, fill="x", expand=True)
        self.balance_progress.set(0)

        # 状态标签
        self.balance_status_label = ctk.CTkLabel(balance_frame, text="",
                                                font=self.font_normal)
        self.balance_status_label.pack(pady=2)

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
        self.wear_result_text = ctk.CTkTextbox(wear_frame, height=200, font=("Courier New", 12))
        self.wear_result_text.pack(fill="x", padx=10, pady=5)

    def query_selected_users_wear(self):
        """查询选中用户的磨损数据"""
        if not self.selected_users:
            messagebox.showwarning("提示", "请先选择要查询的用户")
            return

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
            total = len(self.selected_users)
            completed = 0

            for username in self.selected_users:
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

    def create_futures_account_section(self):
        """创建开通合约账户功能区域"""
        futures_frame = ctk.CTkFrame(self.main_frame)
        futures_frame.pack(fill="x", padx=10, pady=10)

        # 标题
        futures_title = ctk.CTkLabel(futures_frame, text="🚀 开通合约账户",
                                    font=self.font_large)
        futures_title.pack(pady=(10, 5))

        # 按钮和进度条行
        button_frame = ctk.CTkFrame(futures_frame)
        button_frame.pack(fill="x", padx=10, pady=5)

        # 开通合约按钮
        self.open_futures_btn = ctk.CTkButton(
            button_frame,
            text="🔓 开通选中用户合约",
            command=self.open_selected_users_futures,
            font=self.font_normal,
            fg_color="#FF9800",
            hover_color="#F57C00",
            width=180,
            height=35
        )
        self.open_futures_btn.pack(side="left", padx=5)

        # 进度条
        self.futures_progress = ctk.CTkProgressBar(button_frame)
        self.futures_progress.pack(side="right", padx=5, fill="x", expand=True)
        self.futures_progress.set(0)

        # 状态标签
        self.futures_status_label = ctk.CTkLabel(futures_frame, text="",
                                                font=self.font_normal)
        self.futures_status_label.pack(pady=2)

    def create_phone_verify_test_section(self):
        """创建测试手机验证功能区域"""
        phone_verify_frame = ctk.CTkFrame(self.main_frame)
        phone_verify_frame.pack(fill="x", padx=10, pady=10)

        # 标题
        phone_verify_title = ctk.CTkLabel(phone_verify_frame, text="📱 测试手机验证",
                                         font=self.font_large)
        phone_verify_title.pack(pady=(10, 5))

        # 说明文本
        desc_label = ctk.CTkLabel(
            phone_verify_frame,
            text="通过真实买入触发安全验证弹窗，自动点击手机验证并获取二维码",
            font=self.font_small,
            text_color="gray"
        )
        desc_label.pack(pady=2)

        # 输入和按钮行
        input_frame = ctk.CTkFrame(phone_verify_frame)
        input_frame.pack(fill="x", padx=10, pady=5)

        # 代币符号输入
        symbol_label = ctk.CTkLabel(input_frame, text="代币符号:",
                                    font=self.font_normal)
        symbol_label.pack(side="left", padx=5)

        self.phone_verify_symbol_entry = ctk.CTkEntry(
            input_frame,
            placeholder_text="例如: ZENT",
            width=100,
            font=self.font_normal
        )
        self.phone_verify_symbol_entry.insert(0, "ZENT")
        self.phone_verify_symbol_entry.pack(side="left", padx=5)

        # 买入金额输入
        amount_label = ctk.CTkLabel(input_frame, text="买入金额(USDT):",
                                   font=self.font_normal)
        amount_label.pack(side="left", padx=5)

        self.phone_verify_amount_entry = ctk.CTkEntry(
            input_frame,
            placeholder_text="例如: 1",
            width=100,
            font=self.font_normal
        )
        self.phone_verify_amount_entry.insert(0, "1")
        self.phone_verify_amount_entry.pack(side="left", padx=5)

        # 测试按钮
        self.test_phone_verify_btn = ctk.CTkButton(
            input_frame,
            text="🔬 测试手机验证",
            command=self.test_phone_verify,
            font=self.font_normal,
            fg_color="#9C27B0",
            hover_color="#7B1FA2",
            width=150,
            height=35
        )
        self.test_phone_verify_btn.pack(side="left", padx=5)

        # 刷新二维码按钮
        self.refresh_qr_btn = ctk.CTkButton(
            input_frame,
            text="🔄 刷新二维码",
            command=self.test_phone_verify,  # 复用同一个函数
            font=self.font_normal,
            fg_color="#FF9800",
            hover_color="#F57C00",
            width=130,
            height=35
        )
        self.refresh_qr_btn.pack(side="left", padx=5)

        # 状态标签
        self.phone_verify_status_label = ctk.CTkLabel(phone_verify_frame, text="",
                                                     font=self.font_normal)
        self.phone_verify_status_label.pack(pady=2)

    def create_spot_account_section(self):
        """创建开通现货账户功能区域"""
        spot_frame = ctk.CTkFrame(self.main_frame)
        spot_frame.pack(fill="x", padx=10, pady=10)

        # 标题
        spot_title = ctk.CTkLabel(spot_frame, text="💰 开通现货交易",
                                    font=self.font_large)
        spot_title.pack(pady=(10, 5))

        # 按钮和进度条行
        button_frame = ctk.CTkFrame(spot_frame)
        button_frame.pack(fill="x", padx=10, pady=5)

        # 开通现货按钮
        self.open_spot_btn = ctk.CTkButton(
            button_frame,
            text="💎 开通选中用户现货",
            command=self.open_selected_users_spot,
            font=self.font_normal,
            fg_color="#9C27B0",
            hover_color="#7B1FA2",
            width=180,
            height=35
        )
        self.open_spot_btn.pack(side="left", padx=5)

        # 进度条
        self.spot_progress = ctk.CTkProgressBar(button_frame)
        self.spot_progress.pack(side="right", padx=5, fill="x", expand=True)
        self.spot_progress.set(0)

        # 状态标签
        self.spot_status_label = ctk.CTkLabel(spot_frame, text="",
                                                font=self.font_normal)
        self.spot_status_label.pack(pady=2)

    def create_transfer_section(self):
        """创建资金划转功能区域"""
        transfer_frame = ctk.CTkFrame(self.main_frame)
        transfer_frame.pack(fill="x", padx=10, pady=10)

        # 标题
        transfer_title = ctk.CTkLabel(transfer_frame, text="💸 资金划转",
                                    font=self.font_large)
        transfer_title.pack(pady=(10, 5))

        # 划转配置行
        config_frame = ctk.CTkFrame(transfer_frame)
        config_frame.pack(fill="x", padx=10, pady=5)

        # 划转类型选择
        type_label = ctk.CTkLabel(config_frame, text="划转类型:",
                                 font=self.font_normal)
        type_label.pack(side="left", padx=5)

        self.transfer_type_var = tk.StringVar(value="CARD_FUTURE")

        card_radio = ctk.CTkRadioButton(
            config_frame,
            text="资金 → 合约",
            variable=self.transfer_type_var,
            value="CARD_FUTURE",
            font=self.font_normal
        )
        card_radio.pack(side="left", padx=5)

        main_radio = ctk.CTkRadioButton(
            config_frame,
            text="现货 → 合约",
            variable=self.transfer_type_var,
            value="MAIN_FUTURE",
            font=self.font_normal
        )
        main_radio.pack(side="left", padx=5)

        main_card_radio = ctk.CTkRadioButton(
            config_frame,
            text="现货 → 资金",
            variable=self.transfer_type_var,
            value="MAIN_CARD",
            font=self.font_normal
        )
        main_card_radio.pack(side="left", padx=5)

        future_card_radio = ctk.CTkRadioButton(
            config_frame,
            text="合约 → 资金",
            variable=self.transfer_type_var,
            value="FUTURE_CARD",
            font=self.font_normal
        )
        future_card_radio.pack(side="left", padx=5)

        card_main_radio = ctk.CTkRadioButton(
            config_frame,
            text="资金 → 现货",
            variable=self.transfer_type_var,
            value="CARD_MAIN",
            font=self.font_normal
        )
        card_main_radio.pack(side="left", padx=5)

        future_main_radio = ctk.CTkRadioButton(
            config_frame,
            text="合约 → 现货",
            variable=self.transfer_type_var,
            value="FUTURE_MAIN",
            font=self.font_normal
        )
        future_main_radio.pack(side="left", padx=5)

        # 金额输入
        amount_label = ctk.CTkLabel(config_frame, text="金额(USDT):",
                                   font=self.font_normal)
        amount_label.pack(side="left", padx=(20, 5))

        self.transfer_amount_entry = ctk.CTkEntry(
            config_frame,
            placeholder_text="例如: 10",
            width=120,
            font=self.font_normal
        )
        self.transfer_amount_entry.pack(side="left", padx=5)

        # 按钮和进度条行
        button_frame = ctk.CTkFrame(transfer_frame)
        button_frame.pack(fill="x", padx=10, pady=5)

        # 划转按钮
        self.transfer_btn = ctk.CTkButton(
            button_frame,
            text="💰 开始划转",
            command=self.transfer_selected_users,
            font=self.font_normal,
            fg_color="#4CAF50",
            hover_color="#45A049",
            width=180,
            height=35
        )
        self.transfer_btn.pack(side="left", padx=5)

        # 进度条
        self.transfer_progress = ctk.CTkProgressBar(button_frame)
        self.transfer_progress.pack(side="right", padx=5, fill="x", expand=True)
        self.transfer_progress.set(0)

        # 状态标签
        self.transfer_status_label = ctk.CTkLabel(transfer_frame, text="",
                                                 font=self.font_normal)
        self.transfer_status_label.pack(pady=2)

    def create_futures_trading_section(self):
        """创建合约交易功能区域"""
        futures_frame = ctk.CTkFrame(self.main_frame)
        futures_frame.pack(fill="x", padx=10, pady=10)

        # 标题
        futures_title = ctk.CTkLabel(futures_frame, text="📈 合约交易",
                                    font=self.font_large)
        futures_title.pack(pady=(10, 5))

        # 交易配置行1：交易对和方向
        config_frame1 = ctk.CTkFrame(futures_frame)
        config_frame1.pack(fill="x", padx=10, pady=5)

        # 交易对输入
        symbol_label = ctk.CTkLabel(config_frame1, text="交易对:",
                                   font=self.font_normal)
        symbol_label.pack(side="left", padx=5)

        self.futures_symbol_entry = ctk.CTkEntry(
            config_frame1,
            placeholder_text="例如: BTCUSDT",
            width=150,
            font=self.font_normal
        )
        self.futures_symbol_entry.pack(side="left", padx=5)

        # 方向选择
        direction_label = ctk.CTkLabel(config_frame1, text="方向:",
                                      font=self.font_normal)
        direction_label.pack(side="left", padx=(20, 5))

        self.futures_direction_var = tk.StringVar(value="LONG")

        long_radio = ctk.CTkRadioButton(
            config_frame1,
            text="做多 (LONG)",
            variable=self.futures_direction_var,
            value="LONG",
            font=self.font_normal
        )
        long_radio.pack(side="left", padx=5)

        short_radio = ctk.CTkRadioButton(
            config_frame1,
            text="做空 (SHORT)",
            variable=self.futures_direction_var,
            value="SHORT",
            font=self.font_normal
        )
        short_radio.pack(side="left", padx=5)

        # 交易配置行2：金额
        config_frame2 = ctk.CTkFrame(futures_frame)
        config_frame2.pack(fill="x", padx=10, pady=5)

        # 金额输入
        amount_label = ctk.CTkLabel(config_frame2, text="金额(USDT):",
                                   font=self.font_normal)
        amount_label.pack(side="left", padx=5)

        self.futures_amount_entry = ctk.CTkEntry(
            config_frame2,
            placeholder_text="例如: 10",
            width=150,
            font=self.font_normal
        )
        self.futures_amount_entry.pack(side="left", padx=5)

        # 按钮和进度条行
        button_frame = ctk.CTkFrame(futures_frame)
        button_frame.pack(fill="x", padx=10, pady=5)

        # 开仓按钮
        self.open_position_btn = ctk.CTkButton(
            button_frame,
            text="📈 开仓",
            command=self.open_position_selected_users,
            font=self.font_normal,
            fg_color="#2196F3",
            hover_color="#1976D2",
            width=120,
            height=35
        )
        self.open_position_btn.pack(side="left", padx=5)

        # 平仓按钮
        self.close_position_btn = ctk.CTkButton(
            button_frame,
            text="📉 平仓",
            command=self.close_position_selected_users,
            font=self.font_normal,
            fg_color="#FF5722",
            hover_color="#E64A19",
            width=120,
            height=35
        )
        self.close_position_btn.pack(side="left", padx=5)

        # 进度条
        self.futures_progress = ctk.CTkProgressBar(button_frame)
        self.futures_progress.pack(side="right", padx=5, fill="x", expand=True)
        self.futures_progress.set(0)

        # 状态标签
        self.futures_status_label = ctk.CTkLabel(futures_frame, text="",
                                                font=self.font_normal)
        self.futures_status_label.pack(pady=2)

    def create_spot_trading_section(self):
        """创建现货交易功能区域"""
        spot_frame = ctk.CTkFrame(self.main_frame)
        spot_frame.pack(fill="x", padx=10, pady=10)

        # 标题
        spot_title = ctk.CTkLabel(spot_frame, text="💰 现货交易",
                                 font=self.font_large)
        spot_title.pack(pady=(10, 5))

        # 交易配置行：交易对
        config_frame = ctk.CTkFrame(spot_frame)
        config_frame.pack(fill="x", padx=10, pady=5)

        # 交易对输入
        symbol_label = ctk.CTkLabel(config_frame, text="交易对:",
                                   font=self.font_normal)
        symbol_label.pack(side="left", padx=5)

        self.spot_symbol_entry = ctk.CTkEntry(
            config_frame,
            placeholder_text="例如: BNB_USDT",
            width=150,
            font=self.font_normal
        )
        self.spot_symbol_entry.pack(side="left", padx=5)

        # 金额输入（用于买入）
        amount_label = ctk.CTkLabel(config_frame, text="买入金额(USDT):",
                                   font=self.font_normal)
        amount_label.pack(side="left", padx=(20, 5))

        self.spot_amount_entry = ctk.CTkEntry(
            config_frame,
            placeholder_text="例如: 10",
            width=120,
            font=self.font_normal
        )
        self.spot_amount_entry.pack(side="left", padx=5)

        # 按钮和进度条行
        button_frame = ctk.CTkFrame(spot_frame)
        button_frame.pack(fill="x", padx=10, pady=5)

        # 买入按钮
        self.buy_spot_btn = ctk.CTkButton(
            button_frame,
            text="💵 买入",
            command=self.buy_spot_selected_users,
            font=self.font_normal,
            fg_color="#4CAF50",
            hover_color="#45A049",
            width=120,
            height=35
        )
        self.buy_spot_btn.pack(side="left", padx=5)

        # 卖出按钮
        self.sell_spot_btn = ctk.CTkButton(
            button_frame,
            text="💸 卖出",
            command=self.sell_spot_selected_users,
            font=self.font_normal,
            fg_color="#FF5722",
            hover_color="#E64A19",
            width=120,
            height=35
        )
        self.sell_spot_btn.pack(side="left", padx=5)

        # 进度条
        self.spot_progress = ctk.CTkProgressBar(button_frame)
        self.spot_progress.pack(side="right", padx=5, fill="x", expand=True)
        self.spot_progress.set(0)

        # 状态标签
        self.spot_status_label = ctk.CTkLabel(spot_frame, text="",
                                             font=self.font_normal)
        self.spot_status_label.pack(pady=2)

    def create_query_section(self):
        """创建查询功能区域"""
        query_frame = ctk.CTkFrame(self.main_frame)
        query_frame.pack(fill="x", padx=10, pady=10)

        # 标题
        query_title = ctk.CTkLabel(query_frame, text="🔍 账户查询",
                                   font=self.font_large)
        query_title.pack(pady=(10, 5))

        # 按钮行
        button_frame = ctk.CTkFrame(query_frame)
        button_frame.pack(fill="x", padx=10, pady=5)

        # 查询余额按钮
        self.query_balance_btn = ctk.CTkButton(
            button_frame,
            text="💰 查询余额",
            command=self.query_balance_selected_users,
            font=self.font_normal,
            fg_color="#2196F3",
            hover_color="#1976D2",
            width=150,
            height=35
        )
        self.query_balance_btn.pack(side="left", padx=5)

        # 查询合约持仓按钮
        self.query_positions_btn = ctk.CTkButton(
            button_frame,
            text="📊 查询合约持仓",
            command=self.query_positions_selected_users,
            font=self.font_normal,
            fg_color="#9C27B0",
            hover_color="#7B1FA2",
            width=150,
            height=35
        )
        self.query_positions_btn.pack(side="left", padx=5)

        # 查询现货持仓按钮
        self.query_spot_holdings_btn = ctk.CTkButton(
            button_frame,
            text="💎 查询现货持仓",
            command=self.query_spot_holdings_selected_users,
            font=self.font_normal,
            fg_color="#FF9800",
            hover_color="#F57C00",
            width=150,
            height=35
        )
        self.query_spot_holdings_btn.pack(side="left", padx=5)

        # 进度条
        self.query_progress = ctk.CTkProgressBar(button_frame)
        self.query_progress.pack(side="right", padx=5, fill="x", expand=True)
        self.query_progress.set(0)

        # 状态标签
        self.query_status_label = ctk.CTkLabel(query_frame, text="",
                                              font=self.font_normal)
        self.query_status_label.pack(pady=2)

    def create_square_browsing_section(self):
        """创建广场刷活跃度功能区域"""
        square_frame = ctk.CTkFrame(self.main_frame)
        square_frame.pack(fill="x", padx=10, pady=10)

        # 标题
        square_title = ctk.CTkLabel(square_frame, text="🎪 广场刷活跃度",
                                   font=self.font_large)
        square_title.pack(pady=(10, 5))

        # 配置行1：比例控制
        ratio_frame = ctk.CTkFrame(square_frame)
        ratio_frame.pack(fill="x", padx=10, pady=5)

        # 点赞比例
        like_label = ctk.CTkLabel(ratio_frame, text="点赞率(%):",
                                 font=self.font_normal)
        like_label.pack(side="left", padx=5)

        self.like_ratio_slider = ctk.CTkSlider(
            ratio_frame,
            from_=0,
            to=100,
            number_of_steps=100,
            width=150
        )
        self.like_ratio_slider.set(30)  # 默认30%
        self.like_ratio_slider.pack(side="left", padx=5)

        self.like_ratio_label = ctk.CTkLabel(ratio_frame, text="30%",
                                            font=self.font_normal, width=40)
        self.like_ratio_label.pack(side="left", padx=2)
        self.like_ratio_slider.configure(command=lambda v: self.like_ratio_label.configure(text=f"{int(v)}%"))

        # 关注比例
        follow_label = ctk.CTkLabel(ratio_frame, text="关注率(%):",
                                   font=self.font_normal)
        follow_label.pack(side="left", padx=(20, 5))

        self.follow_ratio_slider = ctk.CTkSlider(
            ratio_frame,
            from_=0,
            to=100,
            number_of_steps=100,
            width=150
        )
        self.follow_ratio_slider.set(20)  # 默认20%
        self.follow_ratio_slider.pack(side="left", padx=5)

        self.follow_ratio_label = ctk.CTkLabel(ratio_frame, text="20%",
                                              font=self.font_normal, width=40)
        self.follow_ratio_label.pack(side="left", padx=2)
        self.follow_ratio_slider.configure(command=lambda v: self.follow_ratio_label.configure(text=f"{int(v)}%"))

        # 配置行2：查看比例和帖子数
        config_frame = ctk.CTkFrame(square_frame)
        config_frame.pack(fill="x", padx=10, pady=5)

        # 查看比例
        view_label = ctk.CTkLabel(config_frame, text="查看率(%):",
                                 font=self.font_normal)
        view_label.pack(side="left", padx=5)

        self.view_ratio_slider = ctk.CTkSlider(
            config_frame,
            from_=0,
            to=100,
            number_of_steps=100,
            width=150
        )
        self.view_ratio_slider.set(50)  # 默认50%
        self.view_ratio_slider.pack(side="left", padx=5)

        self.view_ratio_label = ctk.CTkLabel(config_frame, text="50%",
                                            font=self.font_normal, width=40)
        self.view_ratio_label.pack(side="left", padx=2)
        self.view_ratio_slider.configure(command=lambda v: self.view_ratio_label.configure(text=f"{int(v)}%"))

        # 帖子数量
        posts_label = ctk.CTkLabel(config_frame, text="浏览帖子数:",
                                  font=self.font_normal)
        posts_label.pack(side="left", padx=(20, 5))

        self.num_posts_entry = ctk.CTkEntry(
            config_frame,
            placeholder_text="例如: 20",
            width=100,
            font=self.font_normal
        )
        self.num_posts_entry.insert(0, "20")  # 默认20个帖子
        self.num_posts_entry.pack(side="left", padx=5)

        # 按钮和进度条行
        button_frame = ctk.CTkFrame(square_frame)
        button_frame.pack(fill="x", padx=10, pady=5)

        # 开始刷广场按钮
        self.browse_square_btn = ctk.CTkButton(
            button_frame,
            text="🎪 开始刷广场",
            command=self.browse_square_selected_users,
            font=self.font_normal,
            fg_color="#9C27B0",
            hover_color="#7B1FA2",
            width=150,
            height=35
        )
        self.browse_square_btn.pack(side="left", padx=5)

        # 进度条
        self.square_progress = ctk.CTkProgressBar(button_frame)
        self.square_progress.pack(side="right", padx=5, fill="x", expand=True)
        self.square_progress.set(0)

        # 状态标签
        self.square_status_label = ctk.CTkLabel(square_frame, text="",
                                               font=self.font_normal)
        self.square_status_label.pack(pady=2)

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

    # ==================== 事件处理方法 ====================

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
        """加载用户列表 - 只显示Web模式的用户"""
        try:
            # 重新加载部署模式配置（确保获取最新的用户列表）
            self.mode_manager.reload_modes()

            # 清空现有列表
            for item in self.user_tree.get_children():
                self.user_tree.delete(item)

            # 获取所有Web模式用户
            web_users = self.mode_manager.get_all_web_users()

            if not web_users:
                logger.warning("暂无Web模式用户")
                self.update_selected_count()
                return

            # 应用筛选
            if self.username_filter_keyword:
                web_users = [u for u in web_users if self.username_filter_keyword.lower() in u.lower()]

            # 添加到树形视图
            for username in sorted(web_users):
                # 获取用户状态
                is_checked = self.user_checked.get(username, False) or username in self.persistent_selected_users

                # 初始化目标交易量（如果不存在则设置默认值）
                if username not in self.user_targets:
                    self.user_targets[username] = 16400.0
                target = self.user_targets[username]

                progress_info = self.user_progress.get(username, {"current": 0, "status": "未开始"})

                if self.trading_mode == "unified":
                    # 统一模式：显示目标交易量和进度
                    values = (
                        username,
                        f"{target:.2f} USDT",
                        f"{progress_info['current']:.2f} USDT",
                        progress_info['status']
                    )
                else:
                    # 独立模式：显示币种、数量、目标等
                    user_config = self.user_configs.get(username, {})
                    symbol = user_config.get('symbol', 'ZENT')
                    quantity = user_config.get('quantity', 100)
                    values = (
                        username,
                        symbol,
                        f"{quantity}",
                        f"{target:.2f}",
                        f"{progress_info['current']:.2f}",
                        progress_info['status']
                    )

                # 插入行
                item_id = self.user_tree.insert("", "end", text="☑" if is_checked else "☐", values=values)

            self.update_selected_count()
            logger.info(f"加载了 {len(web_users)} 个Web模式用户")

        except Exception as e:
            logger.error(f"加载用户列表失败: {e}")
            messagebox.showerror("错误", f"加载用户列表失败:\n{e}")

    def cleanup_orphaned_users(self):
        """清理已删除但仍在web交易列表中的用户"""
        try:
            # 确认操作
            result = messagebox.askyesno(
                "确认清理",
                "此操作将删除所有账户文件不存在的Web用户配置。\n\n是否继续？"
            )

            if not result:
                return

            # 获取所有Web模式用户
            web_users = self.mode_manager.get_all_web_users()

            if not web_users:
                messagebox.showinfo("提示", "当前没有Web模式用户")
                return

            # 重新加载用户管理器，确保获取最新的用户列表
            self.user_manager.reload_users()

            # 找出失效的用户（账户文件不存在的用户）
            orphaned_users = []
            for username in web_users:
                if not self.user_manager.user_exists(username):
                    orphaned_users.append(username)

            if not orphaned_users:
                messagebox.showinfo("提示", "没有发现失效的用户")
                return

            # 显示待删除的用户列表，让用户确认
            orphaned_list = "\n".join(orphaned_users)
            confirm_msg = f"发现以下 {len(orphaned_users)} 个失效用户:\n\n{orphaned_list}\n\n是否删除这些用户的Web配置？"

            final_confirm = messagebox.askyesno("确认删除", confirm_msg)
            if not final_confirm:
                return

            # 删除失效用户的部署模式配置
            deleted_count = 0
            for username in orphaned_users:
                try:
                    self.mode_manager.clear_mode(username)
                    deleted_count += 1
                    logger.info(f"已删除失效用户的Web配置: {username}")
                except Exception as e:
                    logger.error(f"删除用户 {username} 的配置失败: {e}")

            # 刷新用户列表
            self.load_users()

            # 显示结果
            messagebox.showinfo(
                "清理完成",
                f"成功清理了 {deleted_count} 个失效用户的Web配置"
            )
            logger.info(f"清理失效用户完成，共删除 {deleted_count} 个用户配置")

        except Exception as e:
            logger.error(f"清理失效用户失败: {e}")
            import traceback
            traceback.print_exc()
            messagebox.showerror("错误", f"清理失败:\n{e}")

    def on_user_tree_click(self, event):
        """处理树形视图点击事件 - 切换选中状态"""
        region = self.user_tree.identify("region", event.x, event.y)
        if region == "tree":
            item = self.user_tree.identify_row(event.y)
            if item:
                # 切换选中状态
                current_text = self.user_tree.item(item, "text")
                new_text = "☐" if current_text == "☑" else "☑"
                self.user_tree.item(item, text=new_text)

                # 更新user_checked
                username = self.user_tree.item(item, "values")[0]
                self.user_checked[username] = (new_text == "☑")

                # 更新persistent_selected_users
                if new_text == "☑":
                    self.persistent_selected_users.add(username)
                else:
                    self.persistent_selected_users.discard(username)

                self.update_selected_count()

    def on_user_tree_double_click(self, event):
        """处理双击事件 - 编辑目标交易量"""
        region = self.user_tree.identify("region", event.x, event.y)
        column = self.user_tree.identify_column(event.x)

        if region == "cell":
            item = self.user_tree.identify_row(event.y)
            if item:
                username = self.user_tree.item(item, "values")[0]

                # 双击目标列时编辑目标交易量
                if (self.trading_mode == "unified" and column == "#2") or \
                   (self.trading_mode == "independent" and column == "#4"):
                    self.edit_user_target(username)

    def edit_user_target(self, username):
        """编辑单个用户的目标交易量"""
        current_target = self.user_targets.get(username, 16400.0)

        dialog = ctk.CTkInputDialog(
            text=f"设置 {username} 的目标交易量 (当前: {current_target}):",
            title="编辑目标交易量"
        )

        new_value = dialog.get_input()
        if new_value:
            try:
                target = float(new_value)
                self.user_targets[username] = target
                logger.info(f"用户 {username} 目标交易量设置为: {target}")

                # 刷新显示
                self.refresh_user_display()
            except ValueError:
                messagebox.showerror("错误", "请输入有效的数字")

    def apply_user_filter(self):
        """应用用户筛选"""
        self.username_filter_keyword = self.username_filter_entry.get().strip()
        self.load_users()
        logger.info(f"应用筛选: {self.username_filter_keyword}")

    def clear_user_filter(self):
        """清除用户筛选"""
        self.username_filter_keyword = ""
        self.username_filter_entry.delete(0, tk.END)
        self.load_users()
        logger.info("已清除筛选")

    def select_all_users(self):
        """全选用户"""
        for item in self.user_tree.get_children():
            self.user_tree.item(item, text="☑")
            username = self.user_tree.item(item, "values")[0]
            self.user_checked[username] = True
            self.persistent_selected_users.add(username)

        self.update_selected_count()

    def deselect_all_users(self):
        """全不选用户"""
        for item in self.user_tree.get_children():
            self.user_tree.item(item, text="☐")
            username = self.user_tree.item(item, "values")[0]
            self.user_checked[username] = False
            self.persistent_selected_users.discard(username)

        self.update_selected_count()

    def import_user_list(self):
        """导入用户列表文件"""
        try:
            from tkinter import filedialog
            import os
            import re

            # 打开文件选择对话框
            file_path = filedialog.askopenfilename(
                title="选择用户列表文件",
                initialdir=os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "交易量记录"),
                filetypes=[
                    ("文本文件", "*.txt"),
                    ("所有文件", "*.*")
                ]
            )

            if not file_path:
                return

            # 解析文件
            user_data = self.parse_user_volume_file(file_path)
            if not user_data:
                messagebox.showwarning("提示", "文件中未找到有效的用户数据")
                return

            # 显示导入对话框
            self.show_import_dialog(user_data)

        except Exception as e:
            logger.error(f"导入用户列表失败: {e}")
            import traceback
            traceback.print_exc()
            messagebox.showerror("错误", f"导入失败:\n{e}")

    def parse_user_volume_file(self, file_path: str):
        """解析用户交易量文件（支持两种格式）"""
        import re

        user_data = []
        target_volume = 16400.0  # 默认目标交易量
        current_username = None
        current_volume = 0.0

        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                lines = f.readlines()

            # 先尝试从文件头提取目标交易量
            for line in lines[:10]:
                if '不足' in line or '筛选条件' in line:
                    match = re.search(r'[<不足]\s*(\d+(?:\.\d+)?)', line)
                    if match:
                        target_volume = float(match.group(1))
                        logger.info(f"从文件头提取目标交易量: {target_volume}")
                        break

            # 解析用户名和交易量
            i = 0
            while i < len(lines):
                line = lines[i].strip()

                # 跳过空行和分隔线
                if not line or line.startswith('='):
                    i += 1
                    continue

                # 格式1：旧格式（# 交易量: 0.00 USDT）
                if line.startswith('#'):
                    if current_username and '交易量' in line:
                        # 解析交易量：# 交易量: 0.00 USDT, 批次: 1
                        match = re.search(r'交易量[：:]\s*(\d+(?:\.\d+)?)\s*USDT', line)
                        if match:
                            current_volume = float(match.group(1))
                            missing_volume = target_volume - current_volume

                            # 保存用户数据
                            user_data.append({
                                'username': current_username,
                                'current_volume': current_volume,
                                'target_volume': target_volume,
                                'need_volume': max(0, missing_volume)
                            })
                            logger.info(f"解析用户 {current_username}: 当前 {current_volume}, 还差 {max(0, missing_volume)}")

                            # 重置
                            current_username = None
                            current_volume = 0.0
                    i += 1
                    continue

                # 格式2：新格式（1. 赵总 \n   当前交易量: 0.00 USDT）
                # 检查是否是 "序号. 用户名" 格式
                numbered_match = re.match(r'^\d+\.\s+(.+)$', line)
                if numbered_match:
                    username = numbered_match.group(1).strip()

                    # 读取下一行查找当前交易量
                    if i + 1 < len(lines):
                        next_line = lines[i + 1].strip()
                        volume_match = re.search(r'当前交易量[：:]\s*(\d+(?:\.\d+)?)\s*USDT', next_line)
                        if volume_match:
                            current_volume = float(volume_match.group(1))

                            # 读取下下一行查找还差多少（可选）
                            missing_volume = target_volume - current_volume
                            if i + 2 < len(lines):
                                distance_line = lines[i + 2].strip()
                                distance_match = re.search(r'还差\s*(\d+(?:\.\d+)?)\s*USDT', distance_line)
                                if distance_match:
                                    missing_volume = float(distance_match.group(1))

                            # 保存用户数据
                            user_data.append({
                                'username': username,
                                'current_volume': current_volume,
                                'target_volume': target_volume,
                                'need_volume': max(0, missing_volume)
                            })
                            logger.info(f"解析用户 {username}: 当前 {current_volume}, 还差 {missing_volume}")

                    i += 1
                    continue

                # 格式1：如果不包含"交易量"等关键字，说明是用户名
                if '交易量' not in line and '批次' not in line and not line.startswith('【'):
                    current_username = line

                i += 1

            logger.info(f"解析文件成功，找到 {len(user_data)} 个用户")
            return user_data

        except Exception as e:
            logger.error(f"解析文件失败: {e}")
            raise

    def show_import_dialog(self, user_data: list):
        """显示导入对话框，让用户勾选需要的用户"""
        import tkinter as tk

        dialog = ctk.CTkToplevel(self.parent)
        dialog.title("导入交易量数据")
        dialog.geometry("800x600")
        dialog.transient(self.parent)
        dialog.grab_set()

        # 标题
        title_label = ctk.CTkLabel(
            dialog,
            text=f"📂 找到 {len(user_data)} 个用户",
            font=ctk.CTkFont(size=16, weight="bold")
        )
        title_label.pack(pady=10)

        info_label = ctk.CTkLabel(
            dialog,
            text="勾选需要设置的用户，将自动填入「缺少的交易量」",
            font=ctk.CTkFont(size=12),
            text_color="gray"
        )
        info_label.pack(pady=5)

        # 创建用户列表框架
        list_frame = ctk.CTkScrollableFrame(dialog)
        list_frame.pack(fill="both", expand=True, padx=20, pady=10)

        # 存储复选框变量
        check_vars = {}

        # 获取树形视图中所有用户名
        tree_usernames = set()
        for item in self.user_tree.get_children():
            tree_usernames.add(self.user_tree.item(item, "values")[0])

        # 创建用户复选框列表
        for data in user_data:
            username = data['username']
            current_vol = data['current_volume']
            need_vol = data['need_volume']

            # 检查用户是否在树形视图中
            exists = username in tree_usernames

            user_frame = ctk.CTkFrame(list_frame)
            user_frame.pack(fill="x", pady=2)

            # 复选框
            var = tk.BooleanVar(value=exists)  # 默认勾选存在的用户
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
                text_color="#ff6b6b" if need_vol > 10000 else "#ffa500",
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
                    text_color="#ff6b6b"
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

            logger.info("="*60)
            logger.info("开始导入用户")
            logger.info("="*60)

            # 获取树形视图中所有用户名（去掉emoji前缀）
            tree_usernames = set()
            for item in self.user_tree.get_children():
                username = self.user_tree.item(item, "values")[0]
                # 去掉可能的👤前缀（监控更新时会加上）
                username = username.replace("👤 ", "").strip()
                tree_usernames.add(username)

            logger.info(f"树形视图中有 {len(tree_usernames)} 个用户")
            logger.info(f"树形视图中的前10个用户: {list(tree_usernames)[:10]}")
            logger.info(f"准备导入 {len(user_data)} 个用户")
            logger.info(f"文件中的用户: {[d['username'] for d in user_data]}")

            for data in user_data:
                username = data['username']
                need_vol = data['need_volume']
                current_vol = data['current_volume']

                logger.info(f"\n处理用户: {username}")
                logger.info(f"  用户名长度: {len(username)}")
                logger.info(f"  用户名编码: {username.encode('utf-8')}")
                logger.info(f"  当前交易量: {current_vol:.2f} USDT")
                logger.info(f"  需要交易量: {need_vol:.2f} USDT")
                logger.info(f"  是否勾选: {check_vars[username].get()}")
                logger.info(f"  是否在树中: {username in tree_usernames}")

                # 尝试模糊匹配
                for tree_user in tree_usernames:
                    if username in tree_user or tree_user in username:
                        logger.info(f"  可能匹配的树用户: [{tree_user}] (len={len(tree_user)})")
                        logger.info(f"  树用户编码: {tree_user.encode('utf-8')}")
                        break

                if check_vars[username].get():
                    # 检查用户是否在树形视图中
                    if username in tree_usernames:
                        # 设置目标交易量（在刷新之前）
                        old_target = self.user_targets.get(username, None)
                        self.user_targets[username] = need_vol
                        logger.info(f"  ✅ 已设置目标: {old_target} -> {need_vol:.2f} USDT")

                        # 验证设置成功
                        actual_target = self.user_targets.get(username)
                        logger.info(f"  验证目标值: {actual_target:.2f} USDT")

                        # 勾选用户
                        self.user_checked[username] = True
                        self.persistent_selected_users.add(username)

                        # 刷新单个用户显示
                        logger.info(f"  调用 refresh_user_in_tree...")
                        self.refresh_user_in_tree(username)

                        count += 1
                    else:
                        not_exist_count += 1
                        logger.warning(f"  ❌ 用户不在树形视图中")

            # 更新选中数量
            self.update_selected_count()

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
            fg_color="#28a745",
            width=150
        )
        confirm_btn.pack(side="right", padx=5)

        cancel_btn = ctk.CTkButton(
            btn_frame,
            text="✗ 取消",
            command=dialog.destroy,
            fg_color="#dc3545",
            width=100
        )
        cancel_btn.pack(side="right", padx=5)

    def refresh_user_in_tree(self, username: str):
        """刷新树中某个用户的显示"""
        for item in self.user_tree.get_children():
            item_username = self.user_tree.item(item, "values")[0]
            if item_username == username:
                # 更新勾选状态
                is_checked = self.user_checked.get(username, False) or username in self.persistent_selected_users
                self.user_tree.item(item, text="☑" if is_checked else "☐")

                # 更新数据
                target = self.user_targets.get(username, 16400.0)
                progress_data = self.user_progress.get(username, {"current": 0.0, "status": "未开始"})
                current = progress_data.get("current", 0.0)
                status = progress_data.get("status", "未开始")

                # 只在调试时输出日志
                logger.debug(f"刷新用户 [{username}]: 目标={target:.2f}, 当前={current:.2f}")

                if self.trading_mode == "unified":
                    values = (
                        username,
                        f"{target:.2f} USDT",
                        f"{current:.2f} USDT",
                        status
                    )
                else:
                    config = self.user_configs.get(username, {})
                    symbol = config.get("symbol", "ZENT")
                    quantity = config.get("quantity", 100.0)
                    values = (
                        username,
                        symbol,
                        f"{quantity:.0f}",
                        f"{target:.2f}",
                        f"{current:.2f}",
                        status
                    )

                self.user_tree.item(item, values=values)
                break

    def update_selected_count(self):
        """更新选中数量显示"""
        selected_count = sum(1 for item in self.user_tree.get_children()
                           if self.user_tree.item(item, "text") == "☑")
        self.selected_count_label.configure(text=f"已选择: {selected_count} 个")

    def get_selected_users(self):
        """获取选中的用户列表"""
        selected = []
        for item in self.user_tree.get_children():
            if self.user_tree.item(item, "text") == "☑":
                username = self.user_tree.item(item, "values")[0]
                # 去掉可能的👤前缀（监控更新时会加上）
                username = username.replace("👤 ", "").strip()
                selected.append(username)
        return selected

    def refresh_user_display(self):
        """刷新用户显示（不重新加载，只更新现有数据）"""
        for item in self.user_tree.get_children():
            username = self.user_tree.item(item, "values")[0]
            target = self.user_targets.get(username, 16400.0)
            progress_info = self.user_progress.get(username, {"current": 0, "status": "未开始"})

            if self.trading_mode == "unified":
                values = (
                    username,
                    f"{target:.2f} USDT",
                    f"{progress_info['current']:.2f} USDT",
                    progress_info['status']
                )
            else:
                user_config = self.user_configs.get(username, {})
                symbol = user_config.get('symbol', 'ZENT')
                quantity = user_config.get('quantity', 100)
                values = (
                    username,
                    symbol,
                    f"{quantity}",
                    f"{target:.2f}",
                    f"{progress_info['current']:.2f}",
                    progress_info['status']
                )

            self.user_tree.item(item, values=values)

    def show_batch_target_dialog(self):
        """显示批量设置目标交易量对话框"""
        dialog = ctk.CTkInputDialog(
            text="为所有选中用户设置统一的目标交易量:",
            title="批量设置目标交易量"
        )

        value = dialog.get_input()
        if value:
            try:
                target = float(value)
                selected_users = self.get_selected_users()

                if not selected_users:
                    messagebox.showwarning("提示", "请先选择用户")
                    return

                for username in selected_users:
                    self.user_targets[username] = target

                self.refresh_user_display()
                messagebox.showinfo("成功", f"已为 {len(selected_users)} 个用户设置目标交易量: {target} USDT")
                logger.info(f"批量设置目标交易量: {target} USDT，影响 {len(selected_users)} 个用户")

            except ValueError:
                messagebox.showerror("错误", "请输入有效的数字")

    def quick_set_target(self, value):
        """快速设置目标交易量"""
        selected_users = self.get_selected_users()

        if not selected_users:
            messagebox.showwarning("提示", "请先选择用户")
            return

        for username in selected_users:
            self.user_targets[username] = value

        self.refresh_user_display()
        messagebox.showinfo("成功", f"已为 {len(selected_users)} 个用户设置目标交易量: {value} USDT")

    def import_volume_file(self):
        """导入交易量文件"""
        messagebox.showinfo("提示", "导入文件功能待实现")

    # ==================== 交易控制方法 ====================

    def start_web_trading(self):
        """启动Web交易"""
        try:
            # 1. 获取选中的用户
            selected_users = self.get_selected_users()
            if not selected_users:
                messagebox.showwarning("提示", "请至少选择一个用户进行交易")
                return

            # 2. 验证配置
            if not self.validate_config(selected_users):
                return

            # 3. 显示确认对话框
            symbol = self.symbol_var.get().strip()
            strategy = self.strategy_var.get()
            total_target = sum(self.user_targets.get(u, 0) for u in selected_users)

            if not messagebox.askyesno("确认启动",
                                     f"确定要启动 {len(selected_users)} 个用户的Web交易吗？\n\n"
                                     f"代币: {symbol}\n"
                                     f"策略: {strategy}\n"
                                     f"总目标交易量: {total_target:.2f} USDT"):
                return

            # 4. 启动交易
            self.is_trading = True
            self.start_trading_btn.configure(state="disabled")
            self.stop_trading_btn.configure(state="normal")

            # 启动交易线程
            self.trading_thread = threading.Thread(
                target=self._trading_worker,
                args=(selected_users,),
                daemon=True
            )
            self.trading_thread.start()

            self.status_label.configure(text=f"状态: 交易中... ({len(selected_users)}个用户)")
            logger.info(f"Web交易已启动，共{len(selected_users)}个用户")

        except Exception as e:
            logger.error(f"启动交易失败: {e}")
            messagebox.showerror("错误", f"启动交易失败:\n{e}")

    def validate_config(self, selected_users):
        """验证配置"""
        logger.info("="*60)
        logger.info("开始验证配置")
        logger.info(f"选中的用户数: {len(selected_users)}")
        logger.info(f"选中的用户: {selected_users}")
        logger.info(f"user_targets字典中的用户: {list(self.user_targets.keys())}")
        logger.info("="*60)

        # 验证代币
        symbol = self.symbol_var.get().strip()
        if not symbol:
            messagebox.showerror("配置错误", "请输入Alpha代币符号")
            return False

        # 验证数量
        try:
            if self.use_random_var.get():
                min_qty = float(self.min_quantity_var.get())
                max_qty = float(self.max_quantity_var.get())
                if min_qty <= 0 or max_qty <= 0 or min_qty > max_qty:
                    messagebox.showerror("配置错误", "请输入有效的数量范围")
                    return False
            else:
                qty = float(self.quantity_var.get())
                if qty <= 0:
                    messagebox.showerror("配置错误", "请输入有效的交易数量")
                    return False
        except ValueError:
            messagebox.showerror("配置错误", "交易数量必须是数字")
            return False

        # 验证目标交易量
        logger.info("\n验证每个用户的目标交易量:")
        for username in selected_users:
            target = self.user_targets.get(username, 0)
            logger.info(f"  用户: [{username}] (len={len(username)})")
            logger.info(f"    目标交易量: {target}")
            logger.info(f"    username in user_targets: {username in self.user_targets}")

            if target <= 0:
                logger.error(f"  ❌ 用户 {username} 的目标交易量 <= 0")
                messagebox.showerror("配置错误", f"用户 {username} 的目标交易量必须大于0")
                return False
            else:
                logger.info(f"  ✅ 验证通过")

        return True

    def verify_user_token(self, username, server_info):
        """验证单个用户的token是否有效

        Args:
            username: 用户名
            server_info: 服务器信息

        Returns:
            tuple: (是否有效, 消息)
        """
        try:
            # 通过SSH执行token验证命令
            verify_cmd = f'cd /root && python3 web_trading_agent.py verify_token "{username}"'
            success, output, error = self.server_manager.execute_command(
                server_info,
                verify_cmd
            )

            # 合并stdout和stderr的输出（logger输出到stderr，print输出到stdout）
            combined_output = output + error

            if combined_output:
                output_lower = combined_output.lower()
                # 检查各种成功标志
                if ("token有效" in output_lower or
                    "token验证通过" in output_lower or
                    "验证通过" in combined_output or
                    "可以开始交易" in combined_output or
                    "success" in output_lower or
                    "✅" in combined_output):
                    return True, "Token有效"
                elif ("401" in combined_output or
                      "unauthorized" in output_lower or
                      "已过期" in combined_output or
                      ("token" in output_lower and "过期" in combined_output)):
                    return False, "Token已过期"
                elif "异常" in combined_output or "exception" in output_lower:
                    # 提取异常信息
                    error_lines = [line for line in combined_output.split('\n') if '异常' in line or 'Exception' in line]
                    error_msg = error_lines[0] if error_lines else combined_output[:100]
                    return False, f"验证异常: {error_msg}"
                else:
                    return False, f"验证失败: {combined_output[:100]}"
            else:
                return False, "验证命令执行失败: 无输出 (请检查服务器上的web_trading_agent.py是否为最新版本)"

        except Exception as e:
            logger.error(f"验证用户 {username} token异常: {e}")
            return False, f"验证异常: {str(e)}"

    def quick_query_volume(self):
        """快捷查询选中用户的当天交易量"""
        from concurrent.futures import ThreadPoolExecutor, as_completed
        from datetime import timedelta

        try:
            # 1. 获取选中的用户
            selected_users = self.get_selected_users()
            if not selected_users:
                messagebox.showwarning("提示", "请至少选择一个用户")
                return

            # 2. 计算查询日期（8:00为分界点）
            now = datetime.now()
            if now.hour < 8:
                query_date = (now - timedelta(days=1)).strftime("%Y-%m-%d")
            else:
                query_date = now.strftime("%Y-%m-%d")

            logger.info(f"📊 开始查询交易量，日期: {query_date}，用户数: {len(selected_users)}")

            # 3. 并发查询所有用户的交易量
            results = []
            with ThreadPoolExecutor(max_workers=10) as executor:
                future_to_user = {
                    executor.submit(self._query_single_user_volume, username, query_date): username
                    for username in selected_users
                }

                for future in as_completed(future_to_user):
                    username = future_to_user[future]
                    try:
                        result = future.result()
                        if result:
                            results.append(result)
                    except Exception as e:
                        logger.error(f"查询用户 {username} 交易量异常: {e}")
                        results.append({
                            'username': username,
                            'volume': 0,
                            'status': f'查询失败: {str(e)[:30]}'
                        })

            # 4. 显示结果
            if results:
                self._show_volume_results(results, query_date)
            else:
                messagebox.showinfo("查询结果", "没有查询到任何数据")

        except Exception as e:
            logger.error(f"快捷查询交易量失败: {e}")
            messagebox.showerror("错误", f"查询失败:\n{e}")

    def _query_single_user_volume(self, username, query_date):
        """查询单个用户的交易量 - 直接读取磨损记录文件"""
        try:
            # 获取用户绑定信息
            binding = self.config_manager.get_user_binding(username)
            if not binding:
                return {
                    'username': username,
                    'volume': 0,
                    'status': '未绑定服务器'
                }

            server_info = binding.server_info
            if not server_info:
                return {
                    'username': username,
                    'volume': 0,
                    'status': '无服务器信息'
                }

            # 读取交易量记录的每日累加汇总文件
            volume_file = f'/root/交易量记录/{query_date}/每日累加汇总_{query_date}.json'
            read_cmd = f'cat {volume_file}'

            success, output, error = self.server_manager.execute_command(server_info, read_cmd)

            if success and output:
                try:
                    # 解析JSON - 每日累加汇总文件
                    daily_summary = json.loads(output)

                    # 从users字段中获取该用户的数据
                    users_data = daily_summary.get('users', {})
                    user_data = users_data.get(username)

                    if user_data:
                        volume = user_data.get('total_volume', 0)
                        last_time = user_data.get('last_record', daily_summary.get('last_update', '未记录'))
                        batch_count = user_data.get('batch_count', 0)

                        return {
                            'username': username,
                            'volume': volume,
                            'date': query_date,
                            'last_update': last_time,
                            'batch_count': batch_count,
                            'status': '成功'
                        }
                    else:
                        # 文件存在但该用户没有交易记录
                        return {
                            'username': username,
                            'volume': 0,
                            'date': query_date,
                            'last_update': '未记录',
                            'status': '无交易记录'
                        }
                except json.JSONDecodeError as e:
                    logger.error(f"解析JSON失败: {e}")
                    return {
                        'username': username,
                        'volume': 0,
                        'status': 'JSON解析失败'
                    }
            else:
                return {
                    'username': username,
                    'volume': 0,
                    'status': '文件不存在或读取失败'
                }

        except Exception as e:
            logger.error(f"查询用户 {username} 交易量异常: {e}")
            return {
                'username': username,
                'volume': 0,
                'status': f'异常: {str(e)[:20]}'
            }

    def _show_volume_results(self, results, query_date):
        """显示交易量查询结果 - 使用Treeview表格"""
        from tkinter import ttk
        import tkinter as tk

        # 创建结果对话框
        result_window = tk.Toplevel(self.parent)
        result_window.title(f"交易量查询结果 - {query_date}")
        result_window.geometry("1000x600")

        # 标题框架
        title_frame = tk.Frame(result_window, bg="#2E86DE")
        title_frame.pack(fill="x", padx=10, pady=10)

        # 统计总交易量
        total_volume = sum(r.get('volume', 0) for r in results)
        success_count = sum(1 for r in results if r.get('status') == '成功')
        insufficient_count = sum(1 for r in results if r.get('status') == '成功' and r.get('volume', 0) < 16400)

        # 标题和汇总信息
        title_text = f"📊 交易量查询结果 - {query_date}\n"
        title_text += f"总用户数: {len(results)} | 成功: {success_count} | 不足16400: {insufficient_count} | 总交易量: {total_volume:.2f} USDT"

        title_label = tk.Label(
            title_frame,
            text=title_text,
            font=("Microsoft YaHei UI", 11, "bold"),
            bg="#2E86DE",
            fg="white",
            pady=10
        )
        title_label.pack()

        # 创建表格框架
        tree_frame = tk.Frame(result_window)
        tree_frame.pack(fill="both", expand=True, padx=10, pady=5)

        # 创建滚动条
        v_scrollbar = ttk.Scrollbar(tree_frame, orient="vertical")
        v_scrollbar.pack(side="right", fill="y")

        h_scrollbar = ttk.Scrollbar(tree_frame, orient="horizontal")
        h_scrollbar.pack(side="bottom", fill="x")

        # 创建Treeview表格
        columns = ("序号", "用户名", "交易量(USDT)", "批次", "最后记录时间", "状态")
        tree = ttk.Treeview(
            tree_frame,
            columns=columns,
            show="headings",
            yscrollcommand=v_scrollbar.set,
            xscrollcommand=h_scrollbar.set,
            height=20
        )

        v_scrollbar.config(command=tree.yview)
        h_scrollbar.config(command=tree.xview)

        # 设置列标题和宽度
        tree.heading("序号", text="序号")
        tree.heading("用户名", text="用户名")
        tree.heading("交易量(USDT)", text="交易量(USDT)")
        tree.heading("批次", text="批次")
        tree.heading("最后记录时间", text="最后记录时间")
        tree.heading("状态", text="状态")

        tree.column("序号", width=50, anchor="center")
        tree.column("用户名", width=120, anchor="w")
        tree.column("交易量(USDT)", width=150, anchor="e")
        tree.column("批次", width=80, anchor="center")
        tree.column("最后记录时间", width=200, anchor="center")
        tree.column("状态", width=100, anchor="center")

        # 配置标签颜色
        tree.tag_configure("success_high", background="#C8F7DC", foreground="#00563B")  # 绿色 - 完成16400+
        tree.tag_configure("success_low", background="#FFE5CC", foreground="#994D00")   # 橙色 - 不足16400
        tree.tag_configure("failed", background="#FFD6D6", foreground="#990000")        # 红色 - 失败
        tree.tag_configure("odd", background="#F5F5F5")  # 奇数行背景色
        tree.tag_configure("even", background="#FFFFFF")  # 偶数行背景色

        # 插入数据（按交易量从高到低排序）
        sorted_results = sorted(results, key=lambda x: x.get('volume', 0), reverse=True)

        for idx, result in enumerate(sorted_results, 1):
            username = result.get('username', '未知')
            volume = result.get('volume', 0)
            status = result.get('status', '未知')
            last_update = result.get('last_update', '未记录')
            batch_count = result.get('batch_count', 0)

            # 确定标签
            if status == '成功':
                if volume >= 16400:
                    tag = "success_high"
                else:
                    tag = "success_low"
            else:
                tag = "failed"

            # 添加奇偶行背景
            tags = (tag, "odd" if idx % 2 == 1 else "even")

            tree.insert(
                "",
                "end",
                values=(
                    idx,
                    username,
                    f"{volume:.2f}",
                    batch_count if status == '成功' else '-',
                    last_update if status == '成功' else '-',
                    status
                ),
                tags=tags
            )

        tree.pack(fill="both", expand=True)

        # 按钮区域
        button_frame = tk.Frame(result_window)
        button_frame.pack(pady=10)

        # 导出不足16400按钮
        export_btn = tk.Button(
            button_frame,
            text="📤 导出不足16400",
            command=lambda: self._export_insufficient_users(results, query_date),
            font=("Microsoft YaHei UI", 10),
            bg="#ff9800",
            fg="white",
            padx=20,
            pady=5,
            relief="raised",
            cursor="hand2"
        )
        export_btn.pack(side="left", padx=5)

        # 关闭按钮
        close_btn = tk.Button(
            button_frame,
            text="关闭",
            command=result_window.destroy,
            font=("Microsoft YaHei UI", 10),
            bg="#757575",
            fg="white",
            padx=20,
            pady=5,
            relief="raised",
            cursor="hand2"
        )
        close_btn.pack(side="left", padx=5)

        # 居中显示窗口
        result_window.update_idletasks()
        x = (result_window.winfo_screenwidth() // 2) - (result_window.winfo_width() // 2)
        y = (result_window.winfo_screenheight() // 2) - (result_window.winfo_height() // 2)
        result_window.geometry(f"+{x}+{y}")

    def _export_insufficient_users(self, results, query_date):
        """导出交易量不足16400的用户"""
        try:
            from tkinter import filedialog
            import os

            # 筛选不足16400的用户
            insufficient_users = [
                r for r in results
                if r.get('status') == '成功' and r.get('volume', 0) < 16400
            ]

            if not insufficient_users:
                messagebox.showinfo("提示", "没有交易量不足16400的用户")
                return

            # 选择保存路径
            default_filename = f"交易量不足_{query_date}.txt"
            file_path = filedialog.asksaveasfilename(
                defaultextension=".txt",
                filetypes=[("文本文件", "*.txt"), ("所有文件", "*.*")],
                initialfile=default_filename
            )

            if not file_path:
                return

            # 写入文件
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(f"# 交易量不足16400的用户列表\n")
                f.write(f"# 查询日期: {query_date}\n")
                f.write(f"# 导出时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                f.write(f"# 总计: {len(insufficient_users)} 个用户\n")
                f.write("#" + "="*50 + "\n\n")

                for user in sorted(insufficient_users, key=lambda x: x.get('volume', 0)):
                    username = user.get('username', '')
                    volume = user.get('volume', 0)
                    batch_count = user.get('batch_count', 0)
                    f.write(f"{username}\n")
                    # 可选：添加详细信息作为注释
                    f.write(f"# 交易量: {volume:.2f} USDT, 批次: {batch_count}\n")

            messagebox.showinfo(
                "导出成功",
                f"已导出 {len(insufficient_users)} 个用户到:\n{file_path}"
            )
            logger.info(f"导出不足16400用户成功: {len(insufficient_users)}个 -> {file_path}")

        except Exception as e:
            logger.error(f"导出用户失败: {e}")
            messagebox.showerror("导出失败", f"导出失败:\n{str(e)}")

    def import_users_from_file(self):
        """从文件导入用户并自动勾选"""
        try:
            from tkinter import filedialog

            # 选择文件
            file_path = filedialog.askopenfilename(
                title="选择用户列表文件",
                filetypes=[("文本文件", "*.txt"), ("所有文件", "*.*")]
            )

            if not file_path:
                return

            # 读取文件
            imported_users = []
            with open(file_path, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    # 跳过空行和注释行
                    if not line or line.startswith('#'):
                        continue
                    # 提取用户名（如果有注释，只取第一部分）
                    username = line.split('#')[0].strip()
                    if username:
                        imported_users.append(username)

            if not imported_users:
                messagebox.showwarning("提示", "文件中没有找到有效的用户名")
                return

            # 先取消所有选择
            self.deselect_all_users()

            # 勾选导入的用户
            found_users = []
            not_found_users = []

            for item in self.user_tree.get_children():
                username = self.user_tree.item(item, "values")[0]
                if username in imported_users:
                    self.user_tree.item(item, text="☑")
                    self.user_checked[username] = True
                    self.persistent_selected_users.add(username)
                    found_users.append(username)

            # 找出未找到的用户
            not_found_users = [u for u in imported_users if u not in found_users]

            # 更新选中数量
            self.update_selected_count()

            # 显示结果
            result_msg = f"成功导入 {len(found_users)} 个用户"
            if not_found_users:
                result_msg += f"\n\n未找到以下 {len(not_found_users)} 个用户:\n"
                result_msg += "\n".join(not_found_users[:10])  # 最多显示10个
                if len(not_found_users) > 10:
                    result_msg += f"\n...还有 {len(not_found_users) - 10} 个"

            messagebox.showinfo("导入完成", result_msg)
            logger.info(f"导入用户成功: {len(found_users)}个, 未找到: {len(not_found_users)}个")

        except Exception as e:
            logger.error(f"导入用户失败: {e}")
            messagebox.showerror("导入失败", f"导入失败:\n{str(e)}")

    def _trading_worker(self, selected_users):
        """交易工作线程 - 通过SSH启动服务器端agent"""
        from concurrent.futures import ThreadPoolExecutor, as_completed
        from datetime import datetime
        import json

        try:
            # 第一步：并发验证所有用户的token
            logger.info(f"🔍 开始验证 {len(selected_users)} 个用户的Token...")
            self.parent.after(0, lambda: self.status_label.configure(
                text=f"状态: 正在验证Token... 0/{len(selected_users)}"
            ))

            valid_users = []
            invalid_users = []
            token_check_count = 0

            # 使用线程池并发验证token
            max_workers = min(10, len(selected_users))

            def verify_single_token(username):
                """验证单个用户的token"""
                try:
                    binding = self.config_manager.get_user_binding(username)
                    if not binding:
                        return username, False, "未绑定服务器"

                    # 🔍 从available_servers里找到对应IP的服务器
                    server_info = None
                    for server in self.config_manager.available_servers:
                        if server.ip == binding.server_info.ip:
                            server_info = server
                            break

                    if not server_info:
                        logger.error(f"Token验证: 未找到服务器 {binding.server_info.ip} 的当前配置")
                        return username, False, "服务器配置未找到"

                    is_valid, message = self.verify_user_token(username, server_info)
                    return username, is_valid, message
                except Exception as e:
                    return username, False, f"验证异常: {str(e)}"

            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                future_to_user = {
                    executor.submit(verify_single_token, username): username
                    for username in selected_users
                }

                for future in as_completed(future_to_user):
                    username, is_valid, message = future.result()
                    token_check_count += 1
                    # 更新进度显示
                    count = token_check_count
                    total = len(selected_users)
                    self.parent.after(0, lambda c=count, t=total: self.status_label.configure(
                        text=f"状态: 正在验证Token... {c}/{t}"
                    ))

                    if is_valid:
                        valid_users.append(username)
                        logger.info(f"✅ {username}: Token有效")
                    else:
                        invalid_users.append({"username": username, "reason": message})
                        logger.warning(f"❌ {username}: {message}")
                        # 更新Token失效用户的状态
                        self.update_user_progress(username, 0, "Token失效")

            # 如果有Token失效的用户，生成记录文件
            if invalid_users:
                try:
                    # 创建目录结构：token每日记录/2025-10-23/
                    today = datetime.now().strftime("%Y-%m-%d")
                    record_dir = os.path.join("token每日记录", today)
                    os.makedirs(record_dir, exist_ok=True)

                    # 生成文件名：失效token记录_17-30-45.txt
                    current_time = datetime.now().strftime("%H-%M-%S")
                    record_file = os.path.join(record_dir, f"失效token记录_{current_time}.txt")

                    # 写入记录
                    with open(record_file, 'w', encoding='utf-8') as f:
                        f.write(f"Web交易Token失效记录 - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                        f.write("=" * 60 + "\n\n")
                        f.write(f"共检查: {len(selected_users)} 个用户\n")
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
                    "所有用户的Token均已失效！\n请重新扫码登录后重试。"
                ))
                return

            # 第二步：启动有效用户的交易
            logger.info(f"🚀 开始启动 {len(valid_users)} 个有效用户的Web交易...")

            # 获取配置
            symbol = self.symbol_var.get().strip()
            strategy = self.strategy_var.get()
            slippage = self.slippage_var.get()
            enable_reverse = self.enable_reverse_order_var.get()
            logger.info(f"[DEBUG] GUI反向订单配置: enable_reverse={enable_reverse}")

            # 获取交易数量配置
            use_random = self.use_random_var.get()
            if use_random:
                min_qty = float(self.min_quantity_var.get())
                max_qty = float(self.max_quantity_var.get())
                quantity = None
            else:
                quantity = float(self.quantity_var.get())
                min_qty = None
                max_qty = None

            # 并发启动所有有效用户的交易
            success_count = 0
            failed_users = []

            def start_single_user(username):
                """启动单个用户的Web交易"""
                try:
                    # 更新状态
                    self.update_user_progress(username, 0, "启动中...")

                    # 获取用户绑定信息
                    binding = self.config_manager.get_user_binding(username)
                    if not binding:
                        logger.warning(f"用户 {username} 未绑定服务器")
                        self.update_user_progress(username, 0, "未绑定服务器")
                        return False, username

                    # 🔍 从available_servers里找到对应IP的服务器（确保使用最新密码）
                    server_info = None
                    for server in self.config_manager.available_servers:
                        if server.ip == binding.server_info.ip:
                            server_info = server
                            break

                    if not server_info:
                        logger.error(f"未找到服务器 {binding.server_info.ip} 的当前配置")
                        self.update_user_progress(username, 0, "服务器配置未找到")
                        return False, username

                    target_volume = self.user_targets.get(username, 0)

                    # 构建配置
                    config = {
                        'symbol': symbol,
                        'strategy': strategy,
                        'slippage': slippage,
                        'enable_reverse_order': enable_reverse,
                        'use_random': use_random,
                        'target_volume': target_volume
                    }

                    if use_random:
                        config['min_quantity'] = min_qty
                        config['max_quantity'] = max_qty
                    else:
                        config['quantity'] = quantity

                    config_json = json.dumps(config)

                    # 检查服务器上是否有web_trading_agent.py
                    check_cmd = "ls /root/web_trading_agent.py 2>&1"
                    success, output, error = self.server_manager.execute_command(
                        server_info,
                        check_cmd
                    )
                    if "No such file" in output or "No such file" in error:
                        logger.error(f"❌ 服务器 {server_info.ip} 缺少web_trading_agent.py，请先部署！")
                        self.update_user_progress(username, 0, "缺少agent文件")
                        return False, username

                    # 停止web_qr_server服务（释放浏览器）
                    logger.info(f"🛑 停止用户 {username} 的web_qr_server服务...")
                    import hashlib
                    username_hash = hashlib.md5(username.encode()).hexdigest()
                    service_name = f"web-qr-service-{username_hash}"
                    stop_service_cmd = f"systemctl stop {service_name} 2>/dev/null || true"
                    self.server_manager.execute_command(server_info, stop_service_cmd)
                    import time
                    time.sleep(2)  # 等待浏览器完全关闭

                    # 清理历史记录
                    logger.info(f"🧹 清理用户 {username} 的历史记录...")
                    # 🚨 用引号包裹用户名，避免括号等特殊字符导致bash语法错误
                    cleanup_cmd = (
                        f"rm -f '/root/web_trading_{username}_'*.log "
                        f"'/root/web_trading_status_{username}.json' "
                        f"'/root/stop_signal_{username}.flag' && "
                        f"echo '清理完成'"
                    )
                    self.server_manager.execute_command(server_info, cleanup_cmd)

                    # 构建SSH命令 - 使用screen在后台运行
                    # 使用三引号和转义来处理复杂的JSON字符串
                    # 🚨 对用户名进行bash转义：用双引号包裹，括号等特殊字符会被正确处理
                    import shlex
                    safe_username = shlex.quote(username)
                    session_name = f"web_trading_{username}".replace("(", "_").replace(")", "_")  # screen session名不能有括号
                    command = f"cd /root && screen -dmS {session_name} python3 web_trading_agent.py start {safe_username} '{config_json}'"
                    logger.info(f"[{username}] 启动Web交易命令（config部分略）")

                    # 执行SSH命令
                    success, output, error = self.server_manager.execute_command(
                        server_info,
                        command
                    )

                    # screen -dmS 命令会立即返回，只要没有错误就认为成功
                    if success or "screen" not in error.lower():
                        logger.info(f"✅ 用户 {username} Web交易启动成功")
                        self.update_user_progress(username, 0, "交易中")
                        import time
                        time.sleep(1)
                        return True, username
                    else:
                        logger.error(f"❌ 用户 {username} Web交易启动失败: {error}")
                        self.update_user_progress(username, 0, "启动失败")
                        return False, username

                except Exception as e:
                    logger.error(f"❌ 启动用户 {username} Web交易异常: {e}")
                    self.update_user_progress(username, 0, "启动失败")
                    return False, username

            # 并发执行（最多10个并发）
            max_workers = min(10, len(valid_users))
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                future_to_user = {
                    executor.submit(start_single_user, username): username
                    for username in valid_users
                }

                for future in as_completed(future_to_user):
                    success, username = future.result()
                    if success:
                        success_count += 1
                    else:
                        failed_users.append(username)

            # 更新UI状态
            if success_count > 0:
                self.parent.after(0, lambda: self.status_label.configure(
                    text=f"状态: {success_count}个用户交易中"
                ))

                # 启动监控线程
                self.start_trading_monitor()

            # 显示结果
            result_msg = f"启动完成！\n\n"
            result_msg += f"✅ 成功: {success_count}个\n"
            if len(invalid_users) > 0:
                result_msg += f"⚠️ Token失效跳过: {len(invalid_users)}个\n"
            if failed_users:
                result_msg += f"❌ 启动失败: {len(failed_users)}个\n"
                result_msg += f"失败用户: {', '.join(failed_users)}"

            self.parent.after(0, lambda: messagebox.showinfo("启动结果", result_msg))

        except Exception as e:
            logger.error(f"交易线程异常: {e}")
            import traceback
            logger.error(traceback.format_exc())
            error_msg = str(e)
            self.parent.after(0, lambda msg=error_msg: messagebox.showerror("错误", f"启动交易失败:\n{msg}"))


    def update_user_progress(self, username, current_volume, status):
        """更新用户进度"""
        self.user_progress[username] = {
            'current': current_volume,
            'status': status
        }
        # 只刷新单个用户，不刷新所有用户（提高性能）
        self.parent.after(0, lambda: self.refresh_user_in_tree(username))

    def start_trading_monitor(self):
        """启动交易监控线程"""
        if hasattr(self, 'is_monitoring') and self.is_monitoring:
            logger.warning("监控已在运行")
            return

        self.is_monitoring = True
        self.completed_users = set()
        self.empty_status_count = {}  # 记录每个用户状态文件为空的次数
        self.recorded_errors = {}  # 清空错误记录，开始新一轮监控

        # 初始化认证记录管理器
        from auth_record_manager import get_auth_record_manager
        self.auth_record_manager = get_auth_record_manager()
        self.auth_record_manager.start_batch()
        logger.info("✅ 已初始化Web交易认证记录管理器")

        def monitor_loop():
            """监控循环 - 定期查询服务器上的交易状态"""
            from concurrent.futures import ThreadPoolExecutor, as_completed
            import time

            while self.is_monitoring and self.is_trading:
                try:
                    # 获取所有已启动交易的用户
                    selected_users = self.get_selected_users()
                    active_users = [u for u in selected_users if u not in self.completed_users]

                    if not active_users:
                        logger.info("所有用户已完成交易，停止监控")
                        break

                    # 并发查询所有用户的状态
                    def query_user_status(username):
                        try:
                            binding = self.config_manager.get_user_binding(username)
                            if not binding:
                                return username, None

                            # 🔍 从available_servers里找到对应IP的服务器
                            server_info = None
                            for server in self.config_manager.available_servers:
                                if server.ip == binding.server_info.ip:
                                    server_info = server
                                    break

                            if not server_info:
                                logger.error(f"监控: 未找到服务器 {binding.server_info.ip} 的当前配置")
                                return username, None

                            # 查询状态命令
                            cmd = f'python3 web_trading_agent.py status "{username}"'
                            success, output, error = self.server_manager.execute_command(
                                server_info,
                                cmd
                            )

                            # 调试日志
                            logger.info(f"[监控调试] 用户{username}: success={success}, output长度={len(output) if output else 0}, error={error[:50] if error else 'None'}")

                            if success and output.strip():
                                try:
                                    import json
                                    result = json.loads(output.strip())
                                    # web_trading_agent返回格式: {"success": true, "status": {...}}
                                    if result.get('success') and 'status' in result:
                                        return username, result['status']
                                    else:
                                        logger.error(f"❌ 用户 {username} 状态命令返回失败: {result.get('error', 'Unknown error')}")
                                        return username, None
                                except Exception as json_err:
                                    logger.error(f"❌ 用户 {username} 状态解析失败: {json_err}")
                                    logger.error(f"   输出内容: {output[:200]}")
                                    return username, None
                            return username, None

                        except Exception as e:
                            logger.error(f"查询用户 {username} 状态失败: {e}")
                            return username, None

                    # 并发查询（最多5个）
                    max_workers = min(5, len(active_users))
                    with ThreadPoolExecutor(max_workers=max_workers) as executor:
                        futures = {executor.submit(query_user_status, username): username
                                  for username in active_users}

                        for future in as_completed(futures):
                            username, status_data = future.result()

                            if status_data:
                                # 状态文件有数据，重置空计数
                                self.empty_status_count[username] = 0

                                current_volume = status_data.get('current_volume', 0)
                                status = status_data.get('status', 'unknown')
                                target_volume = status_data.get('target_volume', 0)

                                # 更新进度
                                self.update_user_progress(username, current_volume, status)

                                # =================== 检测并记录错误 ===================
                                # 获取服务器信息用于查询日志
                                binding = self.config_manager.get_user_binding(username)
                                if binding and status_data:
                                    from datetime import datetime
                                    today = datetime.now().strftime("%Y-%m-%d")

                                    # 初始化用户的错误记录字典
                                    if username not in self.recorded_errors:
                                        self.recorded_errors[username] = {}

                                    # 🚨 错误检测优先级：会话过期 > 手机验证 > 2FA > 余额不足
                                    # 注意：一旦检测到高优先级错误，就不再检测低优先级错误

                                    # 1. 检测会话过期 - 只记录一次（最高优先级）
                                    if "会话过期" not in self.recorded_errors[username]:
                                        session_log_cmd = f"tail -100 /root/web_trading_{username}_{today}.log 2>/dev/null | grep -E 'Session过期|会话.*过期|登录会话已超时|安全验证弹窗' | grep -v -E '已记录|记录到|保存' | tail -1 | sed 's/^[0-9-]\\+ [0-9:]\\+,[0-9]\\+ - [A-Z]\\+ - //' || echo ''"
                                        success, session_log, _ = self.server_manager.execute_command(
                                            binding.server_info,
                                            session_log_cmd
                                        )
                                        if success and session_log.strip():
                                            logger.warning(f"⚠️ 检测到用户 {username} 会话过期: {session_log.strip()}")
                                            self.auth_record_manager.add_session_expiration_user(
                                                username,
                                                binding.server_info.ip,
                                                session_log.strip()  # 🚨 使用实际的错误信息
                                            )
                                            self.recorded_errors[username]["会话过期"] = True

                                    # 2. 检测手机验证 - 只记录一次（第二优先级）
                                    # 🚨 如果已记录会话过期，跳过手机验证检测
                                    if "手机验证" not in self.recorded_errors[username] and "会话过期" not in self.recorded_errors[username]:
                                        phone_log_cmd = f"tail -100 /root/web_trading_{username}_{today}.log 2>/dev/null | grep -E '需要额外验证步骤|手机验证弹窗|Phone.*Verification' | grep -v -E '已记录|记录到|保存|intercepts pointer' | tail -1 | sed 's/^[0-9-]\\+ [0-9:]\\+,[0-9]\\+ - [A-Z]\\+ - //' || echo ''"
                                        success, phone_log, _ = self.server_manager.execute_command(
                                            binding.server_info,
                                            phone_log_cmd
                                        )
                                        if success and phone_log.strip():
                                            logger.warning(f"⚠️ 检测到用户 {username} 需要手机验证: {phone_log.strip()}")
                                            self.auth_record_manager.add_phone_verification_user(
                                                username,
                                                binding.server_info.ip,
                                                phone_log.strip()  # 🚨 使用实际的错误信息
                                            )
                                            self.recorded_errors[username]["手机验证"] = True

                                    # 3. 检测2FA认证 - 只记录一次（第三优先级）
                                    # 🚨 如果已记录会话过期或手机验证，跳过2FA检测
                                    if ("2FA认证" not in self.recorded_errors[username] and
                                        "会话过期" not in self.recorded_errors[username] and
                                        "手机验证" not in self.recorded_errors[username]):
                                        twofa_log_cmd = f"tail -100 /root/web_trading_{username}_{today}.log 2>/dev/null | grep -E '2FA验证失败|验证码错误|2FA未绑定' | grep -v -E '已记录|记录到|保存' | tail -1 | sed 's/^[0-9-]\\+ [0-9:]\\+,[0-9]\\+ - [A-Z]\\+ - //' || echo ''"
                                        success, twofa_log, _ = self.server_manager.execute_command(
                                            binding.server_info,
                                            twofa_log_cmd
                                        )
                                        if success and twofa_log.strip():
                                            logger.warning(f"⚠️ 检测到用户 {username} 需要2FA认证: {twofa_log.strip()}")
                                            self.auth_record_manager.add_user(
                                                username=username,
                                                error_msg=twofa_log.strip(),  # 🚨 使用实际的错误信息
                                                biz_no=None,
                                                server_ip=binding.server_info.ip
                                            )
                                            self.recorded_errors[username]["2FA认证"] = True

                                    # 4. 检测余额不足 - 只记录一次（最低优先级）
                                    # 🚨 如果已记录会话过期、手机验证或2FA，跳过余额不足检测
                                    if ("余额不足" not in self.recorded_errors[username] and
                                        "会话过期" not in self.recorded_errors[username] and
                                        "手机验证" not in self.recorded_errors[username] and
                                        "2FA认证" not in self.recorded_errors[username]):
                                        balance_log_cmd = f"tail -100 /root/web_trading_{username}_{today}.log 2>/dev/null | grep -E '余额不足|Insufficient balance|连续失败.*次' | grep -v -E '已记录|记录到|保存' | tail -1 | sed 's/^[0-9-]\\+ [0-9:]\\+,[0-9]\\+ - [A-Z]\\+ - //' || echo ''"
                                        success, balance_log, _ = self.server_manager.execute_command(
                                            binding.server_info,
                                            balance_log_cmd
                                        )
                                        if success and balance_log.strip():
                                            logger.warning(f"⚠️ 检测到用户 {username} 余额不足")
                                            self.auth_record_manager.add_balance_insufficient_user(
                                                username,
                                                balance_log.strip()[:100],  # error_msg（已去除日志前缀）
                                                binding.server_info.ip,  # server_ip
                                                current_volume  # current_volume
                                            )
                                            self.recorded_errors[username]["余额不足"] = True
                                # =================== 错误检测结束 ===================

                                # 检查是否完成
                                if status in ['completed', 'stopped', 'error']:
                                    self.completed_users.add(username)
                                    logger.info(f"用户 {username} 交易{status}")
                            else:
                                # 状态文件为空，累计计数
                                if username not in self.empty_status_count:
                                    self.empty_status_count[username] = 0
                                self.empty_status_count[username] += 1

                                # 如果连续10次（50秒）状态文件为空，检查是否token失效或进程异常
                                if self.empty_status_count[username] >= 10:
                                    logger.warning(f"⚠️ 用户 {username} 状态文件连续50秒为空，检查进程状态...")

                                    # 检查日志文件是否有token失效信息
                                    binding = self.config_manager.get_user_binding(username)
                                    if binding:
                                        server_info = binding.server_info

                                        # 检查日志中是否有token失效
                                        from datetime import datetime
                                        today = datetime.now().strftime("%Y-%m-%d")
                                        log_cmd = f"tail -50 /root/web_trading_{username}_{today}.log 2>/dev/null | grep -i 'token.*失效\\|token.*invalid\\|unauthorized\\|401' || echo ''"
                                        success, log_output, _ = self.server_manager.execute_command(
                                            server_info,
                                            log_cmd
                                        )

                                        if success and log_output.strip():
                                            logger.error(f"❌ 用户 {username} Token失效，从监控队列移除")
                                            self.completed_users.add(username)
                                            self.update_user_progress(username, 0, "Token失效")
                                        else:
                                            # 检查screen进程是否还在
                                            screen_cmd = f"screen -ls | grep 'web_trading_{username}' || echo ''"
                                            success, screen_output, _ = self.server_manager.execute_command(
                                                server_info,
                                                screen_cmd
                                            )

                                            if not success or not screen_output.strip():
                                                logger.error(f"❌ 用户 {username} 进程已退出，从监控队列移除")
                                                self.completed_users.add(username)
                                                self.update_user_progress(username, 0, "进程异常")
                                            else:
                                                logger.warning(f"⚠️ 用户 {username} 进程存在但状态文件为空，继续监控...")

                    # 等待5秒后再次查询
                    time.sleep(5)

                except Exception as e:
                    logger.error(f"监控循环异常: {e}")
                    time.sleep(5)

            # 监控结束
            self.is_monitoring = False
            self.is_trading = False
            logger.info("交易监控已停止")

            # 保存错误记录
            if self.auth_record_manager:
                try:
                    # 保存2FA认证记录
                    if self.auth_record_manager.get_batch_count() > 0:
                        twofa_file = self.auth_record_manager.save_batch_record()
                        if twofa_file:
                            logger.info(f"📝 已保存2FA认证记录: {twofa_file}")

                    # 保存余额不足记录
                    if self.auth_record_manager.get_balance_insufficient_count() > 0:
                        balance_file = self.auth_record_manager.save_balance_insufficient_record()
                        if balance_file:
                            logger.info(f"📝 已保存余额不足记录: {balance_file}")

                    # 保存会话过期记录
                    if self.auth_record_manager.get_session_expiration_count() > 0:
                        session_file = self.auth_record_manager.save_session_expiration_record()
                        if session_file:
                            logger.info(f"📝 已保存会话过期记录: {session_file}")

                    # 保存手机验证记录
                    if hasattr(self.auth_record_manager, 'phone_verification_batch') and len(self.auth_record_manager.phone_verification_batch) > 0:
                        phone_file = self.auth_record_manager.save_phone_verification_record()
                        if phone_file:
                            logger.info(f"📝 已保存手机验证记录: {phone_file}")

                    # 🚨 保存后清空批次，避免累积到下次交易
                    self.auth_record_manager.clear_batch()
                    logger.info(f"✅ 已清空错误记录批次")
                except Exception as e:
                    logger.error(f"保存错误记录失败: {e}")

            # 恢复按钮状态
            self.parent.after(0, lambda: self.start_trading_btn.configure(state="normal"))
            self.parent.after(0, lambda: self.stop_trading_btn.configure(state="disabled"))
            self.parent.after(0, lambda: self.status_label.configure(text="状态: 所有交易已结束"))

            # 弹窗提示交易完成
            self.parent.after(0, lambda: messagebox.showinfo("交易完成", "所有用户的交易已完成！"))

        # 启动监控线程
        import threading
        self.monitoring_thread = threading.Thread(target=monitor_loop, daemon=True)
        self.monitoring_thread.start()
        logger.info("交易监控已启动")

    def stop_web_trading(self):
        """停止Web交易 - 向服务器发送停止命令"""
        if not self.is_trading:
            messagebox.showinfo("提示", "当前没有正在进行的交易")
            return

        # 获取选中的用户（正在交易的用户）
        selected_users = self.get_selected_users()
        if not selected_users:
            messagebox.showwarning("提示", "没有选中的用户")
            return

        # 确认停止
        confirm = messagebox.askyesno(
            "确认停止",
            f"确定要停止 {len(selected_users)} 个用户的交易吗？\n\n"
            "交易将会在当前周期完成后停止"
        )
        if not confirm:
            return

        logger.info(f"用户请求停止交易，共{len(selected_users)}个用户")
        self.status_label.configure(text=f"状态: 正在停止 {len(selected_users)} 个用户的交易...")

        # 在后台线程中执行停止操作
        def stop_worker():
            from concurrent.futures import ThreadPoolExecutor, as_completed

            success_count = 0
            failed_users = []

            with ThreadPoolExecutor(max_workers=10) as executor:
                future_to_user = {
                    executor.submit(self._stop_single_user_trading, username): username
                    for username in selected_users
                }

                for future in as_completed(future_to_user):
                    username = future_to_user[future]
                    try:
                        success, msg = future.result()
                        if success:
                            success_count += 1
                            logger.info(f"✅ {username}: 停止命令已发送")
                        else:
                            failed_users.append(f"{username}: {msg}")
                            logger.error(f"❌ {username}: {msg}")
                    except Exception as e:
                        failed_users.append(f"{username}: {str(e)}")
                        logger.error(f"停止用户 {username} 交易异常: {e}")

            # 更新UI
            self.is_trading = False
            self.is_monitoring = False
            self.parent.after(0, lambda: self.start_trading_btn.configure(state="normal"))
            self.parent.after(0, lambda: self.stop_trading_btn.configure(state="disabled"))

            result_msg = f"停止命令已发送\n\n成功: {success_count}/{len(selected_users)}"
            if failed_users:
                result_msg += f"\n\n失败:\n" + "\n".join(failed_users[:5])
                if len(failed_users) > 5:
                    result_msg += f"\n...还有 {len(failed_users) - 5} 个"

            self.parent.after(0, lambda: self.status_label.configure(text="状态: 已停止"))
            self.parent.after(0, lambda: messagebox.showinfo("停止完成", result_msg))
            logger.info(f"停止交易完成: 成功{success_count}个, 失败{len(failed_users)}个")

        threading.Thread(target=stop_worker, daemon=True).start()

    def _stop_single_user_trading(self, username):
        """停止单个用户的交易"""
        try:
            # 获取用户绑定信息
            logger.info(f"[停止调试] 查询用户绑定: username='{username}', type={type(username)}, repr={repr(username)}")
            logger.info(f"[停止调试] bindings字典keys前5个: {list(self.config_manager.bindings.keys())[:5]}")
            binding = self.config_manager.get_user_binding(username)
            logger.info(f"[停止调试] 用户{username}: binding={'有' if binding else '无'}")
            if not binding:
                return False, "未绑定服务器"

            logger.info(f"[停止调试] 用户{username}: 绑定IP={binding.server_info.ip}, available_servers数量={len(self.config_manager.available_servers)}")

            # 🔍 从available_servers里找到对应IP的服务器（确保使用最新密码）
            server_info = None
            for server in self.config_manager.available_servers:
                if server.ip == binding.server_info.ip:
                    server_info = server
                    break

            if not server_info:
                logger.error(f"未找到服务器 {binding.server_info.ip} 的当前配置")
                logger.error(f"available_servers列表: {[s.ip for s in self.config_manager.available_servers[:5]]}")
                return False, "服务器配置未找到"

            # 执行停止命令
            stop_cmd = f'cd /root && python3 web_trading_agent.py stop "{username}"'
            success, output, error = self.server_manager.execute_command(server_info, stop_cmd)

            if success:
                # 检查输出
                combined_output = output + error
                if "停止信号已发送" in combined_output or "success" in combined_output.lower():
                    return True, "停止信号已发送"
                else:
                    return True, "命令已执行"
            else:
                return False, f"命令执行失败: {error[:50]}"

        except Exception as e:
            logger.error(f"停止用户 {username} 交易异常: {e}")
            return False, f"异常: {str(e)}"

    def query_trading_status(self):
        """查询交易状态"""
        selected_users = self.get_selected_users()
        if not selected_users:
            messagebox.showwarning("提示", "请选择用户")
            return

        status_text = f"交易状态查询 ({len(selected_users)}个用户)\n\n"

        for username in selected_users:
            progress_info = self.user_progress.get(username, {"current": 0, "status": "未开始"})
            target = self.user_targets.get(username, 0)
            current = progress_info['current']
            status = progress_info['status']

            progress_pct = (current / target * 100) if target > 0 else 0
            status_text += f"{username}:\n"
            status_text += f"  进度: {current:.2f}/{target:.2f} USDT ({progress_pct:.1f}%)\n"
            status_text += f"  状态: {status}\n\n"

        messagebox.showinfo("状态查询", status_text)

    def verify_tokens(self):
        """验证选中用户的Token有效性 - 并发版本"""
        from concurrent.futures import ThreadPoolExecutor, as_completed
        import threading

        try:
            selected_users = self.get_selected_users()
            if not selected_users:
                messagebox.showwarning("提示", "请先选择要验证的用户")
                return

            # 确认操作
            confirm = messagebox.askyesno(
                "确认验证",
                f"将验证以下 {len(selected_users)} 个用户的Token状态\n\n是否继续？"
            )
            if not confirm:
                return

            # 禁用按钮
            self.verify_token_btn.configure(state="disabled", text="验证中...")

            # 结果列表
            valid_users = []
            invalid_users = []
            error_users = []
            lock = threading.Lock()

            def verify_thread():
                try:
                    def verify_single_user(username):
                        """验证单个用户Token"""
                        try:
                            # 更新状态
                            self.update_user_status(username, "验证中...")

                            # 获取服务器信息
                            binding = self.config_manager.get_user_binding(username)
                            if not binding:
                                return username, False, "未绑定服务器", None

                            # 验证token
                            is_valid, message = self.verify_user_token(username, binding.server_info)
                            return username, is_valid, message, None

                        except Exception as e:
                            logger.error(f"验证用户 {username} Token失败: {e}")
                            return username, False, None, str(e)

                    # 使用线程池并发验证（最多20个并发）
                    max_workers = min(20, len(selected_users))
                    with ThreadPoolExecutor(max_workers=max_workers) as executor:
                        future_to_user = {
                            executor.submit(verify_single_user, username): username
                            for username in selected_users
                        }

                        for future in as_completed(future_to_user):
                            username, is_valid, message, error = future.result()
                            with lock:
                                if error:
                                    error_users.append((username, error))
                                    self.update_user_status(username, f"❌ 错误")
                                elif is_valid:
                                    valid_users.append((username, message))
                                    self.update_user_status(username, f"✅ Token有效")
                                else:
                                    invalid_users.append((username, message))
                                    self.update_user_status(username, f"❌ Token失效")

                    # 如果有失效或错误的用户，生成记录文件
                    saved_file = None
                    if invalid_users or error_users:
                        try:
                            from datetime import datetime
                            import os

                            # 创建目录结构：token每日记录/2025-11-03/
                            today = datetime.now().strftime("%Y-%m-%d")
                            record_dir = os.path.join("token每日记录", today)
                            os.makedirs(record_dir, exist_ok=True)

                            # 生成文件名：失效token记录_17-55-57.txt
                            current_time = datetime.now().strftime("%H-%M-%S")
                            record_file = os.path.join(record_dir, f"失效token记录_{current_time}.txt")

                            # 写入记录
                            with open(record_file, 'w', encoding='utf-8') as f:
                                f.write(f"Token验证记录 (Web交易) - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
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
                            saved_file = record_file

                        except Exception as e:
                            logger.error(f"保存Token验证记录失败: {e}")

                    # 显示验证结果
                    self.parent.after(0, lambda file=saved_file: self.show_verify_result(valid_users, invalid_users, error_users, file))

                except Exception as e:
                    logger.error(f"Token验证失败: {e}")
                    error_msg = str(e)
                    self.parent.after(0, lambda msg=error_msg: messagebox.showerror("错误", f"验证失败: {msg}"))

                finally:
                    # 恢复按钮状态
                    self.parent.after(0, lambda: self.verify_token_btn.configure(state="normal", text="🔍 验证Token"))

            # 启动验证线程
            threading.Thread(target=verify_thread, daemon=True).start()

        except Exception as e:
            logger.error(f"启动Token验证失败: {e}")
            messagebox.showerror("错误", f"启动验证失败: {e}")

    def update_user_status(self, username: str, status: str):
        """更新用户状态"""
        # 更新内存中的状态
        if username not in self.user_progress:
            self.user_progress[username] = {"current": 0.0, "status": status}
        else:
            self.user_progress[username]["status"] = status

        # 更新Treeview显示
        self.parent.after(0, lambda: self.refresh_user_in_tree(username))

    def refresh_user_in_tree(self, username: str):
        """刷新树中某个用户的显示"""
        for item in self.user_tree.get_children():
            username_display = self.user_tree.item(item, "values")[0]
            # 移除可能的前缀标记
            clean_username = username_display.replace("👤 ", "").strip()
            if clean_username == username:
                # 获取当前数据
                target = self.user_targets.get(username, 16400.0)
                progress_data = self.user_progress.get(username, {"current": 0.0, "status": "待启动"})
                current = progress_data.get("current", 0.0)
                status = progress_data.get("status", "待启动")

                # 根据交易模式更新显示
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

        # 如果保存了文件，显示文件路径
        if saved_file:
            result_text += f"\n📝 详细记录已保存到:\n{saved_file}"

        messagebox.showinfo("验证结果", result_text)

    # ==================== 清仓功能 ====================

    def clear_selected_users_position(self):
        """清仓选中用户的指定代币"""
        # 获取代币符号
        token_symbol = self.clear_token_entry.get().strip().upper()
        if not token_symbol:
            messagebox.showwarning("提示", "请输入要清仓的代币符号")
            return

        # 获取选中的用户
        selected_users = self.get_selected_users()
        if not selected_users:
            messagebox.showwarning("提示", "请先选择要清仓的用户")
            return

        # 确认操作
        confirm = messagebox.askyesno(
            "确认清仓",
            f"⚠️ 警告：将清空以下 {len(selected_users)} 个用户的 {token_symbol} 代币持仓！\n\n"
            f"此操作不可撤销，是否继续？"
        )
        if not confirm:
            return

        # 启动清仓任务
        logger.info(f"开始清仓任务: {token_symbol}，用户数: {len(selected_users)}")
        self.start_clear_position_task(selected_users, token_symbol)

    def start_clear_position_task(self, usernames, token_symbol):
        """开始清仓任务"""
        def clear_thread():
            from concurrent.futures import ThreadPoolExecutor, as_completed
            import threading

            try:
                self.clear_position_btn.configure(state="disabled")
                success_count = 0
                completed_count = 0
                total_count = len(usernames)
                lock = threading.Lock()

                # 存储清仓结果
                clear_results = []

                def clear_single_user(username):
                    """清仓单个用户的代币"""
                    nonlocal completed_count, success_count
                    try:
                        # 获取用户绑定信息
                        binding = self.config_manager.get_user_binding(username)
                        if not binding:
                            raise Exception("未绑定服务器")

                        server_info = binding.server_info
                        if not server_info:
                            raise Exception("无服务器信息")

                        # 执行清仓命令
                        command = f'cd /root && python3 web_trading_agent.py clear_token "{username}" "{token_symbol}"'
                        success, output, error = self.server_manager.execute_command(server_info, command)

                        # 更新进度
                        with lock:
                            completed_count += 1
                            progress = completed_count / total_count
                            self.parent.after(0, lambda: self.clear_progress.set(progress))
                            self.parent.after(0, lambda: self.clear_status_label.configure(
                                text=f"清仓中: {completed_count}/{total_count}"
                            ))

                            # 解析结果
                            result_info = {
                                'username': username,
                                'server': server_info.ip,
                                'success': False,
                                'message': ''
                            }

                            combined_output = output + error
                            if success or "清仓成功" in combined_output:
                                # 检查输出中的结果标志
                                if "清仓成功" in combined_output or "清仓完成" in combined_output:
                                    success_count += 1
                                    result_info['success'] = True
                                    result_info['message'] = f"{token_symbol} 代币已清仓"
                                elif "无持仓" in combined_output or "余额" in combined_output and "0" in combined_output:
                                    result_info['message'] = f"无 {token_symbol} 持仓"
                                else:
                                    result_info['message'] = combined_output[:100] if combined_output else "清仓命令已执行"
                            else:
                                result_info['message'] = f"错误: {error[:100] if error else '未知错误'}"

                            clear_results.append(result_info)
                            logger.info(f"清仓{username}: {result_info['message']}")

                    except Exception as e:
                        logger.error(f"清仓用户{username}失败: {e}")
                        with lock:
                            completed_count += 1
                            self.parent.after(0, lambda: self.clear_progress.set(completed_count / total_count))
                            self.parent.after(0, lambda: self.clear_status_label.configure(
                                text=f"清仓中: {completed_count}/{total_count}"
                            ))

                            clear_results.append({
                                'username': username,
                                'server': 'N/A',
                                'success': False,
                                'message': str(e)
                            })

                # 使用线程池并发清仓（最多10个并发）
                max_workers = min(10, len(usernames))
                with ThreadPoolExecutor(max_workers=max_workers) as executor:
                    futures = {executor.submit(clear_single_user, username): username for username in usernames}
                    for future in as_completed(futures):
                        pass

                # 完成
                self.parent.after(0, lambda: self.clear_progress.set(1.0))
                self.parent.after(0, lambda: self.clear_status_label.configure(
                    text=f"清仓完成: 成功 {success_count}/{len(usernames)}"
                ))

                # 显示清仓结果窗口
                self.parent.after(0, lambda: self.show_clear_results_dialog(token_symbol, clear_results, success_count, len(usernames)))
                logger.info(f"清仓任务完成: 成功{success_count}/{total_count}")

                # 🆕 检查并记录剩余持仓
                logger.info(f"📦 开始检查 {token_symbol} 剩余持仓...")
                position_file = self.collect_position_records(token_symbol)
                if position_file:
                    logger.info(f"📝 已保存持仓记录到: {position_file}")
                    # GUI提示有剩余持仓
                    self.parent.after(0, lambda: messagebox.showwarning(
                        "持仓提醒",
                        f"⚠️ 部分用户有 {token_symbol} 剩余持仓未清空！\n\n"
                        f"详情请查看:\n{position_file}"
                    ))

            except Exception as e:
                logger.error(f"清仓任务失败: {e}")
                self.parent.after(0, lambda: messagebox.showerror("错误", f"清仓任务失败:\n{e}"))

            finally:
                self.parent.after(0, lambda: self.clear_position_btn.configure(state="normal"))
                self.parent.after(0, lambda: self.clear_progress.set(0))
                self.parent.after(0, lambda: self.clear_status_label.configure(text=""))

        threading.Thread(target=clear_thread, daemon=True).start()

    def show_clear_results_dialog(self, token_symbol, results, success_count, total_count):
        """显示清仓结果对话框"""
        import tkinter as tk
        from tkinter import ttk

        try:
            # 创建结果窗口
            dialog = tk.Toplevel(self.parent)
            dialog.title(f"{token_symbol} 清仓结果")
            dialog.geometry("900x600")

            # 标题框架
            title_frame = tk.Frame(dialog, bg="#2E86DE")
            title_frame.pack(fill="x", padx=10, pady=10)

            title_text = f"🧹 {token_symbol} 清仓结果\n成功: {success_count}/{total_count}"
            title_label = tk.Label(
                title_frame,
                text=title_text,
                font=("Microsoft YaHei UI", 12, "bold"),
                bg="#2E86DE",
                fg="white",
                pady=10
            )
            title_label.pack()

            # 创建表格框架
            tree_frame = tk.Frame(dialog)
            tree_frame.pack(fill="both", expand=True, padx=10, pady=5)

            # 创建滚动条
            v_scrollbar = ttk.Scrollbar(tree_frame, orient="vertical")
            v_scrollbar.pack(side="right", fill="y")

            # 创建Treeview表格
            columns = ("用户名", "服务器", "状态", "消息")
            tree = ttk.Treeview(
                tree_frame,
                columns=columns,
                show="headings",
                yscrollcommand=v_scrollbar.set,
                height=20
            )

            v_scrollbar.config(command=tree.yview)

            # 设置列标题和宽度
            tree.heading("用户名", text="用户名")
            tree.heading("服务器", text="服务器")
            tree.heading("状态", text="状态")
            tree.heading("消息", text="消息")

            tree.column("用户名", width=150, anchor="w")
            tree.column("服务器", width=130, anchor="center")
            tree.column("状态", width=80, anchor="center")
            tree.column("消息", width=400, anchor="w")

            # 配置标签颜色
            tree.tag_configure("success", background="#C8F7DC", foreground="#00563B")
            tree.tag_configure("failed", background="#FFD6D6", foreground="#990000")

            # 插入数据
            for result in results:
                username = result.get('username', '未知')
                server = result.get('server', 'N/A')
                is_success = result.get('success', False)
                message = result.get('message', '')

                status_text = "✅ 成功" if is_success else "❌ 失败"
                tag = "success" if is_success else "failed"

                tree.insert(
                    "",
                    "end",
                    values=(username, server, status_text, message),
                    tags=(tag,)
                )

            tree.pack(fill="both", expand=True)

            # 关闭按钮
            close_btn = tk.Button(
                dialog,
                text="关闭",
                command=dialog.destroy,
                font=("Microsoft YaHei UI", 10),
                bg="#757575",
                fg="white",
                padx=20,
                pady=5,
                relief="raised",
                cursor="hand2"
            )
            close_btn.pack(pady=10)

            # 居中显示窗口
            dialog.update_idletasks()
            x = (dialog.winfo_screenwidth() // 2) - (dialog.winfo_width() // 2)
            y = (dialog.winfo_screenheight() // 2) - (dialog.winfo_height() // 2)
            dialog.geometry(f"+{x}+{y}")

        except Exception as e:
            logger.error(f"显示清仓结果对话框失败: {e}")
            messagebox.showinfo("清仓完成", f"成功: {success_count}/{total_count}")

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
            import re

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

    # ==================== 查询余额功能 ====================

    def query_selected_users_balance(self):
        """查询选中用户的账户余额"""
        # 获取选中的用户
        selected_users = self.get_selected_users()
        if not selected_users:
            messagebox.showwarning("提示", "请先选择要查询余额的用户")
            return

        # 启动查询任务
        logger.info(f"开始查询余额任务，用户数: {len(selected_users)}")
        self.start_query_balance_task(selected_users)

    def start_query_balance_task(self, usernames):
        """开始查询余额任务"""
        def query_thread():
            from concurrent.futures import ThreadPoolExecutor, as_completed
            import threading

            try:
                self.query_balance_btn.configure(state="disabled")
                success_count = 0
                completed_count = 0
                total_count = len(usernames)
                lock = threading.Lock()

                # 存储查询结果
                balance_results = []

                def query_single_user_balance(username):
                    """查询单个用户的余额"""
                    nonlocal completed_count, success_count
                    try:
                        # 获取用户绑定信息
                        binding = self.config_manager.get_user_binding(username)
                        if not binding:
                            raise Exception("未绑定服务器")

                        server_info = binding.server_info
                        if not server_info:
                            raise Exception("无服务器信息")

                        # 执行查询余额命令
                        command = f'cd /root && python3 web_trading_agent.py query_balance "{username}"'
                        success, output, error = self.server_manager.execute_command(server_info, command)

                        # 更新进度
                        with lock:
                            completed_count += 1
                            progress = completed_count / total_count
                            self.parent.after(0, lambda: self.balance_progress.set(progress))
                            self.parent.after(0, lambda: self.balance_status_label.configure(
                                text=f"查询中: {completed_count}/{total_count}"
                            ))

                            # 解析结果
                            result_info = {
                                'username': username,
                                'server': server_info.ip,
                                'success': False,
                                'balances': {},
                                'message': ''
                            }

                            # 解析JSON输出
                            combined_output = output + error
                            try:
                                # 查找JSON数据（查找 {"success" 开头的JSON）
                                json_start = combined_output.find('{"success"')
                                if json_start != -1:
                                    json_str = combined_output[json_start:].strip()
                                    # 找到第一个完整的JSON对象（到对应的}结束）
                                    brace_count = 0
                                    json_end = json_start
                                    for i, char in enumerate(combined_output[json_start:]):
                                        if char == '{':
                                            brace_count += 1
                                        elif char == '}':
                                            brace_count -= 1
                                            if brace_count == 0:
                                                json_end = json_start + i + 1
                                                break
                                    json_str = combined_output[json_start:json_end]
                                    data = json.loads(json_str)

                                    if data.get('success'):
                                        success_count += 1
                                        result_info['success'] = True
                                        result_info['balances'] = data.get('balances', {})

                                        # 格式化余额信息
                                        balance_strs = []
                                        for account, amount in result_info['balances'].items():
                                            balance_strs.append(f"{account}: {amount:.2f} USDT")
                                        result_info['message'] = " | ".join(balance_strs) if balance_strs else "所有账户余额为0"
                                    else:
                                        result_info['message'] = f"查询失败: {data.get('error', '未知错误')}"
                                else:
                                    result_info['message'] = "无法解析返回数据"
                            except json.JSONDecodeError as e:
                                result_info['message'] = f"JSON解析失败: {str(e)}"
                            except Exception as e:
                                result_info['message'] = f"数据处理失败: {str(e)}"

                            balance_results.append(result_info)
                            logger.info(f"查询{username}余额: {result_info['message']}")

                    except Exception as e:
                        logger.error(f"查询用户{username}余额失败: {e}")
                        with lock:
                            completed_count += 1
                            self.parent.after(0, lambda: self.balance_progress.set(completed_count / total_count))
                            self.parent.after(0, lambda: self.balance_status_label.configure(
                                text=f"查询中: {completed_count}/{total_count}"
                            ))

                            balance_results.append({
                                'username': username,
                                'server': 'N/A',
                                'success': False,
                                'balances': {},
                                'message': str(e)
                            })

                # 使用线程池并发查询（最多10个并发）
                max_workers = min(10, len(usernames))
                with ThreadPoolExecutor(max_workers=max_workers) as executor:
                    futures = {executor.submit(query_single_user_balance, username): username for username in usernames}
                    for future in as_completed(futures):
                        pass

                # 完成
                self.parent.after(0, lambda: self.balance_progress.set(1.0))
                self.parent.after(0, lambda: self.balance_status_label.configure(
                    text=f"查询完成: 成功 {success_count}/{len(usernames)}"
                ))

                # 显示查询结果窗口
                self.parent.after(0, lambda: self.show_balance_results_dialog(balance_results, success_count, len(usernames)))
                logger.info(f"余额查询任务完成: 成功{success_count}/{total_count}")

            except Exception as e:
                logger.error(f"余额查询任务失败: {e}")
                self.parent.after(0, lambda: messagebox.showerror("错误", f"余额查询任务失败:\n{e}"))

            finally:
                self.parent.after(0, lambda: self.query_balance_btn.configure(state="normal"))
                self.parent.after(0, lambda: self.balance_progress.set(0))
                self.parent.after(0, lambda: self.balance_status_label.configure(text=""))

        threading.Thread(target=query_thread, daemon=True).start()

    def show_balance_results_dialog(self, results, success_count, total_count):
        """显示余额查询结果对话框"""
        import tkinter as tk
        from tkinter import ttk

        try:
            # 创建结果窗口
            dialog = tk.Toplevel(self.parent)
            dialog.title("账户余额查询结果")
            dialog.geometry("1200x600")

            # 标题框架
            title_frame = tk.Frame(dialog, bg="#2196F3")
            title_frame.pack(fill="x", padx=10, pady=10)

            title_text = f"💰 账户余额查询结果\n成功: {success_count}/{total_count}"
            title_label = tk.Label(
                title_frame,
                text=title_text,
                font=("Microsoft YaHei UI", 12, "bold"),
                bg="#2196F3",
                fg="white",
                pady=10
            )
            title_label.pack()

            # Treeview表格
            tree_frame = tk.Frame(dialog)
            tree_frame.pack(fill="both", expand=True, padx=10, pady=10)

            columns = ("用户名", "服务器", "现货(MAIN)", "资金(CARD)", "合约(FUTURE)", "理财(EARN)", "总计", "状态")
            tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=20)

            # 设置列标题
            for col in columns:
                tree.heading(col, text=col)

            # 设置列宽
            tree.column("用户名", width=120, anchor="w")
            tree.column("服务器", width=100, anchor="center")
            tree.column("现货(MAIN)", width=100, anchor="e")
            tree.column("资金(CARD)", width=100, anchor="e")
            tree.column("合约(FUTURE)", width=100, anchor="e")
            tree.column("理财(EARN)", width=100, anchor="e")
            tree.column("总计", width=110, anchor="e")
            tree.column("状态", width=150, anchor="w")

            # 配置标签颜色
            tree.tag_configure("success", background="#C8F7DC", foreground="#00563B")
            tree.tag_configure("failed", background="#FFD6D6", foreground="#990000")

            # 插入数据
            for result in results:
                username = result.get('username', '未知')
                server = result.get('server', 'N/A')
                is_success = result.get('success', False)
                balances = result.get('balances', {})
                message = result.get('message', '')

                # 获取各账户余额（数值）
                main_val = balances.get('MAIN', 0)
                card_val = balances.get('CARD', 0)
                future_val = balances.get('FUTURE', 0)
                earn_val = balances.get('EARN', 0) + balances.get('SAVING', 0)  # 理财账户包括SAVING

                # 计算总计（包含所有账户类型）
                total_val = sum(balances.values()) if balances else 0

                # 格式化显示
                main_balance = f"{main_val:.2f}" if main_val > 0 else "-"
                card_balance = f"{card_val:.2f}" if card_val > 0 else "-"
                future_balance = f"{future_val:.2f}" if future_val > 0 else "-"
                earn_balance = f"{earn_val:.2f}" if earn_val > 0 else "-"
                total_balance = f"{total_val:.2f}" if total_val > 0 else "-"

                status_text = "✅ 查询成功" if is_success else f"❌ {message}"
                tag = "success" if is_success else "failed"

                tree.insert(
                    "",
                    "end",
                    values=(username, server, main_balance, card_balance, future_balance, earn_balance, total_balance, status_text),
                    tags=(tag,)
                )

            # 添加滚动条
            scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
            tree.configure(yscrollcommand=scrollbar.set)
            tree.pack(side="left", fill="both", expand=True)
            scrollbar.pack(side="right", fill="y")

            # 关闭按钮
            close_btn = tk.Button(
                dialog,
                text="关闭",
                command=dialog.destroy,
                font=("Microsoft YaHei UI", 10),
                bg="#757575",
                fg="white",
                padx=20,
                pady=5,
                relief="raised",
                cursor="hand2"
            )
            close_btn.pack(pady=10)

            # 居中显示窗口
            dialog.update_idletasks()
            x = (dialog.winfo_screenwidth() // 2) - (dialog.winfo_width() // 2)
            y = (dialog.winfo_screenheight() // 2) - (dialog.winfo_height() // 2)
            dialog.geometry(f"+{x}+{y}")

        except Exception as e:
            logger.error(f"显示余额查询结果对话框失败: {e}")
            messagebox.showinfo("查询完成", f"成功: {success_count}/{total_count}")

    # ==================== 开通合约账户功能 ====================

    def open_selected_users_futures(self):
        """开通选中用户的合约账户"""
        # 获取选中的用户
        selected_users = self.get_selected_users()
        if not selected_users:
            messagebox.showwarning("提示", "请先选择要开通合约账户的用户")
            return

        # 确认操作
        confirm = messagebox.askyesno(
            "确认开通",
            f"将为以下 {len(selected_users)} 个用户开通合约账户\n\n"
            f"已开通的用户会自动跳过，是否继续？"
        )
        if not confirm:
            return

        # 启动开通任务
        logger.info(f"开始开通合约账户任务，用户数: {len(selected_users)}")
        self.start_open_futures_task(selected_users)

    def start_open_futures_task(self, usernames):
        """开始开通合约账户任务"""
        def open_thread():
            from concurrent.futures import ThreadPoolExecutor, as_completed
            import threading

            try:
                self.open_futures_btn.configure(state="disabled")
                success_count = 0
                completed_count = 0
                total_count = len(usernames)
                lock = threading.Lock()

                # 存储开通结果
                open_results = []

                def open_single_user_futures(username):
                    """开通单个用户的合约账户"""
                    nonlocal completed_count, success_count
                    try:
                        # 获取用户绑定信息
                        binding = self.config_manager.get_user_binding(username)
                        if not binding:
                            raise Exception("未绑定服务器")

                        server_info = binding.server_info
                        if not server_info:
                            raise Exception("无服务器信息")

                        # 执行开通合约命令
                        command = f'cd /root && python3 web_trading_agent.py open_futures "{username}"'
                        success, output, error = self.server_manager.execute_command(server_info, command)

                        # 更新进度
                        with lock:
                            completed_count += 1
                            progress = completed_count / total_count
                            self.parent.after(0, lambda: self.futures_progress.set(progress))
                            self.parent.after(0, lambda: self.futures_status_label.configure(
                                text=f"开通中: {completed_count}/{total_count}"
                            ))

                            # 解析结果
                            result_info = {
                                'username': username,
                                'server': server_info.ip,
                                'success': False,
                                'already_opened': False,
                                'message': ''
                            }

                            # 解析JSON输出
                            combined_output = output + error
                            try:
                                # 查找JSON数据（查找 {"success" 开头的JSON）
                                json_start = combined_output.find('{"success"')
                                if json_start != -1:
                                    json_str = combined_output[json_start:].strip()
                                    # 找到第一个完整的JSON对象（到对应的}结束）
                                    brace_count = 0
                                    json_end = json_start
                                    for i, char in enumerate(combined_output[json_start:]):
                                        if char == '{':
                                            brace_count += 1
                                        elif char == '}':
                                            brace_count -= 1
                                            if brace_count == 0:
                                                json_end = json_start + i + 1
                                                break
                                    json_str = combined_output[json_start:json_end]
                                    data = json.loads(json_str)

                                    if data.get('success'):
                                        success_count += 1
                                        result_info['success'] = True
                                        result_info['already_opened'] = data.get('already_opened', False)
                                        result_info['message'] = data.get('message', '开通成功')
                                    else:
                                        result_info['message'] = f"开通失败: {data.get('error', '未知错误')}"
                                else:
                                    result_info['message'] = "无法解析返回数据"
                            except json.JSONDecodeError as e:
                                result_info['message'] = f"JSON解析失败: {str(e)}"
                            except Exception as e:
                                result_info['message'] = f"数据处理失败: {str(e)}"

                            open_results.append(result_info)
                            logger.info(f"开通{username}合约: {result_info['message']}")

                    except Exception as e:
                        logger.error(f"开通用户{username}合约失败: {e}")
                        with lock:
                            completed_count += 1
                            self.parent.after(0, lambda: self.futures_progress.set(completed_count / total_count))
                            self.parent.after(0, lambda: self.futures_status_label.configure(
                                text=f"开通中: {completed_count}/{total_count}"
                            ))

                            open_results.append({
                                'username': username,
                                'server': 'N/A',
                                'success': False,
                                'already_opened': False,
                                'message': str(e)
                            })

                # 使用线程池并发开通（最多5个并发，因为浏览器操作比较重）
                max_workers = min(5, len(usernames))
                with ThreadPoolExecutor(max_workers=max_workers) as executor:
                    futures = {executor.submit(open_single_user_futures, username): username for username in usernames}
                    for future in as_completed(futures):
                        pass

                # 完成
                self.parent.after(0, lambda: self.futures_progress.set(1.0))
                self.parent.after(0, lambda: self.futures_status_label.configure(
                    text=f"开通完成: 成功 {success_count}/{len(usernames)}"
                ))

                # 显示开通结果窗口
                self.parent.after(0, lambda: self.show_futures_results_dialog(open_results, success_count, len(usernames)))
                logger.info(f"开通合约任务完成: 成功{success_count}/{total_count}")

            except Exception as e:
                logger.error(f"开通合约任务失败: {e}")
                self.parent.after(0, lambda: messagebox.showerror("错误", f"开通合约任务失败:\n{e}"))

            finally:
                self.parent.after(0, lambda: self.open_futures_btn.configure(state="normal"))
                self.parent.after(0, lambda: self.futures_progress.set(0))
                self.parent.after(0, lambda: self.futures_status_label.configure(text=""))

        threading.Thread(target=open_thread, daemon=True).start()

    def show_futures_results_dialog(self, results, success_count, total_count):
        """显示开通合约账户结果对话框"""
        import tkinter as tk
        from tkinter import ttk

        try:
            # 创建结果窗口
            dialog = tk.Toplevel(self.parent)
            dialog.title("开通合约账户结果")
            dialog.geometry("900x600")

            # 标题框架
            title_frame = tk.Frame(dialog, bg="#FF9800")
            title_frame.pack(fill="x", padx=10, pady=10)

            title_text = f"🚀 开通合约账户结果\n成功: {success_count}/{total_count}"
            title_label = tk.Label(
                title_frame,
                text=title_text,
                font=("Microsoft YaHei UI", 12, "bold"),
                bg="#FF9800",
                fg="white",
                pady=10
            )
            title_label.pack()

            # Treeview表格
            tree_frame = tk.Frame(dialog)
            tree_frame.pack(fill="both", expand=True, padx=10, pady=10)

            columns = ("用户名", "服务器", "状态", "消息")
            tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=20)

            # 设置列标题
            for col in columns:
                tree.heading(col, text=col)

            # 设置列宽
            tree.column("用户名", width=150, anchor="w")
            tree.column("服务器", width=130, anchor="center")
            tree.column("状态", width=100, anchor="center")
            tree.column("消息", width=380, anchor="w")

            # 配置标签颜色
            tree.tag_configure("success", background="#C8F7DC", foreground="#00563B")
            tree.tag_configure("already", background="#FFF4E5", foreground="#E65100")
            tree.tag_configure("failed", background="#FFD6D6", foreground="#990000")

            # 插入数据
            for result in results:
                username = result.get('username', '未知')
                server = result.get('server', 'N/A')
                is_success = result.get('success', False)
                already_opened = result.get('already_opened', False)
                message = result.get('message', '')

                if is_success and already_opened:
                    status_text = "⚡ 已开通"
                    tag = "already"
                elif is_success:
                    status_text = "✅ 开通成功"
                    tag = "success"
                else:
                    status_text = "❌ 失败"
                    tag = "failed"

                tree.insert(
                    "",
                    "end",
                    values=(username, server, status_text, message),
                    tags=(tag,)
                )

            # 添加滚动条
            scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
            tree.configure(yscrollcommand=scrollbar.set)
            tree.pack(side="left", fill="both", expand=True)
            scrollbar.pack(side="right", fill="y")

            # 关闭按钮
            close_btn = tk.Button(
                dialog,
                text="关闭",
                command=dialog.destroy,
                font=("Microsoft YaHei UI", 10),
                bg="#757575",
                fg="white",
                padx=20,
                pady=5,
                relief="raised",
                cursor="hand2"
            )
            close_btn.pack(pady=10)

            # 居中显示窗口
            dialog.update_idletasks()
            x = (dialog.winfo_screenwidth() // 2) - (dialog.winfo_width() // 2)
            y = (dialog.winfo_screenheight() // 2) - (dialog.winfo_height() // 2)
            dialog.geometry(f"+{x}+{y}")

        except Exception as e:
            logger.error(f"显示开通合约结果对话框失败: {e}")
            messagebox.showinfo("开通完成", f"成功: {success_count}/{total_count}")

    # ==================== 测试手机验证功能 ====================

    def test_phone_verify(self):
        """测试手机验证功能"""
        try:
            # 获取选中的用户（只支持单个用户）
            selected_users = self.get_selected_users()
            if not selected_users:
                messagebox.showwarning("提示", "请先选择要测试的用户")
                return

            if len(selected_users) > 1:
                messagebox.showwarning("提示", "测试手机验证只支持单个用户，请只选择一个用户")
                return

            username = selected_users[0]

            # 获取输入参数
            symbol = self.phone_verify_symbol_entry.get().strip().upper()
            if not symbol:
                messagebox.showerror("参数错误", "请输入代币符号")
                return

            try:
                amount = float(self.phone_verify_amount_entry.get().strip())
                if amount <= 0:
                    messagebox.showerror("参数错误", "买入金额必须大于0")
                    return
            except ValueError:
                messagebox.showerror("参数错误", "买入金额必须是数字")
                return

            # 获取服务器信息
            binding = self.config_manager.get_user_binding(username)
            if not binding:
                messagebox.showerror("错误", f"用户 {username} 未绑定服务器")
                return

            server_info = binding.server_info
            deployment_config = self.mode_manager.get_mode_info(username)
            if not deployment_config:
                messagebox.showerror("错误", f"用户 {username} 未部署Web模式")
                return

            web_port = deployment_config.get('web_port', 5002)

            # 禁用按钮，更新状态
            self.test_phone_verify_btn.configure(state="disabled")
            self.refresh_qr_btn.configure(state="disabled")
            self.phone_verify_status_label.configure(text="正在测试手机验证...")

            # 在后台线程执行
            def test_thread():
                try:
                    # 执行SSH命令测试手机验证（需要较长超时时间，因为要初始化浏览器、导航、买入等操作）
                    command = f'cd /root && python3 web_trading_agent.py test_phone_verify "{username}" "{symbol}" {amount}'
                    logger.info(f"执行手机验证测试命令: {command}")

                    # 设置超时时间为150秒（2.5分钟），足够完成买入+检测+截图
                    success, output, error = self.server_manager.execute_command(server_info, command, timeout=150)

                    # 解析JSON输出
                    combined_output = output + error
                    logger.info(f"命令输出: {combined_output}")

                    try:
                        # 查找JSON数据（查找 {"success" 开头的JSON）
                        json_start = combined_output.find('{"success"')
                        if json_start != -1:
                            json_str = combined_output[json_start:].strip()
                            # 找到第一个完整的JSON对象
                            brace_count = 0
                            json_end = json_start
                            for i, char in enumerate(combined_output[json_start:]):
                                if char == '{':
                                    brace_count += 1
                                elif char == '}':
                                    brace_count -= 1
                                    if brace_count == 0:
                                        json_end = json_start + i + 1
                                        break
                            json_str = combined_output[json_start:json_end]
                            result = json.loads(json_str)
                        else:
                            # 如果没有找到JSON，检查是否执行成功（通过关键日志判断）
                            if "买入成功，未触发手机验证" in combined_output or "买入成功" in combined_output:
                                # 构造默认成功结果
                                result = {
                                    'success': True,
                                    'has_verification': False,
                                    'message': '买入成功，未触发手机验证'
                                }
                            elif "检测到手机验证" in combined_output and "二维码已保存" in combined_output:
                                # 有验证但没有JSON，从日志提取路径
                                import re
                                path_match = re.search(r'/root/phone_verify_qr_[^\.]+\.png', combined_output)
                                screenshot_path = path_match.group(0) if path_match else None
                                result = {
                                    'success': True,
                                    'has_verification': True,
                                    'screenshot_path': screenshot_path,
                                    'message': '检测到手机验证，二维码已保存'
                                }
                            else:
                                # 真的找不到有效信息
                                result = None

                        # 处理result
                        if result and result.get('success'):
                                has_verification = result.get('has_verification', False)
                                message = result.get('message', '')

                                if has_verification:
                                    # 触发了手机验证，下载二维码截图
                                    screenshot_path = result.get('screenshot_path', '')
                                    if screenshot_path:
                                        # 下载到指定目录：D:\code-program\oneserver-binance\二维码\{username}\
                                        local_qr_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '二维码', username)
                                        os.makedirs(local_qr_dir, exist_ok=True)

                                        timestamp = time.strftime('%Y%m%d_%H%M%S')
                                        local_screenshot_path = os.path.join(local_qr_dir, f'phone_verify_qr_{timestamp}.png')

                                        # 使用SCP下载截图
                                        download_command = f'scp root@{server_info.ip}:{screenshot_path} "{local_screenshot_path}"'
                                        logger.info(f"下载二维码截图: {download_command}")
                                        os.system(download_command)

                                        if os.path.exists(local_screenshot_path):
                                            self.parent.after(0, lambda path=local_screenshot_path: self.phone_verify_status_label.configure(
                                                text=f"✅ 二维码已下载到: {path}", text_color="green"
                                            ))
                                            logger.info(f"✅ 二维码已下载: {local_screenshot_path}")
                                        else:
                                            self.parent.after(0, lambda: self.phone_verify_status_label.configure(
                                                text="❌ 下载截图失败", text_color="red"
                                            ))
                                    else:
                                        self.parent.after(0, lambda: self.phone_verify_status_label.configure(
                                            text="❌ 未返回截图路径", text_color="red"
                                        ))
                                else:
                                    # 没有触发手机验证
                                    self.parent.after(0, lambda: messagebox.showinfo(
                                        "测试结果", f"{message}\n买入成功但未触发手机验证弹窗"
                                    ))
                                    self.parent.after(0, lambda: self.phone_verify_status_label.configure(
                                        text="ℹ️ 未触发验证弹窗", text_color="orange"
                                    ))
                        elif result:
                            # result存在但success=False
                            error_msg = result.get('error', '未知错误')
                            self.parent.after(0, lambda msg=error_msg: messagebox.showerror(
                                "测试失败", f"执行失败:\n{msg}"
                            ))
                            self.parent.after(0, lambda msg=error_msg: self.phone_verify_status_label.configure(
                                text=f"❌ 测试失败: {msg}", text_color="red"
                            ))
                        else:
                            # result为None，真的无法解析
                            self.parent.after(0, lambda out=combined_output: messagebox.showerror(
                                "解析错误", f"无法解析命令输出:\n{out[:200]}"
                            ))
                            self.parent.after(0, lambda: self.phone_verify_status_label.configure(
                                text="❌ 解析失败", text_color="red"
                            ))
                    except json.JSONDecodeError as e:
                        logger.error(f"JSON解析失败: {e}")
                        self.parent.after(0, lambda: messagebox.showerror(
                            "解析错误", f"JSON解析失败:\n{str(e)}"
                        ))
                        self.parent.after(0, lambda: self.phone_verify_status_label.configure(
                            text="❌ JSON解析失败", text_color="red"
                        ))

                except Exception as e:
                    logger.error(f"手机验证测试异常: {e}")
                    self.parent.after(0, lambda: messagebox.showerror(
                        "错误", f"测试失败:\n{str(e)}"
                    ))
                    self.parent.after(0, lambda: self.phone_verify_status_label.configure(
                        text="❌ 测试异常", text_color="red"
                    ))

                finally:
                    # 恢复按钮
                    self.parent.after(0, lambda: self.test_phone_verify_btn.configure(state="normal"))
                    self.parent.after(0, lambda: self.refresh_qr_btn.configure(state="normal"))

            # 启动线程
            thread = threading.Thread(target=test_thread, daemon=True)
            thread.start()

        except Exception as e:
            logger.error(f"测试手机验证异常: {e}")
            messagebox.showerror("错误", f"测试失败:\n{str(e)}")
            self.test_phone_verify_btn.configure(state="normal")
            self.refresh_qr_btn.configure(state="normal")

    def show_phone_verify_qr_dialog(self, username, server_ip, web_port, qr_url, timestamp):
        """显示手机验证二维码弹窗"""
        import tkinter as tk
        from PIL import Image, ImageTk
        import io

        try:
            # 创建弹窗
            dialog = tk.Toplevel(self.parent)
            dialog.title(f"手机验证二维码 - {username}")
            dialog.geometry("500x650")
            dialog.resizable(False, False)

            # 标题
            title_frame = tk.Frame(dialog, bg="#9C27B0", height=60)
            title_frame.pack(fill="x")
            title_frame.pack_propagate(False)

            title_label = tk.Label(
                title_frame,
                text=f"📱 {username} - 手机验证二维码",
                font=("Microsoft YaHei UI", 14, "bold"),
                bg="#9C27B0",
                fg="white"
            )
            title_label.pack(expand=True)

            # 内容区域
            content_frame = tk.Frame(dialog, bg="white")
            content_frame.pack(fill="both", expand=True, padx=20, pady=20)

            # 二维码图片标签
            qr_label = tk.Label(content_frame, bg="white")
            qr_label.pack(pady=10)

            # 倒计时标签
            countdown_label = tk.Label(
                content_frame,
                text="剩余时间: 60秒",
                font=("Microsoft YaHei UI", 12),
                bg="white",
                fg="#9C27B0"
            )
            countdown_label.pack(pady=10)

            # 提示文本
            tip_label = tk.Label(
                content_frame,
                text="请使用手机扫描二维码完成验证\n二维码将在60秒后过期",
                font=("Microsoft YaHei UI", 10),
                bg="white",
                fg="gray"
            )
            tip_label.pack(pady=5)

            # 按钮区域
            button_frame = tk.Frame(content_frame, bg="white")
            button_frame.pack(pady=15)

            # 刷新按钮
            refresh_btn = tk.Button(
                button_frame,
                text="🔄 刷新二维码",
                command=lambda: refresh_qr(),
                font=("Microsoft YaHei UI", 10),
                bg="#9C27B0",
                fg="white",
                padx=20,
                pady=8,
                relief="raised",
                cursor="hand2"
            )
            refresh_btn.pack(side="left", padx=10)

            # 关闭按钮
            close_btn = tk.Button(
                button_frame,
                text="关闭",
                command=dialog.destroy,
                font=("Microsoft YaHei UI", 10),
                bg="#757575",
                fg="white",
                padx=20,
                pady=8,
                relief="raised",
                cursor="hand2"
            )
            close_btn.pack(side="left", padx=10)

            # 状态标签
            status_label = tk.Label(
                content_frame,
                text="",
                font=("Microsoft YaHei UI", 9),
                bg="white",
                fg="gray"
            )
            status_label.pack()

            # 存储定时器ID
            countdown_timer_id = None

            def load_qr_image():
                """加载二维码图片"""
                try:
                    response = requests.get(qr_url, timeout=10)
                    response.raise_for_status()

                    # 加载图片
                    img_data = io.BytesIO(response.content)
                    img = Image.open(img_data)

                    # 调整大小
                    img = img.resize((400, 400), Image.Resampling.LANCZOS)
                    photo = ImageTk.PhotoImage(img)

                    # 更新标签
                    qr_label.configure(image=photo)
                    qr_label.image = photo  # 保持引用

                    return True
                except Exception as e:
                    logger.error(f"加载二维码图片失败: {e}")
                    qr_label.configure(text="❌ 二维码加载失败", fg="red")
                    return False

            def update_countdown(remaining_seconds):
                """更新倒计时"""
                nonlocal countdown_timer_id

                if remaining_seconds > 0:
                    countdown_label.configure(
                        text=f"剩余时间: {remaining_seconds}秒",
                        fg="#9C27B0" if remaining_seconds > 10 else "#FF5722"
                    )
                    countdown_timer_id = dialog.after(1000, lambda: update_countdown(remaining_seconds - 1))
                else:
                    countdown_label.configure(text="⏰ 二维码已过期，请刷新", fg="red")

            def refresh_qr():
                """刷新二维码"""
                nonlocal countdown_timer_id, timestamp

                try:
                    refresh_btn.configure(state="disabled", text="刷新中...")
                    status_label.configure(text="正在刷新二维码...", fg="gray")

                    # 调用刷新接口
                    refresh_url = f"http://{server_ip}:{web_port}/api/refresh_face_qr"
                    response = requests.post(refresh_url, timeout=30)
                    result = response.json()

                    if result.get('success'):
                        # 停止旧的倒计时
                        if countdown_timer_id:
                            dialog.after_cancel(countdown_timer_id)

                        # 更新时间戳
                        timestamp = result.get('timestamp', time.time())

                        # 重新加载图片
                        if load_qr_image():
                            # 重新开始倒计时
                            elapsed = int(time.time() - timestamp)
                            remaining = max(0, 60 - elapsed)
                            update_countdown(remaining)
                            status_label.configure(text="✅ 二维码已刷新", fg="green")
                        else:
                            status_label.configure(text="❌ 加载新二维码失败", fg="red")
                    else:
                        error_msg = result.get('error', '未知错误')
                        status_label.configure(text=f"❌ 刷新失败: {error_msg}", fg="red")
                        messagebox.showerror("刷新失败", f"无法刷新二维码:\n{error_msg}")

                except Exception as e:
                    logger.error(f"刷新二维码失败: {e}")
                    status_label.configure(text="❌ 刷新异常", fg="red")
                    messagebox.showerror("错误", f"刷新二维码失败:\n{str(e)}")

                finally:
                    refresh_btn.configure(state="normal", text="🔄 刷新二维码")

            # 初始加载二维码
            if load_qr_image():
                # 开始倒计时
                elapsed = int(time.time() - timestamp)
                remaining = max(0, 60 - elapsed)
                update_countdown(remaining)

            # 居中显示
            dialog.update_idletasks()
            x = (dialog.winfo_screenwidth() // 2) - (dialog.winfo_width() // 2)
            y = (dialog.winfo_screenheight() // 2) - (dialog.winfo_height() // 2)
            dialog.geometry(f"+{x}+{y}")

            # 清理定时器
            def on_close():
                nonlocal countdown_timer_id
                if countdown_timer_id:
                    dialog.after_cancel(countdown_timer_id)
                dialog.destroy()

            dialog.protocol("WM_DELETE_WINDOW", on_close)

        except Exception as e:
            logger.error(f"显示二维码弹窗失败: {e}")
            messagebox.showerror("错误", f"无法显示二维码:\n{str(e)}")

    def show_phone_verify_qr_image(self, username, local_image_path, server_ip):
        """显示本地手机验证二维码截图"""
        import tkinter as tk
        from PIL import Image, ImageTk

        try:
            # 创建弹窗
            dialog = tk.Toplevel(self.parent)
            dialog.title(f"手机验证二维码 - {username}")
            dialog.geometry("600x700")
            dialog.resizable(False, False)

            # 标题
            title_frame = tk.Frame(dialog, bg="#9C27B0", height=60)
            title_frame.pack(fill="x")
            title_frame.pack_propagate(False)

            title_label = tk.Label(
                title_frame,
                text=f"📱 {username} - 手机验证二维码",
                font=("Microsoft YaHei UI", 14, "bold"),
                bg="#9C27B0",
                fg="white"
            )
            title_label.pack(expand=True)

            # 内容区域
            content_frame = tk.Frame(dialog, bg="white")
            content_frame.pack(fill="both", expand=True, padx=20, pady=20)

            # 服务器信息
            info_label = tk.Label(
                content_frame,
                text=f"服务器: {server_ip}",
                font=("Microsoft YaHei UI", 10),
                bg="white",
                fg="gray"
            )
            info_label.pack(pady=5)

            # 二维码图片标签
            qr_label = tk.Label(content_frame, bg="white")
            qr_label.pack(pady=10)

            # 提示文本
            tip_label = tk.Label(
                content_frame,
                text="请使用手机扫描二维码完成验证\n注意: 二维码可能有60秒有效期限制",
                font=("Microsoft YaHei UI", 10),
                bg="white",
                fg="gray"
            )
            tip_label.pack(pady=10)

            # 按钮区域
            button_frame = tk.Frame(content_frame, bg="white")
            button_frame.pack(pady=15)

            # 关闭按钮
            close_btn = tk.Button(
                button_frame,
                text="关闭",
                command=dialog.destroy,
                font=("Microsoft YaHei UI", 10),
                bg="#757575",
                fg="white",
                padx=30,
                pady=10,
                relief="raised",
                cursor="hand2"
            )
            close_btn.pack()

            # 加载本地图片
            try:
                img = Image.open(local_image_path)

                # 调整大小保持宽高比
                max_size = (550, 450)
                img.thumbnail(max_size, Image.Resampling.LANCZOS)

                photo = ImageTk.PhotoImage(img)

                # 更新标签
                qr_label.configure(image=photo)
                qr_label.image = photo  # 保持引用

                logger.info(f"成功加载手机验证二维码截图: {local_image_path}")

            except Exception as e:
                logger.error(f"加载二维码图片失败: {e}")
                qr_label.configure(text=f"❌ 图片加载失败\n{str(e)}", fg="red")

            # 居中显示
            dialog.update_idletasks()
            x = (dialog.winfo_screenwidth() // 2) - (dialog.winfo_width() // 2)
            y = (dialog.winfo_screenheight() // 2) - (dialog.winfo_height() // 2)
            dialog.geometry(f"+{x}+{y}")

        except Exception as e:
            logger.error(f"显示二维码截图失败: {e}")
            messagebox.showerror("错误", f"无法显示二维码截图:\n{str(e)}")

    # ==================== 现货开通功能 ====================

    def open_selected_users_spot(self):
        """开通选中用户的现货交易"""
        # 获取选中的用户
        selected_users = self.get_selected_users()
        if not selected_users:
            messagebox.showwarning("提示", "请先选择要开通现货交易的用户")
            return

        # 确认操作
        confirm = messagebox.askyesno(
            "确认开通",
            f"将为以下 {len(selected_users)} 个用户开通现货交易\n\n"
            f"已开通的用户会自动跳过，是否继续？"
        )
        if not confirm:
            return

        # 启动开通任务
        logger.info(f"开始开通现货交易任务，用户数: {len(selected_users)}")
        self.start_open_spot_task(selected_users)

    def start_open_spot_task(self, usernames):
        """开始开通现货交易任务"""
        def open_thread():
            from concurrent.futures import ThreadPoolExecutor, as_completed
            import threading

            try:
                self.open_spot_btn.configure(state="disabled")
                success_count = 0
                completed_count = 0
                total_count = len(usernames)
                lock = threading.Lock()

                # 存储开通结果
                open_results = []

                def open_single_user_spot(username):
                    """开通单个用户的现货交易"""
                    nonlocal completed_count, success_count
                    try:
                        # 获取用户绑定信息
                        binding = self.config_manager.get_user_binding(username)
                        if not binding:
                            raise Exception("未绑定服务器")

                        server_info = binding.server_info
                        if not server_info:
                            raise Exception("无服务器信息")

                        # 执行开通现货命令
                        command = f'cd /root && python3 web_trading_agent.py open_spot "{username}"'
                        success, output, error = self.server_manager.execute_command(server_info, command)

                        # 更新进度
                        with lock:
                            completed_count += 1
                            progress = completed_count / total_count
                            self.parent.after(0, lambda: self.spot_progress.set(progress))
                            self.parent.after(0, lambda: self.spot_status_label.configure(
                                text=f"开通中: {completed_count}/{total_count}"
                            ))

                            # 解析结果
                            result_info = {
                                'username': username,
                                'server': server_info.ip,
                                'success': False,
                                'already_opened': False,
                                'message': ''
                            }

                            # 解析JSON输出
                            combined_output = output + error
                            try:
                                # 查找JSON数据（查找 {"success" 开头的JSON）
                                json_start = combined_output.find('{"success"')
                                if json_start != -1:
                                    json_str = combined_output[json_start:].strip()
                                    # 找到第一个完整的JSON对象（到对应的}结束）
                                    brace_count = 0
                                    json_end = json_start
                                    for i, char in enumerate(combined_output[json_start:]):
                                        if char == '{':
                                            brace_count += 1
                                        elif char == '}':
                                            brace_count -= 1
                                            if brace_count == 0:
                                                json_end = json_start + i + 1
                                                break
                                    json_str = combined_output[json_start:json_end]
                                    data = json.loads(json_str)

                                    if data.get('success'):
                                        success_count += 1
                                        result_info['success'] = True
                                        result_info['already_opened'] = data.get('already_opened', False)
                                        result_info['message'] = data.get('message', '开通成功')
                                    else:
                                        result_info['message'] = f"开通失败: {data.get('error', '未知错误')}"
                                else:
                                    result_info['message'] = f"开通失败: 未找到JSON输出"

                                logger.info(f"✅ {username} 开通现货: {result_info['message']}")
                            except json.JSONDecodeError as je:
                                result_info['message'] = f"JSON解析失败: {str(je)}"
                                logger.error(f"❌ {username} JSON解析失败: {je}")
                            except Exception as parse_error:
                                result_info['message'] = f"结果解析异常: {str(parse_error)}"
                                logger.error(f"❌ {username} 解析异常: {parse_error}")

                            open_results.append(result_info)

                    except Exception as e:
                        with lock:
                            completed_count += 1
                            progress = completed_count / total_count
                            self.parent.after(0, lambda: self.spot_progress.set(progress))

                            result_info = {
                                'username': username,
                                'server': server_info.ip if server_info else '未知',
                                'success': False,
                                'already_opened': False,
                                'message': f"异常: {str(e)}"
                            }
                            open_results.append(result_info)
                            logger.error(f"❌ {username} 开通现货异常: {e}")

                # 使用线程池并发执行
                logger.info(f"开始并发开通现货，用户数: {total_count}")
                with ThreadPoolExecutor(max_workers=5) as executor:
                    futures = [executor.submit(open_single_user_spot, username) for username in usernames]
                    for future in as_completed(futures):
                        try:
                            future.result()
                        except Exception as e:
                            logger.error(f"线程执行异常: {e}")

                # 所有任务完成，显示结果
                logger.info(f"现货开通任务完成: 成功 {success_count}/{total_count}")
                self.parent.after(0, lambda: self.show_open_spot_results_dialog(open_results, success_count, total_count))
                self.parent.after(0, lambda: self.spot_progress.set(0))
                self.parent.after(0, lambda: self.spot_status_label.configure(text=""))
                self.parent.after(0, lambda: self.open_spot_btn.configure(state="normal"))

            except Exception as e:
                logger.error(f"开通现货任务异常: {e}")
                self.parent.after(0, lambda: messagebox.showerror("错误", f"开通任务失败:\n{e}"))
                self.parent.after(0, lambda: self.open_spot_btn.configure(state="normal"))

        # 启动后台线程
        thread = threading.Thread(target=open_thread, daemon=True)
        thread.start()

    def show_open_spot_results_dialog(self, results, success_count, total_count):
        """显示现货开通结果对话框"""
        try:
            dialog = tk.Toplevel(self.parent)
            dialog.title("现货开通结果")
            dialog.geometry("800x500")
            dialog.transient(self.parent)

            # 标题
            title_label = tk.Label(
                dialog,
                text=f"现货开通完成: 成功 {success_count}/{total_count}",
                font=("Microsoft YaHei UI", 14, "bold"),
                bg="#f0f0f0",
                pady=10
            )
            title_label.pack(fill="x")

            # 创建Treeview
            tree_frame = tk.Frame(dialog)
            tree_frame.pack(fill="both", expand=True, padx=10, pady=10)

            columns = ("用户名", "服务器", "状态", "说明")
            tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=15)

            for col in columns:
                tree.heading(col, text=col)
                if col == "用户名":
                    tree.column(col, width=150)
                elif col == "服务器":
                    tree.column(col, width=150)
                elif col == "状态":
                    tree.column(col, width=100)
                else:
                    tree.column(col, width=300)

            # 添加滚动条
            scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
            tree.configure(yscrollcommand=scrollbar.set)

            tree.pack(side="left", fill="both", expand=True)
            scrollbar.pack(side="right", fill="y")

            # 填充数据
            for result in results:
                username = result.get('username', '未知')
                server = result.get('server', '未知')
                success = result.get('success', False)
                already_opened = result.get('already_opened', False)
                message = result.get('message', '')

                if success and already_opened:
                    status = "✓ 已开通"
                elif success:
                    status = "✓ 成功"
                else:
                    status = "✗ 失败"

                tree.insert("", "end", values=(username, server, status, message))

            # 关闭按钮
            close_btn = tk.Button(
                dialog,
                text="关闭",
                command=dialog.destroy,
                font=("Microsoft YaHei UI", 10),
                bg="#757575",
                fg="white",
                padx=20,
                pady=5,
                relief="raised",
                cursor="hand2"
            )
            close_btn.pack(pady=10)

            # 居中显示窗口
            dialog.update_idletasks()
            x = (dialog.winfo_screenwidth() // 2) - (dialog.winfo_width() // 2)
            y = (dialog.winfo_screenheight() // 2) - (dialog.winfo_height() // 2)
            dialog.geometry(f"+{x}+{y}")

        except Exception as e:
            logger.error(f"显示开通现货结果对话框失败: {e}")
            messagebox.showinfo("开通完成", f"成功: {success_count}/{total_count}")

    # ==================== 资金划转功能 ====================

    def transfer_selected_users(self):
        """划转选中用户的资金"""
        # 获取金额
        amount = self.transfer_amount_entry.get().strip()
        if not amount:
            messagebox.showwarning("提示", "请输入划转金额")
            return

        try:
            amount_float = float(amount)
            if amount_float <= 0:
                messagebox.showwarning("提示", "金额必须大于0")
                return
        except ValueError:
            messagebox.showwarning("提示", "请输入有效的金额")
            return

        # 获取划转类型
        kind_type = self.transfer_type_var.get()

        # 获取选中的用户
        selected_users = self.get_selected_users()
        if not selected_users:
            messagebox.showwarning("提示", "请先选择要划转的用户")
            return

        # 确认操作
        type_names = {
            "CARD_FUTURE": "资金 → 合约",
            "MAIN_FUTURE": "现货 → 合约",
            "MAIN_CARD": "现货 → 资金",
            "FUTURE_CARD": "合约 → 资金",
            "CARD_MAIN": "资金 → 现货",
            "FUTURE_MAIN": "合约 → 现货"
        }
        type_name = type_names.get(kind_type, kind_type)
        confirm = messagebox.askyesno(
            "确认划转",
            f"将为以下 {len(selected_users)} 个用户划转 {amount} USDT\n"
            f"划转类型: {type_name}\n\n"
            f"是否继续？"
        )
        if not confirm:
            return

        # 启动划转任务
        logger.info(f"开始划转任务: {amount} USDT ({kind_type})，用户数: {len(selected_users)}")
        self.start_transfer_task(selected_users, kind_type, amount)

    def start_transfer_task(self, usernames, kind_type, amount):
        """开始划转任务"""
        def transfer_thread():
            from concurrent.futures import ThreadPoolExecutor, as_completed
            import threading

            try:
                self.transfer_btn.configure(state="disabled")
                success_count = 0
                completed_count = 0
                total_count = len(usernames)
                lock = threading.Lock()

                # 存储划转结果
                transfer_results = []

                def transfer_single_user(username):
                    """划转单个用户"""
                    nonlocal completed_count, success_count
                    try:
                        # 获取用户绑定信息
                        binding = self.config_manager.get_user_binding(username)
                        if not binding:
                            raise Exception("未绑定服务器")

                        server_info = binding.server_info
                        if not server_info:
                            raise Exception("无服务器信息")

                        # 执行划转命令
                        command = f'cd /root && python3 web_trading_agent.py transfer "{username}" "{kind_type}" "{amount}"'
                        success, output, error = self.server_manager.execute_command(server_info, command)

                        # 更新进度
                        with lock:
                            completed_count += 1
                            progress = completed_count / total_count
                            self.parent.after(0, lambda: self.transfer_progress.set(progress))
                            self.parent.after(0, lambda: self.transfer_status_label.configure(
                                text=f"划转中: {completed_count}/{total_count}"
                            ))

                            # 解析结果
                            result_info = {
                                'username': username,
                                'server': server_info.ip,
                                'success': False,
                                'amount': amount,
                                'kindType': kind_type,
                                'message': ''
                            }

                            # 解析JSON输出
                            combined_output = output + error
                            try:
                                # 查找JSON数据（查找 {"success" 开头的JSON）
                                json_start = combined_output.find('{"success"')
                                if json_start != -1:
                                    json_str = combined_output[json_start:].strip()
                                    # 找到第一个完整的JSON对象
                                    brace_count = 0
                                    json_end = json_start
                                    for i, char in enumerate(combined_output[json_start:]):
                                        if char == '{':
                                            brace_count += 1
                                        elif char == '}':
                                            brace_count -= 1
                                            if brace_count == 0:
                                                json_end = json_start + i + 1
                                                break
                                    json_str = combined_output[json_start:json_end]
                                    data = json.loads(json_str)

                                    if data.get('success'):
                                        success_count += 1
                                        result_info['success'] = True
                                        result_info['message'] = data.get('message', '划转成功')
                                    else:
                                        result_info['message'] = f"划转失败: {data.get('error', '未知错误')}"
                                else:
                                    result_info['message'] = "无法解析返回数据"
                            except json.JSONDecodeError as e:
                                result_info['message'] = f"JSON解析失败: {str(e)}"
                            except Exception as e:
                                result_info['message'] = f"数据处理失败: {str(e)}"

                            transfer_results.append(result_info)
                            logger.info(f"划转{username}: {result_info['message']}")

                    except Exception as e:
                        logger.error(f"划转用户{username}失败: {e}")
                        with lock:
                            completed_count += 1
                            self.parent.after(0, lambda: self.transfer_progress.set(completed_count / total_count))
                            self.parent.after(0, lambda: self.transfer_status_label.configure(
                                text=f"划转中: {completed_count}/{total_count}"
                            ))

                            transfer_results.append({
                                'username': username,
                                'server': 'N/A',
                                'success': False,
                                'amount': amount,
                                'kindType': kind_type,
                                'message': str(e)
                            })

                # 使用线程池并发划转（最多10个并发）
                max_workers = min(10, len(usernames))
                with ThreadPoolExecutor(max_workers=max_workers) as executor:
                    futures = {executor.submit(transfer_single_user, username): username for username in usernames}
                    for future in as_completed(futures):
                        pass

                # 完成
                self.parent.after(0, lambda: self.transfer_progress.set(1.0))
                self.parent.after(0, lambda: self.transfer_status_label.configure(
                    text=f"划转完成: 成功 {success_count}/{len(usernames)}"
                ))

                # 显示划转结果窗口
                self.parent.after(0, lambda: self.show_transfer_results_dialog(transfer_results, success_count, len(usernames), kind_type, amount))
                logger.info(f"划转任务完成: 成功{success_count}/{total_count}")

            except Exception as e:
                logger.error(f"划转任务失败: {e}")
                self.parent.after(0, lambda: messagebox.showerror("错误", f"划转任务失败:\n{e}"))

            finally:
                self.parent.after(0, lambda: self.transfer_btn.configure(state="normal"))
                self.parent.after(0, lambda: self.transfer_progress.set(0))
                self.parent.after(0, lambda: self.transfer_status_label.configure(text=""))

        threading.Thread(target=transfer_thread, daemon=True).start()

    def show_transfer_results_dialog(self, results, success_count, total_count, kind_type, amount):
        """显示资金划转结果对话框"""
        import tkinter as tk
        from tkinter import ttk

        try:
            # 创建结果窗口
            dialog = tk.Toplevel(self.parent)
            dialog.title("资金划转结果")
            dialog.geometry("1000x600")

            # 标题框架
            title_frame = tk.Frame(dialog, bg="#4CAF50")
            title_frame.pack(fill="x", padx=10, pady=10)

            type_names = {
                "CARD_FUTURE": "资金 → 合约",
                "MAIN_FUTURE": "现货 → 合约",
                "MAIN_CARD": "现货 → 资金",
                "FUTURE_CARD": "合约 → 资金",
                "CARD_MAIN": "资金 → 现货",
                "FUTURE_MAIN": "合约 → 现货"
            }
            type_name = type_names.get(kind_type, kind_type)
            title_text = f"💸 资金划转结果\n{type_name} | 金额: {amount} USDT | 成功: {success_count}/{total_count}"
            title_label = tk.Label(
                title_frame,
                text=title_text,
                font=("Microsoft YaHei UI", 12, "bold"),
                bg="#4CAF50",
                fg="white",
                pady=10
            )
            title_label.pack()

            # Treeview表格
            tree_frame = tk.Frame(dialog)
            tree_frame.pack(fill="both", expand=True, padx=10, pady=10)

            columns = ("用户名", "服务器", "金额", "类型", "状态", "消息")
            tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=20)

            # 设置列标题
            for col in columns:
                tree.heading(col, text=col)

            # 设置列宽
            tree.column("用户名", width=150, anchor="w")
            tree.column("服务器", width=120, anchor="center")
            tree.column("金额", width=100, anchor="e")
            tree.column("类型", width=120, anchor="center")
            tree.column("状态", width=80, anchor="center")
            tree.column("消息", width=280, anchor="w")

            # 配置标签颜色
            tree.tag_configure("success", background="#C8F7DC", foreground="#00563B")
            tree.tag_configure("failed", background="#FFD6D6", foreground="#990000")

            # 插入数据
            for result in results:
                username = result.get('username', '未知')
                server = result.get('server', 'N/A')
                is_success = result.get('success', False)
                amount_val = result.get('amount', amount)
                kind_type_val = result.get('kindType', kind_type)
                message = result.get('message', '')

                type_display = "资金→合约" if kind_type_val == "CARD_FUTURE" else "现货→合约"
                status_text = "✅ 成功" if is_success else "❌ 失败"
                tag = "success" if is_success else "failed"

                tree.insert(
                    "",
                    "end",
                    values=(username, server, f"{amount_val} USDT", type_display, status_text, message),
                    tags=(tag,)
                )

            # 添加滚动条
            scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
            tree.configure(yscrollcommand=scrollbar.set)
            tree.pack(side="left", fill="both", expand=True)
            scrollbar.pack(side="right", fill="y")

            # 关闭按钮
            close_btn = tk.Button(
                dialog,
                text="关闭",
                command=dialog.destroy,
                font=("Microsoft YaHei UI", 10),
                bg="#757575",
                fg="white",
                padx=20,
                pady=5,
                relief="raised",
                cursor="hand2"
            )
            close_btn.pack(pady=10)

            # 居中显示窗口
            dialog.update_idletasks()
            x = (dialog.winfo_screenwidth() // 2) - (dialog.winfo_width() // 2)
            y = (dialog.winfo_screenheight() // 2) - (dialog.winfo_height() // 2)
            dialog.geometry(f"+{x}+{y}")

        except Exception as e:
            logger.error(f"显示划转结果对话框失败: {e}")
            messagebox.showinfo("划转完成", f"成功: {success_count}/{total_count}")

    # ==================== 合约交易功能 ====================

    def open_position_selected_users(self):
        """为选中用户开仓"""
        # 获取交易对
        symbol = self.futures_symbol_entry.get().strip().upper()
        if not symbol:
            messagebox.showwarning("提示", "请输入交易对")
            return

        # 获取方向
        direction = self.futures_direction_var.get()

        # 获取金额
        amount = self.futures_amount_entry.get().strip()
        if not amount:
            messagebox.showwarning("提示", "请输入开仓金额")
            return

        try:
            amount_float = float(amount)
            if amount_float <= 0:
                messagebox.showwarning("提示", "金额必须大于0")
                return
        except ValueError:
            messagebox.showwarning("提示", "请输入有效的金额")
            return

        # 获取选中的用户
        selected_users = self.get_selected_users()
        if not selected_users:
            messagebox.showwarning("提示", "请先选择要开仓的用户")
            return

        # 确认操作
        direction_name = "做多" if direction == "LONG" else "做空"
        confirm = messagebox.askyesno(
            "确认开仓",
            f"将为以下 {len(selected_users)} 个用户开仓:\n"
            f"交易对: {symbol}\n"
            f"方向: {direction_name}\n"
            f"金额: {amount} USDT\n\n"
            f"用户: {', '.join(selected_users[:5])}" + (f"... 等{len(selected_users)}个" if len(selected_users) > 5 else "")
        )

        if not confirm:
            return

        # 开始开仓任务
        self.start_open_position_task(selected_users, symbol, direction, amount)

    def start_open_position_task(self, usernames, symbol, direction, amount):
        """启动开仓任务（后台线程）"""
        def open_position_thread():
            results = []
            total = len(usernames)
            completed = 0
            success_count = 0

            # 禁用按钮
            self.parent.after(0, lambda: self.open_position_btn.configure(state="disabled"))
            self.parent.after(0, lambda: self.close_position_btn.configure(state="disabled"))
            self.parent.after(0, lambda: self.futures_progress.set(0))

            def open_position_single_user(username):
                """单个用户开仓"""
                try:
                    # 获取用户绑定信息
                    binding = self.config_manager.get_user_binding(username)
                    if not binding:
                        return {'success': False, 'username': username, 'error': '未绑定服务器'}

                    server_info = binding.server_info
                    if not server_info:
                        return {'success': False, 'username': username, 'error': '无服务器信息'}

                    command = f'cd /root && python3 web_trading_agent.py open_position "{username}" "{symbol}" "{direction}" "{amount}"'
                    success, output, error = self.server_manager.execute_command(server_info, command)

                    combined_output = output + '\n' + error
                    logger.info(f"开仓{username}输出: {combined_output}")

                    # 解析JSON结果
                    json_start = combined_output.find('{"success"')
                    if json_start != -1:
                        brace_count = 0
                        json_end = json_start
                        for i in range(json_start, len(combined_output)):
                            if combined_output[i] == '{':
                                brace_count += 1
                            elif combined_output[i] == '}':
                                brace_count -= 1
                                if brace_count == 0:
                                    json_end = i + 1
                                    break

                        if json_end > json_start:
                            json_str = combined_output[json_start:json_end]
                            data = json.loads(json_str)
                            return data

                    return {'success': False, 'username': username, 'error': 'JSON解析失败'}

                except Exception as e:
                    logger.error(f"开仓{username}失败: {e}")
                    return {'success': False, 'username': username, 'error': str(e)}

            with ThreadPoolExecutor(max_workers=10) as executor:
                # 提交所有任务
                future_to_username = {
                    executor.submit(open_position_single_user, username): username
                    for username in usernames
                }

                # 处理完成的任务
                for future in as_completed(future_to_username):
                    username = future_to_username[future]
                    try:
                        result = future.result()
                        results.append(result)

                        if result.get('success'):
                            success_count += 1
                            logger.info(f"开仓{username}: 成功")
                        else:
                            error_msg = result.get('error', '未知错误')
                            logger.error(f"开仓{username}: {error_msg}")

                    except Exception as e:
                        logger.error(f"开仓{username}异常: {e}")
                        results.append({'success': False, 'username': username, 'error': str(e)})

                    completed += 1
                    progress = completed / total
                    self.parent.after(0, lambda p=progress: self.futures_progress.set(p))
                    self.parent.after(0, lambda c=completed, t=total, s=success_count:
                                  self.futures_status_label.configure(text=f"开仓进度: {c}/{t} (成功: {s})"))

            # 显示结果
            self.parent.after(0, lambda: self.show_open_position_results_dialog(results, success_count, total))

            # 恢复按钮
            self.parent.after(0, lambda: self.open_position_btn.configure(state="normal"))
            self.parent.after(0, lambda: self.close_position_btn.configure(state="normal"))
            self.parent.after(0, lambda: self.futures_progress.set(0))
            self.parent.after(0, lambda: self.futures_status_label.configure(text=""))

        # 启动线程
        thread = threading.Thread(target=open_position_thread, daemon=True)
        thread.start()

    def show_open_position_results_dialog(self, results, success_count, total_count):
        """显示开仓结果对话框"""
        try:
            dialog = tk.Toplevel(self.parent)
            dialog.title("开仓结果")
            dialog.geometry("800x500")
            dialog.transient(self.parent)

            # 标题
            title_label = tk.Label(
                dialog,
                text=f"开仓完成: 成功 {success_count}/{total_count}",
                font=("Microsoft YaHei UI", 14, "bold"),
                bg="#f0f0f0",
                pady=10
            )
            title_label.pack(fill="x")

            # 创建Treeview
            tree_frame = tk.Frame(dialog)
            tree_frame.pack(fill="both", expand=True, padx=10, pady=10)

            columns = ("用户名", "交易对", "方向", "金额", "状态", "信息")
            tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=15)

            for col in columns:
                tree.heading(col, text=col)
                if col == "用户名":
                    tree.column(col, width=120)
                elif col == "交易对":
                    tree.column(col, width=100)
                elif col == "方向":
                    tree.column(col, width=80)
                elif col == "金额":
                    tree.column(col, width=100)
                elif col == "状态":
                    tree.column(col, width=80)
                else:
                    tree.column(col, width=200)

            # 添加滚动条
            scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
            tree.configure(yscrollcommand=scrollbar.set)

            tree.pack(side="left", fill="both", expand=True)
            scrollbar.pack(side="right", fill="y")

            # 填充数据
            for result in results:
                username = result.get('username', '未知')
                symbol = result.get('symbol', '-')
                direction = result.get('direction', '-')
                amount = result.get('amount', '-')
                status = "✅ 成功" if result.get('success') else "❌ 失败"
                message = result.get('message', result.get('error', '-'))

                tree.insert("", "end", values=(username, symbol, direction, amount, status, message))

            # 关闭按钮
            close_btn = tk.Button(
                dialog,
                text="关闭",
                command=dialog.destroy,
                font=("Microsoft YaHei UI", 10),
                bg="#757575",
                fg="white",
                padx=20,
                pady=5,
                relief="raised",
                cursor="hand2"
            )
            close_btn.pack(pady=10)

            # 居中显示窗口
            dialog.update_idletasks()
            x = (dialog.winfo_screenwidth() // 2) - (dialog.winfo_width() // 2)
            y = (dialog.winfo_screenheight() // 2) - (dialog.winfo_height() // 2)
            dialog.geometry(f"+{x}+{y}")

        except Exception as e:
            logger.error(f"显示开仓结果对话框失败: {e}")
            messagebox.showinfo("开仓完成", f"成功: {success_count}/{total_count}")

    def close_position_selected_users(self):
        """为选中用户平仓"""
        # 获取交易对
        symbol = self.futures_symbol_entry.get().strip().upper()
        if not symbol:
            messagebox.showwarning("提示", "请输入交易对")
            return

        # 获取选中的用户
        selected_users = self.get_selected_users()
        if not selected_users:
            messagebox.showwarning("提示", "请先选择要平仓的用户")
            return

        # 确认操作
        confirm = messagebox.askyesno(
            "确认平仓",
            f"将为以下 {len(selected_users)} 个用户平仓:\n"
            f"交易对: {symbol}\n\n"
            f"用户: {', '.join(selected_users[:5])}" + (f"... 等{len(selected_users)}个" if len(selected_users) > 5 else "")
        )

        if not confirm:
            return

        # 开始平仓任务
        self.start_close_position_task(selected_users, symbol)

    def start_close_position_task(self, usernames, symbol):
        """启动平仓任务（后台线程）"""
        def close_position_thread():
            results = []
            total = len(usernames)
            completed = 0
            success_count = 0

            # 禁用按钮
            self.parent.after(0, lambda: self.open_position_btn.configure(state="disabled"))
            self.parent.after(0, lambda: self.close_position_btn.configure(state="disabled"))
            self.parent.after(0, lambda: self.futures_progress.set(0))

            def close_position_single_user(username):
                """单个用户平仓"""
                try:
                    # 获取用户绑定信息
                    binding = self.config_manager.get_user_binding(username)
                    if not binding:
                        return {'success': False, 'username': username, 'error': '未绑定服务器'}

                    server_info = binding.server_info
                    if not server_info:
                        return {'success': False, 'username': username, 'error': '无服务器信息'}

                    command = f'cd /root && python3 web_trading_agent.py close_position "{username}" "{symbol}"'
                    success, output, error = self.server_manager.execute_command(server_info, command)

                    combined_output = output + '\n' + error
                    logger.info(f"平仓{username}输出: {combined_output}")

                    # 解析JSON结果
                    json_start = combined_output.find('{"success"')
                    if json_start != -1:
                        brace_count = 0
                        json_end = json_start
                        for i in range(json_start, len(combined_output)):
                            if combined_output[i] == '{':
                                brace_count += 1
                            elif combined_output[i] == '}':
                                brace_count -= 1
                                if brace_count == 0:
                                    json_end = i + 1
                                    break

                        if json_end > json_start:
                            json_str = combined_output[json_start:json_end]
                            data = json.loads(json_str)
                            return data

                    return {'success': False, 'username': username, 'error': 'JSON解析失败'}

                except Exception as e:
                    logger.error(f"平仓{username}失败: {e}")
                    return {'success': False, 'username': username, 'error': str(e)}

            with ThreadPoolExecutor(max_workers=10) as executor:
                # 提交所有任务
                future_to_username = {
                    executor.submit(close_position_single_user, username): username
                    for username in usernames
                }

                # 处理完成的任务
                for future in as_completed(future_to_username):
                    username = future_to_username[future]
                    try:
                        result = future.result()
                        results.append(result)

                        if result.get('success'):
                            success_count += 1
                            logger.info(f"平仓{username}: 成功")
                        else:
                            error_msg = result.get('error', '未知错误')
                            logger.error(f"平仓{username}: {error_msg}")

                    except Exception as e:
                        logger.error(f"平仓{username}异常: {e}")
                        results.append({'success': False, 'username': username, 'error': str(e)})

                    completed += 1
                    progress = completed / total
                    self.parent.after(0, lambda p=progress: self.futures_progress.set(p))
                    self.parent.after(0, lambda c=completed, t=total, s=success_count:
                                  self.futures_status_label.configure(text=f"平仓进度: {c}/{t} (成功: {s})"))

            # 显示结果
            self.parent.after(0, lambda: self.show_close_position_results_dialog(results, success_count, total))

            # 恢复按钮
            self.parent.after(0, lambda: self.open_position_btn.configure(state="normal"))
            self.parent.after(0, lambda: self.close_position_btn.configure(state="normal"))
            self.parent.after(0, lambda: self.futures_progress.set(0))
            self.parent.after(0, lambda: self.futures_status_label.configure(text=""))

        # 启动线程
        thread = threading.Thread(target=close_position_thread, daemon=True)
        thread.start()

    def show_close_position_results_dialog(self, results, success_count, total_count):
        """显示平仓结果对话框"""
        try:
            dialog = tk.Toplevel(self.parent)
            dialog.title("平仓结果")
            dialog.geometry("700x500")
            dialog.transient(self.parent)

            # 标题
            title_label = tk.Label(
                dialog,
                text=f"平仓完成: 成功 {success_count}/{total_count}",
                font=("Microsoft YaHei UI", 14, "bold"),
                bg="#f0f0f0",
                pady=10
            )
            title_label.pack(fill="x")

            # 创建Treeview
            tree_frame = tk.Frame(dialog)
            tree_frame.pack(fill="both", expand=True, padx=10, pady=10)

            columns = ("用户名", "交易对", "状态", "信息")
            tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=15)

            for col in columns:
                tree.heading(col, text=col)
                if col == "用户名":
                    tree.column(col, width=150)
                elif col == "交易对":
                    tree.column(col, width=120)
                elif col == "状态":
                    tree.column(col, width=100)
                else:
                    tree.column(col, width=300)

            # 添加滚动条
            scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
            tree.configure(yscrollcommand=scrollbar.set)

            tree.pack(side="left", fill="both", expand=True)
            scrollbar.pack(side="right", fill="y")

            # 填充数据
            for result in results:
                username = result.get('username', '未知')
                symbol = result.get('symbol', '-')
                status = "✅ 成功" if result.get('success') else "❌ 失败"
                message = result.get('message', result.get('error', '-'))

                tree.insert("", "end", values=(username, symbol, status, message))

            # 关闭按钮
            close_btn = tk.Button(
                dialog,
                text="关闭",
                command=dialog.destroy,
                font=("Microsoft YaHei UI", 10),
                bg="#757575",
                fg="white",
                padx=20,
                pady=5,
                relief="raised",
                cursor="hand2"
            )
            close_btn.pack(pady=10)

            # 居中显示窗口
            dialog.update_idletasks()
            x = (dialog.winfo_screenwidth() // 2) - (dialog.winfo_width() // 2)
            y = (dialog.winfo_screenheight() // 2) - (dialog.winfo_height() // 2)
            dialog.geometry(f"+{x}+{y}")

        except Exception as e:
            logger.error(f"显示平仓结果对话框失败: {e}")
            messagebox.showinfo("平仓完成", f"成功: {success_count}/{total_count}")

    def buy_spot_selected_users(self):
        """为选中用户买入现货"""
        # 获取交易对
        symbol = self.spot_symbol_entry.get().strip().upper()
        if not symbol:
            messagebox.showwarning("提示", "请输入交易对")
            return

        # 获取金额
        amount = self.spot_amount_entry.get().strip()
        if not amount:
            messagebox.showwarning("提示", "请输入买入金额")
            return

        try:
            amount_float = float(amount)
            if amount_float <= 0:
                messagebox.showwarning("提示", "金额必须大于0")
                return
        except ValueError:
            messagebox.showwarning("提示", "请输入有效的金额")
            return

        # 获取选中的用户
        selected_users = self.get_selected_users()
        if not selected_users:
            messagebox.showwarning("提示", "请先选择要买入的用户")
            return

        # 确认操作
        confirm = messagebox.askyesno(
            "确认买入",
            f"将为以下 {len(selected_users)} 个用户买入现货:\n"
            f"交易对: {symbol}\n"
            f"金额: {amount} USDT\n\n"
            f"用户: {', '.join(selected_users[:5])}" + (f"... 等{len(selected_users)}个" if len(selected_users) > 5 else "")
        )

        if not confirm:
            return

        # 开始买入任务
        self.start_buy_spot_task(selected_users, symbol, amount)

    def start_buy_spot_task(self, usernames, symbol, amount):
        """启动买入任务（后台线程）"""
        def buy_spot_thread():
            results = []
            total = len(usernames)
            completed = 0
            success_count = 0

            # 禁用按钮
            self.parent.after(0, lambda: self.buy_spot_btn.configure(state="disabled"))
            self.parent.after(0, lambda: self.sell_spot_btn.configure(state="disabled"))
            self.parent.after(0, lambda: self.spot_progress.set(0))

            def buy_spot_single_user(username):
                """单个用户买入"""
                try:
                    # 获取用户绑定信息
                    binding = self.config_manager.get_user_binding(username)
                    if not binding:
                        return {'success': False, 'username': username, 'error': '未绑定服务器'}

                    server_info = binding.server_info
                    if not server_info:
                        return {'success': False, 'username': username, 'error': '无服务器信息'}

                    command = f'cd /root && python3 web_trading_agent.py buy_spot "{username}" "{symbol}" "{amount}"'
                    success, output, error = self.server_manager.execute_command(server_info, command)

                    combined_output = output + '\n' + error
                    logger.info(f"买入{username}输出: {combined_output}")

                    # 解析JSON结果
                    json_start = combined_output.find('{"success"')
                    if json_start != -1:
                        brace_count = 0
                        json_end = json_start
                        for i in range(json_start, len(combined_output)):
                            if combined_output[i] == '{':
                                brace_count += 1
                            elif combined_output[i] == '}':
                                brace_count -= 1
                                if brace_count == 0:
                                    json_end = i + 1
                                    break

                        if json_end > json_start:
                            json_str = combined_output[json_start:json_end]
                            data = json.loads(json_str)
                            return data

                    return {'success': False, 'username': username, 'error': 'JSON解析失败'}

                except Exception as e:
                    logger.error(f"买入{username}失败: {e}")
                    return {'success': False, 'username': username, 'error': str(e)}

            with ThreadPoolExecutor(max_workers=10) as executor:
                # 提交所有任务
                future_to_username = {
                    executor.submit(buy_spot_single_user, username): username
                    for username in usernames
                }

                # 处理完成的任务
                for future in as_completed(future_to_username):
                    username = future_to_username[future]
                    try:
                        result = future.result()
                        results.append(result)

                        if result.get('success'):
                            success_count += 1
                            logger.info(f"买入{username}: 成功")
                        else:
                            error_msg = result.get('error', '未知错误')
                            logger.error(f"买入{username}: {error_msg}")

                    except Exception as e:
                        logger.error(f"买入{username}异常: {e}")
                        results.append({'success': False, 'username': username, 'error': str(e)})

                    completed += 1
                    progress = completed / total
                    self.parent.after(0, lambda p=progress: self.spot_progress.set(p))
                    self.parent.after(0, lambda c=completed, t=total, s=success_count:
                                  self.spot_status_label.configure(text=f"买入进度: {c}/{t} (成功: {s})"))

            # 显示结果
            self.parent.after(0, lambda: self.show_buy_spot_results_dialog(results, success_count, total))

            # 恢复按钮
            self.parent.after(0, lambda: self.buy_spot_btn.configure(state="normal"))
            self.parent.after(0, lambda: self.sell_spot_btn.configure(state="normal"))
            self.parent.after(0, lambda: self.spot_progress.set(0))
            self.parent.after(0, lambda: self.spot_status_label.configure(text=""))

        # 启动线程
        thread = threading.Thread(target=buy_spot_thread, daemon=True)
        thread.start()

    def show_buy_spot_results_dialog(self, results, success_count, total_count):
        """显示买入结果对话框"""
        try:
            dialog = tk.Toplevel(self.parent)
            dialog.title("买入结果")
            dialog.geometry("700x500")
            dialog.transient(self.parent)

            # 标题
            title_label = tk.Label(
                dialog,
                text=f"买入完成: 成功 {success_count}/{total_count}",
                font=("Microsoft YaHei UI", 14, "bold"),
                bg="#f0f0f0",
                pady=10
            )
            title_label.pack(fill="x")

            # 创建Treeview
            tree_frame = tk.Frame(dialog)
            tree_frame.pack(fill="both", expand=True, padx=10, pady=10)

            columns = ("用户名", "状态", "信息")
            tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=15)

            for col in columns:
                tree.heading(col, text=col)
                if col == "用户名":
                    tree.column(col, width=150)
                elif col == "状态":
                    tree.column(col, width=100)
                else:
                    tree.column(col, width=400)

            # 添加滚动条
            scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
            tree.configure(yscrollcommand=scrollbar.set)

            tree.pack(side="left", fill="both", expand=True)
            scrollbar.pack(side="right", fill="y")

            # 填充数据
            for result in results:
                username = result.get('username', '未知')
                status = "✅ 成功" if result.get('success') else "❌ 失败"
                message = result.get('message', result.get('error', '-'))

                tree.insert("", "end", values=(username, status, message))

            # 关闭按钮
            close_btn = tk.Button(
                dialog,
                text="关闭",
                command=dialog.destroy,
                font=("Microsoft YaHei UI", 10),
                bg="#757575",
                fg="white",
                padx=20,
                pady=5,
                relief="raised",
                cursor="hand2"
            )
            close_btn.pack(pady=10)

            # 居中显示窗口
            dialog.update_idletasks()
            x = (dialog.winfo_screenwidth() // 2) - (dialog.winfo_width() // 2)
            y = (dialog.winfo_screenheight() // 2) - (dialog.winfo_height() // 2)
            dialog.geometry(f"+{x}+{y}")

        except Exception as e:
            logger.error(f"显示买入结果对话框失败: {e}")
            messagebox.showinfo("买入完成", f"成功: {success_count}/{total_count}")

    def sell_spot_selected_users(self):
        """为选中用户卖出现货"""
        # 获取交易对
        symbol = self.spot_symbol_entry.get().strip().upper()
        if not symbol:
            messagebox.showwarning("提示", "请输入交易对")
            return

        # 获取选中的用户
        selected_users = self.get_selected_users()
        if not selected_users:
            messagebox.showwarning("提示", "请先选择要卖出的用户")
            return

        # 确认操作
        confirm = messagebox.askyesno(
            "确认卖出",
            f"将为以下 {len(selected_users)} 个用户卖出现货:\n"
            f"交易对: {symbol}\n"
            f"数量: 全部 (使用最大滑块)\n\n"
            f"用户: {', '.join(selected_users[:5])}" + (f"... 等{len(selected_users)}个" if len(selected_users) > 5 else "")
        )

        if not confirm:
            return

        # 开始卖出任务
        self.start_sell_spot_task(selected_users, symbol)

    def start_sell_spot_task(self, usernames, symbol):
        """启动卖出任务（后台线程）"""
        def sell_spot_thread():
            results = []
            total = len(usernames)
            completed = 0
            success_count = 0

            # 禁用按钮
            self.parent.after(0, lambda: self.buy_spot_btn.configure(state="disabled"))
            self.parent.after(0, lambda: self.sell_spot_btn.configure(state="disabled"))
            self.parent.after(0, lambda: self.spot_progress.set(0))

            def sell_spot_single_user(username):
                """单个用户卖出"""
                try:
                    # 获取用户绑定信息
                    binding = self.config_manager.get_user_binding(username)
                    if not binding:
                        return {'success': False, 'username': username, 'error': '未绑定服务器'}

                    server_info = binding.server_info
                    if not server_info:
                        return {'success': False, 'username': username, 'error': '无服务器信息'}

                    command = f'cd /root && python3 web_trading_agent.py sell_spot "{username}" "{symbol}"'
                    success, output, error = self.server_manager.execute_command(server_info, command)

                    combined_output = output + '\n' + error
                    logger.info(f"卖出{username}输出: {combined_output}")

                    # 解析JSON结果
                    json_start = combined_output.find('{"success"')
                    if json_start != -1:
                        brace_count = 0
                        json_end = json_start
                        for i in range(json_start, len(combined_output)):
                            if combined_output[i] == '{':
                                brace_count += 1
                            elif combined_output[i] == '}':
                                brace_count -= 1
                                if brace_count == 0:
                                    json_end = i + 1
                                    break

                        if json_end > json_start:
                            json_str = combined_output[json_start:json_end]
                            data = json.loads(json_str)
                            return data

                    return {'success': False, 'username': username, 'error': 'JSON解析失败'}

                except Exception as e:
                    logger.error(f"卖出{username}失败: {e}")
                    return {'success': False, 'username': username, 'error': str(e)}

            with ThreadPoolExecutor(max_workers=10) as executor:
                # 提交所有任务
                future_to_username = {
                    executor.submit(sell_spot_single_user, username): username
                    for username in usernames
                }

                # 处理完成的任务
                for future in as_completed(future_to_username):
                    username = future_to_username[future]
                    try:
                        result = future.result()
                        results.append(result)

                        if result.get('success'):
                            success_count += 1
                            logger.info(f"卖出{username}: 成功")
                        else:
                            error_msg = result.get('error', '未知错误')
                            logger.error(f"卖出{username}: {error_msg}")

                    except Exception as e:
                        logger.error(f"卖出{username}异常: {e}")
                        results.append({'success': False, 'username': username, 'error': str(e)})

                    completed += 1
                    progress = completed / total
                    self.parent.after(0, lambda p=progress: self.spot_progress.set(p))
                    self.parent.after(0, lambda c=completed, t=total, s=success_count:
                                  self.spot_status_label.configure(text=f"卖出进度: {c}/{t} (成功: {s})"))

            # 显示结果
            self.parent.after(0, lambda: self.show_sell_spot_results_dialog(results, success_count, total))

            # 恢复按钮
            self.parent.after(0, lambda: self.buy_spot_btn.configure(state="normal"))
            self.parent.after(0, lambda: self.sell_spot_btn.configure(state="normal"))
            self.parent.after(0, lambda: self.spot_progress.set(0))
            self.parent.after(0, lambda: self.spot_status_label.configure(text=""))

        # 启动线程
        thread = threading.Thread(target=sell_spot_thread, daemon=True)
        thread.start()

    def show_sell_spot_results_dialog(self, results, success_count, total_count):
        """显示卖出结果对话框"""
        try:
            dialog = tk.Toplevel(self.parent)
            dialog.title("卖出结果")
            dialog.geometry("700x500")
            dialog.transient(self.parent)

            # 标题
            title_label = tk.Label(
                dialog,
                text=f"卖出完成: 成功 {success_count}/{total_count}",
                font=("Microsoft YaHei UI", 14, "bold"),
                bg="#f0f0f0",
                pady=10
            )
            title_label.pack(fill="x")

            # 创建Treeview
            tree_frame = tk.Frame(dialog)
            tree_frame.pack(fill="both", expand=True, padx=10, pady=10)

            columns = ("用户名", "状态", "信息")
            tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=15)

            for col in columns:
                tree.heading(col, text=col)
                if col == "用户名":
                    tree.column(col, width=150)
                elif col == "状态":
                    tree.column(col, width=100)
                else:
                    tree.column(col, width=400)

            # 添加滚动条
            scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
            tree.configure(yscrollcommand=scrollbar.set)

            tree.pack(side="left", fill="both", expand=True)
            scrollbar.pack(side="right", fill="y")

            # 填充数据
            for result in results:
                username = result.get('username', '未知')
                status = "✅ 成功" if result.get('success') else "❌ 失败"
                message = result.get('message', result.get('error', '-'))

                tree.insert("", "end", values=(username, status, message))

            # 关闭按钮
            close_btn = tk.Button(
                dialog,
                text="关闭",
                command=dialog.destroy,
                font=("Microsoft YaHei UI", 10),
                bg="#757575",
                fg="white",
                padx=20,
                pady=5,
                relief="raised",
                cursor="hand2"
            )
            close_btn.pack(pady=10)

            # 居中显示窗口
            dialog.update_idletasks()
            x = (dialog.winfo_screenwidth() // 2) - (dialog.winfo_width() // 2)
            y = (dialog.winfo_screenheight() // 2) - (dialog.winfo_height() // 2)
            dialog.geometry(f"+{x}+{y}")

        except Exception as e:
            logger.error(f"显示卖出结果对话框失败: {e}")
            messagebox.showinfo("卖出完成", f"成功: {success_count}/{total_count}")

    def browse_square_selected_users(self):
        """为选中用户刷广场"""
        # 获取参数
        like_ratio = self.like_ratio_slider.get()
        follow_ratio = self.follow_ratio_slider.get()
        view_ratio = self.view_ratio_slider.get()
        num_posts = self.num_posts_entry.get().strip()

        if not num_posts:
            messagebox.showwarning("提示", "请输入浏览帖子数")
            return

        try:
            num_posts_int = int(num_posts)
            if num_posts_int <= 0:
                messagebox.showwarning("提示", "帖子数必须大于0")
                return
        except ValueError:
            messagebox.showwarning("提示", "请输入有效的帖子数")
            return

        # 获取选中的用户
        selected_users = self.get_selected_users()
        if not selected_users:
            messagebox.showwarning("提示", "请先选择要刷广场的用户")
            return

        # 确认操作
        confirm = messagebox.askyesno(
            "确认刷广场",
            f"将为以下 {len(selected_users)} 个用户刷广场:\n"
            f"点赞率: {int(like_ratio)}%\n"
            f"关注率: {int(follow_ratio)}%\n"
            f"查看率: {int(view_ratio)}%\n"
            f"帖子数: {num_posts_int}\n\n"
            f"用户: {', '.join(selected_users[:5])}" + (f"... 等{len(selected_users)}个" if len(selected_users) > 5 else "")
        )

        if not confirm:
            return

        # 开始刷广场任务
        self.start_browse_square_task(selected_users, like_ratio, follow_ratio, view_ratio, num_posts_int)

    def start_browse_square_task(self, usernames, like_ratio, follow_ratio, view_ratio, num_posts):
        """启动刷广场任务（后台线程）"""
        def browse_square_thread():
            results = []
            total = len(usernames)
            completed = 0
            success_count = 0

            # 禁用按钮
            self.parent.after(0, lambda: self.browse_square_btn.configure(state="disabled"))
            self.parent.after(0, lambda: self.square_progress.set(0))

            def browse_square_single_user(username):
                """单个用户刷广场"""
                try:
                    # 获取用户绑定信息
                    binding = self.config_manager.get_user_binding(username)
                    if not binding:
                        return {'success': False, 'username': username, 'error': '未绑定服务器'}

                    server_info = binding.server_info
                    if not server_info:
                        return {'success': False, 'username': username, 'error': '无服务器信息'}

                    command = f'cd /root && python3 web_trading_agent.py browse_square "{username}" "{like_ratio}" "{follow_ratio}" "{view_ratio}" "{num_posts}"'
                    success, output, error = self.server_manager.execute_command(server_info, command, timeout=600)

                    combined_output = output + '\n' + error
                    logger.info(f"刷广场{username}输出: {combined_output}")

                    # 解析JSON结果
                    json_start = combined_output.find('{"success"')
                    if json_start != -1:
                        brace_count = 0
                        json_end = json_start
                        for i in range(json_start, len(combined_output)):
                            if combined_output[i] == '{':
                                brace_count += 1
                            elif combined_output[i] == '}':
                                brace_count -= 1
                                if brace_count == 0:
                                    json_end = i + 1
                                    break

                        if json_end > json_start:
                            json_str = combined_output[json_start:json_end]
                            data = json.loads(json_str)
                            return data

                    return {'success': False, 'username': username, 'error': 'JSON解析失败'}

                except Exception as e:
                    logger.error(f"刷广场{username}失败: {e}")
                    return {'success': False, 'username': username, 'error': str(e)}

            with ThreadPoolExecutor(max_workers=5) as executor:
                # 提交所有任务
                future_to_username = {
                    executor.submit(browse_square_single_user, username): username
                    for username in usernames
                }

                # 处理完成的任务
                for future in as_completed(future_to_username):
                    username = future_to_username[future]
                    try:
                        result = future.result()
                        results.append(result)

                        if result.get('success'):
                            success_count += 1
                            logger.info(f"刷广场{username}: 成功")
                        else:
                            error_msg = result.get('error', '未知错误')
                            logger.error(f"刷广场{username}: {error_msg}")

                    except Exception as e:
                        logger.error(f"刷广场{username}异常: {e}")
                        results.append({'success': False, 'username': username, 'error': str(e)})

                    completed += 1
                    progress = completed / total
                    self.parent.after(0, lambda p=progress: self.square_progress.set(p))
                    self.parent.after(0, lambda c=completed, t=total, s=success_count:
                                  self.square_status_label.configure(text=f"刷广场进度: {c}/{t} (成功: {s})"))

            # 显示结果
            self.parent.after(0, lambda: self.show_browse_square_results_dialog(results, success_count, total))

            # 恢复按钮
            self.parent.after(0, lambda: self.browse_square_btn.configure(state="normal"))
            self.parent.after(0, lambda: self.square_progress.set(0))
            self.parent.after(0, lambda: self.square_status_label.configure(text=""))

        # 启动线程
        thread = threading.Thread(target=browse_square_thread, daemon=True)
        thread.start()

    def show_browse_square_results_dialog(self, results, success_count, total_count):
        """显示刷广场结果对话框"""
        try:
            dialog = tk.Toplevel(self.parent)
            dialog.title("刷广场结果")
            dialog.geometry("900x500")
            dialog.transient(self.parent)

            # 标题
            title_label = tk.Label(
                dialog,
                text=f"刷广场完成: 成功 {success_count}/{total_count}",
                font=("Microsoft YaHei UI", 14, "bold"),
                bg="#f0f0f0",
                pady=10
            )
            title_label.pack(fill="x")

            # 创建Treeview
            tree_frame = tk.Frame(dialog)
            tree_frame.pack(fill="both", expand=True, padx=10, pady=10)

            columns = ("用户名", "状态", "点赞", "关注", "查看", "滚动", "信息")
            tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=15)

            for col in columns:
                tree.heading(col, text=col)
                if col == "用户名":
                    tree.column(col, width=120)
                elif col == "状态":
                    tree.column(col, width=80)
                elif col in ["点赞", "关注", "查看", "滚动"]:
                    tree.column(col, width=60)
                else:
                    tree.column(col, width=300)

            # 添加滚动条
            scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
            tree.configure(yscrollcommand=scrollbar.set)

            tree.pack(side="left", fill="both", expand=True)
            scrollbar.pack(side="right", fill="y")

            # 填充数据
            for result in results:
                username = result.get('username', '未知')
                status = "✅ 成功" if result.get('success') else "❌ 失败"
                likes = result.get('likes_given', 0)
                follows = result.get('follows_made', 0)
                views = result.get('posts_viewed', 0)
                scrolled = result.get('posts_scrolled', 0)
                message = result.get('message', result.get('error', '-'))

                tree.insert("", "end", values=(username, status, likes, follows, views, scrolled, message))

            # 关闭按钮
            close_btn = tk.Button(
                dialog,
                text="关闭",
                command=dialog.destroy,
                font=("Microsoft YaHei UI", 10),
                bg="#757575",
                fg="white",
                padx=20,
                pady=5,
                relief="raised",
                cursor="hand2"
            )
            close_btn.pack(pady=10)

            # 居中显示窗口
            dialog.update_idletasks()
            x = (dialog.winfo_screenwidth() // 2) - (dialog.winfo_width() // 2)
            y = (dialog.winfo_screenheight() // 2) - (dialog.winfo_height() // 2)
            dialog.geometry(f"+{x}+{y}")

        except Exception as e:
            logger.error(f"显示刷广场结果对话框失败: {e}")
            messagebox.showinfo("刷广场完成", f"成功: {success_count}/{total_count}")

    def query_balance_selected_users(self):
        """为选中用户查询余额"""
        # 获取选中的用户
        selected_users = self.get_selected_users()
        if not selected_users:
            messagebox.showwarning("提示", "请先选择要查询的用户")
            return

        # 确认操作
        confirm = messagebox.askyesno(
            "确认查询",
            f"将查询以下 {len(selected_users)} 个用户的余额:\n\n"
            f"用户: {', '.join(selected_users[:5])}" + (f"... 等{len(selected_users)}个" if len(selected_users) > 5 else "")
        )

        if not confirm:
            return

        # 开始查询任务
        self.start_query_balance_task(selected_users)

    def start_query_balance_task(self, usernames):
        """启动查询余额任务（后台线程）"""
        def query_balance_thread():
            results = []
            total = len(usernames)
            completed = 0
            success_count = 0

            # 禁用按钮
            self.parent.after(0, lambda: self.query_balance_btn.configure(state="disabled"))
            self.parent.after(0, lambda: self.query_positions_btn.configure(state="disabled"))
            self.parent.after(0, lambda: self.query_progress.set(0))

            def query_balance_single_user(username):
                """单个用户查询余额"""
                try:
                    # 获取用户绑定信息
                    binding = self.config_manager.get_user_binding(username)
                    if not binding:
                        return {'success': False, 'username': username, 'error': '未绑定服务器'}

                    server_info = binding.server_info
                    if not server_info:
                        return {'success': False, 'username': username, 'error': '无服务器信息'}

                    command = f'cd /root && python3 web_trading_agent.py query_balance "{username}"'
                    success, output, error = self.server_manager.execute_command(server_info, command)

                    combined_output = output + '\n' + error
                    logger.info(f"查询余额{username}输出: {combined_output}")

                    # 解析JSON结果
                    json_start = combined_output.find('{"success"')
                    if json_start != -1:
                        brace_count = 0
                        json_end = json_start
                        for i in range(json_start, len(combined_output)):
                            if combined_output[i] == '{':
                                brace_count += 1
                            elif combined_output[i] == '}':
                                brace_count -= 1
                                if brace_count == 0:
                                    json_end = i + 1
                                    break

                        if json_end > json_start:
                            json_str = combined_output[json_start:json_end]
                            data = json.loads(json_str)
                            return data

                    return {'success': False, 'username': username, 'error': 'JSON解析失败'}

                except Exception as e:
                    logger.error(f"查询余额{username}失败: {e}")
                    return {'success': False, 'username': username, 'error': str(e)}

            with ThreadPoolExecutor(max_workers=10) as executor:
                # 提交所有任务
                future_to_username = {
                    executor.submit(query_balance_single_user, username): username
                    for username in usernames
                }

                # 处理完成的任务
                for future in as_completed(future_to_username):
                    username = future_to_username[future]
                    try:
                        result = future.result()
                        results.append(result)

                        if result.get('success'):
                            success_count += 1
                            logger.info(f"查询余额{username}: 成功")
                        else:
                            error_msg = result.get('error', '未知错误')
                            logger.error(f"查询余额{username}: {error_msg}")

                    except Exception as e:
                        logger.error(f"查询余额{username}异常: {e}")
                        results.append({'success': False, 'username': username, 'error': str(e)})

                    completed += 1
                    progress = completed / total
                    self.parent.after(0, lambda p=progress: self.query_progress.set(p))
                    self.parent.after(0, lambda c=completed, t=total, s=success_count:
                                  self.query_status_label.configure(text=f"查询进度: {c}/{t} (成功: {s})"))

            # 显示结果
            self.parent.after(0, lambda: self.show_query_balance_results_dialog(results, success_count, total))

            # 恢复按钮
            self.parent.after(0, lambda: self.query_balance_btn.configure(state="normal"))
            self.parent.after(0, lambda: self.query_positions_btn.configure(state="normal"))
            self.parent.after(0, lambda: self.query_progress.set(0))
            self.parent.after(0, lambda: self.query_status_label.configure(text=""))

        # 启动线程
        thread = threading.Thread(target=query_balance_thread, daemon=True)
        thread.start()

    def show_query_balance_results_dialog(self, results, success_count, total_count):
        """显示查询余额结果对话框"""
        try:
            dialog = tk.Toplevel(self.parent)
            dialog.title("余额查询结果")
            dialog.geometry("1100x600")
            dialog.transient(self.parent)

            # 标题
            title_label = tk.Label(
                dialog,
                text=f"余额查询完成: 成功 {success_count}/{total_count}",
                font=("Microsoft YaHei UI", 14, "bold"),
                bg="#f0f0f0",
                pady=10
            )
            title_label.pack(fill="x")

            # 创建Treeview
            tree_frame = tk.Frame(dialog)
            tree_frame.pack(fill="both", expand=True, padx=10, pady=10)

            columns = ("用户名", "状态", "SPOT余额", "合约余额", "其他余额", "Alpha代币(>5)")
            tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=20)

            for col in columns:
                tree.heading(col, text=col)
                if col == "用户名":
                    tree.column(col, width=100)
                elif col == "状态":
                    tree.column(col, width=70)
                elif col == "SPOT余额":
                    tree.column(col, width=120)
                elif col == "合约余额":
                    tree.column(col, width=120)
                elif col == "其他余额":
                    tree.column(col, width=150)
                elif col == "Alpha代币(>5)":
                    tree.column(col, width=250)

            # 添加滚动条
            scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
            tree.configure(yscrollcommand=scrollbar.set)

            tree.pack(side="left", fill="both", expand=True)
            scrollbar.pack(side="right", fill="y")

            # 填充数据
            for result in results:
                username = result.get('username', '未知')
                if result.get('success'):
                    balances = result.get('balances', {})
                    # 修复：后端返回的是 MAIN (现货) 和 FUTURE (合约)
                    spot = f"{balances.get('MAIN', 0):.2f} USDT"
                    futures = f"{balances.get('FUTURE', 0):.2f} USDT"
                    other_balances = [f"{k}: {v:.2f}" for k, v in balances.items() if k not in ['MAIN', 'FUTURE']]
                    other = ", ".join(other_balances) if other_balances else "-"

                    # 格式化Alpha代币显示
                    alpha_tokens = result.get('alpha_tokens', [])
                    if alpha_tokens:
                        alpha_str = ", ".join([f"{t['symbol']}: {t['amount']:.2f}" for t in alpha_tokens])
                    else:
                        alpha_str = "-"

                    tree.insert("", "end", values=(username, "✅ 成功", spot, futures, other, alpha_str))
                else:
                    error = result.get('error', '未知错误')
                    tree.insert("", "end", values=(username, "❌ 失败", error, "-", "-", "-"))

            # 关闭按钮
            close_btn = tk.Button(
                dialog,
                text="关闭",
                command=dialog.destroy,
                font=("Microsoft YaHei UI", 10),
                bg="#757575",
                fg="white",
                padx=20,
                pady=5,
                relief="raised",
                cursor="hand2"
            )
            close_btn.pack(pady=10)

            # 居中显示窗口
            dialog.update_idletasks()
            x = (dialog.winfo_screenwidth() // 2) - (dialog.winfo_width() // 2)
            y = (dialog.winfo_screenheight() // 2) - (dialog.winfo_height() // 2)
            dialog.geometry(f"+{x}+{y}")

        except Exception as e:
            logger.error(f"显示余额查询结果对话框失败: {e}")
            messagebox.showinfo("查询完成", f"成功: {success_count}/{total_count}")

    def query_positions_selected_users(self):
        """为选中用户查询合约持仓"""
        # 获取选中的用户
        selected_users = self.get_selected_users()
        if not selected_users:
            messagebox.showwarning("提示", "请先选择要查询的用户")
            return

        # 确认操作
        confirm = messagebox.askyesno(
            "确认查询",
            f"将查询以下 {len(selected_users)} 个用户的合约持仓:\n\n"
            f"用户: {', '.join(selected_users[:5])}" + (f"... 等{len(selected_users)}个" if len(selected_users) > 5 else "")
        )

        if not confirm:
            return

        # 开始查询任务
        self.start_query_positions_task(selected_users)

    def start_query_positions_task(self, usernames):
        """启动查询持仓任务（后台线程）"""
        def query_positions_thread():
            results = []
            total = len(usernames)
            completed = 0
            success_count = 0

            # 禁用按钮
            self.parent.after(0, lambda: self.query_balance_btn.configure(state="disabled"))
            self.parent.after(0, lambda: self.query_positions_btn.configure(state="disabled"))
            self.parent.after(0, lambda: self.query_progress.set(0))

            def query_positions_single_user(username):
                """单个用户查询持仓"""
                try:
                    # 获取用户绑定信息
                    binding = self.config_manager.get_user_binding(username)
                    if not binding:
                        return {'success': False, 'username': username, 'error': '未绑定服务器'}

                    server_info = binding.server_info
                    if not server_info:
                        return {'success': False, 'username': username, 'error': '无服务器信息'}

                    command = f'cd /root && python3 web_trading_agent.py query_futures_positions "{username}"'
                    success, output, error = self.server_manager.execute_command(server_info, command)

                    combined_output = output + '\n' + error
                    logger.info(f"查询持仓{username}输出: {combined_output}")

                    # 解析JSON结果
                    json_start = combined_output.find('{"success"')
                    if json_start != -1:
                        brace_count = 0
                        json_end = json_start
                        for i in range(json_start, len(combined_output)):
                            if combined_output[i] == '{':
                                brace_count += 1
                            elif combined_output[i] == '}':
                                brace_count -= 1
                                if brace_count == 0:
                                    json_end = i + 1
                                    break

                        if json_end > json_start:
                            json_str = combined_output[json_start:json_end]
                            data = json.loads(json_str)
                            return data

                    return {'success': False, 'username': username, 'error': 'JSON解析失败'}

                except Exception as e:
                    logger.error(f"查询持仓{username}失败: {e}")
                    return {'success': False, 'username': username, 'error': str(e)}

            with ThreadPoolExecutor(max_workers=10) as executor:
                # 提交所有任务
                future_to_username = {
                    executor.submit(query_positions_single_user, username): username
                    for username in usernames
                }

                # 处理完成的任务
                for future in as_completed(future_to_username):
                    username = future_to_username[future]
                    try:
                        result = future.result()
                        results.append(result)

                        if result.get('success'):
                            success_count += 1
                            logger.info(f"查询持仓{username}: 成功")
                        else:
                            error_msg = result.get('error', '未知错误')
                            logger.error(f"查询持仓{username}: {error_msg}")

                    except Exception as e:
                        logger.error(f"查询持仓{username}异常: {e}")
                        results.append({'success': False, 'username': username, 'error': str(e)})

                    completed += 1
                    progress = completed / total
                    self.parent.after(0, lambda p=progress: self.query_progress.set(p))
                    self.parent.after(0, lambda c=completed, t=total, s=success_count:
                                  self.query_status_label.configure(text=f"查询进度: {c}/{t} (成功: {s})"))

            # 显示结果
            self.parent.after(0, lambda: self.show_query_positions_results_dialog(results, success_count, total))

            # 恢复按钮
            self.parent.after(0, lambda: self.query_balance_btn.configure(state="normal"))
            self.parent.after(0, lambda: self.query_positions_btn.configure(state="normal"))
            self.parent.after(0, lambda: self.query_progress.set(0))
            self.parent.after(0, lambda: self.query_status_label.configure(text=""))

        # 启动线程
        thread = threading.Thread(target=query_positions_thread, daemon=True)
        thread.start()

    def show_query_positions_results_dialog(self, results, success_count, total_count):
        """显示查询持仓结果对话框"""
        try:
            dialog = tk.Toplevel(self.parent)
            dialog.title("合约持仓查询结果")
            dialog.geometry("1000x600")
            dialog.transient(self.parent)

            # 标题
            title_label = tk.Label(
                dialog,
                text=f"持仓查询完成: 成功 {success_count}/{total_count}",
                font=("Microsoft YaHei UI", 14, "bold"),
                bg="#f0f0f0",
                pady=10
            )
            title_label.pack(fill="x")

            # 创建Treeview
            tree_frame = tk.Frame(dialog)
            tree_frame.pack(fill="both", expand=True, padx=10, pady=10)

            columns = ("用户名", "状态", "交易对", "方向", "数量", "开仓价", "当前价", "盈亏率")
            tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=20)

            for col in columns:
                tree.heading(col, text=col)
                if col == "用户名":
                    tree.column(col, width=100)
                elif col == "状态":
                    tree.column(col, width=70)
                elif col == "交易对":
                    tree.column(col, width=100)
                elif col == "方向":
                    tree.column(col, width=70)
                else:
                    tree.column(col, width=120)

            # 添加滚动条
            scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
            tree.configure(yscrollcommand=scrollbar.set)

            tree.pack(side="left", fill="both", expand=True)
            scrollbar.pack(side="right", fill="y")

            # 填充数据
            for result in results:
                username = result.get('username', '未知')
                if result.get('success'):
                    positions = result.get('positions', [])
                    if positions:
                        for pos in positions:
                            symbol = pos.get('symbol', '-')
                            side = pos.get('positionSide', '-')
                            amount = pos.get('positionAmount', 0)
                            entry_price = float(pos.get('entryPrice', 0))
                            mark_price = float(pos.get('markPrice', 0))
                            unrealized_pnl = float(pos.get('unRealizedProfit', 0))

                            # 计算盈亏率
                            if entry_price > 0:
                                pnl_rate = (unrealized_pnl / (abs(float(amount)) * entry_price)) * 100
                                pnl_str = f"{pnl_rate:+.2f}%"
                            else:
                                pnl_str = "-"

                            tree.insert("", "end", values=(
                                username, "✅", symbol, side, amount,
                                f"{entry_price:.4f}", f"{mark_price:.4f}", pnl_str
                            ))
                    else:
                        tree.insert("", "end", values=(username, "✅ 无持仓", "-", "-", "-", "-", "-", "-"))
                else:
                    error = result.get('error', '未知错误')
                    tree.insert("", "end", values=(username, "❌ 失败", error, "-", "-", "-", "-", "-"))

            # 关闭按钮
            close_btn = tk.Button(
                dialog,
                text="关闭",
                command=dialog.destroy,
                font=("Microsoft YaHei UI", 10),
                bg="#757575",
                fg="white",
                padx=20,
                pady=5,
                relief="raised",
                cursor="hand2"
            )
            close_btn.pack(pady=10)

            # 居中显示窗口
            dialog.update_idletasks()
            x = (dialog.winfo_screenwidth() // 2) - (dialog.winfo_width() // 2)
            y = (dialog.winfo_screenheight() // 2) - (dialog.winfo_height() // 2)
            dialog.geometry(f"+{x}+{y}")

        except Exception as e:
            logger.error(f"显示持仓查询结果对话框失败: {e}")
            messagebox.showinfo("查询完成", f"成功: {success_count}/{total_count}")

    def query_spot_holdings_selected_users(self):
        """为选中用户查询现货持仓"""
        # 获取选中的用户
        selected_users = self.get_selected_users()
        if not selected_users:
            messagebox.showwarning("提示", "请先选择要查询的用户")
            return

        # 确认操作
        confirm = messagebox.askyesno(
            "确认查询",
            f"将查询以下 {len(selected_users)} 个用户的现货持仓:\n\n"
            f"用户: {', '.join(selected_users[:5])}" + (f"... 等{len(selected_users)}个" if len(selected_users) > 5 else "")
        )

        if not confirm:
            return

        # 开始查询任务
        self.start_query_spot_holdings_task(selected_users)

    def start_query_spot_holdings_task(self, usernames):
        """启动查询现货持仓任务（后台线程）"""
        def query_spot_holdings_thread():
            results = []
            total = len(usernames)
            completed = 0
            success_count = 0

            # 禁用按钮
            self.parent.after(0, lambda: self.query_balance_btn.configure(state="disabled"))
            self.parent.after(0, lambda: self.query_positions_btn.configure(state="disabled"))
            self.parent.after(0, lambda: self.query_spot_holdings_btn.configure(state="disabled"))
            self.parent.after(0, lambda: self.query_progress.set(0))

            def query_spot_holdings_single_user(username):
                """单个用户查询现货持仓"""
                try:
                    # 获取用户绑定信息
                    binding = self.config_manager.get_user_binding(username)
                    if not binding:
                        return {'success': False, 'username': username, 'error': '未绑定服务器'}

                    server_info = binding.server_info
                    if not server_info:
                        return {'success': False, 'username': username, 'error': '无服务器信息'}

                    # 使用query_spot_holdings命令查询现货持仓
                    command = f'cd /root && python3 web_trading_agent.py query_spot_holdings "{username}"'
                    success, output, error = self.server_manager.execute_command(server_info, command)

                    combined_output = output + '\n' + error
                    logger.info(f"查询现货持仓{username}输出: {combined_output}")

                    # 解析JSON结果
                    json_start = combined_output.find('{"success"')
                    if json_start != -1:
                        brace_count = 0
                        json_end = json_start
                        for i in range(json_start, len(combined_output)):
                            if combined_output[i] == '{':
                                brace_count += 1
                            elif combined_output[i] == '}':
                                brace_count -= 1
                                if brace_count == 0:
                                    json_end = i + 1
                                    break

                        if json_end > json_start:
                            json_str = combined_output[json_start:json_end]
                            data = json.loads(json_str)
                            return data

                    return {'success': False, 'username': username, 'error': 'JSON解析失败'}

                except Exception as e:
                    logger.error(f"查询现货持仓{username}失败: {e}")
                    return {'success': False, 'username': username, 'error': str(e)}

            with ThreadPoolExecutor(max_workers=10) as executor:
                # 提交所有任务
                future_to_username = {
                    executor.submit(query_spot_holdings_single_user, username): username
                    for username in usernames
                }

                # 处理完成的任务
                for future in as_completed(future_to_username):
                    username = future_to_username[future]
                    try:
                        result = future.result()
                        results.append(result)

                        if result.get('success'):
                            success_count += 1
                            logger.info(f"查询现货持仓{username}: 成功")
                        else:
                            error_msg = result.get('error', '未知错误')
                            logger.error(f"查询现货持仓{username}: {error_msg}")

                    except Exception as e:
                        logger.error(f"查询现货持仓{username}异常: {e}")
                        results.append({'success': False, 'username': username, 'error': str(e)})

                    completed += 1
                    progress = completed / total
                    self.parent.after(0, lambda p=progress: self.query_progress.set(p))
                    self.parent.after(0, lambda c=completed, t=total, s=success_count:
                                  self.query_status_label.configure(text=f"查询进度: {c}/{t} (成功: {s})"))

            # 显示结果
            self.parent.after(0, lambda: self.show_query_spot_holdings_results_dialog(results, success_count, total))

            # 恢复按钮
            self.parent.after(0, lambda: self.query_balance_btn.configure(state="normal"))
            self.parent.after(0, lambda: self.query_positions_btn.configure(state="normal"))
            self.parent.after(0, lambda: self.query_spot_holdings_btn.configure(state="normal"))
            self.parent.after(0, lambda: self.query_progress.set(0))
            self.parent.after(0, lambda: self.query_status_label.configure(text=""))

        # 启动线程
        thread = threading.Thread(target=query_spot_holdings_thread, daemon=True)
        thread.start()

    def show_query_spot_holdings_results_dialog(self, results, success_count, total_count):
        """显示查询现货持仓结果对话框"""
        try:
            dialog = tk.Toplevel(self.parent)
            dialog.title("现货持仓查询结果")
            dialog.geometry("1000x600")
            dialog.transient(self.parent)

            # 标题
            title_label = tk.Label(
                dialog,
                text=f"现货持仓查询完成: 成功 {success_count}/{total_count}",
                font=("Microsoft YaHei UI", 14, "bold"),
                bg="#f0f0f0",
                pady=10
            )
            title_label.pack(fill="x")

            # 创建Treeview
            tree_frame = tk.Frame(dialog)
            tree_frame.pack(fill="both", expand=True, padx=10, pady=10)

            columns = ("用户名", "状态", "资产", "资产名称", "可用", "锁定", "总计")
            tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=20)

            for col in columns:
                tree.heading(col, text=col)
                if col == "用户名":
                    tree.column(col, width=100)
                elif col == "状态":
                    tree.column(col, width=80)
                elif col == "资产":
                    tree.column(col, width=100)
                elif col == "资产名称":
                    tree.column(col, width=120)
                else:
                    tree.column(col, width=130)

            # 添加滚动条
            scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
            tree.configure(yscrollcommand=scrollbar.set)

            tree.pack(side="left", fill="both", expand=True)
            scrollbar.pack(side="right", fill="y")

            # 填充数据
            for result in results:
                username = result.get('username', '未知')
                if result.get('success'):
                    holdings = result.get('holdings', [])
                    if holdings:
                        for holding in holdings:
                            symbol = holding.get('symbol', '-')
                            asset_name = holding.get('asset_name', '-')
                            free = holding.get('free', 0)
                            locked = holding.get('locked', 0)
                            total = holding.get('total', 0)

                            tree.insert("", "end", values=(
                                username, "✅", symbol, asset_name,
                                f"{free:.8f}",
                                f"{locked:.8f}",
                                f"{total:.8f}"
                            ))
                    else:
                        tree.insert("", "end", values=(username, "✅ 无持仓", "-", "-", "-", "-", "-"))
                else:
                    error = result.get('error', '未知错误')
                    tree.insert("", "end", values=(username, "❌ 失败", error, "-", "-", "-", "-"))

            # 关闭按钮
            close_btn = tk.Button(
                dialog,
                text="关闭",
                command=dialog.destroy,
                font=("Microsoft YaHei UI", 10),
                bg="#757575",
                fg="white",
                padx=20,
                pady=5,
                relief="raised",
                cursor="hand2"
            )
            close_btn.pack(pady=10)

            # 居中显示窗口
            dialog.update_idletasks()
            x = (dialog.winfo_screenwidth() // 2) - (dialog.winfo_width() // 2)
            y = (dialog.winfo_screenheight() // 2) - (dialog.winfo_height() // 2)
            dialog.geometry(f"+{x}+{y}")

        except Exception as e:
            logger.error(f"显示现货持仓查询结果对话框失败: {e}")
            messagebox.showinfo("查询完成", f"成功: {success_count}/{total_count}")
