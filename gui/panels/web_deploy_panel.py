# -*- coding: utf-8 -*-
"""
Web批量部署管理面板
完全照搬QR部署流程，但使用Web版qr_server（浏览器持久化）
"""
import customtkinter as ctk
from tkinter import messagebox, filedialog
import tkinter as tk
from tkinter import ttk
import threading
import logging
from typing import List, Dict
import os
import time
import paramiko
import hashlib
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed

from core.config_manager import ConfigManager, ServerInfo
from core.user_manager import UserManager
from core.server_manager import ServerManager
from core.deployment_mode_manager import DeploymentModeManager

logger = logging.getLogger(__name__)

class WebDeployPanel:
    """Web批量部署管理面板"""

    def __init__(self, parent, config_manager: ConfigManager, user_manager: UserManager,
                 server_manager: ServerManager, mode_manager: DeploymentModeManager):
        self.parent = parent
        self.config_manager = config_manager
        self.user_manager = user_manager
        self.server_manager = server_manager
        self.mode_manager = mode_manager

        self.deploying_in_progress = False
        self.selected_users = set()
        self.persistent_selected_users = set()
        self.username_filter_keyword = ""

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

        # 底部日志框架
        self.bottom_frame = ctk.CTkFrame(self.main_frame)
        self.bottom_frame.pack(fill="both", expand=True, padx=10, pady=5)

        self.create_bottom_controls()

    def create_top_controls(self):
        """创建顶部控制区域"""
        title_label = ctk.CTkLabel(self.top_frame, text="Web批量部署管理（浏览器持久化）",
                                   font=ctk.CTkFont(size=16, weight="bold"))
        title_label.pack(pady=5)

        # 部署说明
        info_frame = ctk.CTkFrame(self.top_frame)
        info_frame.pack(fill="x", pady=5)

        info_label = ctk.CTkLabel(info_frame,
                                 text="Web批量部署：完整QR服务部署 + 持久化浏览器\n"
                                      "扫码后浏览器保持运行，登录状态保存，可用于Web交易",
                                 font=ctk.CTkFont(size=12))
        info_label.pack(pady=5)

        # 浏览器模式选择框架
        mode_frame = ctk.CTkFrame(self.top_frame)
        mode_frame.pack(fill="x", pady=5)

        ctk.CTkLabel(mode_frame, text="浏览器模式:", font=ctk.CTkFont(size=14, weight="bold")).pack(side="left", padx=10)

        self.browser_mode_var = ctk.StringVar(value="headless")

        self.headless_radio = ctk.CTkRadioButton(
            mode_frame,
            text="无头模式 (推荐，节省资源)",
            variable=self.browser_mode_var,
            value="headless",
            font=ctk.CTkFont(size=12)
        )
        self.headless_radio.pack(side="left", padx=10)

        self.headed_radio = ctk.CTkRadioButton(
            mode_frame,
            text="有头模式 (可远程查看，消耗更多资源)",
            variable=self.browser_mode_var,
            value="headed",
            font=ctk.CTkFont(size=12)
        )
        self.headed_radio.pack(side="left", padx=10)

        # 测试模式选择框架
        test_mode_frame = ctk.CTkFrame(self.top_frame)
        test_mode_frame.pack(fill="x", pady=5)

        ctk.CTkLabel(test_mode_frame, text="运行模式:", font=ctk.CTkFont(size=14, weight="bold")).pack(side="left", padx=10)

        self.test_mode_var = ctk.StringVar(value="production")

        self.production_radio = ctk.CTkRadioButton(
            test_mode_frame,
            text="生产模式 (扫码后自动跳转，用户看不到币安页面)",
            variable=self.test_mode_var,
            value="production",
            font=ctk.CTkFont(size=12)
        )
        self.production_radio.pack(side="left", padx=10)

        self.test_radio = ctk.CTkRadioButton(
            test_mode_frame,
            text="测试模式 (扫码后保持显示币安页面，方便调试)",
            variable=self.test_mode_var,
            value="test",
            font=ctk.CTkFont(size=12)
        )
        self.test_radio.pack(side="left", padx=10)

        # 部署按钮框架
        deploy_btn_frame = ctk.CTkFrame(self.top_frame)
        deploy_btn_frame.pack(fill="x", pady=5)

        self.deploy_btn = ctk.CTkButton(
            deploy_btn_frame,
            text="批量部署选中用户(Web)",
            command=self.deploy_selected_users,
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color="#2563eb"
        )
        self.deploy_btn.pack(side="left", padx=10)

        self.delete_btn = ctk.CTkButton(
            deploy_btn_frame,
            text="删除选中用户",
            command=self.delete_selected_users,
            font=ctk.CTkFont(size=14),
            fg_color="#dc2626"
        )
        self.delete_btn.pack(side="left", padx=10)

        self.check_status_btn = ctk.CTkButton(
            deploy_btn_frame,
            text="检查服务状态",
            command=self.check_service_status,
            font=ctk.CTkFont(size=14),
            fg_color="#0891b2"
        )
        self.check_status_btn.pack(side="left", padx=10)

        self.update_config_btn = ctk.CTkButton(
            deploy_btn_frame,
            text="仅更新团队配置",
            command=self.update_team_config_only,
            font=ctk.CTkFont(size=14),
            fg_color="#f59e0b"
        )
        self.update_config_btn.pack(side="left", padx=10)

        self.cleanup_unused_servers_btn = ctk.CTkButton(
            deploy_btn_frame,
            text="🗑️ 清理未使用机器",
            command=self.cleanup_unused_servers,
            font=ctk.CTkFont(size=14),
            fg_color="#8b5cf6"
        )
        self.cleanup_unused_servers_btn.pack(side="left", padx=10)

        # ❌ 已移除：查看页面功能（应该在网页上直接查看）
        # self.view_browser_btn = ctk.CTkButton(
        #     deploy_btn_frame,
        #     text="📱 查看页面",
        #     command=self.view_browser_page,
        #     font=ctk.CTkFont(size=14),
        #     fg_color="#059669"
        # )
        # self.view_browser_btn.pack(side="left", padx=10)

        # 进度条
        self.deploy_progress = ctk.CTkProgressBar(deploy_btn_frame, width=300)
        self.deploy_progress.pack(side="left", padx=20)
        self.deploy_progress.set(0)

        # 统计标签
        self.stats_label = ctk.CTkLabel(deploy_btn_frame, text="", font=ctk.CTkFont(size=12))
        self.stats_label.pack(side="left", padx=20)

    def create_user_selection(self):
        """创建用户选择区域"""
        # 标题和操作按钮
        header_frame = ctk.CTkFrame(self.user_frame)
        header_frame.pack(fill="x", padx=10, pady=5)

        list_title = ctk.CTkLabel(header_frame, text="用户选择 (勾选要操作的用户)",
                                 font=ctk.CTkFont(size=14, weight="bold"))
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
        columns = ("selected", "username", "binding_status", "server", "mode_status", "deployed_at")
        self.tree = ttk.Treeview(tree_frame, columns=columns, show="tree headings", height=15)

        # 定义列
        self.tree.heading("#0", text="选择")
        self.tree.heading("selected", text="")
        self.tree.heading("username", text="用户名")
        self.tree.heading("binding_status", text="绑定状态")
        self.tree.heading("server", text="绑定服务器")
        self.tree.heading("mode_status", text="部署模式")
        self.tree.heading("deployed_at", text="部署时间")

        # 设置列宽
        self.tree.column("#0", width=50)
        self.tree.column("selected", width=0, stretch=False)
        self.tree.column("username", width=150)
        self.tree.column("binding_status", width=100)
        self.tree.column("server", width=180)
        self.tree.column("mode_status", width=100)
        self.tree.column("deployed_at", width=150)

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
        # 日志框架
        log_frame = ctk.CTkFrame(self.bottom_frame)
        log_frame.pack(fill="both", expand=True, pady=5)

        log_title = ctk.CTkLabel(log_frame, text="部署日志", font=ctk.CTkFont(size=12, weight="bold"))
        log_title.pack(pady=5)

        self.log_text = ctk.CTkTextbox(log_frame, height=200)
        self.log_text.pack(fill="both", expand=True, padx=5, pady=5)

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

            # 获取所有用户
            all_users = self.user_manager.get_all_users()
            bindings = self.config_manager.get_all_bindings()

            # 清理持久化选中状态中不存在的用户
            valid_persistent_users = {u for u in self.persistent_selected_users if u in all_users}
            removed_users = self.persistent_selected_users - valid_persistent_users
            if removed_users:
                logger.warning(f"从持久化选中列表中移除 {len(removed_users)} 个不存在的用户")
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

            # 显示所有用户（未部署、API模式、Web模式都显示）
            available_count = 0
            for username in sorted(users_to_display.keys()):
                mode_info = self.mode_manager.get_mode_info(username)
                current_mode = mode_info['mode'] if mode_info else None

                binding_status = "已绑定" if username in bindings else "未绑定"
                server_ip = bindings[username].server_info.ip if username in bindings else "-"

                # 根据部署模式显示不同的状态
                if current_mode is None:
                    mode_status = "未部署"
                elif current_mode == 'api':
                    mode_status = "API模式"
                elif current_mode == 'web':
                    mode_status = "Web模式"
                else:
                    mode_status = f"{current_mode}模式"

                deployed_at = mode_info.get('deployed_at', '-') if mode_info else '-'

                # 判断是否应该被勾选
                is_selected = username in self.persistent_selected_users

                item_id = self.tree.insert(
                    "",
                    "end",
                    text="☑" if is_selected else "☐",
                    values=("1" if is_selected else "0", username, binding_status, server_ip, mode_status, deployed_at)
                )

                if is_selected:
                    self.selected_users.add(username)

                available_count += 1

            self.log(f"刷新用户列表完成，共 {available_count} 个可部署用户")
            self.update_stats()

        except Exception as e:
            logger.error(f"刷新用户列表失败: {e}")
            messagebox.showerror("错误", f"刷新用户列表失败:\n{e}")

    def on_tree_click(self, event):
        """处理树形列表点击事件"""
        region = self.tree.identify("region", event.x, event.y)
        if region == "tree":
            item = self.tree.identify_row(event.y)
            if item:
                self.toggle_selection(item)

    def toggle_selection(self, item):
        """切换选中状态"""
        values = list(self.tree.item(item, "values"))
        username = values[1]

        if values[0] == "1":
            # 取消选中
            values[0] = "0"
            self.tree.item(item, text="☐", values=values)
            self.selected_users.discard(username)
            self.persistent_selected_users.discard(username)
        else:
            # 选中
            values[0] = "1"
            self.tree.item(item, text="☑", values=values)
            self.selected_users.add(username)
            self.persistent_selected_users.add(username)

    def select_all_users(self):
        """全选"""
        for item in self.tree.get_children():
            values = list(self.tree.item(item, "values"))
            username = values[1]
            values[0] = "1"
            self.tree.item(item, text="☑", values=values)
            self.selected_users.add(username)
            self.persistent_selected_users.add(username)

    def select_none_users(self):
        """全不选"""
        for item in self.tree.get_children():
            values = list(self.tree.item(item, "values"))
            username = values[1]
            values[0] = "0"
            self.tree.item(item, text="☐", values=values)
            self.selected_users.discard(username)
            self.persistent_selected_users.discard(username)

    def select_bound_users(self):
        """选择已绑定用户"""
        for item in self.tree.get_children():
            values = list(self.tree.item(item, "values"))
            binding_status = values[2]
            username = values[1]

            if binding_status == "已绑定":
                values[0] = "1"
                self.tree.item(item, text="☑", values=values)
                self.selected_users.add(username)
                self.persistent_selected_users.add(username)

    def apply_filter(self):
        """应用筛选"""
        keyword = self.username_filter_entry.get().strip()
        self.username_filter_keyword = keyword
        self.refresh_user_list()

    def clear_filter(self):
        """清除筛选"""
        self.username_filter_keyword = ""
        self.username_filter_entry.delete(0, "end")
        self.refresh_user_list()

    def get_selected_usernames(self):
        """获取选中的用户名列表"""
        return list(self.selected_users)

    def deploy_selected_users(self):
        """批量部署选中用户"""
        if self.deploying_in_progress:
            messagebox.showwarning("提示", "部署正在进行中，请等待完成")
            return

        selected_usernames = self.get_selected_usernames()
        if not selected_usernames:
            messagebox.showwarning("提示", "请至少选择一个用户")
            return

        # 检查选中用户是否都已绑定
        bindings = self.config_manager.get_all_bindings()
        unbound_users = [username for username in selected_usernames if username not in bindings]

        if unbound_users:
            warning_msg = f"以下 {len(unbound_users)} 个用户未绑定服务器，将自动跳过:\n{', '.join(str(u) for u in unbound_users[:10])}"
            if len(unbound_users) > 10:
                warning_msg += f"\n... 还有 {len(unbound_users) - 10} 个"
            warning_msg += f"\n\n已绑定用户: {len(selected_usernames) - len(unbound_users)} 个\n是否继续部署?"

            if not messagebox.askyesno("提示", warning_msg):
                return

        # 确认
        confirm_msg = f"确定要批量部署选中的 {len(selected_usernames)} 个用户吗？\n\n"
        confirm_msg += f"部署内容（完整QR服务 + Web持久化浏览器）:\n"
        confirm_msg += f"- Web版QR扫码服务\n"
        confirm_msg += f"- 持久化浏览器（扫码后不关闭）\n"
        confirm_msg += f"- 依赖安装（pip, playwright等）\n"

        if not messagebox.askyesno("确认部署", confirm_msg):
            return

        # 启动部署线程
        self.deploying_in_progress = True
        self.deploy_btn.configure(state="disabled")
        self.log_text.delete("1.0", "end")
        self.deploy_progress.set(0)

        def deploy_thread():
            try:
                success_count = 0
                failed_count = 0
                completed_count = 0
                deploy_results = []  # 收集部署结果

                # 使用线程池并发部署
                progress_lock = threading.Lock()

                def deploy_single_user(username):
                    """部署单个用户"""
                    nonlocal success_count, failed_count, completed_count

                    try:
                        self.log(f"\n{'='*60}")
                        self.log(f"开始为 {username} 部署Web服务...")

                        # 获取服务器绑定信息
                        binding = self.config_manager.get_user_binding(username)
                        if not binding:
                            self.log(f"❌ {username} 没有绑定服务器，跳过")
                            with progress_lock:
                                failed_count += 1
                                deploy_results.append({
                                    'username': username,
                                    'server': 'N/A',
                                    'success': False,
                                    'error': '没有绑定服务器'
                                })
                            return False

                        server_config = binding.server_info

                        # 执行完整部署流程（照搬QR部署）
                        self._deploy_web_service(username, server_config)

                        # ⚠️ 注意：不在这里设置mode，在_deploy_web_service中已设置

                        self.log(f"✅ {username} 部署完成！")
                        with progress_lock:
                            success_count += 1
                            deploy_results.append({
                                'username': username,
                                'server': server_config.ip,
                                'success': True,
                                'url': f"http://{server_config.ip}:5003"
                            })
                        return True

                    except Exception as e:
                        self.log(f"❌ {username} 部署失败: {e}")
                        logger.error(f"部署用户 {username} 失败: {e}", exc_info=True)
                        with progress_lock:
                            failed_count += 1
                            deploy_results.append({
                                'username': username,
                                'server': binding.server_info.ip if binding else 'N/A',
                                'success': False,
                                'error': str(e)
                            })
                        return False
                    finally:
                        with progress_lock:
                            completed_count += 1
                            progress = completed_count / len(selected_usernames)
                            self.parent.after(0, lambda p=progress: self.deploy_progress.set(p))

                # 并发部署
                with ThreadPoolExecutor(max_workers=5) as executor:
                    futures = {executor.submit(deploy_single_user, username): username
                             for username in selected_usernames}

                    for future in as_completed(futures):
                        pass  # 结果已在deploy_single_user中处理

                # 部署完成
                self.log(f"\n{'='*60}")
                self.log(f"部署完成！成功: {success_count}, 失败: {failed_count}")

                # 生成部署日志文件
                log_file = self.save_web_deploy_log(deploy_results, success_count, failed_count)

                # 提示信息
                result_msg = f"Web版部署完成\n\n✅ 成功: {success_count}\n❌ 失败: {failed_count}"
                if log_file:
                    result_msg += f"\n\n📄 日志文件: {log_file}"
                self.parent.after(0, lambda: messagebox.showinfo("部署完成", result_msg))

                # 刷新列表
                self.parent.after(0, self.refresh_user_list)

            finally:
                self.deploying_in_progress = False
                self.parent.after(0, lambda: self.deploy_btn.configure(state="normal"))
                self.parent.after(0, lambda: self.deploy_progress.set(1.0))

        thread = threading.Thread(target=deploy_thread, daemon=True)
        thread.start()

    def _deploy_web_service(self, username, server_config):
        """部署Web服务到单个服务器（完整QR部署流程）"""
        ssh = None
        try:
            # 1. SSH连接
            self.log(f"[{username}] 连接服务器 {server_config.ip}...")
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

            # 设置keepalive，防止长时间操作时断开连接
            transport = ssh.get_transport()
            transport.set_keepalive(30)  # 每30秒发送一次keepalive包

            # 2. 停止旧服务（Web服务 + Alpha交易）
            self.log(f"[{username}] 停止旧Web服务...")
            safe_service_name = hashlib.md5(username.encode('utf-8')).hexdigest()[:16]
            service_name = f"web-qr-service-{safe_service_name}"

            # 🚨 停止并禁用所有web-qr-service服务（防止旧username的服务残留）
            self.log(f"[{username}] 清理所有Web QR服务...")
            cleanup_cmd = """
            # 停止并禁用所有web-qr-service
            for svc in $(systemctl list-units --all 'web-qr-service-*' --no-legend | awk '{print $1}'); do
                systemctl stop $svc 2>/dev/null || true
                systemctl disable $svc 2>/dev/null || true
            done
            # 删除所有service文件
            rm -f /etc/systemd/system/web-qr-service-*.service
            systemctl daemon-reload
            # 杀掉所有web_qr_server进程
            pkill -9 -f 'web_qr_server.py' 2>/dev/null || true
            # 🚨 杀掉所有浏览器进程（解决线程冲突问题）
            pkill -9 chromium 2>/dev/null || true
            pkill -9 chrome 2>/dev/null || true
            pkill -9 -f 'playwright' 2>/dev/null || true
            # 清理端口占用（5002和5003）
            fuser -k 5002/tcp 2>/dev/null || true
            fuser -k 5003/tcp 2>/dev/null || true
            """
            stdin, stdout, stderr = ssh.exec_command(cleanup_cmd)
            stdout.channel.recv_exit_status()

            # 停止Alpha交易（如果有的话）
            self.log(f"[{username}] 停止Alpha交易进程...")
            stop_trading_cmd = f"screen -S trading_{username} -X quit 2>/dev/null || true; pkill -9 -f 'trading_agent.py.*{username}' 2>/dev/null || true"
            stdin, stdout, stderr = ssh.exec_command(stop_trading_cmd)
            stdout.channel.recv_exit_status()

            # 等待进程完全退出
            time.sleep(3)

            # 2.5. 检查并迁移旧username的浏览器数据（保留登录状态）
            self.log(f"[{username}] 检查浏览器数据...")
            check_browser_data_cmd = f"""
            # 查找可能的旧username浏览器数据目录
            for old_dir in /root/.browser_data/*{username}*/; do
                if [ -d "$old_dir" ] && [ "$old_dir" != "/root/.browser_data/{username}/" ]; then
                    echo "发现旧浏览器数据: $old_dir"
                    # 备份新目录（如果存在）
                    if [ -d "/root/.browser_data/{username}/" ]; then
                        rm -rf "/root/.browser_data/{username}.bak" 2>/dev/null || true
                        mv "/root/.browser_data/{username}/" "/root/.browser_data/{username}.bak"
                    fi
                    # 迁移旧数据
                    mv "$old_dir" "/root/.browser_data/{username}/"
                    echo "已迁移浏览器数据到: /root/.browser_data/{username}/"
                    break
                fi
            done
            """
            stdin, stdout, stderr = ssh.exec_command(check_browser_data_cmd)
            stdout.channel.recv_exit_status()
            migration_output = stdout.read().decode().strip()
            if migration_output:
                self.log(f"[{username}] {migration_output}")

            # 3. 删除旧目录并创建新目录
            self.log(f"[{username}] 创建目录结构...")
            stdin, stdout, stderr = ssh.exec_command("rm -rf /root/trading")
            stdout.channel.recv_exit_status()

            stdin, stdout, stderr = ssh.exec_command("mkdir -p /root/trading/web_service/screenshots /root/trading/core /root/trading/config /root/trading/web/templates /root/oneserver-binance/config")
            stdout.channel.recv_exit_status()

            # 4. 上传文件
            self.log(f"[{username}] 上传Web服务文件...")
            sftp = ssh.open_sftp()

            files_to_upload = [
                ('web_service/web_qr_server.py', '/root/trading/web_service/web_qr_server.py'),
                ('web_service/qr_server_api.py', '/root/trading/web_service/qr_server_api.py'),
                ('web_service/requirements.txt', '/root/trading/web_service/requirements.txt'),
                ('trading_agent.py', '/root/trading_agent.py'),  # API交易代理（clear_token等命令需要）
                ('web_trading_agent.py', '/root/web_trading_agent.py'),  # Web交易代理程序
                ('qr_refresh_daemon.py', '/root/qr_refresh_daemon.py'),  # 手机验证二维码刷新守护进程
                ('wear_manager.py', '/root/wear_manager.py'),  # 磨损管理器（Web交易必需）
                ('auth_record_manager.py', '/root/auth_record_manager.py'),  # 🆕 2FA认证记录管理器（清仓等功能需要）
                ('strategy_test_record.py', '/root/strategy_test_record.py'),  # 策略测试记录（TradingAgent依赖）
                ('core/team_manager.py', '/root/trading/core/team_manager.py'),
                ('config/team_config.json', '/root/trading/config/team_config.json'),
                ('config/server_bindings.json', '/root/trading/config/server_bindings.json'),
                ('config/team_passwords.json', '/root/trading/config/team_passwords.json'),
                ('config/deployment_mode.json', '/root/oneserver-binance/config/deployment_mode.json'),  # 部署模式配置（含端口分配）
                ('web/templates/index.html', '/root/trading/web/templates/index.html'),
                ('web/templates/team.html', '/root/trading/web/templates/team.html'),
                ('web/templates/team_login.html', '/root/trading/web/templates/team_login.html'),
            ]

            for local_path, remote_path in files_to_upload:
                if os.path.exists(local_path):
                    sftp.put(local_path, remote_path)
                    self.log(f"  ✓ {os.path.basename(local_path)}")
                else:
                    self.log(f"  ⚠ {local_path} 不存在，跳过")

            sftp.close()

            # 5. 安装依赖（照搬QR部署的完整流程）
            self._install_dependencies(ssh, username)

            # 6. 获取浏览器模式和测试模式
            browser_headless = self.browser_mode_var.get() == "headless"
            test_mode = self.test_mode_var.get() == "test"

            # 7. 记录部署模式并分配端口
            self.mode_manager.set_mode(
                username=username,
                mode='web',
                server_ip=server_config.ip,
                browser_headless=browser_headless,
                test_mode=test_mode
            )

            # 🚨 固定使用5003端口（Web交易服务专用端口）
            web_port = 5003
            self.log(f"[{username}] 🔌 使用固定端口: {web_port}")

            self.log(f"[{username}] 📡 分配端口: {web_port}")

            # 8. 启动Web服务（systemd），传递端口参数
            self._start_web_service(ssh, username, service_name, browser_headless, test_mode, web_port)

            # 9. 检查token状态（仅显示状态，不自动打开浏览器）
            self.log(f"[{username}] 🔍 检查token状态...")
            time.sleep(3)  # 等待服务启动

            try:
                # 调用服务器的/api/check_token接口
                check_url = f"http://{server_config.ip}:{web_port}/api/check_token"
                response = requests.get(check_url, timeout=10)

                if response.status_code == 200:
                    data = response.json()
                    token_valid = data.get('valid', False)

                    if token_valid:
                        self.log(f"[{username}] ✅ Token有效")
                        self.log(f"[{username}] 💡 访问网页并点击'🌐 打开浏览器'按钮即可开始交易")
                    else:
                        self.log(f"[{username}] ❌ Token失效")
                        self.log(f"[{username}] 💡 请访问扫码页面重新登录")
                else:
                    self.log(f"[{username}] ⚠️ 无法检查token状态")
            except Exception as e:
                self.log(f"[{username}] ⚠️ Token检查失败: {e}")

            # 10. 显示扫码URL
            qr_url = f"http://{server_config.ip}:{web_port}/"
            self.log(f"[{username}] 📱 扫码URL: {qr_url}")
            self.log(f"[{username}] 💡 提示: 该Web服务专属于用户 {username}")
            browser_mode_text = "无头模式" if browser_headless else "有头模式"
            test_mode_text = "测试模式" if test_mode else "生产模式"
            self.log(f"[{username}] 🖥️  浏览器模式: {browser_mode_text}")
            self.log(f"[{username}] 🎯 运行模式: {test_mode_text}")
            self.log(f"[{username}] Web服务部署完成！")

        except Exception as e:
            self.log(f"[{username}] 部署失败: {e}")
            raise
        finally:
            if ssh:
                try:
                    ssh.close()
                except:
                    pass

    def _install_dependencies(self, ssh, username):
        """安装依赖（照搬QR部署的完整安装流程）"""
        # 检查pip
        self.log(f"[{username}] 检查pip...")
        stdin, stdout, stderr = ssh.exec_command("which pip3")
        stdout.channel.recv_exit_status()
        pip_path = stdout.read().decode().strip()

        if not pip_path:
            self.log(f"[{username}] pip3未安装，开始安装...")

            # 清理apt锁
            cleanup_cmd = """
            pkill -9 apt-get 2>/dev/null || true
            pkill -9 apt 2>/dev/null || true
            pkill -9 dpkg 2>/dev/null || true
            sleep 1
            rm -f /var/lib/apt/lists/lock 2>/dev/null || true
            rm -f /var/lib/dpkg/lock* 2>/dev/null || true
            rm -f /var/cache/apt/archives/lock 2>/dev/null || true
            dpkg --configure -a 2>/dev/null || true
            """
            stdin, stdout, stderr = ssh.exec_command(cleanup_cmd)
            stdout.channel.recv_exit_status()

            # 安装pip
            install_cmd = "DEBIAN_FRONTEND=noninteractive apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y python3-pip"
            stdin, stdout, stderr = ssh.exec_command(install_cmd, timeout=180)
            exit_status = stdout.channel.recv_exit_status()

            if exit_status == 0:
                self.log(f"[{username}] pip安装成功")
            else:
                self.log(f"[{username}] pip安装失败，继续尝试...")

        # 安装Python依赖
        self.log(f"[{username}] 安装Python依赖...")
        requirements_install_cmds = [
            "cd ~/trading/web_service && pip3 install -r requirements.txt --break-system-packages --ignore-installed",
            "cd ~/trading/web_service && pip3 install -r requirements.txt --user",
            "cd ~/trading/web_service && pip3 install -r requirements.txt",
        ]

        for install_cmd in requirements_install_cmds:
            stdin, stdout, stderr = ssh.exec_command(install_cmd)
            exit_status = stdout.channel.recv_exit_status()
            if exit_status == 0:
                self.log(f"[{username}] requirements.txt 依赖安装成功")
                break

        # 安装pyotp
        self.log(f"[{username}] 安装pyotp...")
        pyotp_cmds = [
            "pip3 install pyotp --break-system-packages",
            "pip3 install pyotp --user",
        ]
        for cmd in pyotp_cmds:
            stdin, stdout, stderr = ssh.exec_command(cmd)
            if stdout.channel.recv_exit_status() == 0:
                break

        # 安装Playwright（需要更长的超时时间）
        self.log(f"[{username}] 安装Playwright...")
        stdin, stdout, stderr = ssh.exec_command("sudo DEBIAN_FRONTEND=noninteractive playwright install-deps chromium", timeout=300)
        stdout.channel.recv_exit_status()

        stdin, stdout, stderr = ssh.exec_command("python3 -m playwright install chromium", timeout=300)
        stdout.channel.recv_exit_status()

        self.log(f"[{username}] 依赖安装完成")

    def _start_web_service(self, ssh, username, service_name, browser_headless=True, test_mode=False, web_port=5002):
        """启动Web服务（systemd）"""
        self.log(f"[{username}] 启动Web服务...")

        # 根据浏览器模式和测试模式构建启动命令
        headless_flag = "--headless" if browser_headless else "--headed"
        test_flag = "--test-mode" if test_mode else ""

        # 创建systemd服务文件
        service_content = f"""[Unit]
Description=Binance Web QR Service for {username}
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=/root/trading/web_service
ExecStart=/usr/bin/python3 /root/trading/web_service/web_qr_server.py --username {username} --port {web_port} {headless_flag} {test_flag}
Restart=always
RestartSec=10
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
"""

        # 写入服务文件
        stdin, stdout, stderr = ssh.exec_command(f"cat > /etc/systemd/system/{service_name}.service << 'EOFSERVICE'\n{service_content}\nEOFSERVICE")
        stdout.channel.recv_exit_status()

        # 重新加载并重启服务（确保加载最新代码）
        stdin, stdout, stderr = ssh.exec_command(f"systemctl daemon-reload && systemctl enable {service_name} && systemctl restart {service_name}")
        stdout.channel.recv_exit_status()

        time.sleep(2)

        # 检查服务状态
        stdin, stdout, stderr = ssh.exec_command(f"systemctl is-active {service_name}")
        stdout.channel.recv_exit_status()
        status = stdout.read().decode().strip()

        if status == "active":
            self.log(f"[{username}] Web服务启动成功 (systemd: {service_name})")
        else:
            self.log(f"[{username}] Web服务状态: {status}")

    def log(self, message):
        """输出日志"""
        from datetime import datetime
        timestamp = datetime.now().strftime("%H:%M:%S")
        log_message = f"[{timestamp}] {message}\n"

        def update_log():
            self.log_text.insert("end", log_message)
            self.log_text.see("end")

        self.parent.after(0, update_log)
        logger.info(message)

    def save_web_deploy_log(self, deploy_results: list, success_count: int, failed_count: int) -> str:
        """保存Web部署日志到本地文件"""
        try:
            from datetime import datetime

            # 创建日志目录
            log_dir = "部署日志"
            os.makedirs(log_dir, exist_ok=True)

            # 生成文件名
            timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            filename = f"log-部署web-{timestamp}.txt"
            filepath = os.path.join(log_dir, filename)

            # 写入日志
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write("=" * 80 + "\n")
                f.write(f"Web版部署日志\n")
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

            logger.info(f"Web部署日志已保存: {filepath}")
            return filepath

        except Exception as e:
            logger.error(f"保存Web部署日志失败: {e}")
            return None

    def save_web_delete_log(self, delete_results: list, success_count: int, failed_count: int) -> str:
        """保存Web删除日志到本地文件"""
        try:
            from datetime import datetime

            # 创建日志目录
            log_dir = "部署日志"
            os.makedirs(log_dir, exist_ok=True)

            # 生成文件名
            timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            filename = f"log-删除web-{timestamp}.txt"
            filepath = os.path.join(log_dir, filename)

            # 写入日志
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write("=" * 80 + "\n")
                f.write(f"Web版删除日志\n")
                f.write(f"删除时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                f.write(f"总计: {len(delete_results)} | 成功: {success_count} | 失败: {failed_count}\n")
                f.write("=" * 80 + "\n\n")

                # 成功列表
                f.write("=" * 80 + "\n")
                f.write(f"✅ 删除成功 ({success_count})\n")
                f.write("=" * 80 + "\n")
                for result in delete_results:
                    if result['success']:
                        f.write(f"用户名: {result['username']}\n")
                        f.write(f"服务器: {result['server']}\n")
                        f.write("-" * 40 + "\n")

                # 失败列表
                f.write("\n")
                f.write("=" * 80 + "\n")
                f.write(f"❌ 删除失败 ({failed_count})\n")
                f.write("=" * 80 + "\n")
                for result in delete_results:
                    if not result['success']:
                        f.write(f"用户名: {result['username']}\n")
                        f.write(f"服务器: {result['server']}\n")
                        f.write(f"错误原因: {result.get('error', '未知错误')}\n")
                        f.write("-" * 40 + "\n")

            logger.info(f"Web删除日志已保存: {filepath}")
            return filepath

        except Exception as e:
            logger.error(f"保存Web删除日志失败: {e}")
            return None

    def update_stats(self):
        """更新统计信息"""
        try:
            stats = self.mode_manager.get_stats()
            stats_text = (
                f"总部署: {stats['total']} | "
                f"API模式: {stats['api_count']} | "
                f"Web模式: {stats['web_count']} "
                f"(有头: {stats['web_headed']}, 无头: {stats['web_headless']})"
            )
            self.stats_label.configure(text=stats_text)
        except Exception as e:
            logger.error(f"更新统计信息失败: {e}")

    def delete_selected_users(self):
        """删除选中的用户（完整删除）"""
        selected_usernames = self.get_selected_usernames()
        if not selected_usernames:
            messagebox.showwarning("提示", "请先选择要删除的用户")
            return

        # 构建确认消息
        confirm_msg = f"确定要删除选中的 {len(selected_usernames)} 个用户吗？\n\n"
        confirm_msg += "将会删除:\n"
        confirm_msg += "【本地文件】\n"
        confirm_msg += "- 用户头文件\n"
        confirm_msg += "- 2FA秘钥文件\n"
        confirm_msg += "- 绑定关系\n"
        confirm_msg += "- 团队关系\n"
        confirm_msg += "- 历史记录（Token、交易量等）\n"
        confirm_msg += "- Web部署模式记录\n\n"
        confirm_msg += "【服务器文件】\n"
        confirm_msg += "- Web QR服务（systemd）\n"
        confirm_msg += "- 浏览器持久化数据\n"
        confirm_msg += "- 用户头文件和2FA秘钥\n"
        confirm_msg += "- 所有日志文件\n\n"
        confirm_msg += "⚠️ 此操作不可恢复！\n\n"
        confirm_msg += f"用户列表:\n" + "\n".join(f"  • {u}" for u in selected_usernames[:10])
        if len(selected_usernames) > 10:
            confirm_msg += f"\n  ... 还有 {len(selected_usernames) - 10} 个"

        if not messagebox.askyesno("确认删除", confirm_msg):
            return

        def delete_thread():
            try:
                self.deploying_in_progress = True
                self.parent.after(0, lambda: self.delete_btn.configure(state="disabled", text="删除中..."))
                self.parent.after(0, lambda: self.deploy_btn.configure(state="disabled"))

                success_count = 0
                failed_count = 0
                delete_results = []  # 收集删除结果

                for i, username in enumerate(selected_usernames):
                    try:
                        # 更新进度
                        progress = i / len(selected_usernames)
                        self.parent.after(0, lambda p=progress: self.deploy_progress.set(p))

                        self.log(f"开始删除用户: {username}")

                        # 获取服务器信息
                        binding = self.config_manager.get_user_binding(username)
                        server_ip = binding.server_info.ip if binding else 'N/A'

                        # 执行删除
                        if self._delete_user_internal(username):
                            success_count += 1
                            self.log(f"✅ [{username}] 删除成功")
                            delete_results.append({
                                'username': username,
                                'server': server_ip,
                                'success': True
                            })
                        else:
                            failed_count += 1
                            self.log(f"❌ [{username}] 删除失败")
                            delete_results.append({
                                'username': username,
                                'server': server_ip,
                                'success': False,
                                'error': '删除操作失败'
                            })

                    except Exception as e:
                        self.log(f"❌ 删除用户 {username} 失败: {e}")
                        failed_count += 1
                        binding = self.config_manager.get_user_binding(username)
                        server_ip = binding.server_info.ip if binding else 'N/A'
                        delete_results.append({
                            'username': username,
                            'server': server_ip,
                            'success': False,
                            'error': str(e)
                        })

                self.parent.after(0, lambda: self.deploy_progress.set(1.0))

                # 生成删除日志文件
                log_file = self.save_web_delete_log(delete_results, success_count, failed_count)

                # 提示信息
                result_msg = f"批量删除完成\n\n"
                result_msg += f"✅ 成功: {success_count}/{len(selected_usernames)}\n"
                if failed_count > 0:
                    result_msg += f"❌ 失败: {failed_count}\n"
                if log_file:
                    result_msg += f"\n📄 日志文件: {log_file}"

                messagebox.showinfo("删除完成", result_msg)

                # 刷新用户列表和统计
                self.parent.after(0, self.refresh_user_list)
                self.parent.after(0, self.update_stats)

            except Exception as e:
                logger.error(f"批量删除失败: {e}")
                messagebox.showerror("错误", f"批量删除失败:\n{e}")

            finally:
                self.deploying_in_progress = False
                self.parent.after(0, lambda: self.delete_btn.configure(state="normal", text="删除选中用户"))
                self.parent.after(0, lambda: self.deploy_btn.configure(state="normal"))
                self.parent.after(0, lambda: self.deploy_progress.set(0))

        thread = threading.Thread(target=delete_thread, daemon=True)
        thread.start()

    def _delete_user_internal(self, username):
        """内部删除方法：执行实际的删除操作"""
        ssh = None
        try:
            username = str(username)

            # 1. 删除服务器上的Web服务和用户文件
            user_binding = self.config_manager.get_user_binding(username)
            if user_binding:
                self.log(f"[{username}] 开始删除服务器 {user_binding.server_info.ip} 上的文件和服务")

                try:
                    # SSH连接
                    ssh = paramiko.SSHClient()
                    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                    ssh.connect(
                        user_binding.server_info.ip,
                        username=user_binding.server_info.ssh_user,
                        password=user_binding.server_info.ssh_password,
                        timeout=15,
                        banner_timeout=10,
                        auth_timeout=10
                    )

                    # 1.1 停止并删除Web QR服务
                    safe_service_name = hashlib.md5(username.encode('utf-8')).hexdigest()[:16]
                    service_name = f"web-qr-service-{safe_service_name}"

                    stop_cmd = f"""
                        systemctl stop {service_name} 2>/dev/null || true
                        systemctl disable {service_name} 2>/dev/null || true
                        rm -f /etc/systemd/system/{service_name}.service
                        systemctl daemon-reload
                    """
                    stdin, stdout, stderr = ssh.exec_command(stop_cmd)
                    stdout.channel.recv_exit_status()
                    self.log(f"[{username}] 已停止并删除Web QR服务")

                    # 1.2 杀掉相关进程
                    kill_cmd = f"pkill -9 -f 'web_qr_server.py.*{username}' 2>/dev/null || true"
                    stdin, stdout, stderr = ssh.exec_command(kill_cmd)
                    stdout.channel.recv_exit_status()

                    # 1.3 删除浏览器持久化数据
                    stdin, stdout, stderr = ssh.exec_command(f"rm -rf /root/.browser_data/{username}")
                    stdout.channel.recv_exit_status()
                    self.log(f"[{username}] 已删除浏览器持久化数据")

                    # 1.4 删除用户头文件（/root/account/）
                    stdin, stdout, stderr = ssh.exec_command(f"rm -f /root/account/{username}.json")
                    stdout.channel.recv_exit_status()

                    # 1.5 删除2FA秘钥文件（Web版本可能在两个位置）
                    stdin, stdout, stderr = ssh.exec_command(f"rm -f /root/{username}_secret.txt /root/2fa_secret_{username}.txt")
                    stdout.channel.recv_exit_status()
                    self.log(f"[{username}] 已删除2FA秘钥文件")

                    # 1.6 删除Web交易日志文件
                    stdin, stdout, stderr = ssh.exec_command(f"rm -f /root/web_trading_{username}_*.log /root/trading_{username}*.log")
                    stdout.channel.recv_exit_status()
                    self.log(f"[{username}] 已删除日志文件")

                    # 1.7 删除Web交易状态和控制文件
                    stdin, stdout, stderr = ssh.exec_command(f"rm -f /root/web_trading_status_{username}.json /root/stop_signal_{username}.flag")
                    stdout.channel.recv_exit_status()
                    self.log(f"[{username}] 已删除Web交易状态文件")

                    # 1.8 删除new_account_headers文件
                    stdin, stdout, stderr = ssh.exec_command(f"rm -f /root/new_account_headers_{username}.txt")
                    stdout.channel.recv_exit_status()
                    self.log(f"[{username}] 已删除headers文件")

                    # 1.9 删除用户头文件（/root/目录下）
                    stdin, stdout, stderr = ssh.exec_command(f"rm -f /root/{username}.json")
                    stdout.channel.recv_exit_status()

                    self.log(f"[{username}] ✅ 服务器上的所有Web相关文件已删除")

                except Exception as e:
                    self.log(f"[{username}] 删除服务器文件时出错: {e}")
                    logger.warning(f"删除服务器文件失败，继续删除本地文件: {e}")
                finally:
                    if ssh:
                        try:
                            ssh.close()
                        except:
                            pass
            else:
                self.log(f"[{username}] 未绑定服务器，跳过服务器文件删除")

            # 2. 删除绑定关系
            if self.config_manager.get_user_binding(username):
                self.config_manager.unbind_user(username)
                self.log(f"[{username}] 已删除绑定关系")

            # 3. 从团队中移除
            from core.team_manager import TeamManager
            team_manager = TeamManager()
            if team_manager.get_member(username):
                team_manager.remove_member(username, reassign_subordinates=False)
                self.log(f"[{username}] 已从团队管理中移除")

            # 4. 清除Web部署模式记录
            if self.mode_manager.is_deployed(username):
                self.mode_manager.clear_mode(username)
                self.log(f"[{username}] 已清除部署模式记录")

            # 5. 删除本地用户文件及所有相关记录
            if self.user_manager.delete_user(username):
                self.log(f"[{username}] ✅ 本地用户文件及记录已删除")
                return True
            else:
                self.log(f"[{username}] ❌ 删除本地用户文件失败")
                return False

        except Exception as e:
            logger.error(f"[{username}] 删除用户失败: {e}")
            self.log(f"[{username}] ❌ 删除失败: {e}")
            return False

    def check_service_status(self):
        """检查选中用户的Web服务状态"""
        selected_usernames = self.get_selected_usernames()
        if not selected_usernames:
            messagebox.showwarning("提示", "请先选择要检查的用户")
            return

        def check_thread():
            try:
                self.log("="*60)
                self.log("开始检查Web服务状态...")
                self.log("="*60)

                bindings = self.config_manager.get_all_bindings()

                for username in selected_usernames:
                    try:
                        binding = bindings.get(username)
                        if not binding:
                            self.log(f"\n[{username}] ⚠️ 未绑定服务器")
                            continue

                        server_config = binding.server_info
                        self.log(f"\n[{username}] 检查服务器: {server_config.ip}")

                        # SSH连接
                        ssh = paramiko.SSHClient()
                        ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                        ssh.connect(
                            server_config.ip,
                            username=server_config.ssh_user,
                            password=server_config.ssh_password,
                            timeout=15
                        )

                        # 检查systemd服务状态
                        safe_service_name = hashlib.md5(username.encode('utf-8')).hexdigest()[:16]
                        service_name = f"web-qr-service-{safe_service_name}"

                        stdin, stdout, stderr = ssh.exec_command(f"systemctl status {service_name}")
                        status_output = stdout.read().decode()

                        if "Active: active (running)" in status_output:
                            self.log(f"  ✅ systemd服务状态: 运行中")
                        elif "Active: inactive" in status_output:
                            self.log(f"  ❌ systemd服务状态: 未运行")
                        elif "could not be found" in status_output:
                            self.log(f"  ❌ systemd服务: 不存在")
                        else:
                            self.log(f"  ⚠️ systemd服务状态: 未知")

                        # 检查进程
                        stdin, stdout, stderr = ssh.exec_command(f"ps aux | grep 'web_qr_server.py.*{username}' | grep -v grep")
                        process_output = stdout.read().decode()
                        if process_output.strip():
                            self.log(f"  ✅ Python进程: 运行中")
                        else:
                            self.log(f"  ❌ Python进程: 未找到")

                        # 检查端口监听
                        stdin, stdout, stderr = ssh.exec_command("netstat -tuln | grep ':5002 '")
                        port_output = stdout.read().decode()
                        if port_output.strip():
                            self.log(f"  ✅ 端口5002: 监听中")
                        else:
                            self.log(f"  ❌ 端口5002: 未监听")

                        # 获取服务日志（最后20行）
                        stdin, stdout, stderr = ssh.exec_command(f"journalctl -u {service_name} -n 20 --no-pager")
                        log_output = stdout.read().decode()
                        if log_output.strip():
                            self.log(f"  📋 服务日志（最后20行）:")
                            for line in log_output.strip().split('\n')[-10:]:  # 只显示最后10行
                                self.log(f"     {line}")
                        else:
                            self.log(f"  ⚠️ 无法获取服务日志")

                        # 检查部署模式记录
                        mode_info = self.mode_manager.get_mode_info(username)
                        if mode_info:
                            self.log(f"  📊 部署模式: {mode_info['mode']}")
                            self.log(f"  📅 部署时间: {mode_info.get('deployed_at', '未知')}")
                        else:
                            self.log(f"  ⚠️ 未找到部署模式记录")

                        # 尝试访问Web服务
                        try:
                            import requests
                            url = f"http://{server_config.ip}:5002/"
                            response = requests.get(url, timeout=5)
                            if response.status_code == 200:
                                self.log(f"  ✅ Web服务访问: 正常 (HTTP 200)")
                            else:
                                self.log(f"  ⚠️ Web服务访问: HTTP {response.status_code}")
                        except Exception as e:
                            self.log(f"  ❌ Web服务访问失败: {e}")

                        ssh.close()

                    except Exception as e:
                        self.log(f"[{username}] ❌ 检查失败: {e}")

                self.log("\n"+"="*60)
                self.log("服务状态检查完成")
                self.log("="*60)

            except Exception as e:
                logger.error(f"检查服务状态失败: {e}")
                self.log(f"❌ 检查失败: {e}")

        thread = threading.Thread(target=check_thread, daemon=True)
        thread.start()

    def update_team_config_only(self):
        """仅更新团队配置文件（team_config.json 和 team_passwords.json）"""
        selected_usernames = self.get_selected_usernames()
        if not selected_usernames:
            messagebox.showwarning("提示", "请先选择要更新配置的用户")
            return

        # 确认对话框
        confirm = messagebox.askyesno(
            "确认更新",
            f"将为以下 {len(selected_usernames)} 个用户更新团队配置文件:\n\n"
            f"{', '.join(selected_usernames[:5])}"
            f"{'...' if len(selected_usernames) > 5 else ''}\n\n"
            "只会上传: team_config.json 和 team_passwords.json"
        )
        if not confirm:
            return

        def update_thread():
            try:
                self.log("="*60)
                self.log("开始更新团队配置文件...")
                self.log("="*60)

                # 要上传的配置文件
                config_files = [
                    ('config/team_config.json', '/root/trading/config/team_config.json'),
                    ('config/team_passwords.json', '/root/trading/config/team_passwords.json'),
                ]

                bindings = self.config_manager.get_all_bindings()
                success_count = 0
                fail_count = 0

                for username in selected_usernames:
                    try:
                        binding = bindings.get(username)
                        if not binding:
                            self.log(f"\n[{username}] ⚠️ 未绑定服务器，跳过")
                            fail_count += 1
                            continue

                        server_config = binding.server_info
                        self.log(f"\n[{username}] 开始上传配置到: {server_config.ip}")

                        # SSH连接
                        ssh = paramiko.SSHClient()
                        ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                        ssh.connect(
                            server_config.ip,
                            username=server_config.ssh_user,
                            password=server_config.ssh_password,
                            timeout=15
                        )

                        sftp = ssh.open_sftp()

                        # 上传每个配置文件
                        for local_path, remote_path in config_files:
                            if not os.path.exists(local_path):
                                self.log(f"  ⚠️ 本地文件不存在: {local_path}")
                                continue

                            try:
                                # 确保远程目录存在
                                remote_dir = os.path.dirname(remote_path)
                                try:
                                    sftp.stat(remote_dir)
                                except FileNotFoundError:
                                    ssh.exec_command(f"mkdir -p {remote_dir}")
                                    time.sleep(0.5)

                                sftp.put(local_path, remote_path)
                                self.log(f"  ✅ 上传成功: {os.path.basename(local_path)}")
                            except Exception as e:
                                self.log(f"  ❌ 上传失败 {os.path.basename(local_path)}: {e}")

                        sftp.close()
                        ssh.close()

                        # 调用reload接口重新加载配置（不需要重启服务）
                        try:
                            import requests

                            # 重新加载团队配置
                            config_reload_url = f"http://{server_config.ip}:5002/api/reload_team_config"
                            config_reload_response = requests.get(config_reload_url, timeout=5)
                            if config_reload_response.status_code == 200:
                                result = config_reload_response.json()
                                if result.get('success'):
                                    self.log(f"  ✅ 团队配置已重新加载")
                                else:
                                    self.log(f"  ⚠️ 团队配置重载失败: {result.get('error')}")
                            else:
                                self.log(f"  ⚠️ 团队配置重载接口返回: {config_reload_response.status_code}")

                            # 重新加载密码配置
                            password_reload_url = f"http://{server_config.ip}:5002/api/reload_passwords"
                            password_reload_response = requests.get(password_reload_url, timeout=5)
                            if password_reload_response.status_code == 200:
                                result = password_reload_response.json()
                                if result.get('success'):
                                    self.log(f"  ✅ 密码配置已重新加载")
                                else:
                                    self.log(f"  ⚠️ 密码配置重载失败: {result.get('error')}")
                            else:
                                self.log(f"  ⚠️ 密码配置重载接口返回: {password_reload_response.status_code}")

                        except Exception as reload_error:
                            self.log(f"  ⚠️ 配置重载失败（可能需要重启服务）: {reload_error}")

                        self.log(f"  ✅ [{username}] 配置文件更新完成")
                        success_count += 1

                    except Exception as e:
                        self.log(f"[{username}] ❌ 更新失败: {e}")
                        fail_count += 1

                self.log("\n"+"="*60)
                self.log(f"团队配置更新完成 - 成功: {success_count}, 失败: {fail_count}")
                self.log("="*60)

                if success_count > 0:
                    messagebox.showinfo("完成", f"成功更新 {success_count} 个用户的团队配置")

            except Exception as e:
                logger.error(f"更新团队配置失败: {e}")
                self.log(f"❌ 更新失败: {e}")
                messagebox.showerror("错误", f"更新团队配置失败:\n{e}")

        thread = threading.Thread(target=update_thread, daemon=True)
        thread.start()

    def cleanup_unused_servers(self):
        """清理未使用的服务器"""
        try:
            # 1. Confirm with user
            confirm = messagebox.askyesno(
                "确认清理",
                "将从 servers.txt 中移除所有未绑定到用户的服务器\n\n"
                "原文件将备份为 servers.txt.backup\n\n"
                "是否继续？"
            )

            if not confirm:
                return

            self.log("="*60)
            self.log("开始清理未使用的服务器...")

            # 2. Get all bound servers
            bindings = self.config_manager.get_all_bindings()
            bound_server_strings = set()

            for username, binding in bindings.items():
                # Use to_string() for comparison (IP:port:user:password)
                server_str = binding.server_info.to_string()
                bound_server_strings.add(server_str)
                self.log(f"  绑定服务器: {username} -> {binding.server_info.ip}")

            self.log(f"\n当前有 {len(bound_server_strings)} 台服务器已绑定到用户")

            # 3. Read all servers from servers.txt
            servers_file = self.config_manager.servers_file

            if not os.path.exists(servers_file):
                messagebox.showerror("错误", f"服务器配置文件不存在: {servers_file}")
                return

            all_servers = []
            with open(servers_file, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith('#'):
                        all_servers.append(line)

            self.log(f"servers.txt 中共有 {len(all_servers)} 台服务器")

            # 4. Filter: keep only bound servers
            used_servers = []
            unused_servers = []

            for server_line in all_servers:
                try:
                    # Parse server to get standardized format
                    server_info = ServerInfo.from_string(server_line)
                    server_str = server_info.to_string()

                    if server_str in bound_server_strings:
                        used_servers.append(server_line)
                    else:
                        unused_servers.append(server_line)
                except ValueError as e:
                    # Invalid format, skip
                    self.log(f"  ⚠️ 跳过无效格式: {server_line}")
                    continue

            removed_count = len(unused_servers)
            kept_count = len(used_servers)

            self.log(f"\n将移除 {removed_count} 台未使用的服务器")
            self.log(f"将保留 {kept_count} 台正在使用的服务器")

            if removed_count > 0:
                self.log("\n未使用的服务器列表:")
                for server in unused_servers[:10]:
                    # Only show IP for security
                    try:
                        server_info = ServerInfo.from_string(server)
                        self.log(f"  - {server_info.ip}")
                    except:
                        self.log(f"  - {server}")
                if len(unused_servers) > 10:
                    self.log(f"  ... 还有 {len(unused_servers) - 10} 台")

            # 5. Backup original file
            import shutil
            backup_file = servers_file + '.backup'
            shutil.copy(servers_file, backup_file)
            self.log(f"\n已备份原文件到: {backup_file}")

            # 6. Write filtered servers
            with open(servers_file, 'w', encoding='utf-8') as f:
                for server in used_servers:
                    f.write(server + '\n')

            self.log(f"✅ 已更新 {servers_file}")

            # 7. Reload servers in config_manager
            self.config_manager.reload_servers()
            self.log("✅ 已重新加载服务器列表")

            # 8. Show results
            self.log("="*60)
            self.log(f"清理完成！移除 {removed_count} 台，保留 {kept_count} 台")
            self.log("="*60)

            messagebox.showinfo(
                "清理完成",
                f"已移除 {removed_count} 台未使用的服务器\n"
                f"保留 {kept_count} 台正在使用的服务器\n\n"
                f"原文件已备份至:\n{backup_file}"
            )

        except Exception as e:
            logger.error(f"清理未使用服务器失败: {e}", exc_info=True)
            self.log(f"❌ 清理失败: {e}")
            messagebox.showerror("错误", f"清理失败:\n{e}")

    # ❌ 已移除：GUI查看页面功能
    # 用户应该直接在网页上查看浏览器页面： http://server_ip:5002/
    # def view_browser_page(self): ...

    # ❌ 已移除以下所有GUI查看页面的方法：
    # - create_browser_viewer_window
    # - refresh_browser_screenshot
    # - toggle_auto_refresh
    # - auto_refresh_loop
    # - open_browser_page
    # - force_refresh_browser
    #
    # 原因：用户应该直接在网页上查看和控制浏览器
    # 访问：http://server_ip:5002/
