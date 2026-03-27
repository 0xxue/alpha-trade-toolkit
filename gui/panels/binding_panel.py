# -*- coding: utf-8 -*-
"""
绑定关系管理面板
"""
import customtkinter as ctk
from tkinter import messagebox
import tkinter as tk
from tkinter import ttk
import logging

from core.config_manager import ConfigManager
from core.user_manager import UserManager
from core.server_manager import ServerManager

logger = logging.getLogger(__name__)

class BindingPanel:
    """绑定关系管理面板"""

    def __init__(self, parent, config_manager: ConfigManager, user_manager: UserManager, server_manager: ServerManager):
        self.parent = parent
        self.config_manager = config_manager
        self.user_manager = user_manager
        self.server_manager = server_manager

        self.create_widgets()
        self.refresh_binding_list()

    def create_widgets(self):
        """创建组件"""
        # 主框架
        self.main_frame = ctk.CTkFrame(self.parent)
        self.main_frame.pack(fill="both", expand=True, padx=5, pady=5)

        # 顶部操作框架
        self.top_frame = ctk.CTkFrame(self.main_frame)
        self.top_frame.pack(fill="x", padx=10, pady=5)

        self.create_top_controls()

        # 绑定列表框架
        self.list_frame = ctk.CTkFrame(self.main_frame)
        self.list_frame.pack(fill="both", expand=True, padx=10, pady=5)

        self.create_binding_list()

        # 底部操作框架
        self.bottom_frame = ctk.CTkFrame(self.main_frame)
        self.bottom_frame.pack(fill="x", padx=10, pady=5)

        self.create_bottom_controls()

    def create_top_controls(self):
        """创建顶部控制按钮"""
        title_label = ctk.CTkLabel(self.top_frame, text="绑定关系管理", font=ctk.CTkFont(size=16, weight="bold"))
        title_label.pack(pady=5)

        # 按钮框架
        btn_frame = ctk.CTkFrame(self.top_frame)
        btn_frame.pack(fill="x", pady=5)

        self.refresh_btn = ctk.CTkButton(btn_frame, text="刷新列表", command=self.refresh_binding_list)
        self.refresh_btn.pack(side="left", padx=5)

        self.auto_bind_btn = ctk.CTkButton(btn_frame, text="自动绑定未绑定用户", command=self.auto_bind_users)
        self.auto_bind_btn.pack(side="left", padx=5)

        self.unbind_btn = ctk.CTkButton(btn_frame, text="解绑选中用户", command=self.unbind_selected)
        self.unbind_btn.pack(side="left", padx=5)

    def create_binding_list(self):
        """创建绑定列表"""
        # 列表标题
        list_title = ctk.CTkLabel(self.list_frame, text="用户-服务器绑定关系", font=ctk.CTkFont(size=14, weight="bold"))
        list_title.pack(pady=5)

        # 创建Treeview容器
        tree_frame = ctk.CTkFrame(self.list_frame)
        tree_frame.pack(fill="both", expand=True, padx=10, pady=5)

        # 创建Treeview
        columns = ("username", "server_ip", "ssh_port", "ssh_user", "bind_time", "status", "file_exists", "deploy_status")
        self.tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=15)

        # 定义列
        self.tree.heading("username", text="用户名")
        self.tree.heading("server_ip", text="服务器IP")
        self.tree.heading("ssh_port", text="SSH端口")
        self.tree.heading("ssh_user", text="SSH用户")
        self.tree.heading("bind_time", text="绑定时间")
        self.tree.heading("status", text="绑定状态")
        self.tree.heading("file_exists", text="本地文件")
        self.tree.heading("deploy_status", text="部署状态")

        # 设置列宽
        self.tree.column("username", width=120)
        self.tree.column("server_ip", width=120)
        self.tree.column("ssh_port", width=80)
        self.tree.column("ssh_user", width=80)
        self.tree.column("bind_time", width=140)
        self.tree.column("status", width=80)
        self.tree.column("file_exists", width=80)
        self.tree.column("deploy_status", width=100)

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
        # 手动绑定框架
        manual_frame = ctk.CTkFrame(self.bottom_frame)
        manual_frame.pack(fill="x", pady=5)

        manual_title = ctk.CTkLabel(manual_frame, text="手动绑定", font=ctk.CTkFont(size=12, weight="bold"))
        manual_title.pack(pady=2)

        # 手动绑定控件
        bind_controls_frame = ctk.CTkFrame(manual_frame)
        bind_controls_frame.pack(fill="x", padx=10, pady=5)

        # 用户选择
        ctk.CTkLabel(bind_controls_frame, text="用户:").pack(side="left", padx=5)
        self.user_var = tk.StringVar()
        self.user_combo = ctk.CTkComboBox(bind_controls_frame, variable=self.user_var, width=150)
        self.user_combo.pack(side="left", padx=5)

        # 服务器搜索框（改为输入框+搜索）
        ctk.CTkLabel(bind_controls_frame, text="服务器IP:").pack(side="left", padx=5)
        self.server_search_var = tk.StringVar()
        self.server_search_entry = ctk.CTkEntry(
            bind_controls_frame,
            textvariable=self.server_search_var,
            width=200,
            placeholder_text="输入IP搜索 (如: 192.168.1)"
        )
        self.server_search_entry.pack(side="left", padx=5)
        self.server_search_var.trace('w', self.on_server_search)  # 监听输入变化

        # 绑定按钮
        self.manual_bind_btn = ctk.CTkButton(bind_controls_frame, text="绑定", command=self.manual_bind)
        self.manual_bind_btn.pack(side="left", padx=10)

        # 服务器搜索结果列表框架
        self.server_list_frame = ctk.CTkFrame(manual_frame)
        self.server_list_frame.pack(fill="both", expand=True, padx=10, pady=5)

        # 搜索结果标题
        result_title_frame = ctk.CTkFrame(self.server_list_frame)
        result_title_frame.pack(fill="x", pady=2)

        self.server_result_label = ctk.CTkLabel(
            result_title_frame,
            text="💡 提示：输入IP关键词快速搜索服务器",
            font=ctk.CTkFont(size=11)
        )
        self.server_result_label.pack(side="left", padx=5)

        # 创建服务器列表框
        list_container = ctk.CTkFrame(self.server_list_frame)
        list_container.pack(fill="both", expand=True)

        # 使用Listbox显示搜索结果
        self.server_listbox = tk.Listbox(
            list_container,
            height=8,
            font=("Consolas", 10),
            selectmode=tk.SINGLE
        )
        self.server_listbox.pack(side="left", fill="both", expand=True)
        self.server_listbox.bind('<<ListboxSelect>>', self.on_server_select)
        self.server_listbox.bind('<Double-Button-1>', lambda e: self.manual_bind())

        # 添加滚动条
        scrollbar = ctk.CTkScrollbar(list_container, command=self.server_listbox.yview)
        scrollbar.pack(side="right", fill="y")
        self.server_listbox.config(yscrollcommand=scrollbar.set)

        # 存储所有服务器信息
        self.all_servers = []

        # 统计信息
        self.stats_label = ctk.CTkLabel(self.bottom_frame, text="")
        self.stats_label.pack(pady=5)

    def refresh_binding_list(self):
        """刷新绑定列表"""
        try:
            # 清空现有数据
            for item in self.tree.get_children():
                self.tree.delete(item)

            # 获取数据
            bindings = self.config_manager.get_all_bindings()
            users = self.user_manager.get_all_users()

            # 添加绑定数据到列表
            for username, binding in bindings.items():
                # 文件存在状态
                user_info = users.get(username)
                file_exists = "存在" if user_info and user_info.file_exists else "缺失"

                # 部署状态 (简化显示)
                deploy_status = "待部署"  # 可以扩展为实际检查服务器文件状态

                # 插入数据
                self.tree.insert("", "end", values=(
                    username,
                    binding.server_info.ip,
                    binding.server_info.ssh_port,
                    binding.server_info.ssh_user,
                    binding.bind_time,
                    binding.status,
                    file_exists,
                    deploy_status
                ))

            # 更新下拉框选项
            self.update_combo_options()

            # 更新统计信息
            self.update_stats()

            logger.info(f"绑定列表刷新完成，共{len(bindings)}个绑定")

        except Exception as e:
            logger.error(f"刷新绑定列表失败: {e}")
            messagebox.showerror("错误", f"刷新绑定列表失败:\n{e}")

    def update_combo_options(self):
        """更新下拉框选项和服务器列表"""
        try:
            # 获取未绑定的用户
            users = self.user_manager.get_all_users()
            bindings = self.config_manager.get_all_bindings()
            unbound_users = [username for username in users.keys() if username not in bindings]

            # 更新用户下拉框
            self.user_combo.configure(values=unbound_users)
            if unbound_users:
                self.user_var.set(unbound_users[0])
            else:
                self.user_var.set("")

            # 获取可用服务器并存储
            available_servers = self.config_manager.get_available_servers()
            self.all_servers = available_servers

            # 初始显示所有服务器
            self.update_server_list()

        except Exception as e:
            logger.error(f"更新下拉框选项失败: {e}")

    def update_server_list(self, search_text=""):
        """更新服务器列表显示"""
        try:
            # 清空列表
            self.server_listbox.delete(0, tk.END)

            # 过滤服务器
            if search_text:
                filtered_servers = [s for s in self.all_servers if search_text.lower() in s.ip.lower()]
            else:
                filtered_servers = self.all_servers

            # 添加到列表框
            for server in filtered_servers:
                display_text = f"{server.ip:<18} | {server.ssh_user}@{server.ssh_port}"
                self.server_listbox.insert(tk.END, display_text)

            # 更新结果提示
            if search_text:
                self.server_result_label.configure(
                    text=f"🔍 搜索结果: 找到 {len(filtered_servers)} 个匹配的服务器"
                )
            else:
                self.server_result_label.configure(
                    text=f"💡 提示：输入IP关键词快速搜索 (共 {len(self.all_servers)} 台服务器)"
                )

        except Exception as e:
            logger.error(f"更新服务器列表失败: {e}")

    def on_server_search(self, *args):
        """服务器搜索框输入变化时触发"""
        search_text = self.server_search_var.get().strip()
        self.update_server_list(search_text)

    def on_server_select(self, event):
        """服务器列表选择时触发"""
        try:
            selection = self.server_listbox.curselection()
            if selection:
                # 获取选中的文本
                selected_text = self.server_listbox.get(selection[0])
                # 提取IP地址（格式：IP | user@port）
                ip = selected_text.split('|')[0].strip()
                # 更新搜索框
                self.server_search_var.set(ip)
        except Exception as e:
            logger.error(f"服务器选择失败: {e}")

    def update_stats(self):
        """更新统计信息"""
        try:
            users = self.user_manager.get_all_users()
            bindings = self.config_manager.get_all_bindings()
            servers = self.config_manager.get_all_servers()

            bound_users = len(bindings)
            unbound_users = len(users) - bound_users
            available_servers = len(self.config_manager.get_available_servers())

            stats_text = (
                f"总用户: {len(users)} | 已绑定: {bound_users} | 未绑定: {unbound_users} | "
                f"总服务器: {len(servers)} | 可用服务器: {available_servers}"
            )

            self.stats_label.configure(text=stats_text)

        except Exception as e:
            logger.error(f"更新统计信息失败: {e}")

    def auto_bind_users(self):
        """自动绑定未绑定的用户"""
        try:
            users = self.user_manager.get_all_users()
            bindings = self.config_manager.get_all_bindings()
            available_servers = self.config_manager.get_available_servers()

            # 找到未绑定的用户
            unbound_users = [username for username in users.keys() if username not in bindings]

            if not unbound_users:
                messagebox.showinfo("提示", "所有用户都已绑定")
                return

            if len(available_servers) < len(unbound_users):
                if not messagebox.askyesno("确认", f"可用服务器({len(available_servers)})少于未绑定用户({len(unbound_users)})，只能绑定部分用户。是否继续？"):
                    return

            # 执行自动绑定
            success_count = 0
            for i, username in enumerate(unbound_users):
                if i >= len(available_servers):
                    break

                server = available_servers[i]
                if self.config_manager.bind_user_to_server(username, server):
                    success_count += 1

            messagebox.showinfo("绑定完成", f"自动绑定完成\n\n成功绑定: {success_count}/{len(unbound_users)}")
            self.refresh_binding_list()

        except Exception as e:
            logger.error(f"自动绑定失败: {e}")
            messagebox.showerror("错误", f"自动绑定失败:\n{e}")

    def manual_bind(self):
        """手动绑定"""
        try:
            username = self.user_var.get().strip()
            server_ip = self.server_search_var.get().strip()

            if not username:
                messagebox.showwarning("提示", "请选择用户")
                return

            if not server_ip:
                messagebox.showwarning("提示", "请输入或选择服务器IP")
                return

            # 从所有服务器中查找匹配的IP
            matching_server = None
            for server in self.all_servers:
                if server.ip == server_ip:
                    matching_server = server
                    break

            if not matching_server:
                messagebox.showerror("错误", f"未找到IP为 {server_ip} 的服务器")
                return

            # 执行绑定
            if self.config_manager.bind_user_to_server(username, matching_server):
                messagebox.showinfo("成功", f"用户 {username} 绑定到服务器 {matching_server.ip} 成功")
                # 清空搜索框
                self.server_search_var.set("")
                self.update_server_list()
                self.refresh_binding_list()
            else:
                messagebox.showerror("错误", f"绑定失败")

        except Exception as e:
            logger.error(f"手动绑定失败: {e}")
            messagebox.showerror("错误", f"手动绑定失败:\n{e}")

    def unbind_selected(self):
        """解绑选中的用户"""
        try:
            selected = self.tree.selection()
            if not selected:
                messagebox.showwarning("提示", "请先选择要解绑的用户")
                return

            username = self.tree.item(selected[0])["values"][0]

            if not messagebox.askyesno("确认解绑", f"确定要解绑用户 {username} 吗？"):
                return

            if self.config_manager.unbind_user(username):
                messagebox.showinfo("成功", f"用户{username}解绑成功")
                self.refresh_binding_list()
            else:
                messagebox.showerror("错误", f"解绑用户{username}失败")

        except Exception as e:
            logger.error(f"解绑用户失败: {e}")
            messagebox.showerror("错误", f"解绑用户失败:\n{e}")