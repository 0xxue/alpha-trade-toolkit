# -*- coding: utf-8 -*-
"""
交易功能管理面板
"""
import customtkinter as ctk
from tkinter import messagebox, ttk
import tkinter as tk
import threading
import logging
from typing import List, Dict
import json
import requests
from datetime import datetime
import os

from core.config_manager import ConfigManager
from core.user_manager import UserManager
from core.server_manager import ServerManager
from core.deployment_mode_manager import DeploymentModeManager
from gui.dialogs import BalanceDetailsDialog

# 字体大小配置
FONT_SIZE_SMALL = 12
FONT_SIZE_NORMAL = 14
FONT_SIZE_LARGE = 16
FONT_SIZE_TITLE = 18

logger = logging.getLogger(__name__)

class TradingPanel:
    """交易功能管理面板"""

    def __init__(self, parent, config_manager: ConfigManager, user_manager: UserManager, server_manager: ServerManager, mode_manager: DeploymentModeManager):
        self.parent = parent
        self.config_manager = config_manager
        self.user_manager = user_manager
        self.server_manager = server_manager
        self.mode_manager = mode_manager

        self.querying_in_progress = False
        self.selected_users = set()
        self.balance_results = {}
        self.user_filter_active = False  # 筛选是否激活
        self.filtered_usernames = set()  # 筛选后的用户名集合

        self.create_widgets()
        self.refresh_user_list()

    def create_widgets(self):
        """创建组件"""
        # 主框架
        self.main_frame = ctk.CTkFrame(self.parent)
        self.main_frame.pack(fill="both", expand=True, padx=5, pady=5)

        # 顶部操作框架
        self.top_frame = ctk.CTkFrame(self.main_frame)
        self.top_frame.pack(fill="x", padx=10, pady=5)

        self.create_top_controls()

        # 用户选择框架
        self.user_frame = ctk.CTkFrame(self.main_frame)
        self.user_frame.pack(fill="both", expand=True, padx=10, pady=5)

        self.create_user_selection()

        # 结果显示框架
        self.result_frame = ctk.CTkFrame(self.main_frame)
        self.result_frame.pack(fill="both", expand=True, padx=10, pady=5)

        self.create_result_display()

    def create_top_controls(self):
        """创建顶部控制区域"""
        title_label = ctk.CTkLabel(self.top_frame, text="交易功能管理", font=ctk.CTkFont(size=FONT_SIZE_TITLE, weight="bold"))
        title_label.pack(pady=5)

        # 余额查询框架
        balance_frame = ctk.CTkFrame(self.top_frame)
        balance_frame.pack(fill="x", pady=5)

        balance_title = ctk.CTkLabel(balance_frame, text="余额查询", font=ctk.CTkFont(size=FONT_SIZE_LARGE, weight="bold"))
        balance_title.pack(pady=2)

        # 查询按钮
        balance_btn_frame = ctk.CTkFrame(balance_frame)
        balance_btn_frame.pack(fill="x", padx=10, pady=5)

        self.query_balance_btn = ctk.CTkButton(balance_btn_frame, text="查询选中用户余额",
                                              command=self.query_selected_balance,
                                              font=ctk.CTkFont(size=FONT_SIZE_NORMAL))
        self.query_balance_btn.pack(side="left", padx=5)

        self.clear_results_btn = ctk.CTkButton(balance_btn_frame, text="清空查询结果",
                                              command=self.clear_balance_results,
                                              font=ctk.CTkFont(size=FONT_SIZE_NORMAL))
        self.clear_results_btn.pack(side="left", padx=5)

        self.show_details_btn = ctk.CTkButton(balance_btn_frame, text="查看详情",
                                             command=self.show_balance_details,
                                             font=ctk.CTkFont(size=FONT_SIZE_NORMAL))
        self.show_details_btn.pack(side="left", padx=5)

        # 进度条
        self.query_progress = ctk.CTkProgressBar(balance_btn_frame)
        self.query_progress.pack(side="right", padx=5, fill="x", expand=True)
        self.query_progress.set(0)

        # 查询状态
        self.query_status_label = ctk.CTkLabel(balance_frame, text="")
        self.query_status_label.pack(pady=2)

        # 清仓功能框架
        clear_position_frame = ctk.CTkFrame(self.top_frame)
        clear_position_frame.pack(fill="x", pady=5)

        clear_title = ctk.CTkLabel(clear_position_frame, text="清仓指定代币", font=ctk.CTkFont(size=FONT_SIZE_LARGE, weight="bold"))
        clear_title.pack(pady=2)

        # 清仓输入和按钮
        clear_input_frame = ctk.CTkFrame(clear_position_frame)
        clear_input_frame.pack(fill="x", padx=10, pady=5)

        token_label = ctk.CTkLabel(clear_input_frame, text="代币符号:", font=ctk.CTkFont(size=FONT_SIZE_NORMAL))
        token_label.pack(side="left", padx=5)

        self.clear_token_entry = ctk.CTkEntry(clear_input_frame, placeholder_text="例如: NUMI", width=150, font=ctk.CTkFont(size=FONT_SIZE_NORMAL))
        self.clear_token_entry.pack(side="left", padx=5)

        self.clear_position_btn = ctk.CTkButton(clear_input_frame, text="清仓选中用户的该代币",
                                               command=self.clear_selected_users_position,
                                               font=ctk.CTkFont(size=FONT_SIZE_NORMAL),
                                               fg_color="red", hover_color="darkred")
        self.clear_position_btn.pack(side="left", padx=5)

        # 清仓进度条
        self.clear_progress = ctk.CTkProgressBar(clear_input_frame)
        self.clear_progress.pack(side="right", padx=5, fill="x", expand=True)
        self.clear_progress.set(0)

        # 清仓状态
        self.clear_status_label = ctk.CTkLabel(clear_position_frame, text="")
        self.clear_status_label.pack(pady=2)

    def create_user_selection(self):
        """创建用户选择区域 - 使用Treeview"""
        # 标题和操作按钮
        header_frame = ctk.CTkFrame(self.user_frame)
        header_frame.pack(fill="x", padx=10, pady=5)

        list_title = ctk.CTkLabel(header_frame, text="用户选择 (点击选择要查询余额的用户)", font=ctk.CTkFont(size=FONT_SIZE_LARGE, weight="bold"))
        list_title.pack(side="left", pady=5)

        # 批量选择按钮
        select_frame = ctk.CTkFrame(header_frame)
        select_frame.pack(side="right", padx=5)

        self.select_all_btn = ctk.CTkButton(select_frame, text="全选", command=self.select_all_users, width=80)
        self.select_all_btn.pack(side="left", padx=2)

        self.select_none_btn = ctk.CTkButton(select_frame, text="全不选", command=self.select_none_users, width=80)
        self.select_none_btn.pack(side="left", padx=2)

        self.select_bound_btn = ctk.CTkButton(select_frame, text="选择已绑定", command=self.select_bound_users, width=100)
        self.select_bound_btn.pack(side="left", padx=2)

        self.refresh_btn = ctk.CTkButton(select_frame, text="刷新", command=self.refresh_user_list, width=80)
        self.refresh_btn.pack(side="left", padx=2)

        # 用户筛选框架
        filter_frame = ctk.CTkFrame(self.user_frame)
        filter_frame.pack(fill="x", padx=10, pady=5)

        ctk.CTkLabel(filter_frame, text="🔍 筛选用户:", font=ctk.CTkFont(size=FONT_SIZE_NORMAL, weight="bold")).pack(side="left", padx=5)

        self.user_filter_entry = ctk.CTkEntry(
            filter_frame,
            placeholder_text="输入用户名关键词筛选...",
            width=200,
            font=ctk.CTkFont(size=FONT_SIZE_SMALL)
        )
        self.user_filter_entry.pack(side="left", padx=5)

        # 绑定实时筛选
        self.user_filter_entry.bind("<KeyRelease>", lambda e: self.apply_user_filter())

        self.apply_user_filter_btn = ctk.CTkButton(
            filter_frame,
            text="应用筛选",
            command=self.apply_user_filter,
            width=90,
            font=ctk.CTkFont(size=FONT_SIZE_SMALL)
        )
        self.apply_user_filter_btn.pack(side="left", padx=2)

        self.clear_user_filter_btn = ctk.CTkButton(
            filter_frame,
            text="清除筛选",
            command=self.clear_user_filter,
            width=90,
            font=ctk.CTkFont(size=FONT_SIZE_SMALL),
            fg_color="gray"
        )
        self.clear_user_filter_btn.pack(side="left", padx=2)

        # Treeview框架
        tree_frame = tk.Frame(self.user_frame)
        tree_frame.pack(fill="both", expand=True, padx=10, pady=5)

        # 创建Treeview
        columns = ("select", "username", "binding_status", "server", "deploy_mode")
        self.users_tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=15)

        # 设置列标题
        self.users_tree.heading("select", text="☐")
        self.users_tree.heading("username", text="用户名")
        self.users_tree.heading("binding_status", text="绑定状态")
        self.users_tree.heading("server", text="服务器")
        self.users_tree.heading("deploy_mode", text="部署模式")

        # 设置列宽
        self.users_tree.column("select", width=50, anchor="center")
        self.users_tree.column("username", width=150, anchor="w")
        self.users_tree.column("binding_status", width=100, anchor="center")
        self.users_tree.column("server", width=180, anchor="w")
        self.users_tree.column("deploy_mode", width=100, anchor="center")

        # 添加滚动条
        scrollbar_y = ttk.Scrollbar(tree_frame, orient="vertical", command=self.users_tree.yview)
        scrollbar_x = ttk.Scrollbar(tree_frame, orient="horizontal", command=self.users_tree.xview)
        self.users_tree.configure(yscrollcommand=scrollbar_y.set, xscrollcommand=scrollbar_x.set)

        # 布局
        self.users_tree.grid(row=0, column=0, sticky="nsew")
        scrollbar_y.grid(row=0, column=1, sticky="ns")
        scrollbar_x.grid(row=1, column=0, sticky="ew")

        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)

        # 点击切换选择
        self.users_tree.bind("<Button-1>", self.on_user_tree_click)

        # 配置标签颜色
        self.users_tree.tag_configure('bound', background='#e8f5e9')
        self.users_tree.tag_configure('unbound', background='#fff3e0')
        self.users_tree.tag_configure('selected', background='#bbdefb')

        # 统计标签
        self.stats_frame = ctk.CTkFrame(self.user_frame)
        self.stats_frame.pack(fill="x", padx=10, pady=5)

        self.selection_stats_label = ctk.CTkLabel(self.stats_frame, text="", font=ctk.CTkFont(size=FONT_SIZE_NORMAL))
        self.selection_stats_label.pack(pady=5)

    def create_result_display(self):
        """创建结果显示区域 - 使用Treeview"""
        # 标题
        result_title = ctk.CTkLabel(self.result_frame, text="余额查询结果", font=ctk.CTkFont(size=FONT_SIZE_LARGE, weight="bold"))
        result_title.pack(pady=5)

        # 筛选控件框架
        filter_frame = ctk.CTkFrame(self.result_frame)
        filter_frame.pack(fill="x", padx=10, pady=5)

        # 币种筛选
        ctk.CTkLabel(filter_frame, text="币种:", font=ctk.CTkFont(size=FONT_SIZE_NORMAL)).pack(side="left", padx=5)
        self.filter_token_entry = ctk.CTkEntry(filter_frame, placeholder_text="例如: USDT", width=100, font=ctk.CTkFont(size=FONT_SIZE_SMALL))
        self.filter_token_entry.pack(side="left", padx=5)

        # 最小金额筛选
        ctk.CTkLabel(filter_frame, text="最小金额:", font=ctk.CTkFont(size=FONT_SIZE_NORMAL)).pack(side="left", padx=5)
        self.filter_amount_entry = ctk.CTkEntry(filter_frame, placeholder_text="例如: 2.0", width=100, font=ctk.CTkFont(size=FONT_SIZE_SMALL))
        self.filter_amount_entry.pack(side="left", padx=5)

        # 筛选按钮
        self.apply_filter_btn = ctk.CTkButton(filter_frame, text="应用筛选", command=self.apply_balance_filter, width=100, font=ctk.CTkFont(size=FONT_SIZE_SMALL))
        self.apply_filter_btn.pack(side="left", padx=5)

        # 重置筛选按钮
        self.reset_filter_btn = ctk.CTkButton(filter_frame, text="重置", command=self.reset_balance_filter, width=80, font=ctk.CTkFont(size=FONT_SIZE_SMALL))
        self.reset_filter_btn.pack(side="left", padx=5)

        # 导出按钮
        self.export_token_balance_btn = ctk.CTkButton(filter_frame, text="导出指定代币余额", command=self.export_token_balances, width=130, font=ctk.CTkFont(size=FONT_SIZE_SMALL))
        self.export_token_balance_btn.pack(side="left", padx=5)

        self.export_low_balance_btn = ctk.CTkButton(filter_frame, text="导出余额不足用户", command=self.export_insufficient_balance_users, width=130, font=ctk.CTkFont(size=FONT_SIZE_SMALL))
        self.export_low_balance_btn.pack(side="left", padx=5)

        self.export_all_btn = ctk.CTkButton(filter_frame, text="导出全部", command=self.export_all_balances, width=80, font=ctk.CTkFont(size=FONT_SIZE_SMALL))
        self.export_all_btn.pack(side="left", padx=5)

        # Treeview框架
        tree_frame = tk.Frame(self.result_frame)
        tree_frame.pack(fill="both", expand=True, padx=10, pady=5)

        # 创建Treeview
        columns = ("username", "server", "status", "usdt_balance", "alpha_tokens", "query_time")
        self.results_tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=15)

        # 设置列标题
        self.results_tree.heading("username", text="用户名")
        self.results_tree.heading("server", text="服务器")
        self.results_tree.heading("status", text="状态")
        self.results_tree.heading("usdt_balance", text="USDT余额")
        self.results_tree.heading("alpha_tokens", text="Alpha代币")
        self.results_tree.heading("query_time", text="查询时间")

        # 设置列宽
        self.results_tree.column("username", width=120, anchor="w")
        self.results_tree.column("server", width=150, anchor="w")
        self.results_tree.column("status", width=80, anchor="center")
        self.results_tree.column("usdt_balance", width=150, anchor="e")
        self.results_tree.column("alpha_tokens", width=200, anchor="w")
        self.results_tree.column("query_time", width=100, anchor="center")

        # 添加滚动条
        scrollbar_y = ttk.Scrollbar(tree_frame, orient="vertical", command=self.results_tree.yview)
        scrollbar_x = ttk.Scrollbar(tree_frame, orient="horizontal", command=self.results_tree.xview)
        self.results_tree.configure(yscrollcommand=scrollbar_y.set, xscrollcommand=scrollbar_x.set)

        # 布局
        self.results_tree.grid(row=0, column=0, sticky="nsew")
        scrollbar_y.grid(row=0, column=1, sticky="ns")
        scrollbar_x.grid(row=1, column=0, sticky="ew")

        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)

        # 双击查看详情
        self.results_tree.bind("<Double-Button-1>", self.on_balance_double_click)

        # 配置标签颜色
        self.results_tree.tag_configure('success', background='#e8f5e9')
        self.results_tree.tag_configure('error', background='#ffebee')
        self.results_tree.tag_configure('warning', background='#fff3e0')

        # 统计信息
        self.stats_label = ctk.CTkLabel(self.result_frame, text="", font=ctk.CTkFont(size=FONT_SIZE_NORMAL))
        self.stats_label.pack(pady=5)

    def on_user_tree_click(self, event):
        """处理用户树形视图的点击事件"""
        try:
            region = self.users_tree.identify("region", event.x, event.y)
            if region == "cell":
                item = self.users_tree.identify_row(event.y)
                if item:
                    values = self.users_tree.item(item, 'values')
                    if values:
                        username = values[1]  # 用户名在第2列

                        # 切换选择状态
                        if username in self.selected_users:
                            self.selected_users.remove(username)
                        else:
                            self.selected_users.add(username)

                        # 更新显示
                        self.refresh_user_tree_display()
                        self.update_selection_stats()
        except Exception as e:
            logger.error(f"处理用户树点击事件失败: {e}")

    def refresh_user_tree_display(self):
        """刷新用户树形视图显示"""
        try:
            # 清空树形视图
            for item in self.users_tree.get_children():
                self.users_tree.delete(item)

            # 获取数据
            users = self.user_manager.get_all_users()
            bindings = self.config_manager.get_all_bindings()

            # 确定要显示的用户列表（根据是否启用筛选）
            if self.user_filter_active:
                usernames_to_show = self.filtered_usernames
            else:
                usernames_to_show = users.keys()

            # 重新填充
            for username in sorted(usernames_to_show):
                if username not in users:
                    continue

                is_bound = username in bindings
                select_mark = "☑" if username in self.selected_users else "☐"
                binding_status = "已绑定" if is_bound else "未绑定"
                server_info = f"{bindings[username].server_info.ip}:{bindings[username].server_info.ssh_port}" if is_bound else "-"

                # 获取部署模式
                mode_info = self.mode_manager.get_mode_info(username)
                if mode_info:
                    if mode_info['mode'] == 'web':
                        deploy_mode = "Web模式"
                    elif mode_info['mode'] == 'api':
                        deploy_mode = "API模式"
                    else:
                        deploy_mode = mode_info['mode']
                else:
                    deploy_mode = "未部署"

                # 确定标签
                if username in self.selected_users:
                    tag = 'selected'
                elif is_bound:
                    tag = 'bound'
                else:
                    tag = 'unbound'

                self.users_tree.insert("", "end", values=(
                    select_mark,
                    username,
                    binding_status,
                    server_info,
                    deploy_mode
                ), tags=(tag,))

        except Exception as e:
            logger.error(f"刷新用户树显示失败: {e}")

    def refresh_user_list(self):
        """刷新用户列表"""
        try:
            # 重新加载数据
            self.user_manager.reload_users()

            # 刷新显示
            self.refresh_user_tree_display()
            self.update_selection_stats()

            logger.info(f"用户列表刷新完成")

        except Exception as e:
            logger.error(f"刷新用户列表失败: {e}")
            messagebox.showerror("错误", f"刷新用户列表失败:\n{e}")

    def update_selection_stats(self):
        """更新选择统计信息"""
        try:
            users = self.user_manager.get_all_users()
            bindings = self.config_manager.get_all_bindings()

            total_users = len(users)
            bound_users = len(bindings)
            selected_count = len(self.selected_users)
            queried_count = len(self.balance_results)

            stats_text = (
                f"总用户: {total_users} | "
                f"已绑定: {bound_users} | "
                f"已选择: {selected_count} | "
                f"已查询: {queried_count}"
            )

            self.selection_stats_label.configure(text=stats_text)

        except Exception as e:
            logger.error(f"更新统计信息失败: {e}")


    def select_all_users(self):
        """全选用户"""
        try:
            users = self.user_manager.get_all_users()
            self.selected_users = set(users.keys())
            self.refresh_user_tree_display()
            self.update_selection_stats()
        except Exception as e:
            logger.error(f"全选用户失败: {e}")

    def select_none_users(self):
        """全不选用户"""
        try:
            self.selected_users.clear()
            self.refresh_user_tree_display()
            self.update_selection_stats()
        except Exception as e:
            logger.error(f"全不选用户失败: {e}")

    def select_bound_users(self):
        """选择已绑定的用户"""
        try:
            bindings = self.config_manager.get_all_bindings()
            self.selected_users = set(bindings.keys())
            self.refresh_user_tree_display()
            self.update_selection_stats()
        except Exception as e:
            logger.error(f"选择已绑定用户失败: {e}")

    def get_selected_usernames(self) -> List[str]:
        """获取选中的用户名列表"""
        return list(self.selected_users)

    def apply_user_filter(self):
        """应用用户筛选"""
        try:
            keyword = self.user_filter_entry.get().strip().lower()

            if not keyword:
                # 如果关键词为空，清除筛选
                self.clear_user_filter()
                return

            # 获取所有用户
            users = self.user_manager.get_all_users()

            # 筛选包含关键词的用户
            self.filtered_usernames = {
                username for username in users.keys()
                if keyword in username.lower()
            }

            # 激活筛选
            self.user_filter_active = True

            # 刷新显示
            self.refresh_user_tree_display()
            self.update_selection_stats()

            logger.info(f"用户筛选: 关键词'{keyword}', 找到 {len(self.filtered_usernames)} 个用户")

        except Exception as e:
            logger.error(f"应用用户筛选失败: {e}")
            messagebox.showerror("错误", f"应用筛选失败:\n{e}")

    def clear_user_filter(self):
        """清除用户筛选"""
        try:
            # 清空筛选输入框
            self.user_filter_entry.delete(0, "end")

            # 停用筛选
            self.user_filter_active = False
            self.filtered_usernames.clear()

            # 刷新显示
            self.refresh_user_tree_display()
            self.update_selection_stats()

            logger.info("已清除用户筛选")

        except Exception as e:
            logger.error(f"清除用户筛选失败: {e}")
            messagebox.showerror("错误", f"清除筛选失败:\n{e}")

    def query_selected_balance(self):
        """查询选中用户余额"""
        if self.querying_in_progress:
            messagebox.showwarning("提示", "查询正在进行中，请等待完成")
            return

        selected_usernames = self.get_selected_usernames()
        if not selected_usernames:
            messagebox.showwarning("提示", "请先选择要查询余额的用户")
            return

        # 检查选中用户是否都已绑定
        bindings = self.config_manager.get_all_bindings()
        unbound_users = [username for username in selected_usernames if username not in bindings]

        if unbound_users:
            messagebox.showerror("错误", f"以下用户未绑定服务器，无法查询余额:\n{', '.join(unbound_users)}")
            return

        if not messagebox.askyesno("确认查询", f"确定要查询选中的 {len(selected_usernames)} 个用户的余额吗？\n\n注意：这将连接到对应的服务器执行查询。"):
            return

        self.start_balance_query(selected_usernames)

    def start_balance_query(self, usernames: List[str]):
        """开始余额查询 - 使用线程池并发查询"""
        def query_thread():
            try:
                self.querying_in_progress = True
                self.query_balance_btn.configure(state="disabled")

                success_count = 0
                bindings = self.config_manager.get_all_bindings()

                # 清空结果显示
                for item in self.results_tree.get_children():
                    self.results_tree.delete(item)

                # 🚀 使用线程池并发查询（最多20个线程同时执行）
                from concurrent.futures import ThreadPoolExecutor, as_completed
                import threading

                completed_count = 0
                total_count = len(usernames)
                lock = threading.Lock()  # 用于保护共享变量

                def query_single_user(username):
                    """查询单个用户的余额"""
                    nonlocal completed_count, success_count
                    try:
                        binding = bindings[username]
                        result = self.query_user_balance(username, binding)

                        # 更新进度（线程安全）
                        with lock:
                            completed_count += 1
                            if result['success']:
                                success_count += 1

                            # 保存查询结果
                            self.balance_results[username] = result

                            # 更新进度条
                            progress = completed_count / total_count
                            self.query_progress.set(progress)
                            self.query_status_label.configure(text=f"查询中: {completed_count}/{total_count}")

                            # 添加到Treeview
                            self.add_balance_result_to_tree(username, binding, result)

                        return result

                    except Exception as e:
                        logger.error(f"查询用户{username}余额失败: {e}")
                        error_result = {
                            'success': False,
                            'balance': {'usdt': {}, 'alpha_tokens': []},
                            'error': str(e),
                            'time': datetime.now().strftime('%H:%M:%S'),
                            'status': '异常'
                        }

                        with lock:
                            completed_count += 1
                            self.balance_results[username] = error_result

                            progress = completed_count / total_count
                            self.query_progress.set(progress)
                            self.query_status_label.configure(text=f"查询中: {completed_count}/{total_count}")

                            # 添加到Treeview
                            self.add_balance_result_to_tree(username, binding, error_result)

                        return error_result

                # 使用线程池并发查询（最多20个并发）
                max_workers = min(20, len(usernames))  # 最多20个线程，避免过多连接
                with ThreadPoolExecutor(max_workers=max_workers) as executor:
                    # 提交所有查询任务
                    futures = {executor.submit(query_single_user, username): username for username in usernames}

                    # 等待所有任务完成
                    for future in as_completed(futures):
                        pass  # 结果已在query_single_user中处理

                # 完成
                self.query_progress.set(1.0)
                self.query_status_label.configure(text=f"查询完成: 成功 {success_count}/{len(usernames)}")

                # 更新统计信息
                self.update_balance_stats()

            except Exception as e:
                logger.error(f"余额查询失败: {e}")
                messagebox.showerror("错误", f"余额查询失败:\n{e}")

            finally:
                self.querying_in_progress = False
                self.query_balance_btn.configure(state="normal")
                self.query_progress.set(0)
                self.query_status_label.configure(text="")

        threading.Thread(target=query_thread, daemon=True).start()

    def show_balance_details(self):
        """显示余额详情弹出窗口"""
        try:
            if not self.balance_results:
                messagebox.showinfo("提示", "暂无余额查询结果")
                return

            # 创建并显示余额详情窗口
            BalanceDetailsDialog(self.main_frame, self.balance_results)

        except Exception as e:
            logger.error(f"显示余额详情失败: {e}")
            messagebox.showerror("错误", f"显示余额详情失败:\n{e}")

    def query_user_balance(self, username: str, binding) -> Dict:
        """查询单个用户余额（通过服务器端交易程序）"""
        try:
            # 获取最新的服务器信息（而不是使用绑定中保存的旧信息）
            current_server_info = None
            bindings = self.config_manager.get_all_bindings()
            for server in self.config_manager.available_servers:
                if server.ip == binding.server_info.ip:
                    current_server_info = server
                    break

            if not current_server_info:
                logger.error(f"未找到服务器 {binding.server_info.ip} 的当前配置")
                return {
                    'success': False,
                    'balance': '-',
                    'error': '未找到服务器配置',
                    'time': datetime.now().strftime('%H:%M:%S'),
                    'status': '失败'
                }

            # 调试信息：显示查询参数
            logger.info(f"[调试] 余额查询 - 用户: '{username}', 服务器: '{current_server_info.ip}'")
            logger.info(f"[调试] 服务器信息 - IP: '{current_server_info.ip}', SSH用户: '{current_server_info.ssh_user}', 密码长度: {len(current_server_info.ssh_password)}")
            # 为用户名添加引号，防止中文或特殊字符问题
            command = f'python3 trading_agent.py balance "{username}"'
            logger.info(f"[调试] 执行命令: {command}")

            # 在绑定的服务器上执行余额查询
            success, output, error = self.server_manager.execute_command(
                current_server_info,
                command
            )

            if success:
                try:
                    # 解析命令输出
                    import json
                    # 查找输出中的JSON部分
                    lines = output.strip().split('\n')
                    result_line = None

                    for line in lines:
                        if '余额查询结果:' in line:
                            result_line = line.split('余额查询结果:', 1)[1].strip()
                            break

                    if result_line:
                        # 处理Python字典格式（单引号）转换为JSON格式（双引号）
                        try:
                            # 首先尝试直接解析JSON
                            result_data = json.loads(result_line)
                        except json.JSONDecodeError:
                            # 如果失败，尝试使用eval（安全地处理Python字典格式）
                            try:
                                result_data = eval(result_line)
                            except:
                                logger.error(f"JSON解析失败，原始数据: {result_line[:200]}...")
                                raise

                        if result_data.get('success'):
                            # 格式化余额信息
                            balance_info = result_data['balance']

                            # 新格式：balance包含usdt和alpha_tokens两部分
                            usdt_info = balance_info.get('usdt', {})
                            alpha_tokens = balance_info.get('alpha_tokens', [])

                            # 处理USDT余额
                            usdt_balances = usdt_info.get('balances', {})
                            balance_parts = []
                            total_usdt = 0.0

                            if usdt_balances:
                                # 按账户类型显示USDT余额
                                for account_type, balance in usdt_balances.items():
                                    if balance > 0:
                                        balance_parts.append(f"{account_type}: {balance:.2f} USDT")
                                        total_usdt += balance

                            # 处理Alpha代币余额
                            alpha_summary = []
                            total_alpha_value = 0.0
                            if alpha_tokens:
                                for token in alpha_tokens[:3]:  # 只显示前3个
                                    symbol = token.get('symbol', '')
                                    amount = token.get('amount', 0)
                                    value_usd = token.get('value_usd', 0)
                                    alpha_summary.append(f"{symbol}: {amount:.4f} (${value_usd:.2f})")
                                    total_alpha_value += value_usd

                                if len(alpha_tokens) > 3:
                                    alpha_summary.append(f"...共{len(alpha_tokens)}种")

                            # 生成显示文本
                            display_parts = []
                            if balance_parts:
                                if len(balance_parts) > 3:
                                    display_parts.append(", ".join(balance_parts[:3]) + f", 总计: {total_usdt:.2f} USDT")
                                else:
                                    display_parts.append(", ".join(balance_parts))

                            if alpha_summary:
                                display_parts.append(f"Alpha: {', '.join(alpha_summary)} (总值${total_alpha_value:.2f})")

                            balance_display = " | ".join(display_parts) if display_parts else "无余额"

                            return {
                                'success': True,
                                'balance': balance_info,  # 返回完整的余额信息而不是display字符串
                                'display': balance_display,  # 显示用的字符串
                                'time': datetime.now().strftime('%H:%M:%S'),
                                'status': '成功'
                            }
                        else:
                            return {
                                'success': False,
                                'balance': {'balances': {}, 'timestamp': datetime.now().isoformat(), 'total_accounts': 0},
                                'display': '-',
                                'error': result_data.get('error', '查询失败'),
                                'time': datetime.now().strftime('%H:%M:%S'),
                                'status': '失败'
                            }
                    else:
                        return {
                            'success': False,
                            'balance': {'balances': {}, 'timestamp': datetime.now().isoformat(), 'total_accounts': 0},
                            'display': '-',
                            'error': '无法解析查询结果',
                            'time': datetime.now().strftime('%H:%M:%S'),
                            'status': '失败'
                        }

                except Exception as e:
                    logger.error(f"解析结果失败: {e}")
                    return {
                        'success': False,
                        'balance': {'balances': {}, 'timestamp': datetime.now().isoformat(), 'total_accounts': 0},
                        'display': '-',
                        'error': f'结果解析失败: {str(e)}',
                        'time': datetime.now().strftime('%H:%M:%S'),
                        'status': '失败'
                    }
            else:
                return {
                    'success': False,
                    'balance': {'balances': {}, 'timestamp': datetime.now().isoformat(), 'total_accounts': 0},
                    'display': '-',
                    'error': f'命令执行失败: {error}',
                    'time': datetime.now().strftime('%H:%M:%S'),
                    'status': '失败'
                }

        except Exception as e:
            logger.error(f"查询用户{username}余额异常: {e}")
            return {
                'success': False,
                'balance': {'balances': {}, 'timestamp': datetime.now().isoformat(), 'total_accounts': 0},
                'display': '-',
                'error': str(e),
                'time': datetime.now().strftime('%H:%M:%S'),
                'status': '异常'
            }

    def clear_balance_results(self):
        """清空查询结果"""
        try:
            self.balance_results.clear()
            for item in self.results_tree.get_children():
                self.results_tree.delete(item)
            self.stats_label.configure(text="")
            messagebox.showinfo("成功", "查询结果已清空")

        except Exception as e:
            logger.error(f"清空查询结果失败: {e}")
            messagebox.showerror("错误", f"清空查询结果失败:\n{e}")

    def add_balance_result_to_tree(self, username: str, binding, result: Dict):
        """添加余额查询结果到Treeview"""
        try:
            # 解析结果
            status = "✓ 成功" if result['success'] else "✗ 失败"
            server_ip = binding.server_info.ip
            query_time = result.get('time', '')

            # 格式化USDT余额
            usdt_text = "-"
            alpha_text = "-"

            if result['success']:
                balance_info = result.get('balance', {})

                # USDT余额
                usdt_info = balance_info.get('usdt', {})
                usdt_balances = usdt_info.get('balances', {})
                if usdt_balances:
                    total_usdt = sum(usdt_balances.values())
                    usdt_text = f"{total_usdt:.2f} USDT"

                # Alpha代币
                alpha_tokens = balance_info.get('alpha_tokens', [])
                if alpha_tokens:
                    token_count = len(alpha_tokens)
                    total_value = sum(t.get('value_usd', 0) for t in alpha_tokens)
                    alpha_text = f"{token_count}种 (${total_value:.2f})"

            # 确定标签
            if result['success']:
                tag = 'success'
            elif result.get('status') == '异常':
                tag = 'error'
            else:
                tag = 'error'

            # 插入到Treeview
            self.results_tree.insert("", "end", values=(
                username,
                server_ip,
                status,
                usdt_text,
                alpha_text,
                query_time
            ), tags=(tag,))

        except Exception as e:
            logger.error(f"添加余额结果到树形视图失败: {e}")

    def update_balance_stats(self):
        """更新余额统计信息"""
        try:
            total = len(self.balance_results)
            success = sum(1 for r in self.balance_results.values() if r.get('success'))
            failed = total - success

            stats_text = f"查询完成 - 总计: {total} | 成功: {success} | 失败: {failed}"
            self.stats_label.configure(text=stats_text)

        except Exception as e:
            logger.error(f"更新统计信息失败: {e}")

    def on_balance_double_click(self, event):
        """双击查看余额详情"""
        try:
            selection = self.results_tree.selection()
            if not selection:
                return

            item = selection[0]
            values = self.results_tree.item(item, 'values')
            if not values:
                return

            username = values[0]

            # 获取该用户的完整余额信息
            if username in self.balance_results:
                result = self.balance_results[username]

                # 创建详情窗口
                detail_window = tk.Toplevel(self.main_frame)
                detail_window.title(f"{username} - 余额详情")
                detail_window.geometry("600x400")

                # 创建文本框显示详情
                text_widget = tk.Text(detail_window, wrap="word", font=("Consolas", 12))
                text_widget.pack(fill="both", expand=True, padx=10, pady=10)

                # 格式化显示
                text_widget.insert("end", f"用户名: {username}\n")
                text_widget.insert("end", f"查询时间: {result.get('time', '')}\n")
                text_widget.insert("end", f"状态: {'成功' if result['success'] else '失败'}\n")
                text_widget.insert("end", "=" * 60 + "\n\n")

                if result['success']:
                    balance_info = result.get('balance', {})

                    # USDT余额详情
                    text_widget.insert("end", "USDT余额:\n")
                    usdt_info = balance_info.get('usdt', {})
                    usdt_balances = usdt_info.get('balances', {})
                    if usdt_balances:
                        for account_type, balance in usdt_balances.items():
                            text_widget.insert("end", f"  {account_type}: {balance:.2f} USDT\n")
                        total_usdt = sum(usdt_balances.values())
                        text_widget.insert("end", f"  总计: {total_usdt:.2f} USDT\n")
                    else:
                        text_widget.insert("end", "  无USDT余额\n")

                    text_widget.insert("end", "\n")

                    # Alpha代币详情
                    text_widget.insert("end", "Alpha代币:\n")
                    alpha_tokens = balance_info.get('alpha_tokens', [])
                    if alpha_tokens:
                        for token in alpha_tokens:
                            symbol = token.get('symbol', 'Unknown')
                            amount = token.get('amount', 0)
                            value_usd = token.get('value_usd', 0)
                            text_widget.insert("end", f"  {symbol}: {amount:.4f} (${value_usd:.2f})\n")
                        total_value = sum(t.get('value_usd', 0) for t in alpha_tokens)
                        text_widget.insert("end", f"  总计价值: ${total_value:.2f}\n")
                    else:
                        text_widget.insert("end", "  无Alpha代币\n")
                else:
                    text_widget.insert("end", f"错误信息: {result.get('error', '未知错误')}\n")

                text_widget.configure(state="disabled")

        except Exception as e:
            logger.error(f"显示余额详情失败: {e}")
            messagebox.showerror("错误", f"显示余额详情失败:\n{e}")

    def apply_balance_filter(self):
        """应用余额筛选"""
        try:
            token_filter = self.filter_token_entry.get().strip().upper()
            amount_str = self.filter_amount_entry.get().strip()

            # 清空树形视图
            for item in self.results_tree.get_children():
                self.results_tree.delete(item)

            # 重新填充符合条件的结果
            bindings = self.config_manager.get_all_bindings()
            filtered_count = 0

            for username, result in self.balance_results.items():
                if username not in bindings:
                    continue

                binding = bindings[username]
                should_show = True

                # 应用筛选条件
                if result['success'] and (token_filter or amount_str):
                    balance_info = result.get('balance', {})

                    if token_filter:
                        # 检查是否有指定币种
                        has_token = False

                        # 检查USDT
                        if token_filter == 'USDT':
                            usdt_info = balance_info.get('usdt', {})
                            usdt_balances = usdt_info.get('balances', {})
                            if usdt_balances:
                                has_token = True

                        # 检查Alpha代币
                        alpha_tokens = balance_info.get('alpha_tokens', [])
                        for token in alpha_tokens:
                            if token_filter in token.get('symbol', '').upper():
                                has_token = True
                                break

                        if not has_token:
                            should_show = False

                    if amount_str and should_show:
                        # 检查金额是否满足最小值
                        try:
                            min_amount = float(amount_str)
                            meets_amount = False

                            if token_filter == 'USDT':
                                usdt_info = balance_info.get('usdt', {})
                                usdt_balances = usdt_info.get('balances', {})
                                total_usdt = sum(usdt_balances.values())
                                if total_usdt >= min_amount:
                                    meets_amount = True
                            elif token_filter:
                                # 检查指定Alpha代币金额
                                alpha_tokens = balance_info.get('alpha_tokens', [])
                                for token in alpha_tokens:
                                    if token_filter in token.get('symbol', '').upper():
                                        if token.get('amount', 0) >= min_amount:
                                            meets_amount = True
                                            break

                            if not meets_amount:
                                should_show = False

                        except ValueError:
                            pass  # 忽略无效的金额输入

                # 显示结果
                if should_show:
                    self.add_balance_result_to_tree(username, binding, result)
                    filtered_count += 1

            # 更新统计信息
            self.stats_label.configure(text=f"筛选结果: {filtered_count}/{len(self.balance_results)}")

        except Exception as e:
            logger.error(f"应用筛选失败: {e}")
            messagebox.showerror("错误", f"应用筛选失败:\n{e}")

    def reset_balance_filter(self):
        """重置筛选"""
        try:
            self.filter_token_entry.delete(0, "end")
            self.filter_amount_entry.delete(0, "end")

            # 清空树形视图
            for item in self.results_tree.get_children():
                self.results_tree.delete(item)

            # 重新显示所有结果
            bindings = self.config_manager.get_all_bindings()
            for username, result in self.balance_results.items():
                if username in bindings:
                    self.add_balance_result_to_tree(username, bindings[username], result)

            self.update_balance_stats()

        except Exception as e:
            logger.error(f"重置筛选失败: {e}")
            messagebox.showerror("错误", f"重置筛选失败:\n{e}")

    def export_insufficient_balance_users(self):
        """导出余额不足的用户（余额小于指定阈值）"""
        try:
            if not self.balance_results:
                messagebox.showwarning("提示", "暂无查询结果")
                return

            # 弹出对话框让用户输入代币符号
            from tkinter import simpledialog
            token_symbol = simpledialog.askstring("导出余额不足用户", "请输入要检查的代币符号（例如: CARD, ALEO）:")

            if not token_symbol:
                return

            token_symbol = token_symbol.strip().upper()

            # 询问阈值
            threshold_str = simpledialog.askstring(
                "设置余额阈值",
                f"请输入余额阈值（导出余额 < 该值的用户）:\n例如: 150 表示导出 {token_symbol} < 150 的用户"
            )

            if not threshold_str:
                return

            try:
                threshold = float(threshold_str.strip())
            except ValueError:
                messagebox.showerror("错误", "阈值必须是数字")
                return

            # 创建导出目录
            export_dir = os.path.join("每日余额查询记录", datetime.now().strftime("%Y-%m-%d"))
            os.makedirs(export_dir, exist_ok=True)

            # 生成文件名
            timestamp = datetime.now().strftime("%H-%M-%S")
            filename = f"{token_symbol}余额不足_{threshold}_{timestamp}.txt"
            filepath = os.path.join(export_dir, filename)

            # 收集余额不足的用户和查询失败的用户
            insufficient_users = []
            failed_users = []
            bindings = self.config_manager.get_all_bindings()

            for username, result in self.balance_results.items():
                server_ip = bindings[username].server_info.ip if username in bindings else "未绑定"

                # 查询失败的用户
                if not result['success']:
                    failed_users.append({
                        'username': username,
                        'server': server_ip,
                        'error': result.get('error', '未知错误')
                    })
                    continue

                balance_info = result.get('balance', {})
                user_balance = None
                account_type = None

                # 检查USDT账户（CARD, SPOT, FUTURE, EARN等）
                if token_symbol in ['USDT', 'CARD', 'SPOT', 'FUTURE', 'EARN']:
                    usdt_info = balance_info.get('usdt', {})
                    usdt_balances = usdt_info.get('balances', {})

                    if token_symbol == 'USDT':
                        # 检查USDT总额
                        user_balance = sum(usdt_balances.values())
                    else:
                        # 检查特定账户
                        user_balance = usdt_balances.get(token_symbol, 0.0)
                        account_type = token_symbol
                else:
                    # 检查Alpha代币
                    alpha_tokens = balance_info.get('alpha_tokens', [])
                    for token in alpha_tokens:
                        if token_symbol in token.get('symbol', '').upper():
                            user_balance = token.get('amount', 0)
                            break

                    # 如果没找到该代币，余额为0
                    if user_balance is None:
                        user_balance = 0.0

                # 余额小于阈值
                if user_balance < threshold:
                    deficit = threshold - user_balance
                    insufficient_users.append({
                        'username': username,
                        'server': server_ip,
                        'balance': user_balance,
                        'deficit': deficit,
                        'account_type': account_type
                    })

            # 按缺口从大到小排序
            insufficient_users.sort(key=lambda x: x['deficit'], reverse=True)

            # 写入文件
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(f"{token_symbol} 余额不足用户导出\n")
                f.write(f"阈值: {threshold}\n")
                f.write(f"导出时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                f.write(f"余额不足: {len(insufficient_users)} 个用户\n")
                f.write(f"查询失败: {len(failed_users)} 个用户\n")
                f.write(f"总查询: {len(insufficient_users) + len(failed_users)}\n")
                f.write("=" * 80 + "\n\n")

                # 【一】余额不足的用户
                if insufficient_users:
                    f.write(f"【一】{token_symbol} 余额不足的用户（按缺口从大到小排序）:\n")
                    f.write("=" * 80 + "\n\n")

                    for idx, user_info in enumerate(insufficient_users, 1):
                        f.write(f"{idx}. {user_info['username']}\n")
                        f.write(f"   服务器: {user_info['server']}\n")
                        if user_info['account_type']:
                            f.write(f"   当前余额 ({user_info['account_type']}): {user_info['balance']:.2f}\n")
                        else:
                            f.write(f"   当前余额: {user_info['balance']:.4f}\n")
                        f.write(f"   距离目标: 还差 {user_info['deficit']:.4f}\n")
                        f.write("\n")

                # 【二】查询失败的用户
                if failed_users:
                    f.write("\n" + "=" * 80 + "\n\n")
                    f.write(f"【二】查询失败的用户:\n")
                    f.write("=" * 80 + "\n\n")

                    for idx, item in enumerate(failed_users, 1):
                        f.write(f"{idx}. {item['username']}\n")
                        f.write(f"   服务器: {item['server']}\n")
                        f.write(f"   错误信息: {item['error']}\n")
                        f.write("\n")

            # 显示成功消息
            success_msg = f"已导出 {token_symbol} 余额不足用户到:\n{filepath}\n\n"
            success_msg += f"余额不足: {len(insufficient_users)} 个用户\n"
            if failed_users:
                success_msg += f"查询失败: {len(failed_users)} 个用户"

            messagebox.showinfo("成功", success_msg)
            logger.info(f"导出 {token_symbol} 余额不足用户成功: 不足 {len(insufficient_users)} 个, 失败 {len(failed_users)} 个, 阈值 {threshold}")

        except Exception as e:
            logger.error(f"导出低余额用户失败: {e}")
            messagebox.showerror("错误", f"导出失败:\n{e}")

    def export_all_balances(self):
        """导出所有余额"""
        try:
            if not self.balance_results:
                messagebox.showwarning("提示", "暂无查询结果")
                return

            # 创建导出目录
            export_dir = os.path.join("每日余额查询记录", datetime.now().strftime("%Y-%m-%d"))
            os.makedirs(export_dir, exist_ok=True)

            # 生成文件名
            timestamp = datetime.now().strftime("%H-%M-%S")
            filename = f"全部余额_{timestamp}.txt"
            filepath = os.path.join(export_dir, filename)

            # 写入文件
            bindings = self.config_manager.get_all_bindings()

            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(f"余额查询结果导出\n")
                f.write(f"导出时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                f.write(f"总计: {len(self.balance_results)} 个用户\n")
                f.write("=" * 80 + "\n\n")

                for username, result in self.balance_results.items():
                    server_ip = bindings[username].server_info.ip if username in bindings else "未绑定"

                    f.write(f"用户名: {username}\n")
                    f.write(f"服务器: {server_ip}\n")
                    f.write(f"查询时间: {result.get('time', '')}\n")
                    f.write(f"状态: {'成功' if result['success'] else '失败'}\n")

                    if result['success']:
                        balance_info = result.get('balance', {})

                        # USDT余额
                        usdt_info = balance_info.get('usdt', {})
                        usdt_balances = usdt_info.get('balances', {})
                        if usdt_balances:
                            f.write("USDT余额:\n")
                            for account_type, balance in usdt_balances.items():
                                f.write(f"  {account_type}: {balance:.2f} USDT\n")
                            total_usdt = sum(usdt_balances.values())
                            f.write(f"  总计: {total_usdt:.2f} USDT\n")

                        # Alpha代币
                        alpha_tokens = balance_info.get('alpha_tokens', [])
                        if alpha_tokens:
                            f.write("Alpha代币:\n")
                            for token in alpha_tokens:
                                symbol = token.get('symbol', 'Unknown')
                                amount = token.get('amount', 0)
                                value_usd = token.get('value_usd', 0)
                                f.write(f"  {symbol}: {amount:.4f} (${value_usd:.2f})\n")
                    else:
                        f.write(f"错误: {result.get('error', '未知错误')}\n")

                    f.write("-" * 80 + "\n\n")

            messagebox.showinfo("成功", f"已导出所有余额到:\n{filepath}")

        except Exception as e:
            logger.error(f"导出所有余额失败: {e}")
            messagebox.showerror("错误", f"导出失败:\n{e}")

    def export_token_balances(self):
        """导出指定代币的余额"""
        try:
            if not self.balance_results:
                messagebox.showwarning("提示", "暂无查询结果")
                return

            # 弹出对话框让用户输入代币符号
            from tkinter import simpledialog
            token_symbol = simpledialog.askstring("导出代币余额", "请输入要导出的代币符号（例如: ALEO, KOGE）:")

            if not token_symbol:
                return

            token_symbol = token_symbol.strip().upper()

            # 询问是否需要设置最小余额
            min_amount_str = simpledialog.askstring(
                "设置最小余额（可选）",
                f"请输入最小余额数量（留空表示不限制）:\n例如: 100 表示只导出余额 >= 100 的用户",
                initialvalue=""
            )

            min_amount = None
            if min_amount_str and min_amount_str.strip():
                try:
                    min_amount = float(min_amount_str.strip())
                    logger.info(f"设置最小余额过滤: {min_amount}")
                except ValueError:
                    messagebox.showerror("错误", "最小余额必须是数字")
                    return

            # 收集该代币的余额数据
            token_data = []
            failed_users = []  # 记录查询失败的用户
            bindings = self.config_manager.get_all_bindings()

            for username, result in self.balance_results.items():
                server_ip = bindings[username].server_info.ip if username in bindings else "未绑定"

                # 查询失败的用户
                if not result['success']:
                    failed_users.append({
                        'username': username,
                        'server': server_ip,
                        'error': result.get('error', '未知错误')
                    })
                    continue

                balance_info = result.get('balance', {})

                # 检查USDT账户（CARD等）
                if token_symbol == 'USDT' or token_symbol in ['CARD', 'SPOT', 'FUTURE', 'EARN']:
                    usdt_info = balance_info.get('usdt', {})
                    usdt_balances = usdt_info.get('balances', {})

                    if token_symbol == 'USDT':
                        # 导出所有USDT账户总和
                        total_usdt = sum(usdt_balances.values())
                        # 应用最小余额过滤
                        if total_usdt > 0 and (min_amount is None or total_usdt >= min_amount):
                            token_data.append({
                                'username': username,
                                'server': server_ip,
                                'amount': total_usdt,
                                'accounts': usdt_balances
                            })
                    else:
                        # 导出特定账户的USDT
                        if token_symbol in usdt_balances:
                            amount = usdt_balances[token_symbol]
                            # 应用最小余额过滤
                            if amount > 0 and (min_amount is None or amount >= min_amount):
                                token_data.append({
                                    'username': username,
                                    'server': server_ip,
                                    'amount': amount,
                                    'account_type': token_symbol
                                })
                else:
                    # 检查Alpha代币
                    alpha_tokens = balance_info.get('alpha_tokens', [])
                    for token in alpha_tokens:
                        if token_symbol in token.get('symbol', '').upper():
                            amount = token.get('amount', 0)
                            # 应用最小余额过滤
                            if min_amount is None or amount >= min_amount:
                                token_data.append({
                                    'username': username,
                                    'server': server_ip,
                                    'symbol': token.get('symbol', ''),
                                    'amount': amount,
                                    'value_usd': token.get('value_usd', 0),
                                    'contract': token.get('contract_address', '')
                                })
                            break

            if not token_data and not failed_users:
                messagebox.showwarning("提示", f"没有找到任何用户持有 {token_symbol} 代币，且无失败记录")
                return

            # 创建导出目录
            export_dir = os.path.join("每日余额查询记录", datetime.now().strftime("%Y-%m-%d"))
            os.makedirs(export_dir, exist_ok=True)

            # 生成文件名
            timestamp = datetime.now().strftime("%H-%M-%S")
            filename = f"{token_symbol}余额_{timestamp}.txt"
            filepath = os.path.join(export_dir, filename)

            # 写入文件
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(f"{token_symbol} 代币余额导出\n")
                f.write(f"导出时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                if min_amount is not None:
                    f.write(f"过滤条件: 余额 >= {min_amount}\n")
                f.write(f"持有用户数: {len(token_data)}\n")
                f.write(f"查询失败: {len(failed_users)}\n")
                f.write(f"总查询: {len(token_data) + len(failed_users)}\n")
                f.write("=" * 80 + "\n\n")

                # 计算总量
                total_amount = 0
                if token_data:
                    total_amount = sum(item['amount'] for item in token_data)

                    if token_symbol == 'USDT' or token_symbol in ['CARD', 'SPOT', 'FUTURE', 'EARN']:
                        f.write(f"总计: {total_amount:.2f} USDT\n\n")
                    else:
                        total_value = sum(item.get('value_usd', 0) for item in token_data)
                        f.write(f"总计: {total_amount:.4f} {token_symbol}\n")
                        f.write(f"总价值: ${total_value:.2f}\n\n")

                f.write("-" * 80 + "\n\n")

                # 【一】持有代币的用户
                if token_data:
                    f.write(f"【一】持有 {token_symbol} 的用户（按余额从高到低排序）:\n")
                    f.write("=" * 80 + "\n\n")

                    # 按余额从高到低排序
                    token_data.sort(key=lambda x: x['amount'], reverse=True)

                    # 写入每个用户的数据
                    for idx, item in enumerate(token_data, 1):
                        f.write(f"{idx}. {item['username']}\n")
                        f.write(f"   服务器: {item['server']}\n")

                        if token_symbol == 'USDT':
                            f.write(f"   USDT总额: {item['amount']:.2f}\n")
                            if 'accounts' in item:
                                f.write(f"   账户明细:\n")
                                for acc_type, balance in item['accounts'].items():
                                    f.write(f"      {acc_type}: {balance:.2f}\n")
                        elif token_symbol in ['CARD', 'SPOT', 'FUTURE', 'EARN']:
                            f.write(f"   {item['account_type']}: {item['amount']:.2f} USDT\n")
                        else:
                            f.write(f"   数量: {item['amount']:.4f} {item.get('symbol', token_symbol)}\n")
                            f.write(f"   价值: ${item.get('value_usd', 0):.2f}\n")
                            if 'contract' in item:
                                f.write(f"   合约: {item['contract']}\n")

                        f.write("\n")

                # 【二】查询失败的用户
                if failed_users:
                    f.write("\n" + "=" * 80 + "\n\n")
                    f.write(f"【二】查询失败的用户:\n")
                    f.write("=" * 80 + "\n\n")

                    for idx, item in enumerate(failed_users, 1):
                        f.write(f"{idx}. {item['username']}\n")
                        f.write(f"   服务器: {item['server']}\n")
                        f.write(f"   错误信息: {item['error']}\n")
                        f.write("\n")

            # 显示成功消息
            success_msg = f"已导出 {token_symbol} 余额到:\n{filepath}\n\n"
            if min_amount is not None:
                success_msg += f"过滤条件: 余额 >= {min_amount}\n"
            success_msg += f"持有代币: {len(token_data)} 个用户\n"
            if failed_users:
                success_msg += f"查询失败: {len(failed_users)} 个用户"

            messagebox.showinfo("成功", success_msg)

            log_msg = f"导出 {token_symbol} 余额成功: 持有 {len(token_data)} 个用户, 失败 {len(failed_users)} 个用户, 总量 {total_amount:.4f}"
            if min_amount is not None:
                log_msg += f", 最小余额过滤: {min_amount}"
            logger.info(log_msg)

        except Exception as e:
            logger.error(f"导出代币余额失败: {e}")
            messagebox.showerror("错误", f"导出失败:\n{e}")

    def clear_selected_users_position(self):
        """清仓选中用户的指定代币"""
        # 获取代币符号
        token_symbol = self.clear_token_entry.get().strip().upper()
        if not token_symbol:
            messagebox.showwarning("提示", "请输入要清仓的代币符号")
            return

        # 获取选中的用户
        selected_usernames = self.get_selected_usernames()
        if not selected_usernames:
            messagebox.showwarning("提示", "请先选择要清仓的用户")
            return

        # 检查选中用户是否都已绑定
        bindings = self.config_manager.get_all_bindings()
        unbound_users = [username for username in selected_usernames if username not in bindings]

        if unbound_users:
            messagebox.showerror("错误", f"以下用户未绑定服务器，无法清仓:\n{', '.join(unbound_users)}")
            return

        # 确认操作
        if not messagebox.askyesno("确认清仓",
                                   f"⚠️ 警告：将清空以下 {len(selected_usernames)} 个用户的 {token_symbol} 代币持仓！\n\n"
                                   f"此操作不可撤销，是否继续？"):
            return

        # 启动清仓任务
        self.start_clear_position_task(selected_usernames, token_symbol)

    def start_clear_position_task(self, usernames: List[str], token_symbol: str):
        """开始清仓任务"""
        def clear_thread():
            try:
                self.clear_position_btn.configure(state="disabled")
                success_count = 0
                bindings = self.config_manager.get_all_bindings()

                # 使用线程池并发清仓
                from concurrent.futures import ThreadPoolExecutor, as_completed
                import threading

                completed_count = 0
                total_count = len(usernames)
                lock = threading.Lock()

                # 存储清仓结果
                clear_results = []

                def clear_single_user(username):
                    """清仓单个用户的代币"""
                    nonlocal completed_count, success_count
                    try:
                        binding = bindings[username]
                        server_info = None

                        # 获取最新的服务器信息
                        for server in self.config_manager.available_servers:
                            if server.ip == binding.server_info.ip:
                                server_info = server
                                break

                        if not server_info:
                            raise Exception(f"未找到服务器 {binding.server_info.ip}")

                        # 执行清仓命令
                        command = f'python3 trading_agent.py clear_token "{username}" "{token_symbol}"'
                        success, output, error = self.server_manager.execute_command(server_info, command)

                        # 更新进度
                        with lock:
                            completed_count += 1
                            progress = completed_count / total_count
                            self.clear_progress.set(progress)
                            self.clear_status_label.configure(text=f"清仓中: {completed_count}/{total_count}")

                            # 解析结果
                            result_info = {
                                'username': username,
                                'server': server_info.ip,
                                'success': False,
                                'message': ''
                            }

                            if success:
                                # 查找输出中的结果
                                if "清仓成功" in output or "清仓完成" in output:
                                    success_count += 1
                                    result_info['success'] = True
                                    result_info['message'] = f"{token_symbol} 代币已清仓"
                                elif "无持仓" in output or "余额为0" in output:
                                    result_info['message'] = f"无 {token_symbol} 持仓"
                                else:
                                    result_info['message'] = output[:100]
                            else:
                                result_info['message'] = f"错误: {error[:100]}"

                            clear_results.append(result_info)

                    except Exception as e:
                        logger.error(f"清仓用户{username}失败: {e}")
                        with lock:
                            completed_count += 1
                            self.clear_progress.set(completed_count / total_count)
                            self.clear_status_label.configure(text=f"清仓中: {completed_count}/{total_count}")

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
                self.clear_progress.set(1.0)
                self.clear_status_label.configure(text=f"清仓完成: 成功 {success_count}/{len(usernames)}")

                # 显示清仓结果窗口
                self.show_clear_results_dialog(token_symbol, clear_results, success_count, len(usernames))

            except Exception as e:
                logger.error(f"清仓任务失败: {e}")
                messagebox.showerror("错误", f"清仓任务失败:\n{e}")

            finally:
                self.clear_position_btn.configure(state="normal")
                self.clear_progress.set(0)
                self.clear_status_label.configure(text="")

        threading.Thread(target=clear_thread, daemon=True).start()

    def show_clear_results_dialog(self, token_symbol: str, results: list, success_count: int, total_count: int):
        """显示清仓结果对话框"""
        try:
            # 创建结果窗口
            dialog = tk.Toplevel(self.main_frame)
            dialog.title(f"{token_symbol} 清仓结果")
            dialog.geometry("800x600")

            # 标题
            title_label = ctk.CTkLabel(dialog, text=f"{token_symbol} 清仓结果",
                                      font=ctk.CTkFont(size=FONT_SIZE_TITLE, weight="bold"))
            title_label.pack(pady=10)

            # 统计信息
            stats_label = ctk.CTkLabel(dialog,
                                      text=f"成功: {success_count} | 失败: {total_count - success_count} | 总计: {total_count}",
                                      font=ctk.CTkFont(size=FONT_SIZE_NORMAL))
            stats_label.pack(pady=5)

            # Treeview框架
            tree_frame = tk.Frame(dialog)
            tree_frame.pack(fill="both", expand=True, padx=10, pady=10)

            # 创建Treeview
            columns = ("username", "server", "status", "message")
            tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=20)

            # 设置列标题
            tree.heading("username", text="用户名")
            tree.heading("server", text="服务器")
            tree.heading("status", text="状态")
            tree.heading("message", text="消息")

            # 设置列宽
            tree.column("username", width=120, anchor="w")
            tree.column("server", width=150, anchor="w")
            tree.column("status", width=80, anchor="center")
            tree.column("message", width=350, anchor="w")

            # 添加滚动条
            scrollbar_y = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
            scrollbar_x = ttk.Scrollbar(tree_frame, orient="horizontal", command=tree.xview)
            tree.configure(yscrollcommand=scrollbar_y.set, xscrollcommand=scrollbar_x.set)

            # 布局
            tree.grid(row=0, column=0, sticky="nsew")
            scrollbar_y.grid(row=0, column=1, sticky="ns")
            scrollbar_x.grid(row=1, column=0, sticky="ew")

            tree_frame.grid_rowconfigure(0, weight=1)
            tree_frame.grid_columnconfigure(0, weight=1)

            # 配置标签颜色
            tree.tag_configure('success', background='#e8f5e9')
            tree.tag_configure('failed', background='#ffebee')
            tree.tag_configure('skipped', background='#fff3e0')

            # 填充数据
            for result in results:
                status = "✓ 成功" if result['success'] else "✗ 失败"
                tag = 'success' if result['success'] else 'failed'

                tree.insert("", "end", values=(
                    result['username'],
                    result['server'],
                    status,
                    result['message']
                ), tags=(tag,))

            # 关闭按钮
            close_btn = ctk.CTkButton(dialog, text="关闭", command=dialog.destroy, width=100)
            close_btn.pack(pady=10)

        except Exception as e:
            logger.error(f"显示清仓结果失败: {e}")
            messagebox.showerror("错误", f"显示结果失败:\n{e}")