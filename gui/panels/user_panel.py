# -*- coding: utf-8 -*-
"""
用户管理面板
"""
import customtkinter as ctk
from tkinter import filedialog, messagebox
import tkinter as tk
from tkinter import ttk
import logging
import threading
import os
from typing import Optional

from core.user_manager import UserManager
from core.config_manager import ConfigManager

logger = logging.getLogger(__name__)

class UserPanel:
    """用户管理面板"""

    def __init__(self, parent, user_manager: UserManager, config_manager: ConfigManager):
        self.parent = parent
        self.user_manager = user_manager
        self.config_manager = config_manager

        # 导入team_manager
        from core.team_manager import TeamManager
        self.team_manager = TeamManager()

        # 导入server_manager
        from core.server_manager import ServerManager
        self.server_manager = ServerManager()

        # 筛选相关
        self.user_filter_active = False
        self.filtered_usernames = set()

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

        # 用户列表框架
        self.list_frame = ctk.CTkFrame(self.main_frame)
        self.list_frame.pack(fill="both", expand=True, padx=10, pady=5)

        self.create_user_list()

        # 底部状态框架
        self.bottom_frame = ctk.CTkFrame(self.main_frame)
        self.bottom_frame.pack(fill="x", padx=10, pady=5)

        self.create_bottom_status()

    def create_top_controls(self):
        """创建顶部控制按钮"""
        title_label = ctk.CTkLabel(self.top_frame, text="用户管理", font=ctk.CTkFont(size=16, weight="bold"))
        title_label.pack(pady=5)

        # 按钮框架
        btn_frame = ctk.CTkFrame(self.top_frame)
        btn_frame.pack(fill="x", pady=5)

        self.refresh_btn = ctk.CTkButton(btn_frame, text="刷新列表", command=self.refresh_user_list)
        self.refresh_btn.pack(side="left", padx=5)

        self.add_btn = ctk.CTkButton(btn_frame, text="批量添加用户", command=self.add_users, fg_color="green")
        self.add_btn.pack(side="left", padx=5)

        self.rename_btn = ctk.CTkButton(btn_frame, text="重命名用户", command=self.rename_user)
        self.rename_btn.pack(side="left", padx=5)

        self.delete_btn = ctk.CTkButton(btn_frame, text="删除用户", command=self.delete_user)
        self.delete_btn.pack(side="left", padx=5)

        self.delete_by_ip_btn = ctk.CTkButton(btn_frame, text="批量删除(按IP)", command=self.delete_by_ip_file, fg_color="#e74c3c")
        self.delete_by_ip_btn.pack(side="left", padx=5)

        self.delete_inactive_btn = ctk.CTkButton(btn_frame, text="删除非活跃服务器", command=self.delete_inactive_servers, fg_color="#c0392b")
        self.delete_inactive_btn.pack(side="left", padx=5)

        self.validate_btn = ctk.CTkButton(btn_frame, text="验证文件", command=self.validate_files)
        self.validate_btn.pack(side="left", padx=5)

        # 团队管理按钮
        self.set_superior_btn = ctk.CTkButton(btn_frame, text="设置上级", command=self.set_user_superior, fg_color="purple")
        self.set_superior_btn.pack(side="left", padx=5)

        self.manage_subordinates_btn = ctk.CTkButton(btn_frame, text="管理下级", command=self.manage_user_subordinates, fg_color="blue")
        self.manage_subordinates_btn.pack(side="left", padx=5)

        self.import_select_btn = ctk.CTkButton(btn_frame, text="📄 导入勾选", command=self.import_and_select_users, fg_color="orange")
        self.import_select_btn.pack(side="left", padx=5)

        self.select_all_btn = ctk.CTkButton(btn_frame, text="☑ 全选", command=self.select_all_users, fg_color="#2ecc71")
        self.select_all_btn.pack(side="left", padx=5)

        self.deselect_all_btn = ctk.CTkButton(btn_frame, text="☐ 取消全选", command=self.deselect_all_users, fg_color="#95a5a6")
        self.deselect_all_btn.pack(side="left", padx=5)

    def create_user_list(self):
        """创建用户列表"""
        # 列表标题
        list_title = ctk.CTkLabel(self.list_frame, text="用户列表", font=ctk.CTkFont(size=14, weight="bold"))
        list_title.pack(pady=5)

        # 用户筛选框架
        filter_frame = ctk.CTkFrame(self.list_frame)
        filter_frame.pack(fill="x", padx=10, pady=5)

        ctk.CTkLabel(filter_frame, text="🔍 筛选用户:", font=ctk.CTkFont(size=12, weight="bold")).pack(side="left", padx=5)

        self.user_filter_entry = ctk.CTkEntry(
            filter_frame,
            placeholder_text="输入用户名关键词筛选...",
            width=250,
            font=ctk.CTkFont(size=12)
        )
        self.user_filter_entry.pack(side="left", padx=5)

        # 绑定实时筛选
        self.user_filter_entry.bind("<KeyRelease>", lambda e: self.apply_user_filter())

        self.apply_user_filter_btn = ctk.CTkButton(
            filter_frame,
            text="应用筛选",
            command=self.apply_user_filter,
            width=80,
            font=ctk.CTkFont(size=12)
        )
        self.apply_user_filter_btn.pack(side="left", padx=2)

        self.clear_user_filter_btn = ctk.CTkButton(
            filter_frame,
            text="清除筛选",
            command=self.clear_user_filter,
            width=80,
            font=ctk.CTkFont(size=12),
            fg_color="gray"
        )
        self.clear_user_filter_btn.pack(side="left", padx=2)

        # 显示筛选状态
        self.filter_status_label = ctk.CTkLabel(
            filter_frame,
            text="",
            font=ctk.CTkFont(size=11),
            text_color="gray"
        )
        self.filter_status_label.pack(side="left", padx=10)

        # 创建Treeview容器
        tree_frame = ctk.CTkFrame(self.list_frame)
        tree_frame.pack(fill="both", expand=True, padx=10, pady=5)

        # 用户选中状态字典
        self.user_selected = {}

        # 创建Treeview
        columns = ("selected", "username", "file_exists", "file_size", "binding_status", "server")
        self.tree = ttk.Treeview(tree_frame, columns=columns, show="tree headings", height=15)

        # 定义列
        self.tree.heading("#0", text="选择")
        self.tree.heading("selected", text="")
        self.tree.heading("username", text="用户名")
        self.tree.heading("file_exists", text="文件状态")
        self.tree.heading("file_size", text="文件大小")
        self.tree.heading("binding_status", text="绑定状态")
        self.tree.heading("server", text="绑定服务器")

        # 设置列宽
        self.tree.column("#0", width=50)
        self.tree.column("selected", width=0, stretch=False)
        self.tree.column("username", width=150)
        self.tree.column("file_exists", width=80)
        self.tree.column("file_size", width=100)
        self.tree.column("binding_status", width=100)
        self.tree.column("server", width=200)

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

    def on_tree_click(self, event):
        """处理树形列表点击事件"""
        region = self.tree.identify_region(event.x, event.y)
        if region == "tree":
            item = self.tree.identify_row(event.y)
            if item:
                username = str(self.tree.item(item)["values"][1])  # values[0]是selected，values[1]是username，确保转换为字符串
                # 切换选中状态
                self.user_selected[username] = not self.user_selected.get(username, False)
                # 更新显示
                self.update_tree_item_checkbox(item, username)

    def update_tree_item_checkbox(self, item, username):
        """更新树形列表项的复选框显示"""
        is_selected = self.user_selected.get(username, False)
        checkbox_text = "☑" if is_selected else "☐"
        self.tree.item(item, text=checkbox_text)

    def create_bottom_status(self):
        """创建底部状态显示"""
        status_title = ctk.CTkLabel(self.bottom_frame, text="状态统计", font=ctk.CTkFont(size=12, weight="bold"))
        status_title.pack(pady=2)

        self.status_label = ctk.CTkLabel(self.bottom_frame, text="")
        self.status_label.pack(pady=2)

    def refresh_user_list(self):
        """刷新用户列表"""
        try:
            # 重新加载用户数据
            self.user_manager.reload_users()

            # 清空现有数据
            for item in self.tree.get_children():
                self.tree.delete(item)

            # 获取用户数据
            users = self.user_manager.get_all_users()
            bindings = self.config_manager.get_all_bindings()

            # 确定要显示的用户列表（根据是否启用筛选）
            if self.user_filter_active:
                usernames_to_show = self.filtered_usernames
            else:
                usernames_to_show = users.keys()

            # 添加用户数据到列表(确保所有用户名都作为字符串排序)
            for username in sorted(usernames_to_show, key=str):
                if username not in users:
                    continue

                user_info = users[username]
                # 文件状态
                file_status = "存在" if user_info.file_exists else "缺失"

                # 文件大小
                if user_info.file_exists:
                    if user_info.file_size == 0:
                        file_size = "空文件"
                    elif user_info.file_size > 1024:
                        file_size = f"{user_info.file_size / 1024:.1f} KB"
                    else:
                        file_size = f"{user_info.file_size} B"
                else:
                    file_size = "-"

                # 绑定状态和服务器
                if username in bindings:
                    binding = bindings[username]
                    binding_status = binding.status
                    server_info = f"{binding.server_info.ip}:{binding.server_info.ssh_port}"
                else:
                    binding_status = "未绑定"
                    server_info = "-"

                # 复选框初始化（默认未选中）
                if username not in self.user_selected:
                    self.user_selected[username] = False

                # 插入数据，添加复选框显示
                checkbox_text = "☑" if self.user_selected[username] else "☐"
                item = self.tree.insert("", "end", text=checkbox_text, values=(
                    "",  # selected列（隐藏）
                    username,
                    file_status,
                    file_size,
                    binding_status,
                    server_info
                ))

            # 更新状态统计
            self.update_status()

            # 更新筛选状态显示
            self.update_filter_status()

            logger.info(f"用户列表刷新完成，共{len(users)}个用户")

        except Exception as e:
            logger.error(f"刷新用户列表失败: {e}")
            messagebox.showerror("错误", f"刷新用户列表失败:\n{e}")

    def update_status(self):
        """更新状态统计"""
        try:
            stats = self.user_manager.get_user_stats()
            bindings = self.config_manager.get_all_bindings()

            status_text = (
                f"总用户数: {stats['total_users']} | "
                f"文件存在: {stats['existing_files']} | "
                f"文件缺失: {stats['missing_files']} | "
                f"已绑定: {len(bindings)} | "
                f"未绑定: {stats['total_users'] - len(bindings)}"
            )

            self.status_label.configure(text=status_text)

        except Exception as e:
            logger.error(f"更新状态统计失败: {e}")

    def add_users(self):
        """批量添加用户"""
        # 创建对话框窗口
        dialog = ctk.CTkToplevel(self.parent)
        dialog.title("批量添加用户")
        dialog.geometry("500x400")
        dialog.transient(self.parent)
        dialog.grab_set()

        # 说明文本
        info_label = ctk.CTkLabel(
            dialog,
            text="请输入用户名（每行一个），将自动创建空的头文件",
            font=ctk.CTkFont(size=12)
        )
        info_label.pack(pady=10)

        # 文本框
        text_frame = ctk.CTkFrame(dialog)
        text_frame.pack(fill="both", expand=True, padx=20, pady=10)

        textbox = ctk.CTkTextbox(text_frame, font=ctk.CTkFont(size=12))
        textbox.pack(fill="both", expand=True)
        textbox.insert("1.0", "用户1\n用户2\n用户3")

        # 按钮框架
        btn_frame = ctk.CTkFrame(dialog)
        btn_frame.pack(fill="x", padx=20, pady=10)

        def confirm_add():
            try:
                # 获取输入的用户名列表
                content = textbox.get("1.0", "end-1c")
                usernames = [line.strip() for line in content.split('\n') if line.strip()]

                if not usernames:
                    messagebox.showwarning("提示", "请输入至少一个用户名")
                    return

                # 检查重复
                existing_users = []
                new_users = []

                for username in usernames:
                    if self.user_manager.user_exists(username):
                        existing_users.append(username)
                    else:
                        new_users.append(username)

                # 显示确认信息
                confirm_msg = f"准备添加 {len(new_users)} 个用户"
                if existing_users:
                    confirm_msg += f"\n\n跳过已存在的用户 ({len(existing_users)}个):\n"
                    confirm_msg += "\n".join(existing_users[:5])
                    if len(existing_users) > 5:
                        confirm_msg += f"\n... 还有 {len(existing_users) - 5} 个"

                if not new_users:
                    messagebox.showwarning("提示", "所有用户都已存在")
                    return

                confirm_msg += f"\n\n新增用户:\n" + "\n".join(new_users[:10])
                if len(new_users) > 10:
                    confirm_msg += f"\n... 还有 {len(new_users) - 10} 个"

                if not messagebox.askyesno("确认添加", confirm_msg):
                    return

                # 批量添加用户
                success_count = 0
                failed_users = []

                for username in new_users:
                    if self.user_manager.add_empty_user(username):
                        success_count += 1
                        logger.info(f"添加用户成功: {username}")
                    else:
                        failed_users.append(username)
                        logger.error(f"添加用户失败: {username}")

                # 显示结果
                result_msg = f"✅ 成功添加: {success_count}/{len(new_users)} 个用户"
                if failed_users:
                    result_msg += f"\n\n❌ 失败的用户:\n" + "\n".join(failed_users)

                messagebox.showinfo("添加完成", result_msg)

                # 刷新列表
                self.refresh_user_list()

                # 关闭对话框
                dialog.destroy()

            except Exception as e:
                logger.error(f"批量添加用户失败: {e}")
                messagebox.showerror("错误", f"批量添加用户失败:\n{e}")

        def cancel_add():
            dialog.destroy()

        confirm_btn = ctk.CTkButton(btn_frame, text="确认添加", command=confirm_add, fg_color="green")
        confirm_btn.pack(side="left", padx=5, expand=True, fill="x")

        cancel_btn = ctk.CTkButton(btn_frame, text="取消", command=cancel_add, fg_color="gray")
        cancel_btn.pack(side="right", padx=5, expand=True, fill="x")

    def rename_user(self):
        """重命名用户"""
        try:
            # 获取选中的用户
            selected = self.tree.selection()
            if not selected:
                messagebox.showwarning("提示", "请先选择要重命名的用户")
                return

            old_username = str(self.tree.item(selected[0])["values"][1])  # values[1]是username，确保转换为字符串

            # 输入新用户名
            new_username = ctk.CTkInputDialog(text=f"请输入新用户名 (当前: {old_username}):", title="重命名用户").get_input()
            if not new_username:
                return

            new_username = new_username.strip()
            if not new_username:
                messagebox.showerror("错误", "用户名不能为空")
                return

            if new_username == old_username:
                messagebox.showinfo("提示", "用户名没有改变")
                return

            # 重命名用户（传递config_manager、team_manager和server_manager进行全面更新）
            if self.user_manager.rename_user(old_username, new_username,
                                            config_manager=self.config_manager,
                                            team_manager=self.team_manager,
                                            server_manager=self.server_manager):
                messagebox.showinfo("成功",
                    f"✅ 用户重命名成功: {old_username} -> {new_username}\n\n"
                    f"已自动更新:\n"
                    f"- 本地用户头文件\n"
                    f"- 本地2FA秘钥文件\n"
                    f"- 服务器绑定配置\n"
                    f"- 团队关系配置\n"
                    f"- 服务器用户头文件\n"
                    f"- 服务器2FA秘钥文件\n"
                    f"- 服务器交易状态文件\n"
                    f"- 服务器交易日志文件\n"
                    f"- 已停止旧QR服务\n\n"
                    f"💡 请重新部署该用户以启动新的QR服务")
                self.refresh_user_list()
            else:
                messagebox.showerror("错误", f"重命名用户失败，请查看日志获取详细信息")

        except Exception as e:
            logger.error(f"重命名用户失败: {e}")
            messagebox.showerror("错误", f"重命名用户失败:\n{e}")

    def delete_user(self):
        """删除用户（支持批量并发删除）"""
        try:
            # 获取所有勾选的用户（确保都是字符串类型）
            selected_usernames = [str(username) for username, selected in self.user_selected.items() if selected]

            if not selected_usernames:
                messagebox.showwarning("提示", "请先勾选要删除的用户")
                return

            # 如果只有一个用户，使用单用户删除流程
            if len(selected_usernames) == 1:
                self._delete_single_user(selected_usernames[0])
            else:
                # 批量删除流程
                self._delete_users_batch(selected_usernames)

        except Exception as e:
            logger.error(f"删除用户失败: {e}")
            messagebox.showerror("错误", f"删除用户失败:\n{e}")

    def _delete_single_user(self, username):
        """删除单个用户"""
        try:
            # 确保 username 是字符串类型
            username = str(username)
            logger.info(f"准备删除用户: {username} (类型: {type(username).__name__})")

            # 检查用户是否存在
            if not self.user_manager.user_exists(username):
                logger.error(f"用户 {username} 在用户管理器中不存在")
                messagebox.showerror("错误", f"用户 {username} 不存在\n\n请刷新用户列表后重试")
                return

            # 检查团队关系
            member = self.team_manager.get_member(username)
            warning_msg = f"确定要删除用户 {username} 吗?\n\n将会删除以下内容:"
            warning_msg += "\n\n【本地文件】"
            warning_msg += "\n- 用户头文件"
            warning_msg += "\n- 2FA秘钥文件"
            warning_msg += "\n- Token每日记录"
            warning_msg += "\n- 交易量记录"
            warning_msg += "\n- 每日查询记录（交易量/余额）"
            warning_msg += "\n- 认证记录"
            warning_msg += "\n- 部署日志"

            warning_msg += "\n\n【服务器文件】"
            warning_msg += "\n- 用户头文件"
            warning_msg += "\n- 2FA秘钥文件"
            warning_msg += "\n- 交易日志文件"
            warning_msg += "\n- QR服务（systemd服务将被停止并删除）"

            warning_msg += "\n\n【配置关系】"
            warning_msg += "\n- 服务器绑定关系"
            warning_msg += "\n- 团队关系（上级/下级）"

            if member:
                if member.is_leader:
                    subordinates = self.team_manager.get_subordinates(username)
                    warning_msg += f"\n\n⚠️ 该用户是团队长，有 {len(subordinates)} 个下级"
                    warning_msg += "\n下级的上级关系将被清除"
                if member.superior:
                    warning_msg += f"\n\n该用户的上级是: {member.superior}"

            # 确认删除
            if not messagebox.askyesno("确认删除", warning_msg):
                return

            # 执行删除
            success = self._delete_user_internal(username)

            if success:
                success_msg = f"用户 {username} 已完全删除\n\n已清理:"
                success_msg += "\n✓ 本地文件（头文件、2FA秘钥）"
                success_msg += "\n✓ 所有历史记录（Token、交易量、余额、认证）"
                success_msg += "\n✓ 部署日志"
                success_msg += "\n✓ 服务器文件（头文件、2FA、日志）"
                success_msg += "\n✓ 服务器QR服务（已停止并删除）"
                success_msg += "\n✓ 服务器绑定关系"
                success_msg += "\n✓ 团队关系"
                messagebox.showinfo("删除成功", success_msg)

                # 取消勾选
                self.user_selected[username] = False
                self.refresh_user_list()
            else:
                messagebox.showerror("错误", f"删除用户{username}失败")

        except Exception as e:
            logger.error(f"删除用户失败: {e}")
            messagebox.showerror("错误", f"删除用户失败:\n{e}")

    def _delete_users_batch(self, usernames):
        """批量并发删除多个用户"""
        try:
            # 确认批量删除
            confirm_msg = f"确定要删除以下 {len(usernames)} 个用户吗？\n\n"
            confirm_msg += "\n".join(usernames[:10])
            if len(usernames) > 10:
                confirm_msg += f"\n... 还有 {len(usernames) - 10} 个"

            confirm_msg += "\n\n每个用户将会删除:"
            confirm_msg += "\n✓ 本地文件（头文件、2FA秘钥、记录）"
            confirm_msg += "\n✓ 服务器文件（头文件、2FA、日志、QR服务）"
            confirm_msg += "\n✓ 配置关系（绑定、团队）"

            if not messagebox.askyesno("确认批量删除", confirm_msg):
                return

            # 在后台线程中执行批量删除
            import threading
            threading.Thread(target=self._batch_delete_thread, args=(usernames,), daemon=True).start()

        except Exception as e:
            logger.error(f"批量删除失败: {e}")
            messagebox.showerror("错误", f"批量删除失败:\n{e}")

    def _batch_delete_thread(self, usernames):
        """批量删除的后台线程"""
        from concurrent.futures import ThreadPoolExecutor, as_completed
        import threading

        try:
            # 禁用删除按钮
            self.delete_btn.configure(state="disabled", text="删除中...")

            total = len(usernames)
            completed = 0
            success_count = 0
            failed_users = []

            # 线程锁
            result_lock = threading.Lock()

            logger.info(f"开始并发删除 {total} 个用户...")

            def delete_one_user(username):
                """删除单个用户的任务"""
                try:
                    logger.info(f"[{username}] 开始删除...")
                    success = self._delete_user_internal(username)

                    if success:
                        logger.info(f"[{username}] ✅ 删除成功")
                        return username, True, None
                    else:
                        logger.error(f"[{username}] ❌ 删除失败")
                        return username, False, "删除失败"

                except Exception as e:
                    logger.error(f"[{username}] ❌ 删除异常: {e}")
                    return username, False, str(e)

            # 使用线程池并发删除（最多5个并发）
            with ThreadPoolExecutor(max_workers=5) as executor:
                # 提交所有任务
                future_to_user = {executor.submit(delete_one_user, username): username
                                  for username in usernames}

                # 处理完成的任务
                for future in as_completed(future_to_user):
                    username = future_to_user[future]
                    try:
                        user, success, error = future.result()

                        with result_lock:
                            completed += 1
                            if success:
                                success_count += 1
                                # 取消勾选
                                self.user_selected[username] = False
                            else:
                                failed_users.append((username, error))

                            # 更新进度
                            progress_text = f"删除中... {completed}/{total}"
                            self.delete_btn.configure(text=progress_text)
                            logger.info(f"进度: {completed}/{total}, 成功: {success_count}, 失败: {len(failed_users)}")

                    except Exception as e:
                        logger.error(f"处理删除结果异常: {e}")
                        with result_lock:
                            completed += 1
                            failed_users.append((username, str(e)))

            # 显示结果
            result_msg = f"批量删除完成\n\n✅ 成功: {success_count}/{total} 个用户"

            if failed_users:
                result_msg += f"\n\n❌ 失败: {len(failed_users)} 个用户\n"
                result_msg += "\n".join([f"- {user}: {error}" for user, error in failed_users[:5]])
                if len(failed_users) > 5:
                    result_msg += f"\n... 还有 {len(failed_users) - 5} 个"

            messagebox.showinfo("批量删除完成", result_msg)

            # 刷新列表
            self.refresh_user_list()

            logger.info(f"批量删除完成: {success_count} 成功, {len(failed_users)} 失败")

        except Exception as e:
            logger.error(f"批量删除线程异常: {e}")
            messagebox.showerror("错误", f"批量删除失败:\n{e}")

        finally:
            # 恢复删除按钮
            self.delete_btn.configure(state="normal", text="删除用户")

    def _delete_user_internal(self, username):
        """内部删除方法：执行实际的删除操作"""
        try:
            # 确保 username 是字符串类型
            username = str(username)
            # 1. 删除服务器上的用户文件和QR服务
            user_binding = self.config_manager.get_user_binding(username)
            if user_binding:
                logger.info(f"[{username}] 开始删除服务器 {user_binding.server_info.ip} 上的用户文件和QR服务")

                # 1.1 停止并删除QR服务和Web服务
                import hashlib
                safe_service_name = hashlib.md5(username.encode('utf-8')).hexdigest()[:16]

                # 清理QR服务（API模式）和Web服务（Web模式）
                qr_service_name = f"qr-service-{safe_service_name}"
                web_service_name = f"web-qr-service-{safe_service_name}"

                for service_type, service_name in [("QR", qr_service_name), ("Web", web_service_name)]:
                    # 检查服务是否存在
                    check_cmd = f"systemctl list-units --all | grep -q '{service_name}.service' && echo 'EXISTS' || echo 'NOT_FOUND'"
                    success, output, error = self.server_manager.execute_command(user_binding.server_info, check_cmd)

                    if success and 'EXISTS' in output:
                        # 停止服务
                        stop_cmd = f"systemctl stop {service_name}.service"
                        success, output, error = self.server_manager.execute_command(user_binding.server_info, stop_cmd)
                        if success:
                            logger.info(f"[{username}] ✅ 已停止{service_type}服务: {service_name}.service")
                        else:
                            logger.warning(f"[{username}] ⚠️ 停止{service_type}服务失败: {error if error else output}")

                        # 禁用服务
                        disable_cmd = f"systemctl disable {service_name}.service"
                        success, output, error = self.server_manager.execute_command(user_binding.server_info, disable_cmd)
                        if success:
                            logger.info(f"[{username}] ✅ 已禁用{service_type}服务: {service_name}.service")

                        # 删除服务文件
                        remove_cmd = f"rm -f /etc/systemd/system/{service_name}.service && systemctl daemon-reload"
                        success, output, error = self.server_manager.execute_command(user_binding.server_info, remove_cmd)
                        if success:
                            logger.info(f"[{username}] ✅ 已删除{service_type}服务配置文件: {service_name}.service")
                        else:
                            logger.warning(f"[{username}] ⚠️ 删除{service_type}服务配置文件失败: {error if error else output}")
                    else:
                        logger.debug(f"[{username}] 服务器上未找到{service_type}服务 {service_name}.service")

                # 额外清理Web相关文件
                logger.info(f"[{username}] 清理Web相关文件...")
                cleanup_cmd = f"""
                rm -rf /root/.browser_data/{username}/ /root/.browser_data/*{username}*/ 2>/dev/null || true
                rm -f /root/web_trading_{username}_*.log 2>/dev/null || true
                find /root/磨损记录/ -name "*{username}*" -delete 2>/dev/null || true
                rm -f /root/web_trading_status_{username}.json /root/stop_signal_{username}.flag 2>/dev/null || true
                pkill -9 -f "web_qr_server.py.*{username}" 2>/dev/null || true
                pkill -9 -f "web_trading_agent.py.*{username}" 2>/dev/null || true
                """
                success, output, error = self.server_manager.execute_command(user_binding.server_info, cleanup_cmd)
                if success:
                    logger.info(f"[{username}] ✅ 已清理Web相关文件")
                else:
                    logger.warning(f"[{username}] ⚠️ 清理Web文件部分失败: {error if error else output}")

                # 1.2 删除用户头文件
                self.server_manager.remove_user_file(user_binding.server_info, username, "/root/account")

                # 1.3 删除2FA秘钥文件
                self.server_manager.remove_user_file(user_binding.server_info, f"2fa_secret_{username}", "/root/2fa验证秘钥")

                # 1.4 删除服务器上的日志文件
                self.server_manager.remove_user_file(user_binding.server_info, f"trading_{username}", "/root")

                # 1.5 删除服务器上的用户头文件（在/root目录下）
                self.server_manager.remove_user_file(user_binding.server_info, username, "/root")

                logger.info(f"[{username}] 已删除服务器上的相关文件和QR服务")

            # 2. 解除服务器绑定关系
            if user_binding:
                self.config_manager.unbind_user(username)
                logger.info(f"[{username}] 已解除服务器绑定")

            # 3. 移除团队关系
            member = self.team_manager.get_member(username)
            if member:
                # 如果是团队长，清除所有下级的上级关系
                if member.is_leader:
                    subordinates = self.team_manager.get_subordinates(username)
                    for sub in subordinates:
                        self.team_manager.remove_subordinate(username, sub)
                    logger.info(f"[{username}] 已清除 {len(subordinates)} 个下级关系")

                # 移除该用户
                self.team_manager.remove_member(username, reassign_subordinates=False)
                logger.info(f"[{username}] 已从团队管理中移除")

            # 4. 删除本地用户文件及所有相关记录
            if self.user_manager.delete_user(username):
                logger.info(f"[{username}] ✅ 本地用户文件及记录已删除")
                return True
            else:
                logger.error(f"[{username}] ❌ 删除本地用户文件失败")
                return False

        except Exception as e:
            logger.error(f"[{username}] 删除失败: {e}")
            return False

    def validate_files(self):
        """验证用户文件"""
        try:
            results = self.user_manager.validate_user_files()

            report = []
            report.append(f"文件验证结果:")
            report.append(f"- 有效文件: {len(results['valid'])} 个")
            report.append(f"- 文件缺失: {len(results['missing'])} 个")
            report.append(f"- 文件为空: {len(results['empty'])} 个")
            report.append(f"- 文件异常: {len(results['invalid'])} 个")

            if results['missing']:
                report.append(f"\n缺失文件的用户: {', '.join(results['missing'])}")

            if results['empty']:
                report.append(f"\n空文件的用户: {', '.join(results['empty'])}")

            if results['invalid']:
                report.append(f"\n异常文件的用户: {', '.join(results['invalid'])}")

            messagebox.showinfo("文件验证结果", "\n".join(report))

        except Exception as e:
            logger.error(f"验证用户文件失败: {e}")
            messagebox.showerror("错误", f"验证用户文件失败:\n{e}")

    def set_user_superior(self):
        """设置用户的上级"""
        try:
            # 获取选中的用户
            selection = self.tree.selection()
            if not selection:
                messagebox.showwarning("提示", "请先选择一个用户")
                return

            selected_user = str(self.tree.item(selection[0])['values'][1])  # values[1]是username，确保转换为字符串

            # 弹出对话框选择上级
            dialog = ctk.CTkToplevel(self.parent)
            dialog.title(f"为 {selected_user} 设置上级")
            dialog.geometry("400x500")
            dialog.transient(self.parent)
            dialog.grab_set()

            # 标题
            title_label = ctk.CTkLabel(dialog, text=f"为 {selected_user} 设置上级",
                                      font=ctk.CTkFont(size=16, weight="bold"))
            title_label.pack(pady=10)

            # 提示
            tip_label = ctk.CTkLabel(dialog, text="选择该用户的上级（团队长）：",
                                   font=ctk.CTkFont(size=12))
            tip_label.pack(pady=5)

            # 用户列表框架
            list_frame = ctk.CTkFrame(dialog)
            list_frame.pack(fill="both", expand=True, padx=10, pady=10)

            # 创建滚动列表
            scrollbar = ctk.CTkScrollbar(list_frame)
            scrollbar.pack(side="right", fill="y")

            # 使用Listbox
            import tkinter
            user_listbox = tkinter.Listbox(list_frame, yscrollcommand=scrollbar.set,
                                          font=("Arial", 12), height=15)
            user_listbox.pack(side="left", fill="both", expand=True)
            scrollbar.configure(command=user_listbox.yview)

            # 填充用户列表（排除自己和会造成循环的用户）
            all_users = sorted(self.user_manager.get_all_users().keys())
            valid_users = []
            for username in all_users:
                if username == selected_user:
                    continue
                # 检查是否会造成循环
                if not self.team_manager._would_create_cycle(selected_user, username):
                    valid_users.append(username)
                    user_listbox.insert("end", username)

            # 显示当前上级
            current_superior = self.team_manager.get_superior(selected_user)
            if current_superior:
                status_label = ctk.CTkLabel(dialog, text=f"当前上级: {current_superior}",
                                          font=ctk.CTkFont(size=12), text_color="green")
                status_label.pack(pady=5)

            # 按钮框架
            btn_frame = ctk.CTkFrame(dialog)
            btn_frame.pack(fill="x", padx=10, pady=10)

            def confirm_set():
                selection = user_listbox.curselection()
                if not selection:
                    messagebox.showwarning("提示", "请选择一个上级")
                    return

                superior_username = valid_users[selection[0]]

                # 设置上级
                if self.team_manager.set_superior(selected_user, superior_username):
                    messagebox.showinfo("成功", f"已将 {selected_user} 的上级设置为 {superior_username}")
                    dialog.destroy()
                    self.refresh_user_list()
                else:
                    messagebox.showerror("失败", "设置上级失败")

            def remove_superior():
                if current_superior:
                    if self.team_manager.remove_superior(selected_user):
                        messagebox.showinfo("成功", f"已移除 {selected_user} 的上级")
                        dialog.destroy()
                        self.refresh_user_list()
                    else:
                        messagebox.showerror("失败", "移除上级失败")
                else:
                    messagebox.showinfo("提示", "该用户没有上级")

            confirm_btn = ctk.CTkButton(btn_frame, text="确认设置", command=confirm_set,
                                       fg_color="green")
            confirm_btn.pack(side="left", padx=5, expand=True)

            if current_superior:
                remove_btn = ctk.CTkButton(btn_frame, text="移除上级", command=remove_superior,
                                         fg_color="red")
                remove_btn.pack(side="left", padx=5, expand=True)

            cancel_btn = ctk.CTkButton(btn_frame, text="取消", command=dialog.destroy)
            cancel_btn.pack(side="left", padx=5, expand=True)

        except Exception as e:
            logger.error(f"设置上级失败: {e}")
            messagebox.showerror("错误", f"设置上级失败:\n{e}")

    def manage_user_subordinates(self):
        """管理用户的下级"""
        try:
            # 获取选中的用户
            selection = self.tree.selection()
            if not selection:
                messagebox.showwarning("提示", "请先选择一个用户")
                return

            selected_user = str(self.tree.item(selection[0])['values'][1])  # values[1]是username，确保转换为字符串

            # 获取当前下级列表
            current_subordinates = self.team_manager.get_subordinates(selected_user)

            # 弹出对话框管理下级
            dialog = ctk.CTkToplevel(self.parent)
            dialog.title(f"管理 {selected_user} 的下级")
            dialog.geometry("800x700")
            dialog.transient(self.parent)
            dialog.grab_set()

            # 标题
            title_label = ctk.CTkLabel(dialog, text=f"管理 {selected_user} 的下级",
                                      font=ctk.CTkFont(size=16, weight="bold"))
            title_label.pack(pady=10)

            # 统计信息
            stats = self.team_manager.get_stats(selected_user)
            stats_label = ctk.CTkLabel(dialog,
                                      text=f"直属下级: {stats['direct_subordinates']} | 团队总人数: {stats['total_subordinates']}",
                                      font=ctk.CTkFont(size=12))
            stats_label.pack(pady=5)

            # 超级团队长设置
            super_frame = ctk.CTkFrame(dialog)
            super_frame.pack(fill="x", padx=10, pady=5)

            member = self.team_manager.get_member(selected_user)
            is_super = member.is_super_leader if member else False

            super_var = ctk.BooleanVar(value=is_super)

            def toggle_super_leader():
                """切换超级团队长状态"""
                new_status = super_var.get()
                if self.team_manager.set_super_leader(selected_user, new_status):
                    status_text = "超级团队长" if new_status else "普通团队长"
                    messagebox.showinfo("成功", f"{selected_user} 已设为 {status_text}")
                else:
                    messagebox.showerror("失败", "设置失败")
                    super_var.set(not new_status)  # 恢复原状态

            super_checkbox = ctk.CTkCheckBox(
                super_frame,
                text="⭐ 超级团队长（可查看所有层级下级）",
                variable=super_var,
                command=toggle_super_leader,
                font=ctk.CTkFont(size=12, weight="bold"),
                fg_color="#f59e0b",
                hover_color="#d97706"
            )
            super_checkbox.pack(side="left", padx=10)

            info_label = ctk.CTkLabel(
                super_frame,
                text="普通团队长只能看直接下级",
                font=ctk.CTkFont(size=10),
                text_color="gray"
            )
            info_label.pack(side="left", padx=5)

            # 分为两栏：当前下级 和 可添加用户
            content_frame = ctk.CTkFrame(dialog)
            content_frame.pack(fill="both", expand=True, padx=10, pady=10)

            # 左侧：当前下级
            left_frame = ctk.CTkFrame(content_frame)
            left_frame.pack(side="left", fill="both", expand=True, padx=5)

            left_label = ctk.CTkLabel(left_frame, text="当前下级:",
                                    font=ctk.CTkFont(size=14, weight="bold"))
            left_label.pack(pady=5)

            import tkinter
            current_listbox = tkinter.Listbox(left_frame, font=("Arial", 11), height=20, selectmode=tkinter.MULTIPLE)
            current_listbox.pack(fill="both", expand=True, padx=5, pady=5)

            for sub in current_subordinates:
                # 显示是否也是团队长
                if self.team_manager.is_leader(sub):
                    current_listbox.insert("end", f"{sub} 👑")
                else:
                    current_listbox.insert("end", sub)

            # 右侧：可添加的用户
            right_frame = ctk.CTkFrame(content_frame)
            right_frame.pack(side="right", fill="both", expand=True, padx=5)

            right_label = ctk.CTkLabel(right_frame, text="可添加用户:",
                                      font=ctk.CTkFont(size=14, weight="bold"))
            right_label.pack(pady=5)

            # 添加筛选框
            filter_frame = ctk.CTkFrame(right_frame)
            filter_frame.pack(fill="x", padx=5, pady=5)

            filter_label = ctk.CTkLabel(filter_frame, text="🔍", font=ctk.CTkFont(size=14))
            filter_label.pack(side="left", padx=2)

            filter_entry = ctk.CTkEntry(filter_frame, placeholder_text="输入关键词...", width=150)
            filter_entry.pack(side="left", padx=5)

            # 应用筛选按钮
            apply_filter_btn = ctk.CTkButton(filter_frame, text="应用", width=60,
                                            command=lambda: update_available_list(filter_entry.get().strip()))
            apply_filter_btn.pack(side="left", padx=2)

            # 清除筛选按钮
            clear_filter_btn = ctk.CTkButton(filter_frame, text="清除", width=60,
                                            fg_color="gray",
                                            command=lambda: [filter_entry.delete(0, 'end'), update_available_list("")])
            clear_filter_btn.pack(side="left", padx=2)

            available_listbox = tkinter.Listbox(right_frame, font=("Arial", 11), height=20, selectmode=tkinter.MULTIPLE)
            available_listbox.pack(fill="both", expand=True, padx=5, pady=5)

            # 填充可添加的用户（排除自己、已是下级的、会造成循环的）
            all_users = sorted(self.user_manager.get_all_users().keys())
            available_users = []
            for username in all_users:
                if username == selected_user:
                    continue
                if username in current_subordinates:
                    continue
                if not self.team_manager._would_create_cycle(selected_user, username):
                    available_users.append(username)

            # 保存选中的用户（用于筛选后恢复选择）
            selected_users_set = set()

            # 筛选和显示函数
            def update_available_list(keyword=""):
                # 保存当前选中的用户
                current_selection = available_listbox.curselection()
                for idx in current_selection:
                    selected_users_set.add(available_listbox.get(idx))

                # 清空并重新填充
                available_listbox.delete(0, "end")
                keyword = keyword.lower()

                for username in available_users:
                    if keyword == "" or keyword in username.lower():
                        available_listbox.insert("end", username)

                # 恢复选中状态
                for idx in range(available_listbox.size()):
                    username = available_listbox.get(idx)
                    if username in selected_users_set:
                        available_listbox.selection_set(idx)

            # 初始显示所有用户
            update_available_list()

            # 绑定回车键触发筛选
            filter_entry.bind("<Return>", lambda e: update_available_list(filter_entry.get().strip()))

            # 按钮框架
            btn_frame = ctk.CTkFrame(dialog)
            btn_frame.pack(fill="x", padx=10, pady=10)

            def add_subordinate():
                selection = available_listbox.curselection()
                if not selection:
                    messagebox.showwarning("提示", "请从右侧选择要添加的用户")
                    return

                # 批量添加（从listbox中获取实际的用户名）
                success_count = 0
                fail_count = 0
                for index in selection:
                    sub_username = available_listbox.get(index)  # 直接从listbox获取用户名
                    if self.team_manager.add_subordinate(selected_user, sub_username):
                        success_count += 1
                    else:
                        fail_count += 1

                # 显示结果
                result_msg = f"成功添加 {success_count} 个下级"
                if fail_count > 0:
                    result_msg += f"\n失败 {fail_count} 个"

                messagebox.showinfo("添加完成", result_msg)
                dialog.destroy()
                self.manage_user_subordinates()  # 重新打开对话框

            def remove_subordinate():
                selection = current_listbox.curselection()
                if not selection:
                    messagebox.showwarning("提示", "请从左侧选择要移除的下级")
                    return

                # 获取选中的用户名
                selected_subs = [current_subordinates[i] for i in selection]

                # 确认
                if len(selected_subs) == 1:
                    confirm_msg = f"确定要移除 {selected_subs[0]} 吗？"
                else:
                    confirm_msg = f"确定要移除以下 {len(selected_subs)} 个下级吗？\n\n" + "\n".join(selected_subs)

                if messagebox.askyesno("确认", confirm_msg):
                    # 批量移除
                    success_count = 0
                    fail_count = 0
                    for sub_username in selected_subs:
                        if self.team_manager.remove_subordinate(selected_user, sub_username):
                            success_count += 1
                        else:
                            fail_count += 1

                    # 显示结果
                    result_msg = f"成功移除 {success_count} 个下级"
                    if fail_count > 0:
                        result_msg += f"\n失败 {fail_count} 个"

                    messagebox.showinfo("移除完成", result_msg)
                    dialog.destroy()
                    self.manage_user_subordinates()  # 重新打开对话框

            def import_subordinates_from_url():
                """从URL文件导入下级"""
                try:
                    # 打开文件选择对话框
                    import os
                    file_path = filedialog.askopenfilename(
                        title="选择下级URL列表文件",
                        initialdir=os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "用户导入"),
                        filetypes=[
                            ("文本文件", "*.txt"),
                            ("所有文件", "*.*")
                        ]
                    )

                    if not file_path:
                        return

                    # 读取文件并提取IP
                    server_ips = []
                    with open(file_path, 'r', encoding='utf-8') as f:
                        for line in f:
                            line = line.strip()
                            if not line:
                                continue

                            # 从URL中提取IP
                            # 格式: http://YOUR_SERVER_IP:5001
                            import re
                            ip_match = re.search(r'(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})', line)
                            if ip_match:
                                server_ips.append(ip_match.group(1))

                    if not server_ips:
                        messagebox.showwarning("提示", "未找到有效的服务器IP地址")
                        return

                    logger.info(f"从文件中读取到 {len(server_ips)} 个服务器IP")

                    # 获取所有用户绑定
                    bindings = self.config_manager.get_all_bindings()

                    # 建立IP到用户名的映射
                    ip_to_users = {}
                    for username, binding in bindings.items():
                        server_ip = binding.server_info.ip
                        if server_ip not in ip_to_users:
                            ip_to_users[server_ip] = []
                        ip_to_users[server_ip].append(username)

                    # 找到匹配的用户
                    matched_users = set()
                    for ip in server_ips:
                        if ip in ip_to_users:
                            matched_users.update(ip_to_users[ip])

                    if not matched_users:
                        messagebox.showwarning("提示", f"导入的 {len(server_ips)} 个服务器IP未找到匹配的用户绑定")
                        return

                    # 排除已经是下级的用户
                    new_subordinates = matched_users - set(current_subordinates)

                    # 排除会造成循环的用户
                    valid_new_subordinates = []
                    for username in new_subordinates:
                        if username != selected_user and not self.team_manager._would_create_cycle(selected_user, username):
                            valid_new_subordinates.append(username)

                    if not valid_new_subordinates:
                        messagebox.showwarning("提示", "没有可添加的新下级用户")
                        return

                    # 确认添加
                    confirm_msg = f"从URL文件匹配到 {len(matched_users)} 个用户\n"
                    confirm_msg += f"其中 {len(new_subordinates)} 个不是现有下级\n"
                    confirm_msg += f"可添加 {len(valid_new_subordinates)} 个用户为 {selected_user} 的下级\n\n"
                    confirm_msg += "确认要批量添加吗？"

                    if not messagebox.askyesno("确认导入", confirm_msg):
                        return

                    # 批量添加
                    success_count = 0
                    fail_count = 0
                    for sub_username in valid_new_subordinates:
                        if self.team_manager.add_subordinate(selected_user, sub_username):
                            success_count += 1
                            logger.info(f"添加下级成功: {selected_user} -> {sub_username}")
                        else:
                            fail_count += 1
                            logger.error(f"添加下级失败: {selected_user} -> {sub_username}")

                    # 显示结果
                    result_msg = f"✅ 成功添加: {success_count} 个下级"
                    if fail_count > 0:
                        result_msg += f"\n❌ 失败: {fail_count} 个"

                    messagebox.showinfo("导入完成", result_msg)

                    logger.info(f"导入下级完成: {success_count} 成功, {fail_count} 失败")

                    # 关闭对话框并重新打开
                    dialog.destroy()
                    self.manage_user_subordinates()

                except Exception as e:
                    logger.error(f"导入下级失败: {e}")
                    messagebox.showerror("错误", f"导入下级失败: {str(e)}")

            add_btn = ctk.CTkButton(btn_frame, text="→ 添加为下级", command=add_subordinate,
                                   fg_color="green", width=150)
            add_btn.pack(side="left", padx=5)

            import_btn = ctk.CTkButton(btn_frame, text="📄 导入URL下级", command=import_subordinates_from_url,
                                      fg_color="#FF6B6B", width=150)
            import_btn.pack(side="left", padx=5)

            if current_subordinates:
                remove_btn = ctk.CTkButton(btn_frame, text="← 移除下级", command=remove_subordinate,
                                         fg_color="red", width=150)
                remove_btn.pack(side="left", padx=5)

            close_btn = ctk.CTkButton(btn_frame, text="关闭", command=dialog.destroy, width=100)
            close_btn.pack(side="right", padx=5)

        except Exception as e:
            logger.error(f"管理下级失败: {e}")
            messagebox.showerror("错误", f"管理下级失败:\n{e}")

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
            matched_users = {
                username for username in users.keys()
                if keyword in username.lower()
            }

            # 添加已勾选的用户（即使不匹配关键词也要显示）
            selected_users = {username for username, selected in self.user_selected.items() if selected}
            self.filtered_usernames = matched_users | selected_users

            # 激活筛选
            self.user_filter_active = True

            # 刷新显示
            self.refresh_user_list()

            logger.info(f"用户筛选: 关键词'{keyword}', 匹配 {len(matched_users)} 个，已选 {len(selected_users)} 个，总显示 {len(self.filtered_usernames)} 个用户")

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
            self.refresh_user_list()

            logger.info("已清除用户筛选")

        except Exception as e:
            logger.error(f"清除用户筛选失败: {e}")

    def update_filter_status(self):
        """更新筛选状态显示"""
        try:
            if self.user_filter_active:
                total_users = len(self.user_manager.get_all_users())
                filtered_count = len(self.filtered_usernames)
                self.filter_status_label.configure(
                    text=f"已筛选: {filtered_count}/{total_users} 个用户",
                    text_color="#1f6aa5"
                )
            else:
                self.filter_status_label.configure(text="", text_color="gray")

        except Exception as e:
            logger.error(f"更新筛选状态失败: {e}")

    def import_and_select_users(self):
        """从文件导入用户名并自动勾选"""
        try:
            # 打开文件选择对话框
            import os
            file_path = filedialog.askopenfilename(
                title="选择用户名列表文件",
                initialdir=os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "客户分类"),
                filetypes=[
                    ("文本文件", "*.txt"),
                    ("所有文件", "*.*")
                ]
            )

            if not file_path:
                return

            # 读取文件中的用户名
            usernames = []
            with open(file_path, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line:
                        usernames.append(line)

            if not usernames:
                messagebox.showwarning("提示", "文件中没有找到用户名")
                return

            logger.info(f"从文件中读取到 {len(usernames)} 个用户名")

            # 获取所有存在的用户
            all_users = self.user_manager.get_all_users()

            # 找到匹配的用户
            matched_users = []
            not_found_users = []

            for username in usernames:
                if username in all_users:
                    matched_users.append(username)
                else:
                    not_found_users.append(username)

            if not matched_users:
                messagebox.showwarning("提示", f"文件中的 {len(usernames)} 个用户名都不存在于系统中")
                return

            # 自动勾选匹配的用户
            for username in matched_users:
                self.user_selected[username] = True

            # 刷新显示
            self.refresh_user_list()

            # 显示结果
            result_msg = f"✅ 成功勾选: {len(matched_users)} 个用户"
            if not_found_users:
                result_msg += f"\n\n⚠️ 未找到以下 {len(not_found_users)} 个用户:\n"
                result_msg += "\n".join(not_found_users[:10])
                if len(not_found_users) > 10:
                    result_msg += f"\n... 还有 {len(not_found_users) - 10} 个"

            messagebox.showinfo("导入完成", result_msg)

            # 详细日志输出
            logger.info(f"导入勾选完成: {len(matched_users)} 成功, {len(not_found_users)} 未找到")

            # 如果有未找到的用户，在日志中详细列出
            if not_found_users:
                logger.warning(f"⚠️ 未找到的用户列表 (共{len(not_found_users)}个):")
                for i, username in enumerate(not_found_users, 1):
                    logger.warning(f"  {i}. {username}")

        except Exception as e:
            logger.error(f"导入勾选失败: {e}")
            messagebox.showerror("错误", f"导入勾选失败:\n{e}")

    def select_all_users(self):
        """全选当前显示的用户"""
        try:
            # 确定要选择的用户列表（根据是否启用筛选）
            if self.user_filter_active:
                users_to_select = self.filtered_usernames
            else:
                all_users = self.user_manager.get_all_users()
                users_to_select = all_users.keys()

            # 全部设为选中
            selected_count = 0
            for username in users_to_select:
                self.user_selected[username] = True
                selected_count += 1

            # 刷新显示
            self.refresh_user_list()

            logger.info(f"✅ 全选完成: 已选中 {selected_count} 个用户")

        except Exception as e:
            logger.error(f"全选用户失败: {e}")
            messagebox.showerror("错误", f"全选用户失败:\n{e}")

    def deselect_all_users(self):
        """取消全选当前显示的用户"""
        try:
            # 确定要取消选择的用户列表（根据是否启用筛选）
            if self.user_filter_active:
                users_to_deselect = self.filtered_usernames
            else:
                all_users = self.user_manager.get_all_users()
                users_to_deselect = all_users.keys()

            # 全部设为未选中
            deselected_count = 0
            for username in users_to_deselect:
                self.user_selected[username] = False
                deselected_count += 1

            # 刷新显示
            self.refresh_user_list()

            logger.info(f"✅ 取消全选完成: 已取消 {deselected_count} 个用户的选中状态")

        except Exception as e:
            logger.error(f"取消全选用户失败: {e}")
            messagebox.showerror("错误", f"取消全选用户失败:\n{e}")

    def delete_by_ip_file(self):
        """导入IP文件并批量删除对应的用户和服务器"""
        try:
            # 打开文件选择对话框，默认路径为客户分类目录
            default_dir = os.path.join(os.getcwd(), "客户分类")
            file_path = filedialog.askopenfilename(
                title="选择要删除的IP列表文件",
                initialdir=default_dir,
                filetypes=[
                    ("文本文件", "*.txt"),
                    ("所有文件", "*.*")
                ]
            )

            if not file_path:
                return

            # 读取IP列表
            server_ips = []
            with open(file_path, 'r', encoding='utf-8') as f:
                for line in f:
                    ip = line.strip()
                    if ip and not ip.startswith('#'):  # 跳过空行和注释
                        server_ips.append(ip)

            if not server_ips:
                messagebox.showwarning("提示", "文件中没有有效的IP地址")
                return

            logger.info(f"从文件中读取到 {len(server_ips)} 个IP地址")

            # 分析这些IP对应的用户和服务器
            all_bindings = self.config_manager.get_all_bindings()

            # 找到需要删除的用户和服务器
            users_to_delete = []  # 绑定了用户的服务器
            servers_to_delete = []  # 未绑定用户的服务器（仅删除服务器配置）

            for ip in server_ips:
                # 查找绑定到这个IP的用户
                bound_users = [username for username, binding in all_bindings.items()
                              if binding.server_info.ip == ip]

                if bound_users:
                    # 服务器有绑定用户
                    for username in bound_users:
                        users_to_delete.append({
                            'username': username,
                            'server_ip': ip
                        })
                else:
                    # 服务器没有绑定用户，只删除服务器配置
                    servers_to_delete.append(ip)

            # 显示确认对话框
            confirm_msg = f"从文件中读取到 {len(server_ips)} 个IP地址\n\n"
            confirm_msg += f"⚠️ 注意：这些服务器已下线，将只删除本地内容\n\n"
            confirm_msg += f"将执行以下操作:\n\n"

            if users_to_delete:
                confirm_msg += f"✓ 删除 {len(users_to_delete)} 个用户的本地内容:\n"
                confirm_msg += f"  - 本地用户文件和头文件\n"
                confirm_msg += f"  - 团队关系和服务器绑定\n"
                confirm_msg += f"  - 历史记录（Token、交易量、余额等）\n\n"
                confirm_msg += f"  涉及用户（前10个）:\n"
                # 只显示前10个
                for i, user_info in enumerate(users_to_delete[:10]):
                    confirm_msg += f"  • {user_info['username']} (原服务器: {user_info['server_ip']})\n"
                if len(users_to_delete) > 10:
                    confirm_msg += f"  ... 还有 {len(users_to_delete) - 10} 个用户\n"

            if servers_to_delete:
                confirm_msg += f"\n✓ 删除 {len(servers_to_delete)} 个未绑定用户的服务器配置:\n"
                # 只显示前10个
                for i, ip in enumerate(servers_to_delete[:10]):
                    confirm_msg += f"  • {ip}\n"
                if len(servers_to_delete) > 10:
                    confirm_msg += f"  ... 还有 {len(servers_to_delete) - 10} 个服务器\n"

            if not users_to_delete and not servers_to_delete:
                messagebox.showinfo("提示", "这些IP地址没有对应的用户或服务器配置，无需删除")
                return

            confirm_msg += f"\n⚠️ 此操作不可恢复！是否继续？\n"
            confirm_msg += f"💡 提示：不会连接到服务器，仅清理本地数据"

            if not messagebox.askyesno("确认批量删除", confirm_msg):
                return

            # 执行删除操作
            threading.Thread(target=self._delete_by_ip_thread,
                           args=(users_to_delete, servers_to_delete),
                           daemon=True).start()

        except Exception as e:
            logger.error(f"导入IP文件失败: {e}")
            messagebox.showerror("错误", f"导入IP文件失败:\n{e}")

    def _delete_user_local_only(self, username):
        """仅删除本地用户内容（用于服务器已下线的情况）"""
        try:
            # 确保 username 是字符串类型
            username = str(username)
            logger.info(f"[{username}] 开始删除本地内容（跳过服务器操作）")

            # 1. 解除服务器绑定关系
            user_binding = self.config_manager.get_user_binding(username)
            if user_binding:
                self.config_manager.unbind_user(username)
                logger.info(f"[{username}] 已解除服务器绑定")

            # 2. 移除团队关系
            member = self.team_manager.get_member(username)
            if member:
                # 如果是团队长，清除所有下级的上级关系
                if member.is_leader:
                    subordinates = self.team_manager.get_subordinates(username)
                    for sub in subordinates:
                        self.team_manager.remove_subordinate(username, sub)
                    logger.info(f"[{username}] 已清除 {len(subordinates)} 个下级关系")

                # 移除该用户
                self.team_manager.remove_member(username, reassign_subordinates=False)
                logger.info(f"[{username}] 已从团队管理中移除")

            # 3. 删除本地用户文件及所有相关记录
            if self.user_manager.delete_user(username):
                logger.info(f"[{username}] ✅ 本地用户文件及记录已删除")
                return True
            else:
                logger.error(f"[{username}] ❌ 删除本地用户文件失败")
                return False

        except Exception as e:
            logger.error(f"[{username}] 删除本地内容失败: {e}")
            return False

    def _delete_by_ip_thread(self, users_to_delete, servers_to_delete):
        """后台线程执行批量删除"""
        try:
            import time

            deleted_users = []
            failed_users = []
            deleted_servers = []
            failed_servers = []

            # 禁用删除按钮
            self.delete_by_ip_btn.configure(state="disabled")

            # 1. 先删除用户（仅删除本地内容，因为服务器已下线）
            logger.info(f"开始删除 {len(users_to_delete)} 个用户的本地内容...")
            for user_info in users_to_delete:
                username = user_info['username']
                logger.info(f"正在删除用户本地内容: {username} (原服务器: {user_info['server_ip']} 已下线)")

                try:
                    success = self._delete_user_local_only(username)
                    if success:
                        deleted_users.append(username)
                        logger.info(f"✅ 用户 {username} 本地内容删除成功")
                    else:
                        failed_users.append(username)
                        logger.error(f"❌ 用户 {username} 本地内容删除失败")
                except Exception as e:
                    failed_users.append(username)
                    logger.error(f"❌ 用户 {username} 删除异常: {e}")

                time.sleep(0.05)  # 避免并发问题

            # 2. 删除未绑定用户的服务器配置
            logger.info(f"开始删除 {len(servers_to_delete)} 个未绑定用户的服务器...")
            for server_ip in servers_to_delete:
                logger.info(f"正在删除服务器配置: {server_ip}")

                try:
                    # 从服务器配置中删除
                    success = self.config_manager.remove_server_by_ip(server_ip)
                    if success:
                        deleted_servers.append(server_ip)
                        logger.info(f"✅ 服务器 {server_ip} 配置删除成功")
                    else:
                        failed_servers.append(server_ip)
                        logger.error(f"❌ 服务器 {server_ip} 配置删除失败")
                except Exception as e:
                    failed_servers.append(server_ip)
                    logger.error(f"❌ 服务器 {server_ip} 配置删除异常: {e}")

            # 刷新用户列表
            self.refresh_user_list()

            # 显示结果
            result_msg = "批量删除完成！\n\n"

            if deleted_users:
                result_msg += f"✅ 成功删除用户: {len(deleted_users)} 个\n"
            if failed_users:
                result_msg += f"❌ 删除失败用户: {len(failed_users)} 个\n"
                result_msg += f"   {', '.join(failed_users[:10])}\n"
                if len(failed_users) > 10:
                    result_msg += f"   ... 还有 {len(failed_users) - 10} 个\n"

            result_msg += "\n"

            if deleted_servers:
                result_msg += f"✅ 成功删除服务器配置: {len(deleted_servers)} 个\n"
            if failed_servers:
                result_msg += f"❌ 删除失败服务器: {len(failed_servers)} 个\n"
                result_msg += f"   {', '.join(failed_servers[:10])}\n"
                if len(failed_servers) > 10:
                    result_msg += f"   ... 还有 {len(failed_servers) - 10} 个\n"

            messagebox.showinfo("批量删除结果", result_msg)

            logger.info(f"批量删除完成 - 用户: 成功{len(deleted_users)}/失败{len(failed_users)}, "
                       f"服务器: 成功{len(deleted_servers)}/失败{len(failed_servers)}")

        except Exception as e:
            logger.error(f"批量删除执行失败: {e}")
            messagebox.showerror("错误", f"批量删除执行失败:\n{e}")

        finally:
            # 恢复删除按钮
            self.delete_by_ip_btn.configure(state="normal")

    def delete_inactive_servers(self):
        """删除非活跃服务器（保留qr_urls-目前正在使用.txt中的服务器）"""
        try:
            # 读取活跃服务器列表
            active_file = os.path.join(os.getcwd(), "导出qr", "qr_urls-目前正在使用.txt")

            if not os.path.exists(active_file):
                messagebox.showerror("错误", f"未找到活跃服务器列表文件:\n{active_file}")
                return

            # 提取活跃服务器IP
            active_ips = set()
            with open(active_file, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line and 'http://' in line:
                        # 格式：用户名-http://IP:5001
                        try:
                            url_part = line.split('-http://')[1] if '-http://' in line else line.split('http://')[1]
                            ip = url_part.split(':')[0]
                            active_ips.add(ip)
                        except:
                            continue

            if not active_ips:
                messagebox.showwarning("提示", "活跃服务器列表为空，无法执行删除操作")
                return

            logger.info(f"从活跃列表中读取到 {len(active_ips)} 个活跃服务器")

            # 获取所有绑定的服务器IP
            all_bindings = self.config_manager.get_all_bindings()
            all_server_ips = set()

            # 从绑定中获取所有服务器IP
            for username, binding in all_bindings.items():
                all_server_ips.add(binding.server_info.ip)

            # 从服务器列表中获取所有服务器IP
            for server in self.config_manager.available_servers:
                all_server_ips.add(server.ip)

            # 计算需要删除的服务器（不在活跃列表中的）
            inactive_ips = all_server_ips - active_ips

            if not inactive_ips:
                messagebox.showinfo("提示", "没有需要删除的非活跃服务器")
                return

            # 分析需要删除的用户和服务器
            users_to_delete = []
            servers_to_delete = []

            for ip in inactive_ips:
                # 查找绑定到这个IP的用户
                bound_users = [username for username, binding in all_bindings.items()
                              if binding.server_info.ip == ip]

                if bound_users:
                    for username in bound_users:
                        users_to_delete.append({
                            'username': username,
                            'server_ip': ip
                        })
                else:
                    servers_to_delete.append(ip)

            # 显示确认对话框
            confirm_msg = f"活跃服务器数量: {len(active_ips)} 台\n"
            confirm_msg += f"总服务器数量: {len(all_server_ips)} 台\n"
            confirm_msg += f"非活跃服务器: {len(inactive_ips)} 台\n\n"
            confirm_msg += f"⚠️ 将删除以下非活跃服务器的本地内容:\n\n"

            if users_to_delete:
                confirm_msg += f"✓ 删除 {len(users_to_delete)} 个用户的本地内容:\n"
                # 显示前15个
                for i, user_info in enumerate(users_to_delete[:15]):
                    confirm_msg += f"  • {user_info['username']} (服务器: {user_info['server_ip']})\n"
                if len(users_to_delete) > 15:
                    confirm_msg += f"  ... 还有 {len(users_to_delete) - 15} 个用户\n"

            if servers_to_delete:
                confirm_msg += f"\n✓ 删除 {len(servers_to_delete)} 个未绑定用户的服务器配置:\n"
                # 显示前10个
                for i, ip in enumerate(servers_to_delete[:10]):
                    confirm_msg += f"  • {ip}\n"
                if len(servers_to_delete) > 10:
                    confirm_msg += f"  ... 还有 {len(servers_to_delete) - 10} 个服务器\n"

            confirm_msg += f"\n⚠️ 此操作不可恢复！是否继续？\n"
            confirm_msg += f"💡 提示：将保留活跃列表中的 {len(active_ips)} 台服务器"

            if not messagebox.askyesno("确认删除非活跃服务器", confirm_msg):
                return

            # 执行删除操作
            threading.Thread(target=self._delete_inactive_thread,
                           args=(users_to_delete, servers_to_delete, len(active_ips), len(inactive_ips)),
                           daemon=True).start()

        except Exception as e:
            logger.error(f"删除非活跃服务器失败: {e}")
            messagebox.showerror("错误", f"删除非活跃服务器失败:\n{e}")

    def _delete_inactive_thread(self, users_to_delete, servers_to_delete, active_count, inactive_count):
        """后台线程执行删除非活跃服务器"""
        try:
            import time
            from datetime import datetime

            deleted_users = []
            failed_users = []
            deleted_servers = []
            failed_servers = []

            # 准备删除日志
            deletion_log = {
                'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                'operation': '删除非活跃服务器',
                'active_servers_count': active_count,
                'inactive_servers_count': inactive_count,
                'deleted_users': [],
                'failed_users': [],
                'deleted_servers': [],
                'failed_servers': []
            }

            # 禁用删除按钮
            self.delete_inactive_btn.configure(state="disabled")

            # 1. 删除用户（仅删除本地内容）
            logger.info(f"开始删除 {len(users_to_delete)} 个非活跃服务器上的用户...")
            for user_info in users_to_delete:
                username = user_info['username']
                server_ip = user_info['server_ip']
                logger.info(f"正在删除用户本地内容: {username} (非活跃服务器: {server_ip})")

                try:
                    success = self._delete_user_local_only(username)
                    if success:
                        deleted_users.append(username)
                        deletion_log['deleted_users'].append({
                            'username': username,
                            'server_ip': server_ip,
                            'deleted_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                        })
                        logger.info(f"✅ 用户 {username} 本地内容删除成功")
                    else:
                        failed_users.append(username)
                        deletion_log['failed_users'].append({
                            'username': username,
                            'server_ip': server_ip,
                            'reason': '删除失败'
                        })
                        logger.error(f"❌ 用户 {username} 本地内容删除失败")
                except Exception as e:
                    failed_users.append(username)
                    deletion_log['failed_users'].append({
                        'username': username,
                        'server_ip': server_ip,
                        'reason': str(e)
                    })
                    logger.error(f"❌ 用户 {username} 删除异常: {e}")

                time.sleep(0.05)

            # 2. 删除未绑定用户的服务器配置
            logger.info(f"开始删除 {len(servers_to_delete)} 个未绑定用户的非活跃服务器...")
            for server_ip in servers_to_delete:
                logger.info(f"正在删除服务器配置: {server_ip}")

                try:
                    success = self.config_manager.remove_server_by_ip(server_ip)
                    if success:
                        deleted_servers.append(server_ip)
                        deletion_log['deleted_servers'].append({
                            'server_ip': server_ip,
                            'deleted_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                        })
                        logger.info(f"✅ 服务器 {server_ip} 配置删除成功")
                    else:
                        failed_servers.append(server_ip)
                        deletion_log['failed_servers'].append({
                            'server_ip': server_ip,
                            'reason': '删除失败'
                        })
                        logger.error(f"❌ 服务器 {server_ip} 配置删除失败")
                except Exception as e:
                    failed_servers.append(server_ip)
                    deletion_log['failed_servers'].append({
                        'server_ip': server_ip,
                        'reason': str(e)
                    })
                    logger.error(f"❌ 服务器 {server_ip} 配置删除异常: {e}")

            # 刷新用户列表
            self.refresh_user_list()

            # 添加统计信息到日志
            deletion_log['summary'] = {
                'total_deleted_users': len(deleted_users),
                'total_failed_users': len(failed_users),
                'total_deleted_servers': len(deleted_servers),
                'total_failed_servers': len(failed_servers)
            }

            # 保存删除日志
            log_saved = False
            log_file_path = ""
            try:
                import json

                # 创建删除日志目录
                log_dir = os.path.join(os.getcwd(), "删除记录")
                os.makedirs(log_dir, exist_ok=True)

                # 生成日志文件名
                timestamp_str = datetime.now().strftime('%Y%m%d_%H%M%S')
                log_file_path = os.path.join(log_dir, f"删除非活跃服务器_{timestamp_str}.json")

                # 保存JSON格式日志
                with open(log_file_path, 'w', encoding='utf-8') as f:
                    json.dump(deletion_log, f, ensure_ascii=False, indent=2)

                logger.info(f"删除日志已保存到: {log_file_path}")
                log_saved = True

                # 同时保存一份文本格式的摘要
                txt_log_path = os.path.join(log_dir, f"删除非活跃服务器_{timestamp_str}.txt")
                with open(txt_log_path, 'w', encoding='utf-8') as f:
                    f.write(f"删除非活跃服务器日志\n")
                    f.write(f"{'='*60}\n\n")
                    f.write(f"删除时间: {deletion_log['timestamp']}\n")
                    f.write(f"保留活跃服务器: {active_count} 台\n")
                    f.write(f"删除非活跃服务器: {inactive_count} 台\n\n")

                    f.write(f"{'='*60}\n")
                    f.write(f"已删除用户 ({len(deleted_users)} 个):\n")
                    f.write(f"{'='*60}\n")
                    for user_info in deletion_log['deleted_users']:
                        f.write(f"  • {user_info['username']} (服务器: {user_info['server_ip']}) - {user_info['deleted_at']}\n")

                    if deletion_log['failed_users']:
                        f.write(f"\n{'='*60}\n")
                        f.write(f"删除失败用户 ({len(failed_users)} 个):\n")
                        f.write(f"{'='*60}\n")
                        for user_info in deletion_log['failed_users']:
                            f.write(f"  • {user_info['username']} (服务器: {user_info['server_ip']}) - 失败原因: {user_info['reason']}\n")

                    if deletion_log['deleted_servers']:
                        f.write(f"\n{'='*60}\n")
                        f.write(f"已删除服务器配置 ({len(deleted_servers)} 个):\n")
                        f.write(f"{'='*60}\n")
                        for server_info in deletion_log['deleted_servers']:
                            f.write(f"  • {server_info['server_ip']} - {server_info['deleted_at']}\n")

                    if deletion_log['failed_servers']:
                        f.write(f"\n{'='*60}\n")
                        f.write(f"删除失败服务器 ({len(failed_servers)} 个):\n")
                        f.write(f"{'='*60}\n")
                        for server_info in deletion_log['failed_servers']:
                            f.write(f"  • {server_info['server_ip']} - 失败原因: {server_info['reason']}\n")

                logger.info(f"文本日志已保存到: {txt_log_path}")

            except Exception as log_error:
                logger.error(f"保存删除日志失败: {log_error}")

            # 显示结果
            result_msg = "删除非活跃服务器完成！\n\n"
            result_msg += f"📊 统计信息:\n"
            result_msg += f"  • 保留活跃服务器: {active_count} 台\n"
            result_msg += f"  • 删除非活跃服务器: {inactive_count} 台\n\n"

            if deleted_users:
                result_msg += f"✅ 成功删除用户: {len(deleted_users)} 个\n"
            if failed_users:
                result_msg += f"❌ 删除失败用户: {len(failed_users)} 个\n"
                result_msg += f"   {', '.join(failed_users[:10])}\n"
                if len(failed_users) > 10:
                    result_msg += f"   ... 还有 {len(failed_users) - 10} 个\n"

            result_msg += "\n"

            if deleted_servers:
                result_msg += f"✅ 成功删除服务器配置: {len(deleted_servers)} 个\n"
            if failed_servers:
                result_msg += f"❌ 删除失败服务器: {len(failed_servers)} 个\n"
                result_msg += f"   {', '.join(failed_servers[:10])}\n"
                if len(failed_servers) > 10:
                    result_msg += f"   ... 还有 {len(failed_servers) - 10} 个\n"

            if log_saved:
                result_msg += f"\n📄 删除日志已保存到:\n{log_file_path}"

            messagebox.showinfo("删除非活跃服务器结果", result_msg)

            logger.info(f"删除非活跃服务器完成 - 保留: {active_count}台, 删除: {inactive_count}台, "
                       f"用户: 成功{len(deleted_users)}/失败{len(failed_users)}, "
                       f"服务器: 成功{len(deleted_servers)}/失败{len(failed_servers)}")

        except Exception as e:
            logger.error(f"删除非活跃服务器执行失败: {e}")
            messagebox.showerror("错误", f"删除非活跃服务器执行失败:\n{e}")

        finally:
            # 恢复删除按钮
            self.delete_inactive_btn.configure(state="normal")