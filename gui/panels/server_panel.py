# -*- coding: utf-8 -*-
"""
服务器管理面板
"""
import customtkinter as ctk
from tkinter import messagebox
import tkinter as tk
from tkinter import ttk
import threading
import logging
from typing import List

from core.server_manager import ServerManager, ServerTestResult
from core.config_manager import ConfigManager, ServerInfo

logger = logging.getLogger(__name__)

class ServerPanel:
    """服务器管理面板"""

    def __init__(self, parent, server_manager: ServerManager, config_manager: ConfigManager):
        self.parent = parent
        self.server_manager = server_manager
        self.config_manager = config_manager

        self.testing_in_progress = False

        self.create_widgets()
        self.refresh_server_list()

    def create_widgets(self):
        """创建组件"""
        # 主框架
        self.main_frame = ctk.CTkFrame(self.parent)
        self.main_frame.pack(fill="both", expand=True, padx=5, pady=5)

        # 顶部操作框架
        self.top_frame = ctk.CTkFrame(self.main_frame)
        self.top_frame.pack(fill="x", padx=10, pady=5)

        self.create_top_controls()

        # 服务器列表框架
        self.list_frame = ctk.CTkFrame(self.main_frame)
        self.list_frame.pack(fill="both", expand=True, padx=10, pady=5)

        self.create_server_list()

        # 底部状态框架
        self.bottom_frame = ctk.CTkFrame(self.main_frame)
        self.bottom_frame.pack(fill="x", padx=10, pady=5)

        self.create_bottom_status()

    def create_top_controls(self):
        """创建顶部控制按钮"""
        title_label = ctk.CTkLabel(self.top_frame, text="服务器管理", font=ctk.CTkFont(size=16, weight="bold"))
        title_label.pack(pady=5)

        # 按钮框架
        btn_frame = ctk.CTkFrame(self.top_frame)
        btn_frame.pack(fill="x", pady=5)

        self.refresh_btn = ctk.CTkButton(btn_frame, text="刷新列表", command=self.refresh_server_list)
        self.refresh_btn.pack(side="left", padx=5)

        self.test_selected_btn = ctk.CTkButton(btn_frame, text="测试选中服务器", command=self.test_selected_servers)
        self.test_selected_btn.pack(side="left", padx=5)

        self.test_all_btn = ctk.CTkButton(btn_frame, text="测试所有服务器", command=self.test_all_servers)
        self.test_all_btn.pack(side="left", padx=5)

        self.clear_results_btn = ctk.CTkButton(btn_frame, text="清空测试结果", command=self.clear_test_results)
        self.clear_results_btn.pack(side="left", padx=5)

        # 进度条
        self.progress = ctk.CTkProgressBar(btn_frame)
        self.progress.pack(side="right", padx=5)
        self.progress.set(0)

    def create_server_list(self):
        """创建服务器列表"""
        # 列表标题
        list_title = ctk.CTkLabel(self.list_frame, text="服务器列表 (勾选要测试的服务器)", font=ctk.CTkFont(size=14, weight="bold"))
        list_title.pack(pady=5)

        # 创建Treeview容器
        tree_frame = ctk.CTkFrame(self.list_frame)
        tree_frame.pack(fill="both", expand=True, padx=10, pady=5)

        # 创建Treeview
        columns = ("selected", "server_ip", "ssh_port", "ssh_user", "binding_status", "test_status", "response_time", "error_message")
        self.tree = ttk.Treeview(tree_frame, columns=columns, show="tree headings", height=15)

        # 定义列
        self.tree.heading("#0", text="选择")
        self.tree.heading("selected", text="")
        self.tree.heading("server_ip", text="服务器IP")
        self.tree.heading("ssh_port", text="SSH端口")
        self.tree.heading("ssh_user", text="SSH用户")
        self.tree.heading("binding_status", text="绑定状态")
        self.tree.heading("test_status", text="测试状态")
        self.tree.heading("response_time", text="响应时间")
        self.tree.heading("error_message", text="错误信息")

        # 设置列宽
        self.tree.column("#0", width=50)
        self.tree.column("selected", width=0, stretch=False)
        self.tree.column("server_ip", width=120)
        self.tree.column("ssh_port", width=80)
        self.tree.column("ssh_user", width=80)
        self.tree.column("binding_status", width=100)
        self.tree.column("test_status", width=100)
        self.tree.column("response_time", width=100)
        self.tree.column("error_message", width=200)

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

        # 用于跟踪选中状态
        self.selected_servers = set()

    def create_bottom_status(self):
        """创建底部状态显示"""
        status_title = ctk.CTkLabel(self.bottom_frame, text="服务器统计", font=ctk.CTkFont(size=12, weight="bold"))
        status_title.pack(pady=2)

        self.status_label = ctk.CTkLabel(self.bottom_frame, text="")
        self.status_label.pack(pady=2)

        self.test_status_label = ctk.CTkLabel(self.bottom_frame, text="")
        self.test_status_label.pack(pady=2)

    def on_tree_click(self, event):
        """处理树形控件点击事件"""
        region = self.tree.identify("region", event.x, event.y)
        if region == "tree":
            item = self.tree.identify_row(event.y)
            if item:
                # 切换选中状态
                if item in self.selected_servers:
                    self.selected_servers.remove(item)
                    self.tree.set(item, "selected", "")
                    # 移除复选标记
                    self.tree.item(item, text="☐")
                else:
                    self.selected_servers.add(item)
                    self.tree.set(item, "selected", "✓")
                    # 添加复选标记
                    self.tree.item(item, text="☑")

    def refresh_server_list(self):
        """刷新服务器列表"""
        try:
            # 清空现有数据
            for item in self.tree.get_children():
                self.tree.delete(item)

            self.selected_servers.clear()

            # 获取服务器数据
            servers = self.config_manager.get_all_servers()
            bindings = self.config_manager.get_all_bindings()
            test_results = self.server_manager.get_test_results()

            # 创建绑定服务器映射
            bound_servers = {}
            for username, binding in bindings.items():
                server_key = binding.server_info.to_string()
                bound_servers[server_key] = username

            # 添加服务器数据到列表
            for server in servers:
                server_key = server.to_string()

                # 绑定状态
                if server_key in bound_servers:
                    binding_status = f"已绑定 ({bound_servers[server_key]})"
                else:
                    binding_status = "未绑定"

                # 测试状态
                if server_key in test_results:
                    test_result = test_results[server_key]
                    test_status = "成功" if test_result.success else "失败"
                    response_time = f"{test_result.response_time_ms:.0f}ms" if test_result.success else "-"
                    error_message = test_result.error_message if not test_result.success else ""
                else:
                    test_status = "未测试"
                    response_time = "-"
                    error_message = ""

                # 插入数据
                item = self.tree.insert("", "end", text="☐", values=(
                    "",  # selected
                    server.ip,
                    server.ssh_port,
                    server.ssh_user,
                    binding_status,
                    test_status,
                    response_time,
                    error_message
                ))

            # 更新状态统计
            self.update_status()

            logger.info(f"服务器列表刷新完成，共{len(servers)}台服务器")

        except Exception as e:
            logger.error(f"刷新服务器列表失败: {e}")
            messagebox.showerror("错误", f"刷新服务器列表失败:\n{e}")

    def update_status(self):
        """更新状态统计"""
        try:
            stats = self.config_manager.get_server_stats()
            test_results = self.server_manager.get_test_results()

            # 测试统计
            tested_count = len(test_results)
            success_count = sum(1 for result in test_results.values() if result.success)
            failed_count = tested_count - success_count

            status_text = (
                f"总服务器: {stats['total_servers']} | "
                f"已绑定: {stats['bound_servers']} | "
                f"可用: {stats['available_servers']} | "
                f"已选择: {len(self.selected_servers)}"
            )

            test_status_text = (
                f"已测试: {tested_count} | "
                f"成功: {success_count} | "
                f"失败: {failed_count}"
            )

            self.status_label.configure(text=status_text)
            self.test_status_label.configure(text=test_status_text)

        except Exception as e:
            logger.error(f"更新状态统计失败: {e}")

    def get_selected_servers(self) -> List[ServerInfo]:
        """获取选中的服务器"""
        selected_servers = []
        servers = self.config_manager.get_all_servers()

        for item in self.selected_servers:
            values = self.tree.item(item)["values"]
            server_ip = values[1]  # server_ip列
            ssh_port = values[2]   # ssh_port列

            # 找到对应的服务器
            for server in servers:
                if server.ip == server_ip and server.ssh_port == int(ssh_port):
                    selected_servers.append(server)
                    break

        return selected_servers

    def test_selected_servers(self):
        """测试选中的服务器"""
        if self.testing_in_progress:
            messagebox.showwarning("提示", "测试正在进行中，请等待完成")
            return

        selected_servers = self.get_selected_servers()
        if not selected_servers:
            messagebox.showwarning("提示", "请先选择要测试的服务器")
            return

        self.start_server_test(selected_servers)

    def test_all_servers(self):
        """测试所有服务器"""
        if self.testing_in_progress:
            messagebox.showwarning("提示", "测试正在进行中，请等待完成")
            return

        servers = self.config_manager.get_all_servers()
        if not servers:
            messagebox.showwarning("提示", "没有可测试的服务器")
            return

        if not messagebox.askyesno("确认", f"确定要测试所有 {len(servers)} 台服务器吗？\n\n这可能需要较长时间。"):
            return

        self.start_server_test(servers)

    def start_server_test(self, servers: List[ServerInfo]):
        """开始服务器测试"""
        def test_progress_callback(completed: int, total: int, result: ServerTestResult):
            """测试进度回调"""
            try:
                # 更新进度条
                progress = completed / total
                self.progress.set(progress)

                # 更新状态
                self.test_status_label.configure(text=f"测试进度: {completed}/{total} - 最新: {result}")

                # 刷新列表显示最新结果
                self.refresh_server_list()

            except Exception as e:
                logger.error(f"更新测试进度失败: {e}")

        def test_thread():
            """测试线程"""
            try:
                self.testing_in_progress = True

                # 禁用按钮
                self.test_selected_btn.configure(state="disabled")
                self.test_all_btn.configure(state="disabled")

                # 开始测试
                results = self.server_manager.test_multiple_servers(
                    servers,
                    progress_callback=test_progress_callback
                )

                # 测试完成
                success_count = sum(1 for result in results.values() if result.success)
                messagebox.showinfo("测试完成", f"服务器测试完成\n\n成功: {success_count}/{len(servers)}")

            except Exception as e:
                logger.error(f"服务器测试失败: {e}")
                messagebox.showerror("错误", f"服务器测试失败:\n{e}")

            finally:
                # 恢复按钮状态
                self.testing_in_progress = False
                self.test_selected_btn.configure(state="normal")
                self.test_all_btn.configure(state="normal")
                self.progress.set(0)
                self.refresh_server_list()

        # 启动测试线程
        threading.Thread(target=test_thread, daemon=True).start()

    def clear_test_results(self):
        """清空测试结果"""
        try:
            self.server_manager.clear_test_results()
            self.refresh_server_list()
            messagebox.showinfo("成功", "测试结果已清空")

        except Exception as e:
            logger.error(f"清空测试结果失败: {e}")
            messagebox.showerror("错误", f"清空测试结果失败:\n{e}")