# -*- coding: utf-8 -*-
"""
批量部署管理面板
"""
import customtkinter as ctk
from tkinter import messagebox, filedialog
import tkinter as tk
from tkinter import ttk
import threading
import logging
from typing import List, Dict
import os

from core.config_manager import ConfigManager
from core.user_manager import UserManager
from core.server_manager import ServerManager
from core.deployment_mode_manager import DeploymentModeManager

logger = logging.getLogger(__name__)

class DeployPanel:
    """批量部署管理面板"""

    def __init__(self, parent, config_manager: ConfigManager, user_manager: UserManager, server_manager: ServerManager):
        self.parent = parent
        self.config_manager = config_manager
        self.user_manager = user_manager
        self.server_manager = server_manager
        self.mode_manager = DeploymentModeManager()

        self.deploying_in_progress = False
        self.selected_users = set()
        self.persistent_selected_users = set()  # 持久化保存选中的用户
        self.username_filter_keyword = ""  # 用户名筛选关键词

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

        # 底部操作框架
        self.bottom_frame = ctk.CTkFrame(self.main_frame)
        self.bottom_frame.pack(fill="x", padx=10, pady=5)

        self.create_bottom_controls()

    def create_top_controls(self):
        """创建顶部控制区域"""
        title_label = ctk.CTkLabel(self.top_frame, text="批量部署管理", font=ctk.CTkFont(size=16, weight="bold"))
        title_label.pack(pady=5)

        # 部署说明
        info_frame = ctk.CTkFrame(self.top_frame)
        info_frame.pack(fill="x", pady=5)

        info_label = ctk.CTkLabel(info_frame, text="批量部署：清除旧程序 → 部署交易程序 + 2FA秘钥（不包含头文件，头文件请使用「上传头文件到服务器」按钮）",
                                 font=ctk.CTkFont(size=12))
        info_label.pack(pady=5)

        # 部署按钮框架
        deploy_btn_frame = ctk.CTkFrame(self.top_frame)
        deploy_btn_frame.pack(fill="x", pady=5)

        self.deploy_all_btn = ctk.CTkButton(deploy_btn_frame, text="批量部署选中用户", command=self.deploy_selected_users,
                                           font=ctk.CTkFont(size=14, weight="bold"))
        self.deploy_all_btn.pack(side="left", padx=10)

        self.deploy_qr_btn = ctk.CTkButton(deploy_btn_frame, text="批量部署QR扫码程序", command=self.deploy_qr_service,
                                          font=ctk.CTkFont(size=14, weight="bold"),
                                          fg_color="orange")
        self.deploy_qr_btn.pack(side="left", padx=10)

        self.generate_2fa_btn = ctk.CTkButton(deploy_btn_frame, text="生成2FA秘钥文件", command=self.generate_2fa_secrets,
                                             font=ctk.CTkFont(size=14, weight="bold"),
                                             fg_color="#9C27B0")
        self.generate_2fa_btn.pack(side="left", padx=10)

        self.update_team_config_btn = ctk.CTkButton(deploy_btn_frame, text="仅更新团队配置", command=self.update_team_config_only,
                                                    font=ctk.CTkFont(size=14, weight="bold"),
                                                    fg_color="#2196F3")
        self.update_team_config_btn.pack(side="left", padx=10)

        self.check_2fa_btn = ctk.CTkButton(deploy_btn_frame, text="检查2FA秘钥", command=self.check_2fa_secrets,
                                           font=ctk.CTkFont(size=14, weight="bold"),
                                           fg_color="#FF5722")
        self.check_2fa_btn.pack(side="left", padx=10)

        self.download_2fa_btn = ctk.CTkButton(deploy_btn_frame, text="下载2FA秘钥", command=self.download_2fa_secrets,
                                              font=ctk.CTkFont(size=14, weight="bold"),
                                              fg_color="#4CAF50")
        self.download_2fa_btn.pack(side="left", padx=10)

        # 进度条
        self.deploy_progress = ctk.CTkProgressBar(deploy_btn_frame)
        self.deploy_progress.pack(side="right", padx=10, fill="x", expand=True)
        self.deploy_progress.set(0)

        # 部署状态
        self.deploy_status_label = ctk.CTkLabel(self.top_frame, text="")
        self.deploy_status_label.pack(pady=2)

    def create_user_selection(self):
        """创建用户选择区域"""
        # 标题和操作按钮
        header_frame = ctk.CTkFrame(self.user_frame)
        header_frame.pack(fill="x", padx=10, pady=5)

        list_title = ctk.CTkLabel(header_frame, text="用户选择 (勾选要操作的用户)", font=ctk.CTkFont(size=14, weight="bold"))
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

        self.import_failed_btn = ctk.CTkButton(select_frame, text="导入失败服务器", command=self.import_failed_servers,
                                               width=120, fg_color="#FF6B6B")
        self.import_failed_btn.pack(side="left", padx=2)

        # 筛选框架
        filter_frame = ctk.CTkFrame(self.user_frame)
        filter_frame.pack(fill="x", padx=10, pady=5)

        ctk.CTkLabel(filter_frame, text="🔍 用户名筛选:", font=ctk.CTkFont(size=12)).pack(side="left", padx=5)

        self.username_filter_entry = ctk.CTkEntry(filter_frame, placeholder_text="输入用户名关键词进行累积搜索", width=250)
        self.username_filter_entry.pack(side="left", padx=5)

        apply_filter_btn = ctk.CTkButton(filter_frame, text="应用", command=self.apply_filter, width=80)
        apply_filter_btn.pack(side="left", padx=2)

        clear_filter_btn = ctk.CTkButton(filter_frame, text="清除", command=self.clear_filter, width=80, fg_color="gray")
        clear_filter_btn.pack(side="left", padx=2)

        # 创建Treeview容器
        tree_frame = ctk.CTkFrame(self.user_frame)
        tree_frame.pack(fill="both", expand=True, padx=10, pady=5)

        # 创建Treeview
        columns = ("selected", "username", "binding_status", "server", "file_exists", "file_size")
        self.tree = ttk.Treeview(tree_frame, columns=columns, show="tree headings", height=15)

        # 定义列
        self.tree.heading("#0", text="选择")
        self.tree.heading("selected", text="")
        self.tree.heading("username", text="用户名")
        self.tree.heading("binding_status", text="绑定状态")
        self.tree.heading("server", text="绑定服务器")
        self.tree.heading("file_exists", text="文件状态")
        self.tree.heading("file_size", text="文件大小")

        # 设置列宽
        self.tree.column("#0", width=50)
        self.tree.column("selected", width=0, stretch=False)
        self.tree.column("username", width=150)
        self.tree.column("binding_status", width=100)
        self.tree.column("server", width=180)
        self.tree.column("file_exists", width=80)
        self.tree.column("file_size", width=100)

        # 绑定点击事件
        self.tree.bind("<Button-1>", self.on_tree_click)

        # 滚动条
        scrollbar_y = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        scrollbar_x = ttk.Scrollbar(tree_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scrollbar_y.set, xscrollcommand=scrollbar_x.set)

        # 布局
        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar_y.pack(side="right", fill="y")
        scrollbar_x.pack(side="bottom", fill="x")

    def create_bottom_controls(self):
        """创建底部控制区域"""
        # 操作按钮框架
        control_frame = ctk.CTkFrame(self.bottom_frame)
        control_frame.pack(fill="x", pady=5)

        # 其他操作按钮
        btn_frame = ctk.CTkFrame(control_frame)
        btn_frame.pack(fill="x", padx=10, pady=5)

        self.update_headers_btn = ctk.CTkButton(btn_frame, text="上传头文件到服务器", command=self.update_selected_headers)
        self.update_headers_btn.pack(side="left", padx=5)

        self.download_headers_btn = ctk.CTkButton(btn_frame, text="下载头文件到本地", command=self.download_selected_headers, fg_color="orange")
        self.download_headers_btn.pack(side="left", padx=5)

        self.update_2fa_btn = ctk.CTkButton(btn_frame, text="仅更新2FA秘钥", command=self.update_selected_2fa, fg_color="purple")
        self.update_2fa_btn.pack(side="left", padx=5)

        self.clear_servers_btn = ctk.CTkButton(btn_frame, text="清理选中用户服务器", command=self.clear_selected_servers)
        self.clear_servers_btn.pack(side="left", padx=5)

        self.export_qr_urls_btn = ctk.CTkButton(btn_frame, text="导出QR网址", command=self.export_qr_urls, fg_color="green")
        self.export_qr_urls_btn.pack(side="left", padx=5)

        self.refresh_btn = ctk.CTkButton(btn_frame, text="刷新列表", command=self.refresh_user_list)
        self.refresh_btn.pack(side="right", padx=5)

        # 统计信息
        self.stats_label = ctk.CTkLabel(self.bottom_frame, text="")
        self.stats_label.pack(pady=5)

    def on_tree_click(self, event):
        """处理树形控件点击事件"""
        region = self.tree.identify("region", event.x, event.y)
        if region == "tree":
            item = self.tree.identify_row(event.y)
            if item:
                # 获取用户名
                username = self.tree.item(item, "values")[1]  # username在第2列

                # 切换选中状态
                if username in self.selected_users:
                    self.selected_users.remove(username)
                    self.persistent_selected_users.discard(username)
                    self.tree.set(item, "selected", "")
                    self.tree.item(item, text="☐")
                else:
                    self.selected_users.add(username)
                    self.persistent_selected_users.add(username)
                    self.tree.set(item, "selected", "✓")
                    self.tree.item(item, text="☑")

                self.update_stats()

    def refresh_user_list(self):
        """刷新用户列表 - 支持累积筛选"""
        try:
            # 保存当前选中状态到持久化集合
            self.persistent_selected_users.update(self.selected_users)

            # 重新加载数据
            self.user_manager.reload_users()

            # 清空现有数据
            for item in self.tree.get_children():
                self.tree.delete(item)

            self.selected_users.clear()

            # 获取所有用户数据
            all_users = self.user_manager.get_all_users()
            bindings = self.config_manager.get_all_bindings()

            # 清理持久化选中状态中不存在的用户
            valid_persistent_users = {u for u in self.persistent_selected_users if u in all_users}
            removed_users = self.persistent_selected_users - valid_persistent_users
            if removed_users:
                logger.warning(f"从持久化选中列表中移除 {len(removed_users)} 个不存在的用户: {list(removed_users)[:5]}")
                self.persistent_selected_users = valid_persistent_users

            # 应用累积筛选：显示匹配关键词的用户 + 已勾选的用户
            users_to_display = {}

            if self.username_filter_keyword:
                # 匹配关键词的用户
                for username, user_info in all_users.items():
                    if self.username_filter_keyword.lower() in username.lower():
                        users_to_display[username] = user_info

                # 添加已勾选的用户（即使不匹配关键词也要显示）
                for username in self.persistent_selected_users:
                    if username in all_users and username not in users_to_display:
                        users_to_display[username] = all_users[username]

                logger.info(f"筛选关键词 '{self.username_filter_keyword}': 匹配 {len([u for u in all_users if self.username_filter_keyword.lower() in u.lower()])} 个，"
                          f"已选 {len(self.persistent_selected_users)} 个，总显示 {len(users_to_display)} 个用户")
            else:
                users_to_display = all_users

            # 添加用户数据到列表
            for username in sorted(users_to_display.keys()):
                user_info = users_to_display[username]

                # 绑定状态和服务器
                if username in bindings:
                    binding = bindings[username]
                    binding_status = binding.status
                    server_info = f"{binding.server_info.ip}:{binding.server_info.ssh_port}"
                else:
                    binding_status = "未绑定"
                    server_info = "-"

                # 文件状态
                file_status = "存在" if user_info.file_exists else "缺失"

                # 文件大小
                if user_info.file_exists:
                    if user_info.file_size > 1024:
                        file_size = f"{user_info.file_size / 1024:.1f} KB"
                    else:
                        file_size = f"{user_info.file_size} B"
                else:
                    file_size = "-"

                # 检查是否应该被选中
                is_selected = username in self.persistent_selected_users
                check_mark = "☑" if is_selected else "☐"

                # 插入数据
                item = self.tree.insert("", "end", text=check_mark, values=(
                    "",  # selected
                    username,
                    binding_status,
                    server_info,
                    file_status,
                    file_size
                ))

                # 恢复选中状态
                if is_selected:
                    self.selected_users.add(username)

            self.update_stats()

            logger.info(f"用户列表刷新完成，显示 {len(users_to_display)}/{len(all_users)} 个用户")

        except Exception as e:
            logger.error(f"刷新用户列表失败: {e}")
            messagebox.showerror("错误", f"刷新用户列表失败:\n{e}")

    def apply_filter(self):
        """应用用户名筛选"""
        keyword = self.username_filter_entry.get().strip()
        self.username_filter_keyword = keyword
        self.refresh_user_list()
        logger.info(f"应用筛选关键词: '{keyword}'")

    def clear_filter(self):
        """清除用户名筛选"""
        self.username_filter_entry.delete(0, 'end')
        self.username_filter_keyword = ""
        self.refresh_user_list()
        logger.info("已清除筛选条件")

    def update_stats(self):
        """更新统计信息"""
        try:
            users = self.user_manager.get_all_users()
            bindings = self.config_manager.get_all_bindings()

            total_users = len(users)
            bound_users = len(bindings)
            selected_count = len(self.selected_users)

            stats_text = (
                f"总用户: {total_users} | "
                f"已绑定: {bound_users} | "
                f"已选择: {selected_count}"
            )

            self.stats_label.configure(text=stats_text)

        except Exception as e:
            logger.error(f"更新统计信息失败: {e}")

    def select_all_users(self):
        """全选用户"""
        self.selected_users.clear()
        self.persistent_selected_users.clear()
        for item in self.tree.get_children():
            username = self.tree.item(item, "values")[1]  # 从values[1]获取用户名
            self.selected_users.add(username)
            self.persistent_selected_users.add(username)
            self.tree.set(item, "selected", "✓")
            self.tree.item(item, text="☑")
        self.update_stats()

    def select_none_users(self):
        """全不选用户"""
        self.selected_users.clear()
        self.persistent_selected_users.clear()
        for item in self.tree.get_children():
            self.tree.set(item, "selected", "")
            self.tree.item(item, text="☐")
        self.update_stats()

    def select_bound_users(self):
        """选择已绑定的用户"""
        self.selected_users.clear()
        self.persistent_selected_users.clear()
        bindings = self.config_manager.get_all_bindings()

        for item in self.tree.get_children():
            values = self.tree.item(item)["values"]
            username = values[1]  # username列

            if username in bindings:
                self.selected_users.add(username)
                self.persistent_selected_users.add(username)
                self.tree.set(item, "selected", "✓")
                self.tree.item(item, text="☑")
            else:
                self.tree.set(item, "selected", "")
                self.tree.item(item, text="☐")

        self.update_stats()

    def import_failed_servers(self):
        """导入失败服务器列表，自动勾选对应用户"""
        try:
            # 打开文件选择对话框
            file_path = filedialog.askopenfilename(
                title="选择失败服务器/用户列表文件",
                initialdir=os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "部署日志"),
                filetypes=[
                    ("部署日志", "*.txt;*.json"),
                    ("文本文件", "*.txt"),
                    ("JSON文件", "*.json"),
                    ("所有文件", "*.*")
                ]
            )

            if not file_path:
                return

            # 读取文件并提取IP/用户名
            server_ips = []
            failed_usernames = []  # 直接失败的用户名列表

            import re
            import json

            # 判断文件类型
            if file_path.endswith('.json'):
                # JSON格式 - 直接解析
                with open(file_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)

                # 支持两种JSON格式：
                # 格式1: failed_users数组格式（旧格式）
                # 格式2: bindings对象格式（新格式，从"仅更新团队配置"功能保存）

                # 尝试格式1: failed_users数组
                failed_users = data.get('failed_users', [])
                if failed_users:
                    for user_info in failed_users:
                        username = user_info.get('username')
                        server_ip = user_info.get('server_ip')

                        if username:
                            failed_usernames.append(username)
                        if server_ip and server_ip != '未知' and server_ip != '未绑定':
                            server_ips.append(server_ip)
                    logger.info(f"从JSON文件(failed_users格式)提取到 {len(failed_usernames)} 个失败用户, {len(server_ips)} 个失败服务器IP")

                # 尝试格式2: bindings对象
                bindings_data = data.get('bindings', {})
                if bindings_data:
                    for username, binding_info in bindings_data.items():
                        if username:
                            failed_usernames.append(username)
                        server_ip = binding_info.get('server_ip')
                        if server_ip and server_ip != '未知' and server_ip != '未绑定':
                            server_ips.append(server_ip)
                    logger.info(f"从JSON文件(bindings格式)提取到 {len(failed_usernames)} 个失败用户, {len(server_ips)} 个失败服务器IP")

                if not failed_users and not bindings_data:
                    logger.warning("JSON文件中未找到failed_users或bindings字段")
            else:
                # 文本格式 - 使用原有逻辑
                with open(file_path, 'r', encoding='utf-8') as f:
                    content = f.read()

                    # 支持多种格式
                    # 格式1: 部署日志格式 - "服务器: YOUR_SERVER_IP"（带失败标记）
                    # 格式2: IP:root:密码（纯列表）
                    # 格式3: 纯IP（纯列表）

                    # 检查是否是部署日志格式（包含"部署失败"或"失败用户"等标记）
                    is_deploy_log = any(marker in content for marker in ['❌ 部署失败', '❌ 失败用户', '失败的用户'])

                    if is_deploy_log:
                        # 部署日志格式 - 只提取失败部分的IP
                        failed_section_start = content.find('❌ 部署失败')
                        if failed_section_start == -1:
                            failed_section_start = content.find('❌ 失败用户')
                        if failed_section_start == -1:
                            failed_section_start = content.find('失败的用户')

                        if failed_section_start != -1:
                            # 找到失败部分的结束位置
                            # 方法：从失败标记往后搜索，找到第一行分隔线后的下一行分隔线
                            # 日志格式:
                            # ========================================
                            # ❌ 部署失败 (6)
                            # ========================================
                            # 用户名: xxx
                            # 服务器: xxx
                            # ...
                            # ========================================  <- 这里是结束

                            # 找第一行分隔线（在标题之后）
                            search_start = failed_section_start + len('❌ 部署失败')
                            first_sep_pos = content.find('\n', search_start)  # 找到标题行结束
                            if first_sep_pos != -1:
                                first_sep_pos = content.find('=', first_sep_pos)  # 找到下一行的分隔线
                                if first_sep_pos != -1:
                                    # 从分隔线后继续找下一个分隔线（就是失败部分的结束）
                                    # 需要跳过当前这行分隔线
                                    next_line_pos = content.find('\n', first_sep_pos)
                                    if next_line_pos != -1:
                                        # 从下一行开始搜索分隔线
                                        failed_section_end = content.find('=' * 30, next_line_pos)
                                    else:
                                        failed_section_end = -1
                                else:
                                    failed_section_end = -1
                            else:
                                failed_section_end = -1

                            if failed_section_end == -1:
                                failed_section_end = len(content)

                            # 从失败部分提取IP和用户名
                            failed_content = content[failed_section_start:failed_section_end]

                            # 提取IP
                            log_pattern = r'服务器:\s*(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})'
                            log_matches = re.findall(log_pattern, failed_content)

                            # 排除 "未知"、"未绑定"、"N/A" 和无效IP
                            server_ips = [ip for ip in log_matches if ip not in ['未知', '未绑定', 'N/A']]

                            # 提取用户名（支持中文、英文、数字、特殊字符）
                            username_pattern = r'用户名:\s*(.+?)(?:\n|$)'
                            username_matches = re.findall(username_pattern, failed_content)
                            # 清理用户名（去除首尾空白）
                            failed_usernames = [username.strip() for username in username_matches if username.strip()]

                            logger.info(f"从部署日志失败部分提取到 {len(server_ips)} 个IP, {len(failed_usernames)} 个用户名")
                        else:
                            logger.warning("检测到部署日志格式，但未找到失败部分标记")
                    else:
                        # 纯列表格式 - 按行解析
                        logger.info("检测到纯列表格式，逐行解析...")
                        for line in content.split('\n'):
                            line = line.strip()
                            if not line or line.startswith('#'):  # 跳过空行和注释
                                continue

                            # 格式2: IP:root:密码
                            # 格式3: 纯IP
                            if ':' in line:
                                ip = line.split(':')[0].strip()
                            else:
                                ip = line.strip()

                            # 验证IP格式
                            if ip and re.match(r'^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$', ip):
                                parts = ip.split('.')
                                if all(0 <= int(part) <= 255 for part in parts):
                                    server_ips.append(ip)

                        logger.info(f"从纯列表格式提取到 {len(server_ips)} 个IP")

            if not server_ips and not failed_usernames:
                messagebox.showwarning("提示", "未找到有效的服务器IP地址或用户名")
                return

            logger.info(f"从文件中读取到 {len(server_ips)} 个服务器IP, {len(failed_usernames)} 个失败用户名")

            # 获取所有用户绑定
            bindings = self.config_manager.get_all_bindings()

            # 找到匹配的用户
            matched_users = set()

            # 方法1: 通过用户名直接匹配（JSON格式）
            if failed_usernames:
                all_users = self.user_manager.get_all_users()
                for username in failed_usernames:
                    if username in all_users:
                        matched_users.add(username)
                logger.info(f"通过用户名匹配到 {len(matched_users)} 个用户")

            # 方法2: 通过IP匹配用户（文本格式或JSON格式的IP）
            if server_ips:
                # 建立IP到用户名的映射
                ip_to_users = {}
                for username, binding in bindings.items():
                    server_ip = binding.server_info.ip
                    if server_ip not in ip_to_users:
                        ip_to_users[server_ip] = []
                    ip_to_users[server_ip].append(username)

                # 通过IP找到对应的用户
                for ip in server_ips:
                    if ip in ip_to_users:
                        matched_users.update(ip_to_users[ip])
                logger.info(f"通过IP匹配到 {len(matched_users)} 个用户（累计）")

            if not matched_users:
                messagebox.showwarning("提示",
                    f"未找到匹配的用户\n"
                    f"导入的服务器IP: {len(server_ips)} 个\n"
                    f"导入的用户名: {len(failed_usernames)} 个")
                return

            # 清除当前选择
            self.selected_users.clear()
            self.persistent_selected_users.clear()

            # 将匹配的用户加入持久化选中集合
            self.persistent_selected_users.update(matched_users)
            self.selected_users.update(matched_users)
            selected_count = len(matched_users)

            # 清除筛选，显示所有用户
            if self.username_filter_keyword:
                self.username_filter_entry.delete(0, 'end')
                self.username_filter_keyword = ""
                logger.info("导入后自动清除筛选")

            # 刷新用户列表（会自动恢复持久化的勾选状态）
            self.refresh_user_list()

            self.update_stats()

            # 显示结果
            result_msg = "导入成功\n\n"
            if failed_usernames:
                result_msg += f"📋 导入用户名: {len(failed_usernames)} 个\n"
            if server_ips:
                result_msg += f"🖥️ 导入服务器IP: {len(server_ips)} 个\n"
            result_msg += f"\n✅ 匹配到 {len(matched_users)} 个用户\n"
            result_msg += f"✅ 已自动勾选 {selected_count} 个用户"

            messagebox.showinfo("导入成功", result_msg)

            logger.info(f"导入失败用户完成: {len(failed_usernames)} 个用户名, {len(server_ips)} 个IP, 匹配 {len(matched_users)} 个用户")

        except Exception as e:
            logger.error(f"导入失败服务器出错: {e}")
            messagebox.showerror("错误", f"导入失败: {str(e)}")

    def get_selected_usernames(self) -> List[str]:
        """获取选中的用户名列表"""
        # self.selected_users 现在存储的是用户名，不是tree item ID
        return list(self.selected_users)

    def deploy_selected_users(self):
        """批量部署选中用户"""
        if self.deploying_in_progress:
            messagebox.showwarning("提示", "部署正在进行中，请等待完成")
            return

        # 强制重新加载服务器配置，确保使用最新的密码
        logger.info("重新加载服务器配置以确保使用最新密码")
        self.config_manager.reload_servers()

        selected_usernames = self.get_selected_usernames()
        if not selected_usernames:
            messagebox.showwarning("提示", "请先选择要部署的用户")
            return

        # 检查选中用户是否都已绑定
        bindings = self.config_manager.get_all_bindings()
        unbound_users = [username for username in selected_usernames if username not in bindings]

        if unbound_users:
            # 显示警告，但允许继续（自动跳过未绑定用户）
            warning_msg = f"以下 {len(unbound_users)} 个用户未绑定服务器，将自动跳过:\n{', '.join(str(u) for u in unbound_users[:10])}"
            if len(unbound_users) > 10:
                warning_msg += f"\n... 还有 {len(unbound_users) - 10} 个"
            warning_msg += f"\n\n已绑定用户: {len(selected_usernames) - len(unbound_users)} 个\n是否继续部署?"

            if not messagebox.askyesno("提示", warning_msg):
                return

        # 检查交易程序是否存在
        trading_program_path = "trading_agent.py"  # 默认交易程序文件
        wear_manager_path = "wear_manager.py"  # 磨损管理器文件
        auth_record_path = "auth_record_manager.py"  # 2FA认证记录管理器
        strategy_test_record_path = "strategy_test_record.py"  # 策略测试记录
        websocket_orderbook_path = "websocket_orderbook.py"  # WebSocket订单簿

        if not os.path.exists(trading_program_path):
            messagebox.showerror("错误", f"交易程序不存在: {trading_program_path}\n\n请确保交易程序文件在项目根目录。")
            return

        if not os.path.exists(wear_manager_path):
            messagebox.showerror("错误", f"磨损管理器不存在: {wear_manager_path}\n\n请确保wear_manager.py文件在项目根目录。")
            return

        if not os.path.exists(auth_record_path):
            messagebox.showerror("错误", f"认证记录管理器不存在: {auth_record_path}\n\n请确保auth_record_manager.py文件在项目根目录。")
            return

        if not os.path.exists(strategy_test_record_path):
            messagebox.showerror("错误", f"策略测试记录不存在: {strategy_test_record_path}\n\n请确保strategy_test_record.py文件在项目根目录。")
            return

        if not os.path.exists(websocket_orderbook_path):
            messagebox.showerror("错误", f"WebSocket订单簿不存在: {websocket_orderbook_path}\n\n请确保websocket_orderbook.py文件在项目根目录。")
            return

        if not messagebox.askyesno("确认部署",
                                 f"确定要批量部署选中的 {len(selected_usernames)} 个用户吗？\n\n"
                                 f"部署内容:\n"
                                 f"- 交易程序: {trading_program_path}\n"
                                 f"- 磨损管理器: {wear_manager_path}\n"
                                 f"- 认证记录管理器: {auth_record_path}\n"
                                 f"- 策略测试记录: {strategy_test_record_path}\n"
                                 f"- WebSocket订单簿: {websocket_orderbook_path}\n"
                                 f"- 2FA验证秘钥: 2fa验证秘钥/用户名.txt\n\n"
                                 f"注意:\n"
                                 f"• 会先清除服务器上的旧程序文件\n"
                                 f"• 不会部署/覆盖头文件，请使用「上传头文件到服务器」按钮"):
            return

        self.start_batch_deploy(selected_usernames, trading_program_path, wear_manager_path, auth_record_path, strategy_test_record_path, websocket_orderbook_path)

    def start_batch_deploy(self, usernames: List[str], trading_program_path: str, wear_manager_path: str, auth_record_path: str, strategy_test_record_path: str = "strategy_test_record.py", websocket_orderbook_path: str = "websocket_orderbook.py"):
        """开始批量部署 - 并发版本"""
        def deploy_thread():
            try:
                self.deploying_in_progress = True
                self.deploy_all_btn.configure(state="disabled")
                self.update_headers_btn.configure(state="disabled")
                self.clear_servers_btn.configure(state="disabled")

                success_count = 0
                failed_users = []
                skipped_users = []  # 跳过的用户
                bindings = self.config_manager.get_all_bindings()

                # 并发部署 - 使用ThreadPoolExecutor
                from concurrent.futures import ThreadPoolExecutor, as_completed
                import threading

                max_workers = min(10, len(usernames))  # 最多10个并发
                completed_count = 0
                progress_lock = threading.Lock()

                def deploy_single_user(username):
                    """部署单个用户"""
                    try:
                        binding = bindings.get(username)
                        if not binding:
                            logger.warning(f"跳过用户 {username}: 未绑定服务器")
                            return None, f"未绑定服务器(已跳过)"

                        # 获取最新的服务器信息
                        server_info = None
                        for server in self.config_manager.available_servers:
                            if server.ip == binding.server_info.ip:
                                server_info = server
                                break

                        if not server_info:
                            return False, f"未找到服务器"

                        # 清理旧程序和头文件
                        self.clear_user_server(username, server_info)

                        # 部署交易程序
                        program_result = self.server_manager.deploy_user_file(
                            server_info,
                            "trading_agent",
                            trading_program_path,
                            "/root/"
                        )

                        # 部署wear_manager.py
                        wear_result = self.server_manager.deploy_user_file(
                            server_info,
                            "wear_manager",
                            wear_manager_path,
                            "/root/"
                        )

                        # 部署auth_record_manager.py
                        auth_result = self.server_manager.deploy_user_file(
                            server_info,
                            "auth_record_manager",
                            auth_record_path,
                            "/root/"
                        )

                        # 部署strategy_test_record.py
                        strategy_result = self.server_manager.deploy_user_file(
                            server_info,
                            "strategy_test_record",
                            strategy_test_record_path,
                            "/root/"
                        )

                        # 部署websocket_orderbook.py
                        websocket_result = self.server_manager.deploy_user_file(
                            server_info,
                            "websocket_orderbook",
                            websocket_orderbook_path,
                            "/root/"
                        )

                        # 部署2FA秘钥文件（必需）- 格式: 2fa_secret_用户名.txt，上传到 /root/
                        # 先检查服务器上是否已存在，如果已存在则跳过（避免覆盖已扫描的验证码）
                        local_secret_file = os.path.join("2fa验证秘钥", f"{username}.txt")
                        remote_secret_file = f"/root/2fa_secret_{username}.txt"
                        twofa_success = True  # 默认成功（如果文件不存在也不算失败）

                        # 检查服务器上是否已存在2FA秘钥文件
                        check_cmd = f"[ -f {remote_secret_file} ] && echo 'exists' || echo 'not_exists'"
                        check_success, check_output, check_error = self.server_manager.execute_command(server_info, check_cmd)

                        if check_success and 'exists' in check_output:
                            logger.info(f"服务器上已存在2FA秘钥，跳过上传: {username} -> {server_info.ip}{remote_secret_file}")
                        elif os.path.exists(local_secret_file):
                            # 上传到服务器 /root/ 目录，文件名改为 2fa_secret_用户名.txt
                            twofa_result = self.server_manager.deploy_user_file(
                                server_info,
                                f"2fa_secret_{username}.txt",  # 服务器端文件名: 2fa_secret_用户名.txt
                                local_secret_file,
                                "/root/"  # 上传到 /root/ 目录
                            )
                            twofa_success = twofa_result.success
                            logger.info(f"部署2FA秘钥: {username} -> {server_info.ip}/root/2fa_secret_{username}.txt (成功={twofa_success})")
                        else:
                            logger.warning(f"2FA秘钥文件不存在，跳过: {local_secret_file}")

                        # 检查必需文件是否部署成功（不再部署头文件，但要部署2FA秘钥）
                        if program_result.success and wear_result.success and auth_result.success and strategy_result.success and websocket_result.success:
                            # 记录部署模式为API
                            self.mode_manager.set_mode(
                                username=username,
                                mode='api',
                                server_ip=server_info.ip
                            )
                            logger.info(f"用户 {username} 部署成功到 {server_info.ip} (2FA={twofa_success}, 模式=API)")
                            return True, f"成功"
                        else:
                            error_msg = f"程序={program_result.success}, 磨损管理器={wear_result.success}, 认证记录器={auth_result.success}, 策略测试={strategy_result.success}, WebSocket={websocket_result.success}"
                            return False, error_msg

                    except Exception as e:
                        logger.error(f"部署用户 {username} 失败: {e}")
                        return False, str(e)

                # 使用线程池并发执行
                with ThreadPoolExecutor(max_workers=max_workers) as executor:
                    # 提交所有任务
                    future_to_user = {executor.submit(deploy_single_user, username): username
                                     for username in usernames}

                    # 处理完成的任务
                    for future in as_completed(future_to_user):
                        username = future_to_user[future]
                        try:
                            success, message = future.result()

                            with progress_lock:
                                completed_count += 1
                                progress = completed_count / len(usernames)
                                self.deploy_progress.set(progress)

                                if success is None:
                                    # 跳过的用户
                                    skipped_users.append((username, message))
                                elif success:
                                    success_count += 1
                                else:
                                    failed_users.append((username, message))

                                # 更新状态
                                self.deploy_status_label.configure(
                                    text=f"进度: {completed_count}/{len(usernames)} | 成功: {success_count} | 跳过: {len(skipped_users)}"
                                )

                        except Exception as e:
                            logger.error(f"处理用户 {username} 结果失败: {e}")
                            with progress_lock:
                                completed_count += 1
                                failed_users.append((username, str(e)))

                # 完成
                self.deploy_progress.set(1.0)

                result_text = f"批量部署完成!\n\n"
                result_text += f"✅ 成功: {success_count}/{len(usernames)}\n"
                result_text += f"⏭️ 跳过: {len(skipped_users)}\n"
                result_text += f"❌ 失败: {len(failed_users)}\n"

                if skipped_users:
                    result_text += f"\n⏭️ 跳过的用户:\n"
                    for username, reason in skipped_users[:10]:  # 最多显示10个
                        result_text += f"  • {username}: {reason}\n"
                    if len(skipped_users) > 10:
                        result_text += f"  ... 还有 {len(skipped_users) - 10} 个\n"

                if failed_users:
                    result_text += f"\n❌ 失败用户:\n"
                    for username, error in failed_users[:10]:  # 最多显示10个
                        result_text += f"  • {username}: {error}\n"
                    if len(failed_users) > 10:
                        result_text += f"  ... 还有 {len(failed_users) - 10} 个\n"

                # 保存部署记录到本地文件
                self._save_deploy_record(usernames, success_count, skipped_users, failed_users)

                self.deploy_status_label.configure(text=f"部署完成: 成功 {success_count}/{len(usernames)}")
                messagebox.showinfo("部署完成", result_text)

            except Exception as e:
                logger.error(f"批量部署失败: {e}")
                messagebox.showerror("错误", f"批量部署失败:\n{e}")

            finally:
                self.deploying_in_progress = False
                self.deploy_all_btn.configure(state="normal")
                self.update_headers_btn.configure(state="normal")
                self.clear_servers_btn.configure(state="normal")
                self.deploy_progress.set(0)
                self.deploy_status_label.configure(text="")

        threading.Thread(target=deploy_thread, daemon=True).start()

    def _save_deploy_record(self, usernames: List[str], success_count: int,
                           skipped_users: List[tuple], failed_users: List[tuple]):
        """保存部署记录到本地文件"""
        try:
            from datetime import datetime
            import json

            # 获取当前日期和时间
            now = datetime.now()
            date_str = now.strftime('%Y-%m-%d')
            time_str = now.strftime('%H-%M-%S')

            # 创建目录结构：部署记录/日期/
            record_dir = os.path.join('部署记录', date_str)
            os.makedirs(record_dir, exist_ok=True)

            # 文件名：批量部署_时间.txt
            filename = f'批量部署_{time_str}.txt'
            filepath = os.path.join(record_dir, filename)

            # 获取绑定信息，用于显示服务器IP
            bindings = self.config_manager.get_all_bindings()

            # 写入记录
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(f'批量部署记录\n')
                f.write(f'记录时间: {now.strftime("%Y-%m-%d %H:%M:%S")}\n')
                f.write('=' * 60 + '\n\n')

                f.write(f'部署总数: {len(usernames)} 个用户\n')
                f.write(f'✅ 成功: {success_count}\n')
                f.write(f'⏭️ 跳过: {len(skipped_users)}\n')
                f.write(f'❌ 失败: {len(failed_users)}\n')
                f.write('\n' + '=' * 60 + '\n')

                # 成功的用户
                if success_count > 0:
                    f.write('✅ 成功部署的用户:\n')
                    f.write('=' * 60 + '\n')
                    idx = 1
                    for username in usernames:
                        # 检查是否在跳过或失败列表中
                        is_skipped = any(u == username for u, _ in skipped_users)
                        is_failed = any(u == username for u, _ in failed_users)
                        if not is_skipped and not is_failed:
                            binding = bindings.get(username)
                            server_ip = binding.server_info.ip if binding else '未知'
                            f.write(f'{idx}. {username}\n')
                            f.write(f'   服务器: {server_ip}\n')
                            f.write(f'   状态: 部署成功\n\n')
                            idx += 1
                    f.write('\n')

                # 跳过的用户
                if skipped_users:
                    f.write('⏭️ 跳过的用户:\n')
                    f.write('=' * 60 + '\n')
                    for idx, (username, reason) in enumerate(skipped_users, 1):
                        binding = bindings.get(username)
                        server_ip = binding.server_info.ip if binding else '未绑定'
                        f.write(f'{idx}. {username}\n')
                        f.write(f'   服务器: {server_ip}\n')
                        f.write(f'   原因: {reason}\n\n')
                    f.write('\n')

                # 失败的用户
                if failed_users:
                    f.write('❌ 失败的用户:\n')
                    f.write('=' * 60 + '\n')
                    for idx, (username, error) in enumerate(failed_users, 1):
                        binding = bindings.get(username)
                        server_ip = binding.server_info.ip if binding else '未知'
                        f.write(f'{idx}. {username}\n')
                        f.write(f'   服务器: {server_ip}\n')
                        f.write(f'   错误: {error}\n\n')
                    f.write('\n')

                f.write('=' * 60 + '\n')
                f.write('处理建议:\n')
                if failed_users:
                    f.write('1. 检查失败用户的服务器连接状态\n')
                    f.write('2. 确认服务器SSH密码是否正确\n')
                    f.write('3. 检查网络连接是否正常\n')
                    f.write('4. 可重新选择失败用户进行部署\n')
                else:
                    f.write('所有用户部署成功！\n')
                f.write('=' * 60 + '\n')

            # 同时保存JSON格式，便于程序读取
            json_filepath = filepath.replace('.txt', '.json')
            with open(json_filepath, 'w', encoding='utf-8') as f:
                json.dump({
                    'record_time': now.strftime('%Y-%m-%d %H:%M:%S'),
                    'total_users': len(usernames),
                    'success_count': success_count,
                    'skipped_count': len(skipped_users),
                    'failed_count': len(failed_users),
                    'skipped_users': [{'username': u, 'reason': r, 'server_ip': bindings.get(u).server_info.ip if bindings.get(u) else '未绑定'}
                                     for u, r in skipped_users],
                    'failed_users': [{'username': u, 'error': e, 'server_ip': bindings.get(u).server_info.ip if bindings.get(u) else '未知'}
                                    for u, e in failed_users]
                }, f, ensure_ascii=False, indent=2)

            logger.info(f"📝 已保存部署记录到: {filepath}")

        except Exception as e:
            logger.error(f"保存部署记录失败: {e}")

    def clear_user_server(self, username: str, server_info):
        """清理用户在服务器上的程序文件（不清理头文件和2FA秘钥）"""
        try:
            # 清理旧的交易程序
            self.server_manager.remove_user_file(server_info, "trading_agent", "/root/")

            # 清理旧的磨损管理器
            self.server_manager.remove_user_file(server_info, "wear_manager", "/root/")

            # 清理旧的认证记录管理器
            self.server_manager.remove_user_file(server_info, "auth_record_manager", "/root/")

            # 清理旧的策略测试记录
            self.server_manager.remove_user_file(server_info, "strategy_test_record", "/root/")

            # 清理旧的WebSocket订单簿
            self.server_manager.remove_user_file(server_info, "websocket_orderbook", "/root/")

            # 清理用户日志文件
            self.server_manager.remove_user_file(server_info, f"trading_{username}", "/root/")

            # 注意：不再清理头文件和2FA秘钥文件，这些由"仅更新头文件"功能单独管理

            logger.info(f"清理服务器 {server_info.ip} 上用户 {username} 的程序文件完成")

        except Exception as e:
            logger.warning(f"清理服务器 {server_info.ip} 失败: {e}")

    def clear_selected_servers(self):
        """清理选中用户的服务器"""
        selected_usernames = self.get_selected_usernames()
        if not selected_usernames:
            messagebox.showwarning("提示", "请先选择要清理的用户")
            return

        bindings = self.config_manager.get_all_bindings()
        unbound_users = [username for username in selected_usernames if username not in bindings]

        # 构建确认消息
        confirm_msg = f"确定要清理选中的 {len(selected_usernames)} 个用户对应服务器上的程序文件吗？\n\n注意：不会清理头文件和2FA秘钥"

        if unbound_users:
            confirm_msg += f"\n\n⚠️ 注意: {len(unbound_users)} 个用户未绑定服务器，将自动跳过"
            confirm_msg += f"\n实际清理: {len(selected_usernames) - len(unbound_users)} 个用户"

        if not messagebox.askyesno("确认清理", confirm_msg):
            return

        def clear_thread():
            try:
                self.deploying_in_progress = True
                self.clear_servers_btn.configure(state="disabled")

                success_count = 0
                skipped_count = 0
                for i, username in enumerate(selected_usernames):
                    try:
                        # 检查用户是否绑定
                        binding = bindings.get(username)
                        if not binding:
                            logger.warning(f"跳过用户 {username}: 未绑定服务器")
                            skipped_count += 1
                            continue

                        progress = i / len(selected_usernames)
                        self.deploy_progress.set(progress)
                        # 获取最新的服务器信息（而不是使用绑定中保存的旧信息）
                        current_server_info = None
                        for server in self.config_manager.available_servers:
                            if server.ip == binding.server_info.ip:
                                current_server_info = server
                                break

                        if not current_server_info:
                            logger.error(f"未找到服务器 {binding.server_info.ip} 的当前配置")
                            continue

                        self.deploy_status_label.configure(text=f"清理: {username} @ {current_server_info.ip}")

                        self.clear_user_server(username, current_server_info)
                        success_count += 1

                    except Exception as e:
                        logger.error(f"清理用户 {username} 失败: {e}")

                self.deploy_progress.set(1.0)

                result_msg = f"服务器清理完成\n\n✅ 成功: {success_count}/{len(selected_usernames)}"
                if skipped_count > 0:
                    result_msg += f"\n⏭️ 跳过: {skipped_count}"

                messagebox.showinfo("清理完成", result_msg)

            except Exception as e:
                logger.error(f"清理服务器失败: {e}")
                messagebox.showerror("错误", f"清理服务器失败:\n{e}")

            finally:
                self.deploying_in_progress = False
                self.clear_servers_btn.configure(state="normal")
                self.deploy_progress.set(0)
                self.deploy_status_label.configure(text="")

        threading.Thread(target=clear_thread, daemon=True).start()

    def update_selected_headers(self):
        """仅更新选中用户头文件到服务器"""
        selected_usernames = self.get_selected_usernames()
        if not selected_usernames:
            messagebox.showwarning("提示", "请先选择要更新的用户")
            return

        # 检查选中用户是否都已绑定
        bindings = self.config_manager.get_all_bindings()
        unbound_users = [username for username in selected_usernames if username not in bindings]

        # 构建确认消息
        confirm_msg = f"确定要仅更新选中的 {len(selected_usernames)} 个用户的头文件吗？\n\n注意：不会更新交易程序"

        if unbound_users:
            confirm_msg += f"\n\n⚠️ 警告: {len(unbound_users)} 个用户未绑定服务器，将自动跳过"
            confirm_msg += f"\n实际更新: {len(selected_usernames) - len(unbound_users)} 个用户"

        if not messagebox.askyesno("确认更新", confirm_msg):
            return

        def update_thread():
            try:
                self.deploying_in_progress = True
                self.update_headers_btn.configure(state="disabled")

                success_count = 0
                skipped_count = 0

                for i, username in enumerate(selected_usernames):
                    try:
                        # 更新进度
                        progress = i / len(selected_usernames)
                        self.deploy_progress.set(progress)
                        self.deploy_status_label.configure(text=f"更新头文件: {username}")

                        # 检查用户是否绑定
                        binding = bindings.get(username)
                        if not binding:
                            logger.warning(f"跳过用户 {username}: 未绑定服务器")
                            skipped_count += 1
                            continue

                        user_file_path = self.user_manager.get_user_file_path(username)

                        if not self.user_manager.user_exists(username):
                            logger.warning(f"用户文件不存在: {user_file_path}")
                            continue

                        # 获取最新的服务器信息（而不是使用绑定中保存的旧信息）
                        current_server_info = None
                        for server in self.config_manager.available_servers:
                            if server.ip == binding.server_info.ip:
                                current_server_info = server
                                break

                        if not current_server_info:
                            logger.error(f"未找到服务器 {binding.server_info.ip} 的当前配置")
                            continue

                        # 部署头文件 - 使用最新的服务器配置
                        result = self.server_manager.deploy_user_file(
                            current_server_info,
                            username,
                            user_file_path
                        )

                        if result.success:
                            success_count += 1

                    except Exception as e:
                        logger.error(f"更新用户{username}头文件失败: {e}")

                # 完成
                self.deploy_progress.set(1.0)

                result_msg = f"头文件更新完成\n\n✅ 成功: {success_count}/{len(selected_usernames)}"
                if skipped_count > 0:
                    result_msg += f"\n⏭️ 跳过: {skipped_count}"

                self.deploy_status_label.configure(text=f"头文件更新完成: 成功 {success_count}/{len(selected_usernames)}")
                messagebox.showinfo("更新完成", result_msg)

            except Exception as e:
                logger.error(f"头文件更新失败: {e}")
                messagebox.showerror("错误", f"头文件更新失败:\n{e}")

            finally:
                self.deploying_in_progress = False
                self.update_headers_btn.configure(state="normal")
                self.deploy_progress.set(0)
                self.deploy_status_label.configure(text="")

        threading.Thread(target=update_thread, daemon=True).start()

    def deploy_qr_service(self):
        """批量部署QR扫码程序到服务器"""
        selected_usernames = self.get_selected_usernames()

        if not selected_usernames:
            messagebox.showwarning("警告", "请先选择要部署的用户")
            return

        if self.deploying_in_progress:
            messagebox.showwarning("警告", "部署正在进行中，请稍候...")
            return

        # 确认对话框
        result = messagebox.askyesno("确认",
                                    f"将为以下 {len(selected_usernames)} 个用户部署QR扫码程序：\n\n" +
                                    "\n".join(selected_usernames[:5]) +
                                    (f"\n... (共{len(selected_usernames)}个)" if len(selected_usernames) > 5 else "") +
                                    "\n\n确定继续？")
        if not result:
            return

        def deploy_thread():
            try:
                self.deploying_in_progress = True
                self.deploy_qr_btn.configure(state="disabled")
                self.deploy_progress.set(0)

                success_count = 0
                failed_count = 0
                completed_count = 0

                # 使用线程池并发部署
                from concurrent.futures import ThreadPoolExecutor, as_completed
                import threading
                progress_lock = threading.Lock()

                # 存储部署结果
                deploy_results = []

                def deploy_single_qr(username):
                    """部署单个用户的QR服务"""
                    nonlocal success_count, failed_count, completed_count

                    try:
                        logger.info(f"开始为 {username} 部署QR服务...")

                        # 获取服务器绑定信息
                        binding = self.config_manager.get_user_binding(username)
                        if not binding:
                            logger.warning(f"{username} 没有绑定服务器，跳过")
                            with progress_lock:
                                deploy_results.append({
                                    'username': username,
                                    'server': 'N/A',
                                    'success': False,
                                    'error': '未绑定服务器'
                                })
                            return False, f"未绑定服务器"

                        server_config = binding.server_info

                        # 使用paramiko连接到服务器
                        import paramiko
                        import os
                        import time

                        ssh = None
                        try:
                            ssh = paramiko.SSHClient()
                            ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                            ssh.connect(
                                server_config.ip,
                                username=server_config.ssh_user,
                                password=server_config.ssh_password,
                                timeout=15,
                                banner_timeout=10,
                                auth_timeout=10
                            )

                            logger.info(f"[{username}] 已连接到服务器 {server_config.ip}")

                            # 1. 先停止所有旧的QR服务（包括API版和Web版）
                            logger.info(f"[{username}] 停止旧QR服务...")
                            kill_cmd = "pkill -9 -f 'qr_server.py' 2>/dev/null; pkill -9 -f 'web_qr_server.py' 2>/dev/null; fuser -k 5001/tcp 2>/dev/null || true"
                            stdin, stdout, stderr = ssh.exec_command(kill_cmd)
                            stdout.channel.recv_exit_status()
                            time.sleep(2)

                            # 2. 删除旧的 /root/trading 目录（完全清理）
                            logger.info(f"[{username}] 删除旧的trading目录...")
                            stdin, stdout, stderr = ssh.exec_command("rm -rf /root/trading")
                            stdout.channel.recv_exit_status()

                            # 3. 创建新的目录结构
                            logger.info(f"[{username}] 创建新的目录结构...")
                            stdin, stdout, stderr = ssh.exec_command("mkdir -p /root/trading/web_service/screenshots /root/trading/core /root/trading/config /root/trading/web/templates")
                            stdout.channel.recv_exit_status()

                            sftp = ssh.open_sftp()

                            # 2. 上传 web_qr_server.py（Web版扫码程序，支持手机验证）
                            logger.info(f"[{username}] 上传web_qr_server.py...")
                            local_qr_server = os.path.join(os.getcwd(), "web_service", "web_qr_server.py")
                            remote_qr_server = "/root/trading/web_service/web_qr_server.py"

                            if os.path.exists(local_qr_server):
                                local_size = os.path.getsize(local_qr_server)
                                sftp.put(local_qr_server, remote_qr_server)
                                remote_size = sftp.stat(remote_qr_server).st_size
                                logger.info(f"[{username}] web_qr_server.py 上传成功，大小: {remote_size} bytes")
                            else:
                                logger.warning(f"[{username}] web_qr_server.py 不存在，跳过")

                            # 2.1 qr_server_api.py 已废弃，使用 web_qr_server.py 替代
                            # logger.info(f"[{username}] qr_server_api.py 已废弃")

                            # 2.1.1 上传 web_trading_agent.py（手机验证功能需要）
                            logger.info(f"[{username}] 上传web_trading_agent.py...")
                            local_web_agent = os.path.join(os.getcwd(), "web_trading_agent.py")
                            remote_web_agent = "/root/web_trading_agent.py"

                            if os.path.exists(local_web_agent):
                                sftp.put(local_web_agent, remote_web_agent)
                                remote_size = sftp.stat(remote_web_agent).st_size
                                logger.info(f"[{username}] web_trading_agent.py 上传成功，大小: {remote_size} bytes")
                            else:
                                logger.warning(f"[{username}] web_trading_agent.py 不存在，跳过")

                            # 2.1.2 上传 qr_refresh_daemon.py（手机验证二维码刷新守护进程）
                            logger.info(f"[{username}] 上传qr_refresh_daemon.py...")
                            local_daemon = os.path.join(os.getcwd(), "qr_refresh_daemon.py")
                            remote_daemon = "/root/qr_refresh_daemon.py"

                            if os.path.exists(local_daemon):
                                sftp.put(local_daemon, remote_daemon)
                                remote_size = sftp.stat(remote_daemon).st_size
                                logger.info(f"[{username}] qr_refresh_daemon.py 上传成功，大小: {remote_size} bytes")
                            else:
                                logger.warning(f"[{username}] qr_refresh_daemon.py 不存在，跳过")

                            # 2.1.3 上传 wear_manager.py（Web交易磨损管理器）
                            logger.info(f"[{username}] 上传wear_manager.py...")
                            local_wear = os.path.join(os.getcwd(), "wear_manager.py")
                            remote_wear = "/root/wear_manager.py"

                            if os.path.exists(local_wear):
                                sftp.put(local_wear, remote_wear)
                                remote_size = sftp.stat(remote_wear).st_size
                                logger.info(f"[{username}] wear_manager.py 上传成功，大小: {remote_size} bytes")
                            else:
                                logger.warning(f"[{username}] wear_manager.py 不存在，跳过")

                            # 2.1.4 上传 auth_record_manager.py（2FA认证记录管理器）
                            logger.info(f"[{username}] 上传auth_record_manager.py...")
                            local_auth = os.path.join(os.getcwd(), "auth_record_manager.py")
                            remote_auth = "/root/auth_record_manager.py"

                            if os.path.exists(local_auth):
                                sftp.put(local_auth, remote_auth)
                                remote_size = sftp.stat(remote_auth).st_size
                                logger.info(f"[{username}] auth_record_manager.py 上传成功，大小: {remote_size} bytes")
                            else:
                                logger.warning(f"[{username}] auth_record_manager.py 不存在，跳过")

                            # 2.2 上传 team_manager.py
                            logger.info(f"[{username}] 上传team_manager.py...")
                            local_team_mgr = os.path.join(os.getcwd(), "core", "team_manager.py")
                            remote_team_mgr = "/root/trading/core/team_manager.py"

                            if os.path.exists(local_team_mgr):
                                sftp.put(local_team_mgr, remote_team_mgr)
                                logger.info(f"[{username}] team_manager.py 上传成功")
                            else:
                                logger.warning(f"[{username}] team_manager.py 不存在，跳过")

                            # 2.3 上传 team_config.json
                            logger.info(f"[{username}] 上传team_config.json...")
                            local_team_config = os.path.join(os.getcwd(), "config", "team_config.json")
                            remote_team_config = "/root/trading/config/team_config.json"

                            if os.path.exists(local_team_config):
                                sftp.put(local_team_config, remote_team_config)
                                logger.info(f"[{username}] team_config.json 上传成功")
                            else:
                                logger.warning(f"[{username}] team_config.json 不存在，跳过")

                            # 2.3.1 上传 server_bindings.json
                            logger.info(f"[{username}] 上传server_bindings.json...")
                            local_bindings = os.path.join(os.getcwd(), "config", "server_bindings.json")
                            remote_bindings = "/root/trading/config/server_bindings.json"

                            if os.path.exists(local_bindings):
                                sftp.put(local_bindings, remote_bindings)
                                logger.info(f"[{username}] server_bindings.json 上传成功")
                            else:
                                logger.warning(f"[{username}] server_bindings.json 不存在，跳过")

                            # 2.3.2 上传 team_passwords.json（团队长密码配置）
                            logger.info(f"[{username}] 上传team_passwords.json...")
                            local_passwords = os.path.join(os.getcwd(), "config", "team_passwords.json")
                            remote_passwords = "/root/trading/config/team_passwords.json"

                            if os.path.exists(local_passwords):
                                sftp.put(local_passwords, remote_passwords)
                                logger.info(f"[{username}] team_passwords.json 上传成功")
                            else:
                                logger.warning(f"[{username}] team_passwords.json 不存在，跳过")

                            # 2.4 上传 web templates
                            logger.info(f"[{username}] 上传web模板...")
                            template_files = ["index.html", "team.html", "team_login.html"]
                            for tmpl in template_files:
                                local_tmpl = os.path.join(os.getcwd(), "web", "templates", tmpl)
                                remote_tmpl = f"/root/trading/web/templates/{tmpl}"
                                if os.path.exists(local_tmpl):
                                    sftp.put(local_tmpl, remote_tmpl)
                                    logger.info(f"[{username}] {tmpl} 上传成功")
                                else:
                                    logger.warning(f"[{username}] {tmpl} 不存在，跳过")

                            # 3. 上传 requirements.txt
                            logger.info(f"[{username}] 上传requirements.txt...")
                            local_req = os.path.join(os.getcwd(), "web_service", "requirements.txt")
                            remote_req = "/root/trading/web_service/requirements.txt"
                            if os.path.exists(local_req):
                                sftp.put(local_req, remote_req)
                                logger.info(f"[{username}] requirements.txt 上传成功")

                            sftp.close()

                            # 4. 检查并安装pip
                            logger.info(f"[{username}] 检查pip...")
                            stdin, stdout, stderr = ssh.exec_command("which pip3")
                            stdout.channel.recv_exit_status()
                            pip_path = stdout.read().decode().strip()

                            if not pip_path:
                                logger.info(f"[{username}] pip3未安装，开始安装...")

                                # 先清理可能存在的apt锁文件和进程
                                logger.info(f"[{username}] 检查并清理apt锁...")
                                cleanup_cmd = """
                                # 杀掉可能存在的apt进程
                                pkill -9 apt-get 2>/dev/null || true
                                pkill -9 apt 2>/dev/null || true
                                pkill -9 dpkg 2>/dev/null || true
                                # 等待1秒让进程完全退出
                                sleep 1
                                # 删除锁文件
                                rm -f /var/lib/apt/lists/lock 2>/dev/null || true
                                rm -f /var/lib/dpkg/lock* 2>/dev/null || true
                                rm -f /var/cache/apt/archives/lock 2>/dev/null || true
                                # 重新配置dpkg
                                dpkg --configure -a 2>/dev/null || true
                                """
                                stdin, stdout, stderr = ssh.exec_command(cleanup_cmd)
                                stdout.channel.recv_exit_status()
                                logger.info(f"[{username}] apt锁清理完成")

                                # 尝试安装pip（Ubuntu系统）
                                install_attempts = [
                                    ("apt-root", "DEBIAN_FRONTEND=noninteractive apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y python3-pip"),
                                ]

                                pip_installed = False
                                for method_name, install_cmd in install_attempts:
                                    logger.info(f"[{username}] 尝试使用 {method_name} 安装pip...")

                                    # 执行安装命令,设置超时为180秒(apt update + install 可能需要较长时间)
                                    stdin, stdout, stderr = ssh.exec_command(install_cmd, timeout=180)
                                    exit_status = stdout.channel.recv_exit_status()
                                    stdout_msg = stdout.read().decode()
                                    stderr_msg = stderr.read().decode()

                                    if exit_status == 0:
                                        # 刷新PATH并验证安装
                                        stdin, stdout, stderr = ssh.exec_command("hash -r && which pip3")
                                        stdout.channel.recv_exit_status()
                                        pip_path = stdout.read().decode().strip()

                                        if pip_path:
                                            logger.info(f"[{username}] pip安装成功 ({method_name}): {pip_path}")
                                            pip_installed = True
                                            break
                                        else:
                                            logger.warning(f"[{username}] {method_name} 安装命令成功但pip3仍未找到")
                                    else:
                                        logger.warning(f"[{username}] {method_name} 安装失败 (退出码: {exit_status})")
                                        if stderr_msg:
                                            logger.warning(f"[{username}] {method_name} 错误信息: {stderr_msg[:200]}")

                                if not pip_installed:
                                    logger.error(f"[{username}] pip安装失败，所有方法都失败了")
                                    # 继续部署，但记录错误
                            else:
                                logger.info(f"[{username}] pip3已安装: {pip_path}")

                            # 5. 安装Python依赖（包括pyotp）
                            # 只有在pip可用的情况下才安装依赖
                            if pip_path or pip_installed:
                                logger.info(f"[{username}] 安装Python依赖...")

                                # 尝试多种pip安装方式
                                requirements_install_cmds = [
                                    "cd ~/trading/web_service && pip3 install -r requirements.txt --break-system-packages --ignore-installed",
                                    "cd ~/trading/web_service && pip3 install -r requirements.txt --user",
                                    "cd ~/trading/web_service && pip3 install -r requirements.txt",
                                    "cd ~/trading/web_service && python3 -m pip install -r requirements.txt",
                                ]

                                requirements_installed = False
                                for install_cmd in requirements_install_cmds:
                                    stdin, stdout, stderr = ssh.exec_command(install_cmd)
                                    exit_status = stdout.channel.recv_exit_status()
                                    if exit_status == 0:
                                        logger.info(f"[{username}] requirements.txt 依赖安装成功")
                                        requirements_installed = True
                                        break
                                    else:
                                        error_msg = stderr.read().decode()
                                        logger.debug(f"[{username}] 尝试安装失败: {error_msg[:100]}")

                                if not requirements_installed:
                                    error_msg = stderr.read().decode()
                                    logger.warning(f"[{username}] requirements.txt 安装失败: {error_msg[:200]}")

                                # 额外安装pyotp（用于2FA自动验证）
                                logger.info(f"[{username}] 安装pyotp...")
                                pyotp_install_cmds = [
                                    "pip3 install pyotp --break-system-packages",
                                    "pip3 install pyotp --user",
                                    "pip3 install pyotp",
                                    "python3 -m pip install pyotp --user",
                                ]

                                pyotp_installed = False
                                for pyotp_cmd in pyotp_install_cmds:
                                    stdin, stdout, stderr = ssh.exec_command(pyotp_cmd)
                                    exit_status = stdout.channel.recv_exit_status()
                                    if exit_status == 0:
                                        logger.info(f"[{username}] pyotp安装成功")
                                        pyotp_installed = True
                                        break

                                if not pyotp_installed:
                                    logger.warning(f"[{username}] pyotp安装失败，可能影响2FA自动验证")
                            else:
                                logger.error(f"[{username}] pip不可用，跳过Python依赖安装")

                            # 6. 安装 Playwright 系统依赖
                            logger.info(f"[{username}] 安装Playwright系统依赖...")
                            playwright_deps_cmd = "sudo DEBIAN_FRONTEND=noninteractive playwright install-deps chromium"
                            stdin, stdout, stderr = ssh.exec_command(playwright_deps_cmd)
                            exit_status = stdout.channel.recv_exit_status()
                            if exit_status != 0:
                                error_msg = stderr.read().decode()
                                logger.warning(f"[{username}] Playwright系统依赖安装警告: {error_msg[:200]}")
                            else:
                                logger.info(f"[{username}] Playwright系统依赖安装完成")

                            # 7. 安装 Playwright 浏览器
                            logger.info(f"[{username}] 安装Playwright浏览器...")
                            stdin, stdout, stderr = ssh.exec_command("python3 -m playwright install chromium")
                            exit_status = stdout.channel.recv_exit_status()
                            if exit_status == 0:
                                logger.info(f"[{username}] Playwright安装成功")
                            else:
                                logger.warning(f"[{username}] Playwright安装可能有问题")

                            # 8. 停止所有旧的QR服务并释放端口5001
                            logger.info(f"[{username}] 停止旧QR服务并释放端口5001...")

                            # 生成安全的服务名称(使用hash,与启动时保持一致)
                            import hashlib
                            safe_service_name = hashlib.md5(username.encode('utf-8')).hexdigest()[:16]
                            service_name = f"qr-service-{safe_service_name}"

                            # 首先停止systemd服务(如果存在)
                            stop_systemd_cmd = f"systemctl stop {service_name}.service 2>/dev/null || true; systemctl disable {service_name}.service 2>/dev/null || true"
                            stdin, stdout, stderr = ssh.exec_command(stop_systemd_cmd)
                            stdout.channel.recv_exit_status()
                            logger.info(f"[{username}] 已停止systemd服务(如果存在)")

                            # 杀掉所有qr_server进程（包括API版和Web版）
                            kill_cmd = "pkill -9 -f 'qr_server.py' 2>/dev/null; pkill -9 -f 'web_qr_server.py' 2>/dev/null; sleep 1; pkill -9 -f 'qr_server.py' 2>/dev/null; pkill -9 -f 'web_qr_server.py' 2>/dev/null || true"
                            stdin, stdout, stderr = ssh.exec_command(kill_cmd)
                            stdout.channel.recv_exit_status()
                            logger.info(f"[{username}] 已杀掉所有qr_server进程")

                            # 使用fuser释放5001端口
                            port_cmd = "fuser -k 5001/tcp 2>/dev/null || true"
                            stdin, stdout, stderr = ssh.exec_command(port_cmd)
                            stdout.channel.recv_exit_status()
                            logger.info(f"[{username}] 已释放端口5001")

                            # 等待端口完全释放
                            time.sleep(2)

                            # 验证端口是否释放
                            check_cmd = "netstat -tuln | grep ':5001 ' || echo 'PORT_FREE'"
                            stdin, stdout, stderr = ssh.exec_command(check_cmd)
                            stdout.channel.recv_exit_status()
                            port_status = stdout.read().decode().strip()

                            if 'PORT_FREE' in port_status:
                                logger.info(f"[{username}] ✅ 端口5001已完全释放")
                            else:
                                logger.warning(f"[{username}] ⚠️ 端口5001可能仍被占用: {port_status}")
                                stdin, stdout, stderr = ssh.exec_command("fuser -k 5001/tcp 2>/dev/null || true")
                                stdout.channel.recv_exit_status()
                                time.sleep(1)

                            # 9. 创建systemd服务并设置开机自启动
                            logger.info(f"[{username}] 创建systemd服务...")
                            port = 5001

                            # 生成安全的服务名称(使用hash避免中文和特殊字符)
                            import hashlib
                            safe_service_name = hashlib.md5(username.encode('utf-8')).hexdigest()[:16]
                            service_name = f"qr-service-{safe_service_name}"

                            # 创建systemd服务文件（使用Web版QR服务，支持手机验证）
                            service_content = f"""[Unit]
Description=Web QR Service for {username}
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=/root/trading
ExecStart=/usr/bin/python3 -u /root/trading/web_service/web_qr_server.py --username="{username}" --port={port} --headless
Restart=always
RestartSec=10
StandardOutput=append:/root/trading/web_qr_service.log
StandardError=append:/root/trading/web_qr_service.log

[Install]
WantedBy=multi-user.target
"""

                            # 写入systemd服务文件
                            service_file_path = f"/etc/systemd/system/{service_name}.service"
                            write_service_cmd = f"cat > {service_file_path} << 'EOFSERVICE'\n{service_content}\nEOFSERVICE"
                            stdin, stdout, stderr = ssh.exec_command(write_service_cmd)
                            stdout.channel.recv_exit_status()
                            logger.info(f"[{username}] systemd服务文件已创建: {service_name}.service")

                            # 重新加载systemd配置
                            stdin, stdout, stderr = ssh.exec_command("systemctl daemon-reload")
                            stdout.channel.recv_exit_status()

                            # 启用开机自启动
                            stdin, stdout, stderr = ssh.exec_command(f"systemctl enable {service_name}.service")
                            stdout.channel.recv_exit_status()
                            logger.info(f"[{username}] 已启用开机自启动")

                            # 启动服务
                            logger.info(f"[{username}] 启动QR服务...")
                            stdin, stdout, stderr = ssh.exec_command(f"systemctl start {service_name}.service")
                            exit_status = stdout.channel.recv_exit_status()

                            if exit_status == 0:
                                logger.info(f"[{username}] QR服务已启动（systemd），端口: {port}")
                                logger.info(f"[{username}] 访问地址: http://{server_config.ip}:{port}")

                                # 检查服务状态
                                time.sleep(2)
                                stdin, stdout, stderr = ssh.exec_command(f"systemctl is-active {service_name}.service")
                                stdout.channel.recv_exit_status()
                                status = stdout.read().decode().strip()
                                logger.info(f"[{username}] 服务状态: {status}")
                            else:
                                error_msg = stderr.read().decode()
                                logger.error(f"[{username}] QR服务启动失败: {error_msg[:200]}")

                            # 记录成功
                            with progress_lock:
                                deploy_results.append({
                                    'username': username,
                                    'server': server_config.ip,
                                    'success': True,
                                    'url': f"http://{server_config.ip}:{port}"
                                })

                            return True, f"成功"

                        except Exception as deploy_error:
                            logger.error(f"[{username}] 部署过程错误: {str(deploy_error)}")

                            # 记录失败
                            with progress_lock:
                                deploy_results.append({
                                    'username': username,
                                    'server': server_config.ip if 'server_config' in locals() else 'N/A',
                                    'success': False,
                                    'error': str(deploy_error)
                                })

                            return False, str(deploy_error)

                        finally:
                            if ssh:
                                ssh.close()

                    except Exception as e:
                        logger.error(f"{username} 部署失败: {str(e)}")

                        # 记录失败
                        with progress_lock:
                            deploy_results.append({
                                'username': username,
                                'server': 'N/A',
                                'success': False,
                                'error': str(e)
                            })

                        return False, str(e)

                # 使用线程池并发部署（最多10个并发）
                max_workers = min(10, len(selected_usernames))
                with ThreadPoolExecutor(max_workers=max_workers) as executor:
                    # 提交所有任务
                    future_to_user = {executor.submit(deploy_single_qr, username): username
                                     for username in selected_usernames}

                    # 处理完成的任务
                    for future in as_completed(future_to_user):
                        username = future_to_user[future]
                        try:
                            success, message = future.result()

                            with progress_lock:
                                completed_count += 1
                                progress = completed_count / len(selected_usernames)
                                self.deploy_progress.set(progress)

                                if success:
                                    success_count += 1
                                else:
                                    failed_count += 1

                                # 更新状态
                                self.deploy_status_label.configure(
                                    text=f"QR部署进度: {completed_count}/{len(selected_usernames)} | 成功: {success_count} | 失败: {failed_count}"
                                )

                        except Exception as e:
                            logger.error(f"处理用户 {username} 结果失败: {e}")
                            with progress_lock:
                                completed_count += 1
                                failed_count += 1

                # 完成提示
                self.deploy_progress.set(1.0)
                result_msg = f"QR扫码程序部署完成\n\n✅ 成功: {success_count}\n❌ 失败: {failed_count}"
                self.deploy_status_label.configure(text=f"QR部署完成: 成功 {success_count}/{len(selected_usernames)}")

                # 生成部署日志文件
                log_file = self.save_qr_deploy_log(deploy_results, success_count, failed_count)

                # 在提示信息中包含日志文件路径
                if log_file:
                    result_msg += f"\n\n📄 日志文件: {log_file}"

                messagebox.showinfo("部署完成", result_msg)

            except Exception as e:
                logger.error(f"QR服务部署失败: {e}")
                messagebox.showerror("错误", f"部署失败:\n{e}")

            finally:
                self.deploying_in_progress = False
                self.deploy_qr_btn.configure(state="normal")
                self.deploy_progress.set(0)
                self.deploy_status_label.configure(text="")

        threading.Thread(target=deploy_thread, daemon=True).start()

    def download_selected_headers(self):
        """从服务器下载头文件到本地"""
        selected_usernames = self.get_selected_usernames()
        if not selected_usernames:
            messagebox.showwarning("提示", "请先选择要下载的用户")
            return

        # 检查选中用户是否都已绑定
        bindings = self.config_manager.get_all_bindings()
        unbound_users = [username for username in selected_usernames if username not in bindings]

        # 构建确认消息
        confirm_msg = f"确定要从服务器下载选中的 {len(selected_usernames)} 个用户的头文件到本地吗？\n\n"
        confirm_msg += f"本地路径: account/new_account_headers_{{用户名}}.txt\n"
        confirm_msg += f"注意：如果本地已有文件将被覆盖"

        if unbound_users:
            confirm_msg += f"\n\n⚠️ 警告: {len(unbound_users)} 个用户未绑定服务器，将自动跳过"
            confirm_msg += f"\n实际下载: {len(selected_usernames) - len(unbound_users)} 个用户"

        if not messagebox.askyesno("确认下载", confirm_msg):
            return

        def download_thread():
            try:
                self.deploying_in_progress = True
                self.download_headers_btn.configure(state="disabled")

                success_count = 0
                skipped_count = 0
                failed_count = 0

                for i, username in enumerate(selected_usernames):
                    try:
                        # 更新进度
                        progress = i / len(selected_usernames)
                        self.deploy_progress.set(progress)
                        self.deploy_status_label.configure(text=f"下载头文件: {username}")

                        # 检查用户是否绑定
                        binding = bindings.get(username)
                        if not binding:
                            logger.warning(f"跳过用户 {username}: 未绑定服务器")
                            skipped_count += 1
                            continue

                        # 获取最新的服务器信息
                        current_server_info = None
                        for server in self.config_manager.available_servers:
                            if server.ip == binding.server_info.ip:
                                current_server_info = server
                                break

                        if not current_server_info:
                            logger.error(f"未找到服务器 {binding.server_info.ip} 的当前配置")
                            failed_count += 1
                            continue

                        # 从服务器下载文件
                        import paramiko
                        ssh = None
                        try:
                            ssh = paramiko.SSHClient()
                            ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                            ssh.connect(
                                current_server_info.ip,
                                username=current_server_info.ssh_user,
                                password=current_server_info.ssh_password,
                                timeout=15
                            )

                            sftp = ssh.open_sftp()

                            # 远程文件路径
                            remote_file = f"/root/new_account_headers_{username}.txt"
                            # 本地文件路径
                            local_file = self.user_manager.get_user_file_path(username)

                            # 检查远程文件是否存在
                            try:
                                sftp.stat(remote_file)
                            except FileNotFoundError:
                                logger.warning(f"服务器上不存在文件: {remote_file}")
                                failed_count += 1
                                continue

                            # 下载文件
                            sftp.get(remote_file, local_file)
                            sftp.close()

                            logger.info(f"用户 {username} 的头文件已下载到本地")
                            success_count += 1

                        except Exception as e:
                            logger.error(f"下载用户 {username} 的头文件失败: {e}")
                            failed_count += 1

                        finally:
                            if ssh:
                                ssh.close()

                    except Exception as e:
                        logger.error(f"处理用户 {username} 失败: {e}")
                        failed_count += 1

                # 完成
                self.deploy_progress.set(1.0)

                result_msg = f"头文件下载完成\n\n✅ 成功: {success_count}/{len(selected_usernames)}"
                if skipped_count > 0:
                    result_msg += f"\n⏭️ 跳过(未绑定): {skipped_count}"
                if failed_count > 0:
                    result_msg += f"\n❌ 失败: {failed_count}"

                self.deploy_status_label.configure(text=f"头文件下载完成: 成功 {success_count}/{len(selected_usernames)}")
                messagebox.showinfo("下载完成", result_msg)

                # 刷新用户列表（因为本地文件可能有变化）
                self.user_manager.reload_users()

            except Exception as e:
                logger.error(f"头文件下载失败: {e}")
                messagebox.showerror("错误", f"下载失败:\n{e}")

            finally:
                self.deploying_in_progress = False
                self.download_headers_btn.configure(state="normal")
                self.deploy_progress.set(0)
                self.deploy_status_label.configure(text="")

        threading.Thread(target=download_thread, daemon=True).start()

    def update_selected_2fa(self):
        """仅更新选中用户的2FA秘钥到服务器"""
        selected_usernames = self.get_selected_usernames()
        if not selected_usernames:
            messagebox.showwarning("提示", "请先选择要更新的用户")
            return

        # 检查选中用户是否都已绑定
        bindings = self.config_manager.get_all_bindings()
        unbound_users = [username for username in selected_usernames if username not in bindings]

        # 构建确认消息
        confirm_msg = f"确定要仅更新选中的 {len(selected_usernames)} 个用户的2FA秘钥吗？\n\n注意：不会更新交易程序和头文件"

        if unbound_users:
            confirm_msg += f"\n\n⚠️ 警告: {len(unbound_users)} 个用户未绑定服务器，将自动跳过"
            confirm_msg += f"\n实际更新: {len(selected_usernames) - len(unbound_users)} 个用户"

        if not messagebox.askyesno("确认更新", confirm_msg):
            return

        def update_thread():
            try:
                self.deploying_in_progress = True
                self.update_2fa_btn.configure(state="disabled")

                success_count = 0
                skipped_count = 0
                no_secret_count = 0
                failed_count = 0

                # 准备并发任务列表
                tasks = []

                for username in selected_usernames:
                    # 检查用户是否绑定
                    binding = bindings.get(username)
                    if not binding:
                        logger.warning(f"跳过用户 {username}: 未绑定服务器")
                        skipped_count += 1
                        continue

                    # 检查2FA秘钥文件是否存在
                    import os
                    secret_file_path = os.path.join("2fa验证秘钥", f"{username}.txt")

                    if not os.path.exists(secret_file_path):
                        logger.warning(f"用户 {username} 没有2FA秘钥文件: {secret_file_path}")
                        no_secret_count += 1
                        continue

                    # 获取最新的服务器信息
                    current_server_info = None
                    for server in self.config_manager.available_servers:
                        if server.ip == binding.server_info.ip:
                            current_server_info = server
                            break

                    if not current_server_info:
                        logger.error(f"未找到服务器 {binding.server_info.ip} 的当前配置")
                        continue

                    tasks.append({
                        'username': username,
                        'server_info': current_server_info,
                        'secret_file_path': secret_file_path
                    })

                logger.info(f"准备并发上传2FA秘钥: {len(tasks)} 个用户")

                # 并发执行上传
                import concurrent.futures
                from threading import Lock

                progress_lock = Lock()
                completed = [0]  # 使用列表以便在闭包中修改

                def upload_2fa(task):
                    """单个用户的2FA上传任务"""
                    username = task['username']
                    server_info = task['server_info']
                    secret_file_path = task['secret_file_path']

                    try:
                        # 先检查服务器上是否已存在2FA秘钥文件
                        remote_secret_file = f"/root/2fa_secret_{username}.txt"
                        check_cmd = f"[ -f {remote_secret_file} ] && echo 'exists' || echo 'not_exists'"
                        check_success, check_output, check_error = self.server_manager.execute_command(server_info, check_cmd)

                        # 如果已存在，跳过上传
                        if check_success and 'exists' in check_output:
                            logger.info(f"服务器上已存在2FA秘钥，跳过上传: {username} -> {server_info.ip}{remote_secret_file}")
                            result = type('obj', (object,), {'success': True, 'output': 'skipped'})()
                        else:
                            # 部署2FA秘钥文件
                            result = self.server_manager.deploy_user_file(
                                server_info,
                                f"2fa_secret_{username}.txt",
                                secret_file_path,
                                "/root/"
                            )

                        # 更新进度
                        with progress_lock:
                            completed[0] += 1
                            progress = completed[0] / len(tasks)
                            self.deploy_progress.set(progress)
                            self.deploy_status_label.configure(text=f"更新2FA秘钥: {username} ({completed[0]}/{len(tasks)})")

                        if result.success:
                            logger.info(f"✅ [{username}] 2FA秘钥已更新到 {server_info.ip}")
                            return True, username
                        else:
                            logger.error(f"❌ [{username}] 2FA秘钥更新失败: {result.error_message}")
                            return False, username

                    except Exception as e:
                        logger.error(f"❌ [{username}] 更新2FA秘钥异常: {e}")
                        return False, username

                # 使用线程池并发执行（最大20个并发）
                with concurrent.futures.ThreadPoolExecutor(max_workers=20) as executor:
                    futures = [executor.submit(upload_2fa, task) for task in tasks]

                    for future in concurrent.futures.as_completed(futures):
                        try:
                            success, username = future.result()
                            if success:
                                success_count += 1
                            else:
                                failed_count += 1
                        except Exception as e:
                            logger.error(f"任务执行异常: {e}")
                            failed_count += 1

                # 完成
                self.deploy_progress.set(1.0)

                result_msg = f"2FA秘钥更新完成\n\n✅ 成功: {success_count}/{len(selected_usernames)}"
                if failed_count > 0:
                    result_msg += f"\n❌ 失败: {failed_count}"
                if skipped_count > 0:
                    result_msg += f"\n⏭️ 跳过(未绑定): {skipped_count}"
                if no_secret_count > 0:
                    result_msg += f"\n⚠️ 无秘钥文件: {no_secret_count}"

                self.deploy_status_label.configure(text=f"2FA秘钥更新完成: 成功 {success_count}/{len(selected_usernames)}")
                messagebox.showinfo("更新完成", result_msg)

            except Exception as e:
                logger.error(f"2FA秘钥更新失败: {e}")
                messagebox.showerror("错误", f"更新失败:\n{e}")

            finally:
                self.deploying_in_progress = False
                self.update_2fa_btn.configure(state="normal")
                self.deploy_progress.set(0)
                self.deploy_status_label.configure(text="")

        threading.Thread(target=update_thread, daemon=True).start()

    def save_qr_deploy_log(self, deploy_results: list, success_count: int, failed_count: int) -> str:
        """保存QR部署日志到本地文件"""
        try:
            import os
            from datetime import datetime

            # 创建日志目录
            log_dir = "部署日志"
            os.makedirs(log_dir, exist_ok=True)

            # 生成文件名
            timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            filename = f"log-部署qr-{timestamp}.txt"
            filepath = os.path.join(log_dir, filename)

            # 写入日志
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write("=" * 80 + "\n")
                f.write(f"QR扫码程序部署日志\n")
                f.write(f"部署时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                f.write(f"总计: {len(deploy_results)} | 成功: {success_count} | 失败: {failed_count}\n")
                f.write("=" * 80 + "\n\n")

                # 成功列表
                f.write("=" * 80 + "\n")
                f.write(f"✅ 部署成功 ({success_count})\n")
                f.write("=" * 80 + "\n")
                for result in deploy_results:
                    if result['success']:
                        f.write(f"用户名: {result['username']}\n")
                        f.write(f"服务器: {result['server']}\n")
                        f.write(f"访问地址: {result.get('url', 'N/A')}\n")
                        f.write("-" * 40 + "\n")

                # 失败列表
                f.write("\n")
                f.write("=" * 80 + "\n")
                f.write(f"❌ 部署失败 ({failed_count})\n")
                f.write("=" * 80 + "\n")
                for result in deploy_results:
                    if not result['success']:
                        f.write(f"用户名: {result['username']}\n")
                        f.write(f"服务器: {result['server']}\n")
                        f.write(f"错误原因: {result.get('error', '未知错误')}\n")
                        f.write("-" * 40 + "\n")

            logger.info(f"QR部署日志已保存: {filepath}")
            return filepath

        except Exception as e:
            logger.error(f"保存QR部署日志失败: {e}")
            return None

    def export_qr_urls(self):
        """导出选中用户的QR网址到文本文件"""
        selected_usernames = self.get_selected_usernames()
        if not selected_usernames:
            messagebox.showwarning("提示", "请先选择要导出的用户")
            return

        bindings = self.config_manager.get_all_bindings()

        # 生成导出内容
        export_lines = []
        skipped_users = []

        for username in selected_usernames:
            binding = bindings.get(username)
            if binding:
                server_ip = binding.server_info.ip
                qr_url = f"http://{server_ip}:5001"
                export_lines.append(f"{username}-{qr_url}")
            else:
                skipped_users.append(username)

        if not export_lines:
            messagebox.showwarning("提示", "选中的用户都没有绑定服务器")
            return

        # 选择保存位置
        file_path = filedialog.asksaveasfilename(
            title="保存QR网址列表",
            defaultextension=".txt",
            filetypes=[("文本文件", "*.txt"), ("所有文件", "*.*")],
            initialfile="qr_urls.txt"
        )

        if not file_path:
            return

        # 写入文件
        try:
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write('\n'.join(export_lines))

            result_msg = f"✅ 导出成功！\n\n导出用户数: {len(export_lines)}"
            if skipped_users:
                result_msg += f"\n⏭️ 跳过未绑定用户: {len(skipped_users)}"
            result_msg += f"\n\n保存位置:\n{file_path}"

            messagebox.showinfo("导出成功", result_msg)
            logger.info(f"导出QR网址成功: {len(export_lines)}个用户 -> {file_path}")

        except Exception as e:
            logger.error(f"导出QR网址失败: {e}")
            messagebox.showerror("错误", f"导出失败:\n{e}")

    def generate_2fa_secrets(self):
        """生成2FA秘钥文件"""
        try:
            if not messagebox.askyesno("确认", "是否为所有用户生成2FA秘钥文件？\n\n注意：已存在的秘钥文件将被跳过"):
                return

            # 在后台线程执行
            threading.Thread(target=self._do_generate_2fa_secrets, daemon=True).start()

        except Exception as e:
            logger.error(f"生成2FA秘钥文件失败: {e}")
            messagebox.showerror("错误", f"生成失败:\n{e}")

    def _do_generate_2fa_secrets(self):
        """执行2FA秘钥文件生成"""
        try:
            import os

            # 确保2fa验证秘钥目录存在
            secret_dir = "2fa验证秘钥"
            if not os.path.exists(secret_dir):
                os.makedirs(secret_dir)

            # 获取所有用户名
            usernames = list(self.config_manager.bindings.keys())
            if not usernames:
                messagebox.showwarning("提示", "未找到任何用户")
                return

            created_count = 0
            skipped_count = 0

            self.deploy_progress.set(0)
            self.deploy_status_label.configure(text=f"生成2FA秘钥文件中...")

            for i, username in enumerate(usernames):
                secret_file = os.path.join(secret_dir, f"{username}.txt")

                # 检查文件是否已存在
                if os.path.exists(secret_file):
                    skipped_count += 1
                else:
                    # 创建空白秘钥文件
                    with open(secret_file, 'w', encoding='utf-8') as f:
                        f.write("")
                    created_count += 1

                # 更新进度
                progress = (i + 1) / len(usernames)
                self.deploy_progress.set(progress)
                self.deploy_status_label.configure(text=f"生成中: {i+1}/{len(usernames)}")

            self.deploy_progress.set(1)
            self.deploy_status_label.configure(text=f"完成: 新建 {created_count}, 跳过 {skipped_count}")

            messagebox.showinfo("完成",
                              f"2FA秘钥文件生成完成！\n\n"
                              f"✅ 新建: {created_count}\n"
                              f"⏭️ 跳过: {skipped_count}\n"
                              f"📁 总计: {len(usernames)}\n\n"
                              f"保存位置: {os.path.abspath(secret_dir)}\n\n"
                              f"⚠️ 提示: 所有秘钥文件都是空白的，\n请手动编辑填写对应用户的2FA秘钥！")

        except Exception as e:
            logger.error(f"生成2FA秘钥文件失败: {e}")
            messagebox.showerror("错误", f"生成失败:\n{e}")

    def install_pyotp(self):
        """批量安装pyotp"""
        try:
            servers = self.config_manager.available_servers
            if not servers:
                messagebox.showwarning("提示", "未找到任何服务器配置")
                return

            if not messagebox.askyesno("确认",
                                      f"是否在所有 {len(servers)} 台服务器上安装pyotp？\n\n"
                                      f"这是2FA自动验证的必需依赖"):
                return

            # 在后台线程执行
            threading.Thread(target=self._do_install_pyotp, args=(servers,), daemon=True).start()

        except Exception as e:
            logger.error(f"安装pyotp失败: {e}")
            messagebox.showerror("错误", f"安装失败:\n{e}")

    def _do_install_pyotp(self, servers):
        """执行pyotp安装"""
        try:
            from concurrent.futures import ThreadPoolExecutor, as_completed

            def install_on_server(server_info):
                """在单个服务器上安装pyotp"""
                try:
                    # 检查是否已安装
                    check_cmd = "python3 -c 'import pyotp; print(\"ok\")' 2>&1"
                    success, output, error = self.server_manager.execute_command(server_info, check_cmd)

                    if 'ok' in output and 'Error' not in output:
                        return server_info.ip, True, "已安装"

                    # 尝试安装
                    install_cmds = [
                        "pip3 install pyotp --break-system-packages",
                        "python3 -m pip install pyotp --break-system-packages",
                        "pip3 install pyotp --user",
                        "pip3 install pyotp"
                    ]

                    for cmd in install_cmds:
                        success, output, error = self.server_manager.execute_command(server_info, cmd)
                        if success or 'Successfully installed' in output:
                            # 验证安装
                            verify_success, verify_output, _ = self.server_manager.execute_command(server_info, check_cmd)
                            if 'ok' in verify_output:
                                return server_info.ip, True, "安装成功"

                    return server_info.ip, False, "所有安装方式都失败"

                except Exception as e:
                    return server_info.ip, False, str(e)

            success_count = 0
            failed_count = 0
            results = []

            self.deploy_progress.set(0)
            self.deploy_status_label.configure(text=f"安装pyotp中...")

            # 并发安装
            with ThreadPoolExecutor(max_workers=10) as executor:
                future_to_server = {
                    executor.submit(install_on_server, server): server
                    for server in servers
                }

                completed = 0
                for future in as_completed(future_to_server):
                    completed += 1
                    ip, success, message = future.result()
                    results.append((ip, success, message))

                    if success:
                        success_count += 1
                    else:
                        failed_count += 1

                    # 更新进度
                    progress = completed / len(servers)
                    self.deploy_progress.set(progress)
                    self.deploy_status_label.configure(text=f"安装中: {completed}/{len(servers)}")

            self.deploy_progress.set(1)
            self.deploy_status_label.configure(text=f"完成: 成功 {success_count}, 失败 {failed_count}")

            # 显示结果
            result_msg = f"pyotp安装完成！\n\n✅ 成功: {success_count}/{len(servers)}\n❌ 失败: {failed_count}/{len(servers)}"

            if failed_count > 0:
                result_msg += "\n\n失败的服务器:"
                for ip, success, message in results:
                    if not success:
                        result_msg += f"\n• {ip}: {message[:50]}"

            messagebox.showinfo("完成", result_msg)

        except Exception as e:
            logger.error(f"安装pyotp失败: {e}")
            messagebox.showerror("错误", f"安装失败:\n{e}")

    def update_team_config_only(self):
        """仅更新团队配置文件到所有服务器（不重启服务）"""
        if not self.selected_users:
            messagebox.showwarning("提示", "请先选择要更新配置的用户")
            return

        if messagebox.askyesno("确认", f"确定要更新 {len(self.selected_users)} 个用户的团队配置吗？\n\n将上传:\n• team_config.json\n• server_bindings.json\n• team_passwords.json\n\n并自动重载配置（不重启服务）"):
            threading.Thread(target=self._update_team_config_thread, daemon=True).start()

    def _update_team_config_thread(self):
        """更新团队配置的后台线程（并发）"""
        import paramiko
        from concurrent.futures import ThreadPoolExecutor, as_completed
        from datetime import datetime

        try:
            self.update_team_config_btn.configure(state="disabled")
            self.deploy_progress.set(0)

            total = len(self.selected_users)
            success_count = 0
            fail_count = 0
            results = []
            completed = 0

            logger.info(f"开始并发更新 {total} 个用户的团队配置...")

            # 用于线程安全的锁
            import threading
            result_lock = threading.Lock()

            def update_one_user(username):
                """更新单个用户的团队配置"""
                try:
                    logger.info(f"更新 {username} 的团队配置...")

                    # 获取用户绑定信息
                    user_binding = self.config_manager.get_user_binding(username)
                    if not user_binding:
                        logger.error(f"[{username}] 未绑定服务器")
                        return username, False, "未绑定服务器"

                    server_info = user_binding.server_info

                    # 建立SSH连接
                    ssh = paramiko.SSHClient()
                    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())

                    try:
                        ssh.connect(
                            hostname=server_info.ip,
                            port=server_info.ssh_port,
                            username=server_info.ssh_user,
                            password=server_info.ssh_password,
                            timeout=30
                        )

                        sftp = ssh.open_sftp()

                        # 确保目录存在
                        try:
                            sftp.stat('/root/trading/config')
                        except FileNotFoundError:
                            stdin, stdout, stderr = ssh.exec_command("mkdir -p /root/trading/config")
                            stdout.channel.recv_exit_status()

                        # 上传 team_config.json
                        local_team_config = os.path.join(os.getcwd(), "config", "team_config.json")
                        remote_team_config = "/root/trading/config/team_config.json"

                        if os.path.exists(local_team_config):
                            sftp.put(local_team_config, remote_team_config)
                            logger.info(f"[{username}] team_config.json 上传成功")
                        else:
                            logger.warning(f"[{username}] team_config.json 不存在")

                        # 上传 server_bindings.json
                        local_bindings = os.path.join(os.getcwd(), "config", "server_bindings.json")
                        remote_bindings = "/root/trading/config/server_bindings.json"

                        if os.path.exists(local_bindings):
                            sftp.put(local_bindings, remote_bindings)
                            logger.info(f"[{username}] server_bindings.json 上传成功")
                        else:
                            logger.warning(f"[{username}] server_bindings.json 不存在")

                        # 上传 team_passwords.json（团队长密码配置）
                        local_passwords = os.path.join(os.getcwd(), "config", "team_passwords.json")
                        remote_passwords = "/root/trading/config/team_passwords.json"

                        if os.path.exists(local_passwords):
                            sftp.put(local_passwords, remote_passwords)
                            logger.info(f"[{username}] team_passwords.json 上传成功")
                        else:
                            logger.warning(f"[{username}] team_passwords.json 不存在")

                        sftp.close()
                        ssh.close()

                        # 调用reload接口重新加载配置（不需要重启服务）
                        try:
                            import requests

                            # 重载团队配置
                            reload_url = f"http://{server_info.ip}:5001/api/reload_team_config"
                            reload_response = requests.get(reload_url, timeout=5)
                            if reload_response.status_code == 200:
                                reload_data = reload_response.json()
                                if reload_data.get('success'):
                                    logger.info(f"[{username}] 团队配置已自动重载: {reload_data.get('message')}")
                                else:
                                    logger.warning(f"[{username}] 团队配置重载失败: {reload_data.get('error')}")
                            else:
                                logger.warning(f"[{username}] 团队配置重载接口返回: {reload_response.status_code}")

                            # 重载密码配置
                            password_reload_url = f"http://{server_info.ip}:5001/api/reload_passwords"
                            password_reload_response = requests.get(password_reload_url, timeout=5)
                            if password_reload_response.status_code == 200:
                                password_reload_data = password_reload_response.json()
                                if password_reload_data.get('success'):
                                    logger.info(f"[{username}] 密码配置已自动重载: {password_reload_data.get('message')}")
                                else:
                                    logger.warning(f"[{username}] 密码配置重载失败: {password_reload_data.get('error')}")
                            else:
                                logger.warning(f"[{username}] 密码配置重载接口返回: {password_reload_response.status_code}")

                        except Exception as reload_error:
                            logger.warning(f"[{username}] 配置重载失败（可能需要重启服务）: {reload_error}")

                        logger.info(f"[{username}] ✅ 团队配置更新成功")
                        return username, True, "配置更新成功"

                    except Exception as e:
                        logger.error(f"[{username}] 连接或上传失败: {e}")
                        if ssh:
                            ssh.close()
                        return username, False, str(e)

                except Exception as e:
                    logger.error(f"[{username}] 更新配置异常: {e}")
                    return username, False, str(e)

            # 使用线程池并发更新（最多15个并发）
            with ThreadPoolExecutor(max_workers=15) as executor:
                # 提交所有任务
                future_to_user = {executor.submit(update_one_user, username): username
                                  for username in self.selected_users}

                # 处理完成的任务
                for future in as_completed(future_to_user):
                    username, success, message = future.result()

                    with result_lock:
                        if success:
                            success_count += 1
                        else:
                            fail_count += 1
                        results.append((username, success, message))

                        # 更新进度
                        completed += 1
                        progress = completed / total
                        self.deploy_progress.set(progress)
                        self.deploy_status_label.configure(text=f"正在更新配置... ({completed}/{total})")

            # 完成
            self.deploy_progress.set(1.0)
            self.deploy_status_label.configure(text=f"配置更新完成！成功: {success_count}, 失败: {fail_count}")

            # 保存失败的服务器信息到文件
            if fail_count > 0:
                try:
                    failed_bindings = {"bindings": {}}

                    for username, success, message in results:
                        if not success:
                            # 获取用户的服务器绑定信息
                            user_binding = self.config_manager.get_user_binding(username)
                            if user_binding:
                                server_info = user_binding.server_info
                                failed_bindings["bindings"][username] = {
                                    "server_ip": server_info.ip,
                                    "ssh_port": server_info.ssh_port,
                                    "ssh_user": server_info.ssh_user,
                                    "ssh_password": server_info.ssh_password,
                                    "bind_time": user_binding.bind_time,
                                    "status": "active",
                                    "error_reason": message  # 添加失败原因
                                }

                    # 保存到文件
                    import json
                    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
                    failed_file = os.path.join(os.getcwd(), "config", f"failed_update_servers_{timestamp}.json")

                    with open(failed_file, 'w', encoding='utf-8') as f:
                        json.dump(failed_bindings, f, ensure_ascii=False, indent=2)

                    logger.info(f"失败服务器信息已保存到: {failed_file}")
                    logger.info(f"📁 文件包含 {fail_count} 个失败的服务器绑定")

                except Exception as save_error:
                    logger.error(f"保存失败服务器文件时出错: {save_error}")

            # 显示结果
            result_msg = f"团队配置更新完成！\n\n总计: {total}\n成功: {success_count}\n失败: {fail_count}"

            if fail_count > 0:
                result_msg += f"\n\n失败的用户已保存到:\nconfig/failed_update_servers_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
                result_msg += "\n\n失败详情:"
                for username, success, message in results:
                    if not success:
                        result_msg += f"\n• {username}: {message[:50]}"

            messagebox.showinfo("完成", result_msg)
            logger.info(f"团队配置更新完成 - 成功: {success_count}, 失败: {fail_count}")

        except Exception as e:
            logger.error(f"更新团队配置失败: {e}")
            messagebox.showerror("错误", f"更新失败:\n{e}")

        finally:
            self.update_team_config_btn.configure(state="normal")
            self.deploy_progress.set(0)
            self.deploy_status_label.configure(text="")

    def check_2fa_secrets(self):
        """检查2FA秘钥文件状态"""
        if not self.selected_users:
            messagebox.showwarning("提示", "请先选择要检查的用户")
            return

        if messagebox.askyesno("确认", f"确定要检查 {len(self.selected_users)} 个用户的2FA秘钥吗？"):
            threading.Thread(target=self._check_2fa_thread, daemon=True).start()

    def _check_2fa_thread(self):
        """检查2FA秘钥的后台线程（并发）"""
        import paramiko
        from concurrent.futures import ThreadPoolExecutor, as_completed

        try:
            self.check_2fa_btn.configure(state="disabled")
            self.deploy_progress.set(0)

            total = len(self.selected_users)
            has_secret = []  # 有秘钥的用户
            empty_secret = []  # 秘钥为空的用户
            no_file = []  # 没有文件的用户
            check_failed = []  # 检查失败的用户
            completed = 0

            logger.info(f"开始并发检查 {total} 个用户的2FA秘钥...")

            # 用于线程安全的锁
            import threading
            result_lock = threading.Lock()

            def check_one_user(username):
                """检查单个用户的2FA秘钥"""
                try:
                    logger.info(f"检查 {username} 的2FA秘钥...")

                    # 获取用户绑定信息
                    user_binding = self.config_manager.get_user_binding(username)
                    if not user_binding:
                        logger.error(f"[{username}] 未绑定服务器")
                        return username, 'failed', "未绑定服务器"

                    server_info = user_binding.server_info

                    # 建立SSH连接
                    ssh = paramiko.SSHClient()
                    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())

                    try:
                        ssh.connect(
                            hostname=server_info.ip,
                            port=server_info.ssh_port,
                            username=server_info.ssh_user,
                            password=server_info.ssh_password,
                            timeout=30
                        )

                        # 检查2FA秘钥文件（去除用户名首尾空格）
                        clean_username = username.strip()
                        secret_file = f"/root/2fa_secret_{clean_username}.txt"
                        # 同时检查带空格和不带空格的文件名
                        check_cmd = f"if [ -f '{secret_file}' ]; then cat '{secret_file}' | wc -c; elif [ -f '/root/2fa_secret_{username}.txt' ]; then cat '/root/2fa_secret_{username}.txt' | wc -c; else echo 'NOT_FOUND'; fi"

                        stdin, stdout, stderr = ssh.exec_command(check_cmd)
                        stdout.channel.recv_exit_status()
                        output = stdout.read().decode().strip()

                        ssh.close()

                        if output == 'NOT_FOUND':
                            logger.info(f"[{username}] 2FA文件不存在")
                            return username, 'no_file', None
                        elif output == '0':
                            logger.info(f"[{username}] 2FA文件为空")
                            return username, 'empty', None
                        else:
                            logger.info(f"[{username}] 2FA秘钥正常 (长度: {output} 字节)")
                            return username, 'has_secret', None

                    except Exception as e:
                        logger.error(f"[{username}] SSH连接或检查失败: {e}")
                        if ssh:
                            ssh.close()
                        return username, 'failed', str(e)

                except Exception as e:
                    logger.error(f"[{username}] 检查2FA秘钥异常: {e}")
                    return username, 'failed', str(e)

            # 使用线程池并发检查（最多10个并发）
            with ThreadPoolExecutor(max_workers=10) as executor:
                # 提交所有任务
                future_to_user = {executor.submit(check_one_user, username): username
                                  for username in self.selected_users}

                # 处理完成的任务
                for future in as_completed(future_to_user):
                    username, status, error = future.result()

                    with result_lock:
                        if status == 'has_secret':
                            has_secret.append(username)
                        elif status == 'empty':
                            empty_secret.append(username)
                        elif status == 'no_file':
                            no_file.append(username)
                        else:  # failed
                            check_failed.append((username, error))

                        # 更新进度
                        completed += 1
                        progress = completed / total
                        self.deploy_progress.set(progress)
                        self.deploy_status_label.configure(text=f"正在检查2FA秘钥... ({completed}/{total})")

            # 完成
            self.deploy_progress.set(1.0)
            self.deploy_status_label.configure(text=f"2FA秘钥检查完成！")

            # 生成报告
            report = f"=== 2FA秘钥检查报告 ===\n\n"
            report += f"总计: {total} 个用户\n"
            report += f"✅ 有秘钥: {len(has_secret)} 个\n"
            report += f"⚠️ 秘钥为空: {len(empty_secret)} 个\n"
            report += f"❌ 文件不存在: {len(no_file)} 个\n"
            report += f"🔴 检查失败: {len(check_failed)} 个\n\n"

            if has_secret:
                report += "【✅ 有秘钥的用户】\n"
                for u in has_secret:
                    report += f"  • {u}\n"
                report += "\n"

            if empty_secret:
                report += "【⚠️ 秘钥为空的用户】\n"
                for u in empty_secret:
                    report += f"  • {u}\n"
                report += "\n"

            if no_file:
                report += "【❌ 文件不存在的用户】\n"
                for u in no_file:
                    report += f"  • {u}\n"
                report += "\n"

            if check_failed:
                report += "【🔴 检查失败的用户】\n"
                for u, err in check_failed:
                    report += f"  • {u}: {err[:50]}\n"
                report += "\n"

            # 显示报告对话框
            self.show_2fa_report(report, has_secret, empty_secret, no_file, check_failed)

            logger.info(f"2FA秘钥检查完成")

        except Exception as e:
            logger.error(f"检查2FA秘钥失败: {e}")
            messagebox.showerror("错误", f"检查失败:\n{e}")

        finally:
            self.check_2fa_btn.configure(state="normal")
            self.deploy_progress.set(0)
            self.deploy_status_label.configure(text="")

    def show_2fa_report(self, report_text, has_secret, empty_secret, no_file, check_failed):
        """显示2FA检查报告"""
        dialog = ctk.CTkToplevel(self.parent)
        dialog.title("2FA秘钥检查报告")
        dialog.geometry("700x600")
        dialog.transient(self.parent)

        # 报告文本框
        text_frame = ctk.CTkFrame(dialog)
        text_frame.pack(fill="both", expand=True, padx=10, pady=10)

        import tkinter
        text_widget = tkinter.Text(text_frame, wrap="word", font=("Courier", 10))
        text_widget.pack(fill="both", expand=True, padx=5, pady=5)

        scrollbar = tkinter.Scrollbar(text_frame, command=text_widget.yview)
        scrollbar.pack(side="right", fill="y")
        text_widget.config(yscrollcommand=scrollbar.set)

        text_widget.insert("1.0", report_text)
        text_widget.config(state="disabled")

        # 按钮框架
        btn_frame = ctk.CTkFrame(dialog)
        btn_frame.pack(fill="x", padx=10, pady=10)

        def export_report():
            """导出报告到文件"""
            from tkinter import filedialog
            from datetime import datetime

            filename = filedialog.asksaveasfilename(
                defaultextension=".txt",
                filetypes=[("文本文件", "*.txt"), ("所有文件", "*.*")],
                initialfile=f"2FA秘钥检查报告_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
            )

            if filename:
                try:
                    with open(filename, 'w', encoding='utf-8') as f:
                        f.write(report_text)
                    messagebox.showinfo("成功", f"报告已导出到:\n{filename}")
                except Exception as e:
                    messagebox.showerror("错误", f"导出失败:\n{e}")

        export_btn = ctk.CTkButton(btn_frame, text="📄 导出报告", command=export_report,
                                   font=ctk.CTkFont(size=14, weight="bold"))
        export_btn.pack(side="left", padx=5)

        close_btn = ctk.CTkButton(btn_frame, text="关闭", command=dialog.destroy,
                                  font=ctk.CTkFont(size=14))
        close_btn.pack(side="right", padx=5)

    def download_2fa_secrets(self):
        """下载2FA秘钥到本地"""
        if not self.selected_users:
            messagebox.showwarning("提示", "请先选择要下载2FA秘钥的用户")
            return

        if messagebox.askyesno("确认", f"确定要从服务器下载 {len(self.selected_users)} 个用户的2FA秘钥吗？\n\n秘钥将保存到: 2fa验证秘钥/"):
            threading.Thread(target=self._download_2fa_thread, daemon=True).start()

    def _download_2fa_thread(self):
        """下载2FA秘钥的后台线程（并发）"""
        import paramiko
        from concurrent.futures import ThreadPoolExecutor, as_completed
        from datetime import datetime

        try:
            self.download_2fa_btn.configure(state="disabled")
            self.deploy_progress.set(0)

            total = len(self.selected_users)
            success_downloads = []  # 下载成功的用户
            file_not_found = []  # 服务器上没有文件的用户
            download_failed = []  # 下载失败的用户
            completed = 0

            logger.info(f"开始并发下载 {total} 个用户的2FA秘钥...")

            # 确保本地目录存在
            local_dir = "2fa验证秘钥"
            os.makedirs(local_dir, exist_ok=True)

            # 用于线程安全的锁
            import threading
            result_lock = threading.Lock()

            def download_one_user(username):
                """下载单个用户的2FA秘钥"""
                try:
                    logger.info(f"[{username}] 开始下载2FA秘钥...")

                    # 获取用户绑定信息
                    user_binding = self.config_manager.get_user_binding(username)
                    if not user_binding:
                        logger.error(f"[{username}] 未绑定服务器")
                        return username, 'failed', "未绑定服务器", None

                    server_info = user_binding.server_info

                    # 建立SSH连接
                    ssh = paramiko.SSHClient()
                    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())

                    try:
                        ssh.connect(
                            hostname=server_info.ip,
                            port=server_info.ssh_port,
                            username=server_info.ssh_user,
                            password=server_info.ssh_password,
                            timeout=30
                        )

                        # 检查2FA秘钥文件（去除用户名首尾空格）
                        clean_username = username.strip()
                        remote_file = f"/root/2fa_secret_{clean_username}.txt"

                        # 检查文件是否存在
                        check_cmd = f"[ -f '{remote_file}' ] && echo 'exists' || echo 'not_exists'"
                        stdin, stdout, stderr = ssh.exec_command(check_cmd)
                        stdout.channel.recv_exit_status()
                        exists = stdout.read().decode().strip()

                        if exists != 'exists':
                            logger.warning(f"[{username}] 服务器上2FA秘钥文件不存在: {remote_file}")
                            ssh.close()
                            return username, 'not_found', None, server_info.ip

                        # 使用SFTP下载文件
                        sftp = ssh.open_sftp()
                        local_file = os.path.join(local_dir, f"{clean_username}.txt")

                        sftp.get(remote_file, local_file)
                        sftp.close()
                        ssh.close()

                        # 验证下载的文件
                        if os.path.exists(local_file):
                            file_size = os.path.getsize(local_file)
                            logger.info(f"[{username}] 2FA秘钥下载成功 ({file_size} 字节) -> {local_file}")
                            return username, 'success', local_file, server_info.ip
                        else:
                            logger.error(f"[{username}] 下载后本地文件不存在")
                            return username, 'failed', "下载后文件不存在", server_info.ip

                    except FileNotFoundError:
                        logger.warning(f"[{username}] 服务器上文件不存在: {remote_file}")
                        if ssh:
                            ssh.close()
                        return username, 'not_found', None, server_info.ip

                    except Exception as e:
                        logger.error(f"[{username}] SSH/SFTP操作失败: {e}")
                        if ssh:
                            try:
                                ssh.close()
                            except:
                                pass
                        return username, 'failed', str(e), server_info.ip if user_binding else None

                except Exception as e:
                    logger.error(f"[{username}] 下载2FA秘钥异常: {e}")
                    return username, 'failed', str(e), None

            # 使用线程池并发下载（最多10个并发）
            with ThreadPoolExecutor(max_workers=10) as executor:
                # 提交所有任务
                future_to_user = {executor.submit(download_one_user, username): username
                                  for username in self.selected_users}

                # 处理完成的任务
                for future in as_completed(future_to_user):
                    username, status, info, server_ip = future.result()

                    with result_lock:
                        if status == 'success':
                            success_downloads.append((username, info, server_ip))
                        elif status == 'not_found':
                            file_not_found.append((username, server_ip))
                        else:  # failed
                            download_failed.append((username, info, server_ip))

                        # 更新进度
                        completed += 1
                        progress = completed / total
                        self.deploy_progress.set(progress)
                        self.deploy_status_label.configure(text=f"正在下载2FA秘钥... ({completed}/{total})")

            # 完成
            self.deploy_progress.set(1.0)
            self.deploy_status_label.configure(text=f"2FA秘钥下载完成！")

            # 保存下载记录
            record_file = self._save_download_record(success_downloads, file_not_found, download_failed)

            # 生成报告
            report = f"=== 2FA秘钥下载报告 ===\n\n"
            report += f"下载时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            report += f"总计: {total} 个用户\n"
            report += f"✅ 下载成功: {len(success_downloads)} 个\n"
            report += f"❌ 文件不存在: {len(file_not_found)} 个\n"
            report += f"🔴 下载失败: {len(download_failed)} 个\n\n"

            if success_downloads:
                report += "【✅ 下载成功的用户】\n"
                for idx, (username, local_path, server_ip) in enumerate(success_downloads, 1):
                    file_size = os.path.getsize(local_path) if os.path.exists(local_path) else 0
                    report += f"{idx}. {username} ({server_ip})\n"
                    report += f"   本地路径: {local_path}\n"
                    report += f"   文件大小: {file_size} 字节\n"
                report += "\n"

            if file_not_found:
                report += "【❌ 服务器上文件不存在】\n"
                for idx, (username, server_ip) in enumerate(file_not_found, 1):
                    report += f"{idx}. {username} ({server_ip})\n"
                report += "\n"

            if download_failed:
                report += "【🔴 下载失败】\n"
                for idx, (username, error, server_ip) in enumerate(download_failed, 1):
                    report += f"{idx}. {username} ({server_ip})\n"
                    report += f"   错误: {error}\n"
                report += "\n"

            report += f"下载记录已保存到: {record_file}\n"

            # 显示报告对话框
            self._show_download_report(report)

            logger.info(f"2FA秘钥下载完成: 成功 {len(success_downloads)}/{total}")

        except Exception as e:
            logger.error(f"下载2FA秘钥失败: {e}")
            messagebox.showerror("错误", f"下载失败:\n{e}")

        finally:
            self.download_2fa_btn.configure(state="normal")
            self.deploy_progress.set(0)
            self.deploy_status_label.configure(text="")

    def _save_download_record(self, success_downloads, file_not_found, download_failed):
        """保存下载记录到本地文件"""
        try:
            from datetime import datetime
            import json

            now = datetime.now()
            date_str = now.strftime('%Y-%m-%d')
            time_str = now.strftime('%H-%M-%S')

            # 创建目录结构：2FA下载记录/日期/
            record_dir = os.path.join('2FA下载记录', date_str)
            os.makedirs(record_dir, exist_ok=True)

            # 文件名：2FA秘钥下载_时间.txt
            filename = f'2FA秘钥下载_{time_str}.txt'
            filepath = os.path.join(record_dir, filename)

            # 写入记录
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(f'2FA秘钥下载记录\n')
                f.write(f'下载时间: {now.strftime("%Y-%m-%d %H:%M:%S")}\n')
                f.write('=' * 60 + '\n\n')

                f.write(f'总计: {len(success_downloads) + len(file_not_found) + len(download_failed)} 个用户\n')
                f.write(f'✅ 下载成功: {len(success_downloads)}\n')
                f.write(f'❌ 文件不存在: {len(file_not_found)}\n')
                f.write(f'🔴 下载失败: {len(download_failed)}\n')
                f.write('\n' + '=' * 60 + '\n')

                if success_downloads:
                    f.write('✅ 下载成功的用户:\n')
                    f.write('=' * 60 + '\n')
                    for idx, (username, local_path, server_ip) in enumerate(success_downloads, 1):
                        file_size = os.path.getsize(local_path) if os.path.exists(local_path) else 0
                        f.write(f'{idx}. {username}\n')
                        f.write(f'   服务器: {server_ip}\n')
                        f.write(f'   本地路径: {local_path}\n')
                        f.write(f'   文件大小: {file_size} 字节\n\n')

                if file_not_found:
                    f.write('=' * 60 + '\n')
                    f.write('❌ 服务器上文件不存在:\n')
                    f.write('=' * 60 + '\n')
                    for idx, (username, server_ip) in enumerate(file_not_found, 1):
                        f.write(f'{idx}. {username}\n')
                        f.write(f'   服务器: {server_ip}\n\n')

                if download_failed:
                    f.write('=' * 60 + '\n')
                    f.write('🔴 下载失败:\n')
                    f.write('=' * 60 + '\n')
                    for idx, (username, error, server_ip) in enumerate(download_failed, 1):
                        f.write(f'{idx}. {username}\n')
                        f.write(f'   服务器: {server_ip}\n')
                        f.write(f'   错误: {error}\n\n')

                f.write('=' * 60 + '\n')

            # 同时保存JSON格式
            json_filepath = filepath.replace('.txt', '.json')
            with open(json_filepath, 'w', encoding='utf-8') as f:
                json.dump({
                    'download_time': now.strftime('%Y-%m-%d %H:%M:%S'),
                    'total_users': len(success_downloads) + len(file_not_found) + len(download_failed),
                    'success_count': len(success_downloads),
                    'not_found_count': len(file_not_found),
                    'failed_count': len(download_failed),
                    'success_downloads': [{'username': u, 'local_path': p, 'server_ip': s} for u, p, s in success_downloads],
                    'file_not_found': [{'username': u, 'server_ip': s} for u, s in file_not_found],
                    'download_failed': [{'username': u, 'error': e, 'server_ip': s} for u, e, s in download_failed],
                }, f, ensure_ascii=False, indent=2)

            logger.info(f"下载记录已保存: {filepath}")
            return filepath

        except Exception as e:
            logger.error(f"保存下载记录失败: {e}")
            return None

    def _show_download_report(self, report_text):
        """显示下载报告对话框"""
        dialog = ctk.CTkToplevel(self.parent)
        dialog.title("2FA秘钥下载报告")
        dialog.geometry("800x600")
        dialog.transient(self.parent)

        # 报告文本框
        text_frame = ctk.CTkFrame(dialog)
        text_frame.pack(fill="both", expand=True, padx=10, pady=10)

        import tkinter
        text_widget = tkinter.Text(text_frame, wrap="word", font=("Courier", 10))
        text_widget.pack(fill="both", expand=True, padx=5, pady=5)

        scrollbar = tkinter.Scrollbar(text_frame, command=text_widget.yview)
        scrollbar.pack(side="right", fill="y")
        text_widget.config(yscrollcommand=scrollbar.set)

        text_widget.insert("1.0", report_text)
        text_widget.config(state="disabled")

        # 按钮框架
        btn_frame = ctk.CTkFrame(dialog)
        btn_frame.pack(fill="x", padx=10, pady=10)

        def open_download_folder():
            """打开下载目录"""
            try:
                local_dir = os.path.abspath("2fa验证秘钥")
                if os.path.exists(local_dir):
                    os.startfile(local_dir)
                else:
                    messagebox.showwarning("提示", "下载目录不存在")
            except Exception as e:
                messagebox.showerror("错误", f"打开目录失败:\n{e}")

        open_folder_btn = ctk.CTkButton(btn_frame, text="📂 打开下载目录", command=open_download_folder,
                                        font=ctk.CTkFont(size=14, weight="bold"),
                                        fg_color="#4CAF50")
        open_folder_btn.pack(side="left", padx=5)

        close_btn = ctk.CTkButton(btn_frame, text="关闭", command=dialog.destroy,
                                  font=ctk.CTkFont(size=14))
        close_btn.pack(side="right", padx=5)
