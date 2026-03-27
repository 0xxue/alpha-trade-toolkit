# -*- coding: utf-8 -*-
"""
团队密码管理面板 - 管理团队长的专属密码
"""
import customtkinter as ctk
from tkinter import messagebox, ttk
import logging
import json
import hashlib
import secrets
from pathlib import Path
from typing import Dict

logger = logging.getLogger(__name__)

class TeamPasswordPanel(ctk.CTkFrame):
    """团队密码管理面板"""

    def __init__(self, parent, config_manager, user_manager, server_manager):
        super().__init__(parent)
        self.config_manager = config_manager
        self.user_manager = user_manager
        self.server_manager = server_manager

        self.passwords_file = Path("config/team_passwords.json")
        self.team_config_file = Path("config/team_config.json")

        self.team_passwords = {}
        self.team_config = {}

        # 加载配置
        self.load_configs()

        # 创建UI
        self.create_widgets()

        # 加载数据
        self.refresh_list()

        logger.info("团队密码管理面板初始化完成")

    def load_configs(self):
        """加载团队配置和密码配置"""
        try:
            # 加载团队配置
            if self.team_config_file.exists():
                with open(self.team_config_file, 'r', encoding='utf-8') as f:
                    self.team_config = json.load(f)

            # 加载密码配置
            if self.passwords_file.exists():
                with open(self.passwords_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self.team_passwords = data.get('passwords', {})

            logger.info(f"加载配置完成 - 团队长: {len(self.team_passwords)}")
        except Exception as e:
            logger.error(f"加载配置失败: {e}")
            messagebox.showerror("错误", f"加载配置失败:\n{e}")

    def save_passwords(self):
        """保存密码配置"""
        try:
            output = {
                'version': '1.0',
                'description': '团队长密码配置文件 - 每个团队长访问其团队管理页面时需要输入专属密码',
                'passwords': self.team_passwords
            }

            with open(self.passwords_file, 'w', encoding='utf-8') as f:
                json.dump(output, f, ensure_ascii=False, indent=2)

            logger.info("密码配置保存成功")
            return True
        except Exception as e:
            logger.error(f"保存密码配置失败: {e}")
            messagebox.showerror("错误", f"保存密码配置失败:\n{e}")
            return False

    def create_widgets(self):
        """创建界面组件"""
        self.pack(fill="both", expand=True, padx=10, pady=10)

        # 标题区域
        title_frame = ctk.CTkFrame(self)
        title_frame.pack(fill="x", pady=(0, 10))

        title_label = ctk.CTkLabel(
            title_frame,
            text="团队长密码管理",
            font=ctk.CTkFont(size=20, weight="bold")
        )
        title_label.pack(side="left", padx=10, pady=10)

        # 操作按钮区域
        btn_frame = ctk.CTkFrame(self)
        btn_frame.pack(fill="x", pady=(0, 10))

        ctk.CTkButton(
            btn_frame,
            text="🔄 刷新列表",
            command=self.refresh_list,
            width=120
        ).pack(side="left", padx=5, pady=5)

        ctk.CTkButton(
            btn_frame,
            text="➕ 随机生成密码",
            command=self.generate_password_for_selected,
            width=140,
            fg_color="green"
        ).pack(side="left", padx=5, pady=5)

        ctk.CTkButton(
            btn_frame,
            text="✏️ 手动设置密码",
            command=self.set_custom_password,
            width=140,
            fg_color="#2E8B57"
        ).pack(side="left", padx=5, pady=5)

        ctk.CTkButton(
            btn_frame,
            text="🔑 批量设置统一密码",
            command=self.batch_set_uniform_password,
            width=160,
            fg_color="#FF6347"
        ).pack(side="left", padx=5, pady=5)

        ctk.CTkButton(
            btn_frame,
            text="👁️ 查看密码",
            command=self.view_password,
            width=120,
            fg_color="blue"
        ).pack(side="left", padx=5, pady=5)

        ctk.CTkButton(
            btn_frame,
            text="📋 复制密码",
            command=self.copy_password,
            width=120,
            fg_color="purple"
        ).pack(side="left", padx=5, pady=5)

        ctk.CTkButton(
            btn_frame,
            text="✅ 启用密码验证",
            command=self.enable_password_requirement,
            width=140,
            fg_color="#228B22"
        ).pack(side="left", padx=5, pady=5)

        ctk.CTkButton(
            btn_frame,
            text="❌ 禁用密码验证",
            command=self.disable_password_requirement,
            width=140,
            fg_color="#DC143C"
        ).pack(side="left", padx=5, pady=5)

        ctk.CTkButton(
            btn_frame,
            text="🔄 批量生成所有密码",
            command=self.generate_all_passwords,
            width=160,
            fg_color="orange"
        ).pack(side="left", padx=5, pady=5)

        ctk.CTkButton(
            btn_frame,
            text="📤 上传到选中用户的服务器",
            command=self.upload_to_selected_servers,
            width=200,
            fg_color="red"
        ).pack(side="left", padx=5, pady=5)

        ctk.CTkButton(
            btn_frame,
            text="📤 上传到所有服务器",
            command=self.upload_passwords_to_servers,
            width=160,
            fg_color="#8B0000"
        ).pack(side="left", padx=5, pady=5)

        ctk.CTkButton(
            btn_frame,
            text="📄 导出团队长URL",
            command=self.export_team_leader_urls,
            width=150,
            fg_color="#4682B4"
        ).pack(side="left", padx=5, pady=5)

        # 统计信息
        self.stats_label = ctk.CTkLabel(
            btn_frame,
            text="",
            font=ctk.CTkFont(size=12)
        )
        self.stats_label.pack(side="right", padx=10)

        # 列表区域
        list_frame = ctk.CTkFrame(self)
        list_frame.pack(fill="both", expand=True)

        # 全选按钮
        select_frame = ctk.CTkFrame(list_frame)
        select_frame.pack(fill="x", padx=5, pady=5)

        self.select_all_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            select_frame,
            text="全选/取消全选",
            variable=self.select_all_var,
            command=self.toggle_select_all
        ).pack(side="left", padx=5)

        ctk.CTkLabel(
            select_frame,
            text="(双击行可查看密码)",
            font=ctk.CTkFont(size=12),
            text_color="gray"
        ).pack(side="left", padx=20)

        # 创建Treeview
        columns = ("选择", "用户名", "是否超级团队长", "下级数量", "是否需要密码", "密码状态", "密码(明文)")

        self.tree = ttk.Treeview(list_frame, columns=columns, show='tree headings', height=20)

        # 设置列标题
        self.tree.heading("#0", text="")
        for col in columns:
            self.tree.heading(col, text=col)

        # 设置列宽
        self.tree.column("#0", width=30, stretch=False)
        self.tree.column("选择", width=60)
        self.tree.column("用户名", width=150)
        self.tree.column("是否超级团队长", width=120)
        self.tree.column("下级数量", width=100)
        self.tree.column("是否需要密码", width=120)
        self.tree.column("密码状态", width=100)
        self.tree.column("密码(明文)", width=200)

        # 用于存储每行的选中状态
        self.row_checkboxes = {}

        # 滚动条
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)

        # 布局
        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # 绑定双击事件查看密码
        self.tree.bind('<Double-Button-1>', lambda e: self.view_password())

        # 绑定单击事件切换选中状态
        self.tree.bind('<Button-1>', self.on_tree_click)

    def refresh_list(self):
        """刷新团队长列表"""
        try:
            # 重新加载配置
            self.load_configs()

            # 清空列表
            for item in self.tree.get_children():
                self.tree.delete(item)
            self.row_checkboxes.clear()

            # 获取所有团队长
            team_leaders = []
            members = self.team_config.get('members', {})

            for username, info in members.items():
                subordinates = info.get('subordinates', [])
                if subordinates and len(subordinates) > 0:
                    is_super = info.get('is_super_leader', False)
                    has_password = username in self.team_passwords

                    team_leaders.append({
                        'username': username,
                        'is_super': is_super,
                        'sub_count': len(subordinates),
                        'has_password': has_password
                    })

            # 排序：超级团队长优先
            team_leaders.sort(key=lambda x: (not x['is_super'], x['username']))

            # 添加到列表
            for leader in team_leaders:
                username = leader['username']
                is_super_text = "✅ 是" if leader['is_super'] else "否"

                # 检查是否需要密码验证（默认为True）
                password_required = True
                if leader['has_password']:
                    password_required = self.team_passwords[username].get('password_required', True)

                password_required_text = "✅ 需要" if password_required else "❌ 不需要"
                password_status = "✅ 已设置" if leader['has_password'] else "❌ 未设置"

                # 获取明文密码（仅显示前3位和后3位，中间用*代替）
                password_display = ""
                if leader['has_password']:
                    plain_pw = self.team_passwords[username].get('password_plain', '')
                    if plain_pw:
                        if len(plain_pw) > 6:
                            password_display = f"{plain_pw[:3]}{'*' * (len(plain_pw) - 6)}{plain_pw[-3:]}"
                        else:
                            password_display = '*' * len(plain_pw)
                    else:
                        password_display = "[仅哈希]"

                # 默认选中
                check_mark = "☑" if self.select_all_var.get() else "☐"

                item_id = self.tree.insert('', 'end', values=(
                    check_mark,
                    username,
                    is_super_text,
                    leader['sub_count'],
                    password_required_text,
                    password_status,
                    password_display
                ))

                # 存储选中状态
                self.row_checkboxes[item_id] = self.select_all_var.get()

            # 更新统计信息
            total_leaders = len(team_leaders)
            with_password = sum(1 for l in team_leaders if l['has_password'])
            self.stats_label.configure(
                text=f"团队长总数: {total_leaders} | 已设置密码: {with_password} | 未设置: {total_leaders - with_password}"
            )

            logger.info(f"刷新列表完成 - {total_leaders} 个团队长")

        except Exception as e:
            logger.error(f"刷新列表失败: {e}")
            messagebox.showerror("错误", f"刷新列表失败:\n{e}")

    def toggle_select_all(self):
        """全选/取消全选"""
        select_all = self.select_all_var.get()

        for item_id in self.tree.get_children():
            # 更新复选框状态
            self.row_checkboxes[item_id] = select_all
            values = list(self.tree.item(item_id)['values'])
            values[0] = "☑" if select_all else "☐"
            self.tree.item(item_id, values=values)

    def on_tree_click(self, event):
        """处理树形列表点击事件"""
        # 获取点击的区域
        region = self.tree.identify_region(event.x, event.y)
        if region != "cell":
            return

        # 获取点击的列
        column = self.tree.identify_column(event.x)
        if column != "#1":  # 只处理第一列（选择列）的点击
            return

        # 获取点击的行
        item_id = self.tree.identify_row(event.y)
        if not item_id:
            return

        # 切换选中状态
        current_state = self.row_checkboxes.get(item_id, False)
        new_state = not current_state
        self.row_checkboxes[item_id] = new_state

        # 更新显示
        values = list(self.tree.item(item_id)['values'])
        values[0] = "☑" if new_state else "☐"
        self.tree.item(item_id, values=values)

    def get_selected_usernames(self):
        """获取选中的用户名列表"""
        selected = []
        for item_id in self.tree.get_children():
            if self.row_checkboxes.get(item_id, False):
                values = self.tree.item(item_id)['values']
                username = values[1]  # 用户名在第2列（索引1，没有变）
                # 确保返回的是字符串类型
                selected.append(str(username))
        return selected

    def generate_password_for_selected(self):
        """为选中的团队长生成新密码"""
        try:
            selected = self.tree.selection()
            if not selected:
                messagebox.showwarning("提示", "请先选择一个团队长")
                return

            # 获取选中的用户名（第2列，索引1）
            item = self.tree.item(selected[0])
            username = str(item['values'][1])

            # 确认对话框
            if username in self.team_passwords:
                confirm = messagebox.askyesno(
                    "确认",
                    f"用户 {username} 已有密码，确定要生成新密码吗？\n旧密码将会被覆盖！"
                )
                if not confirm:
                    return

            # 生成新密码
            new_password = ''.join(
                secrets.choice('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789')
                for _ in range(8)
            )
            password_hash = hashlib.sha256(new_password.encode()).hexdigest()

            # 保存密码
            is_super = self.team_config['members'][username].get('is_super_leader', False)
            # 保留原有的 password_required 设置，如果没有则默认为 False（团队长默认不需要密码）
            old_password_required = False
            if username in self.team_passwords:
                old_password_required = self.team_passwords[username].get('password_required', False)

            self.team_passwords[username] = {
                'password_hash': password_hash,
                'password_plain': new_password,
                'is_super_leader': is_super,
                'password_required': old_password_required
            }

            if self.save_passwords():
                # 显示新密码
                messagebox.showinfo(
                    "密码生成成功",
                    f"用户: {username}\n新密码: {new_password}\n\n请妥善保管此密码！"
                )
                self.refresh_list()

                # 自动复制到剪贴板
                self.master.clipboard_clear()
                self.master.clipboard_append(new_password)
                logger.info(f"为 {username} 生成新密码并已复制到剪贴板")

        except Exception as e:
            logger.error(f"生成密码失败: {e}")
            messagebox.showerror("错误", f"生成密码失败:\n{e}")

    def set_custom_password(self):
        """手动设置密码"""
        try:
            selected = self.tree.selection()
            if not selected:
                messagebox.showwarning("提示", "请先选择一个团队长")
                return

            # 获取选中的用户名
            item = self.tree.item(selected[0])
            username = str(item['values'][1])

            # 创建输入对话框
            input_window = ctk.CTkToplevel(self)
            input_window.title(f"为 {username} 设置密码")
            input_window.geometry("400x250")
            input_window.transient(self)
            input_window.grab_set()

            # 标题
            ctk.CTkLabel(
                input_window,
                text=f"为用户 {username} 设置密码",
                font=ctk.CTkFont(size=16, weight="bold")
            ).pack(pady=20)

            # 密码输入框
            ctk.CTkLabel(
                input_window,
                text="请输入密码（建议6-16位）："
            ).pack(pady=(10, 5))

            password_entry = ctk.CTkEntry(
                input_window,
                width=300,
                placeholder_text="输入您想要设置的密码"
            )
            password_entry.pack(pady=5)
            password_entry.focus()

            # 提示信息
            tip_label = ctk.CTkLabel(
                input_window,
                text="",
                font=ctk.CTkFont(size=11),
                text_color="gray"
            )
            tip_label.pack(pady=5)

            # 检查密码强度
            def check_password_strength(*args):
                password = password_entry.get()
                if len(password) == 0:
                    tip_label.configure(text="", text_color="gray")
                elif len(password) < 6:
                    tip_label.configure(text="⚠️ 密码太短，建议至少6位", text_color="orange")
                elif len(password) > 16:
                    tip_label.configure(text="⚠️ 密码太长，建议不超过16位", text_color="orange")
                else:
                    tip_label.configure(text="✓ 密码长度合适", text_color="green")

            password_entry.bind('<KeyRelease>', check_password_strength)

            # 按钮区域
            btn_frame = ctk.CTkFrame(input_window)
            btn_frame.pack(pady=20)

            def confirm_set():
                password = password_entry.get().strip()

                if not password:
                    messagebox.showwarning("提示", "密码不能为空")
                    return

                if len(password) < 4:
                    messagebox.showwarning("提示", "密码太短，至少需要4位")
                    return

                # 确认设置
                if username in self.team_passwords:
                    old_password = self.team_passwords[username].get('password_plain', '[未知]')
                    confirm = messagebox.askyesno(
                        "确认修改",
                        f"用户 {username} 的当前密码是: {old_password}\n\n确定要修改为新密码吗？"
                    )
                    if not confirm:
                        return

                # 生成密码哈希
                password_hash = hashlib.sha256(password.encode()).hexdigest()

                # 保存密码
                is_super = self.team_config['members'][username].get('is_super_leader', False)
                # 保留原有的 password_required 设置，如果没有则默认为 False（团队长默认不需要密码）
                old_password_required = False
                if username in self.team_passwords:
                    old_password_required = self.team_passwords[username].get('password_required', False)

                self.team_passwords[username] = {
                    'password_hash': password_hash,
                    'password_plain': password,
                    'is_super_leader': is_super,
                    'password_required': old_password_required
                }

                if self.save_passwords():
                    messagebox.showinfo(
                        "设置成功",
                        f"用户: {username}\n密码: {password}\n\n密码已设置成功！"
                    )

                    # 自动复制到剪贴板
                    self.master.clipboard_clear()
                    self.master.clipboard_append(password)

                    logger.info(f"为 {username} 手动设置密码")

                    self.refresh_list()
                    input_window.destroy()

            ctk.CTkButton(
                btn_frame,
                text="确认设置",
                command=confirm_set,
                width=120,
                fg_color="green"
            ).pack(side="left", padx=5)

            ctk.CTkButton(
                btn_frame,
                text="取消",
                command=input_window.destroy,
                width=120,
                fg_color="gray"
            ).pack(side="left", padx=5)

            # 回车键快速确认
            password_entry.bind('<Return>', lambda e: confirm_set())

        except Exception as e:
            logger.error(f"设置密码失败: {e}")
            messagebox.showerror("错误", f"设置密码失败:\n{e}")

    def batch_set_uniform_password(self):
        """批量设置统一密码给所有选中的团队长"""
        try:
            selected_usernames = self.get_selected_usernames()

            if not selected_usernames:
                messagebox.showwarning("提示", "请先勾选要设置密码的团队长")
                return

            # 创建输入对话框
            input_window = ctk.CTkToplevel(self)
            input_window.title("批量设置统一密码")
            input_window.geometry("500x350")
            input_window.transient(self)
            input_window.grab_set()

            # 标题
            ctk.CTkLabel(
                input_window,
                text=f"为 {len(selected_usernames)} 个团队长设置统一密码",
                font=ctk.CTkFont(size=16, weight="bold")
            ).pack(pady=20)

            # 显示选中的用户
            users_text = ", ".join(selected_usernames[:5])
            if len(selected_usernames) > 5:
                users_text += f" ... 等{len(selected_usernames)}人"

            ctk.CTkLabel(
                input_window,
                text=f"选中的用户: {users_text}",
                font=ctk.CTkFont(size=12),
                text_color="gray",
                wraplength=450
            ).pack(pady=(0, 10))

            # 密码输入框
            ctk.CTkLabel(
                input_window,
                text="请输入统一密码（建议6-16位）："
            ).pack(pady=(10, 5))

            password_entry = ctk.CTkEntry(
                input_window,
                width=400,
                placeholder_text="输入您想要为所有选中用户设置的统一密码"
            )
            password_entry.pack(pady=5)
            password_entry.focus()

            # 提示信息
            tip_label = ctk.CTkLabel(
                input_window,
                text="",
                font=ctk.CTkFont(size=11),
                text_color="gray"
            )
            tip_label.pack(pady=5)

            # 警告信息
            warning_label = ctk.CTkLabel(
                input_window,
                text="⚠️ 注意：此操作将为所有选中用户设置相同的密码！",
                font=ctk.CTkFont(size=11, weight="bold"),
                text_color="orange"
            )
            warning_label.pack(pady=5)

            # 检查密码强度
            def check_password_strength(*args):
                password = password_entry.get()
                if len(password) == 0:
                    tip_label.configure(text="", text_color="gray")
                elif len(password) < 6:
                    tip_label.configure(text="⚠️ 密码太短，建议至少6位", text_color="orange")
                elif len(password) > 16:
                    tip_label.configure(text="⚠️ 密码太长，建议不超过16位", text_color="orange")
                else:
                    tip_label.configure(text="✓ 密码长度合适", text_color="green")

            password_entry.bind('<KeyRelease>', check_password_strength)

            # 按钮区域
            btn_frame = ctk.CTkFrame(input_window)
            btn_frame.pack(pady=20)

            def confirm_set():
                password = password_entry.get().strip()

                if not password:
                    messagebox.showwarning("提示", "密码不能为空")
                    return

                if len(password) < 4:
                    messagebox.showwarning("提示", "密码太短，至少需要4位")
                    return

                # 检查哪些用户已有密码
                existing_users = [u for u in selected_usernames if u in self.team_passwords]

                # 确认对话框
                confirm_msg = f"确定要为以下 {len(selected_usernames)} 个用户设置统一密码吗？\n\n"
                confirm_msg += f"密码: {password}\n\n"

                if existing_users:
                    confirm_msg += f"其中 {len(existing_users)} 个用户已有密码，将被覆盖:\n"
                    confirm_msg += ", ".join(existing_users[:5])
                    if len(existing_users) > 5:
                        confirm_msg += f" ... 等{len(existing_users)}人"
                    confirm_msg += "\n\n"

                confirm_msg += "确定继续吗？"

                confirm = messagebox.askyesno("确认批量设置", confirm_msg)
                if not confirm:
                    return

                # 生成密码哈希
                password_hash = hashlib.sha256(password.encode()).hexdigest()

                # 批量设置密码
                members = self.team_config.get('members', {})
                updated_count = 0

                for username in selected_usernames:
                    is_super = members.get(username, {}).get('is_super_leader', False)
                    # 保留原有的 password_required 设置，如果没有则默认为 False（团队长默认不需要密码）
                    old_password_required = False
                    if username in self.team_passwords:
                        old_password_required = self.team_passwords[username].get('password_required', False)

                    self.team_passwords[username] = {
                        'password_hash': password_hash,
                        'password_plain': password,
                        'is_super_leader': is_super,
                        'password_required': old_password_required
                    }
                    updated_count += 1

                # 保存
                if self.save_passwords():
                    messagebox.showinfo(
                        "批量设置成功",
                        f"成功为 {updated_count} 个用户设置统一密码！\n\n"
                        f"密码: {password}\n\n"
                        "密码已复制到剪贴板"
                    )

                    # 自动复制到剪贴板
                    self.master.clipboard_clear()
                    self.master.clipboard_append(password)

                    logger.info(f"批量设置统一密码: {updated_count} 个用户")

                    self.refresh_list()
                    input_window.destroy()

            ctk.CTkButton(
                btn_frame,
                text="确认设置",
                command=confirm_set,
                width=150,
                fg_color="green"
            ).pack(side="left", padx=5)

            ctk.CTkButton(
                btn_frame,
                text="取消",
                command=input_window.destroy,
                width=150,
                fg_color="gray"
            ).pack(side="left", padx=5)

            # 回车键快速确认
            password_entry.bind('<Return>', lambda e: confirm_set())

        except Exception as e:
            logger.error(f"批量设置统一密码失败: {e}")
            messagebox.showerror("错误", f"批量设置统一密码失败:\n{e}")

    def enable_password_requirement(self):
        """启用选中用户的密码验证"""
        try:
            selected_usernames = self.get_selected_usernames()

            if not selected_usernames:
                messagebox.showwarning("提示", "请先勾选要启用密码验证的用户")
                return

            # 确认对话框
            confirm = messagebox.askyesno(
                "确认启用",
                f"确定要为以下 {len(selected_usernames)} 个用户启用密码验证吗？\n\n" +
                "\n".join(selected_usernames[:10]) +
                (f"\n... 等 {len(selected_usernames)} 个用户" if len(selected_usernames) > 10 else "") +
                "\n\n启用后，这些用户需要输入正确的密码才能访问团队管理页面。"
            )

            if not confirm:
                return

            # 批量启用
            updated_count = 0
            not_configured = []

            for username in selected_usernames:
                if username in self.team_passwords:
                    self.team_passwords[username]['password_required'] = True
                    updated_count += 1
                else:
                    not_configured.append(username)

            # 保存
            if self.save_passwords():
                msg = f"成功为 {updated_count} 个用户启用密码验证"
                if not_configured:
                    msg += f"\n\n以下 {len(not_configured)} 个用户未配置密码，请先设置密码:\n"
                    msg += "\n".join(not_configured[:10])
                    if len(not_configured) > 10:
                        msg += f"\n... 等 {len(not_configured)} 个用户"

                messagebox.showinfo("启用成功", msg)
                self.refresh_list()
                logger.info(f"启用密码验证: {updated_count} 个用户")

        except Exception as e:
            logger.error(f"启用密码验证失败: {e}")
            messagebox.showerror("错误", f"启用密码验证失败:\n{e}")

    def disable_password_requirement(self):
        """禁用选中用户的密码验证"""
        try:
            selected_usernames = self.get_selected_usernames()

            if not selected_usernames:
                messagebox.showwarning("提示", "请先勾选要禁用密码验证的用户")
                return

            # 确认对话框
            confirm = messagebox.askyesno(
                "确认禁用",
                f"确定要为以下 {len(selected_usernames)} 个用户禁用密码验证吗？\n\n" +
                "\n".join(selected_usernames[:10]) +
                (f"\n... 等 {len(selected_usernames)} 个用户" if len(selected_usernames) > 10 else "") +
                "\n\n⚠️ 警告：禁用后，这些用户可以直接访问团队管理页面，不需要输入密码！"
            )

            if not confirm:
                return

            # 批量禁用
            updated_count = 0

            for username in selected_usernames:
                if username not in self.team_passwords:
                    # 如果用户还没有密码配置，创建一个空配置
                    is_super = self.team_config.get('members', {}).get(username, {}).get('is_super_leader', False)
                    self.team_passwords[username] = {
                        'password_hash': '',
                        'password_plain': '',
                        'is_super_leader': is_super,
                        'password_required': False
                    }
                else:
                    self.team_passwords[username]['password_required'] = False

                updated_count += 1

            # 保存
            if self.save_passwords():
                messagebox.showinfo(
                    "禁用成功",
                    f"成功为 {updated_count} 个用户禁用密码验证\n\n"
                    "这些用户现在可以直接访问团队管理页面，无需密码。"
                )
                self.refresh_list()
                logger.info(f"禁用密码验证: {updated_count} 个用户")

        except Exception as e:
            logger.error(f"禁用密码验证失败: {e}")
            messagebox.showerror("错误", f"禁用密码验证失败:\n{e}")

    def view_password(self):
        """查看选中团队长的完整密码"""
        try:
            selected = self.tree.selection()
            if not selected:
                messagebox.showwarning("提示", "请先选择一个团队长")
                return

            item = self.tree.item(selected[0])
            username = str(item['values'][1])  # 用户名在第2列（索引1）

            if username not in self.team_passwords:
                messagebox.showwarning("提示", f"用户 {username} 还没有设置密码")
                return

            password_plain = self.team_passwords[username].get('password_plain', '')

            if not password_plain:
                messagebox.showwarning("提示", "该用户的密码配置中没有明文密码\n只有哈希值")
                return

            # 显示完整密码
            messagebox.showinfo(
                f"{username} 的密码",
                f"用户: {username}\n密码: {password_plain}\n\n请妥善保管此密码！"
            )

        except Exception as e:
            logger.error(f"查看密码失败: {e}")
            messagebox.showerror("错误", f"查看密码失败:\n{e}")

    def copy_password(self):
        """复制选中团队长的密码到剪贴板"""
        try:
            selected = self.tree.selection()
            if not selected:
                messagebox.showwarning("提示", "请先选择一个团队长")
                return

            item = self.tree.item(selected[0])
            username = str(item['values'][1])  # 用户名在第2列（索引1）

            if username not in self.team_passwords:
                messagebox.showwarning("提示", f"用户 {username} 还没有设置密码")
                return

            password_plain = self.team_passwords[username].get('password_plain', '')

            if not password_plain:
                messagebox.showwarning("提示", "该用户的密码配置中没有明文密码")
                return

            # 复制到剪贴板
            self.master.clipboard_clear()
            self.master.clipboard_append(password_plain)

            messagebox.showinfo("成功", f"已复制 {username} 的密码到剪贴板")
            logger.info(f"复制 {username} 的密码到剪贴板")

        except Exception as e:
            logger.error(f"复制密码失败: {e}")
            messagebox.showerror("错误", f"复制密码失败:\n{e}")

    def generate_all_passwords(self):
        """为所有没有密码的团队长生成密码"""
        try:
            # 获取所有团队长
            members = self.team_config.get('members', {})
            team_leaders = []

            for username, info in members.items():
                subordinates = info.get('subordinates', [])
                if subordinates and len(subordinates) > 0:
                    if username not in self.team_passwords:
                        team_leaders.append(username)

            if not team_leaders:
                messagebox.showinfo("提示", "所有团队长都已经有密码了")
                return

            # 确认对话框
            confirm = messagebox.askyesno(
                "确认批量生成",
                f"将为以下 {len(team_leaders)} 个团队长生成密码:\n\n" +
                "\n".join(team_leaders[:10]) +
                (f"\n... 等 {len(team_leaders)} 个用户" if len(team_leaders) > 10 else "")
            )

            if not confirm:
                return

            # 批量生成密码
            generated = []
            for username in team_leaders:
                # 生成新密码
                new_password = ''.join(
                    secrets.choice('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789')
                    for _ in range(8)
                )
                password_hash = hashlib.sha256(new_password.encode()).hexdigest()

                is_super = members[username].get('is_super_leader', False)
                self.team_passwords[username] = {
                    'password_hash': password_hash,
                    'password_plain': new_password,
                    'is_super_leader': is_super,
                    'password_required': False  # 批量生成时默认不需要密码
                }

                generated.append(f"{username}: {new_password}")

            # 保存
            if self.save_passwords():
                # 显示生成结果
                result_text = "\n".join(generated)

                # 创建一个新窗口显示所有密码
                result_window = ctk.CTkToplevel(self)
                result_window.title("批量生成密码结果")
                result_window.geometry("600x400")

                ctk.CTkLabel(
                    result_window,
                    text=f"成功为 {len(generated)} 个团队长生成密码",
                    font=ctk.CTkFont(size=16, weight="bold")
                ).pack(pady=10)

                text_widget = ctk.CTkTextbox(result_window, width=550, height=300)
                text_widget.pack(padx=20, pady=10)
                text_widget.insert("1.0", result_text)
                text_widget.configure(state="disabled")

                def copy_all():
                    self.master.clipboard_clear()
                    self.master.clipboard_append(result_text)
                    messagebox.showinfo("成功", "已复制所有密码到剪贴板")

                ctk.CTkButton(
                    result_window,
                    text="📋 复制所有密码",
                    command=copy_all,
                    width=200
                ).pack(pady=10)

                self.refresh_list()
                logger.info(f"批量生成 {len(generated)} 个团队长的密码")

        except Exception as e:
            logger.error(f"批量生成密码失败: {e}")
            messagebox.showerror("错误", f"批量生成密码失败:\n{e}")

    def upload_to_selected_servers(self):
        """上传密码文件到选中用户的服务器"""
        selected_usernames = self.get_selected_usernames()

        if not selected_usernames:
            messagebox.showwarning("提示", "请先勾选要上传的用户")
            return

        # 调用通用上传方法，传入选中的用户名
        self._upload_passwords_impl(selected_usernames)

    def upload_passwords_to_servers(self):
        """上传密码文件到所有服务器"""
        # 调用通用上传方法，不传用户名（上传到所有服务器）
        self._upload_passwords_impl(None)

    def _upload_passwords_impl(self, filter_usernames=None):
        """上传密码文件的实现

        Args:
            filter_usernames: 如果提供，只上传到这些用户绑定的服务器；如果为None，上传到所有服务器
        """
        try:
            # 构建确认消息
            if filter_usernames:
                msg = (f"将上传 team_passwords.json 文件到选中的 {len(filter_usernames)} 个用户的服务器：\n\n" +
                       "\n".join(filter_usernames[:5]) +
                       (f"\n... 等 {len(filter_usernames)} 个用户" if len(filter_usernames) > 5 else "") +
                       "\n\n路径: /root/trading/config/team_passwords.json\n\n确定继续？")
            else:
                msg = "将上传 team_passwords.json 文件到所有服务器\n\n路径: /root/trading/config/team_passwords.json\n\n确定继续？"

            # 确认对话框
            confirm = messagebox.askyesno("确认上传", msg)

            if not confirm:
                return

            # 检查文件是否存在
            if not self.passwords_file.exists():
                messagebox.showerror("错误", "密码文件不存在，请先生成密码")
                return

            # 创建进度窗口
            progress_window = ctk.CTkToplevel(self)
            progress_window.title("上传密码文件")
            progress_window.geometry("600x400")
            progress_window.transient(self)
            progress_window.grab_set()

            # 标题
            ctk.CTkLabel(
                progress_window,
                text="正在上传密码文件到所有服务器...",
                font=ctk.CTkFont(size=16, weight="bold")
            ).pack(pady=10)

            # 进度条
            progress_bar = ctk.CTkProgressBar(progress_window, width=500)
            progress_bar.pack(pady=10, padx=20)
            progress_bar.set(0)

            # 状态标签
            status_label = ctk.CTkLabel(progress_window, text="准备中...")
            status_label.pack(pady=5)

            # 日志文本框
            log_text = ctk.CTkTextbox(progress_window, width=550, height=250)
            log_text.pack(padx=20, pady=10)

            def log_message(msg):
                log_text.insert("end", msg + "\n")
                log_text.see("end")
                progress_window.update()

            # 在后台线程中执行上传
            import threading

            def upload_thread():
                try:
                    import paramiko
                    from concurrent.futures import ThreadPoolExecutor, as_completed

                    # 获取服务器列表
                    if filter_usernames:
                        # 只获取选中用户绑定的服务器
                        server_ips = set()
                        servers = []

                        for username in filter_usernames:
                            binding = self.config_manager.get_user_binding(username)
                            if binding and binding.server_info:
                                server_ip = binding.server_info.ip
                                if server_ip not in server_ips:
                                    server_ips.add(server_ip)
                                    servers.append(binding.server_info)

                        log_message(f"选中 {len(filter_usernames)} 个用户")
                        log_message(f"涉及 {len(servers)} 台不同的服务器")
                    else:
                        # 获取所有服务器
                        servers = self.config_manager.get_all_servers()
                        log_message(f"找到 {len(servers)} 台服务器")

                    total = len(servers)

                    if total == 0:
                        log_message("没有找到需要上传的服务器")
                        messagebox.showwarning("提示", "没有找到需要上传的服务器")
                        return

                    log_message("=" * 60)

                    success_count = 0
                    failed_count = 0
                    completed = 0

                    def upload_to_one_server(server):
                        """上传到单个服务器"""
                        try:
                            ssh = paramiko.SSHClient()
                            ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                            ssh.connect(
                                server.ip,
                                username=server.ssh_user,
                                password=server.ssh_password,
                                timeout=15
                            )

                            sftp = ssh.open_sftp()

                            # 确保目录存在
                            try:
                                sftp.stat('/root/trading/config')
                            except:
                                ssh.exec_command('mkdir -p /root/trading/config')
                                import time
                                time.sleep(0.5)

                            # 上传文件
                            local_file = str(self.passwords_file)
                            remote_file = '/root/trading/config/team_passwords.json'

                            sftp.put(local_file, remote_file)

                            # 验证文件大小
                            import os
                            local_size = os.path.getsize(local_file)
                            remote_size = sftp.stat(remote_file).st_size

                            sftp.close()
                            ssh.close()

                            if local_size == remote_size:
                                return True, f"✓ {server.ip} - 上传成功 ({remote_size} bytes)"
                            else:
                                return False, f"✗ {server.ip} - 文件大小不匹配"

                        except Exception as e:
                            return False, f"✗ {server.ip} - {str(e)}"

                    # 并发上传
                    with ThreadPoolExecutor(max_workers=10) as executor:
                        futures = {executor.submit(upload_to_one_server, srv): srv for srv in servers}

                        for future in as_completed(futures):
                            success, msg = future.result()
                            log_message(msg)

                            if success:
                                success_count += 1
                            else:
                                failed_count += 1

                            completed += 1
                            progress = completed / total
                            progress_bar.set(progress)
                            status_label.configure(
                                text=f"进度: {completed}/{total} (成功: {success_count}, 失败: {failed_count})"
                            )

                    log_message("=" * 60)
                    log_message(f"上传完成: 成功 {success_count} 台，失败 {failed_count} 台")

                    # 重新加载每台服务器的密码配置
                    if success_count > 0:
                        log_message("")
                        log_message("正在重新加载密码配置...")
                        import requests
                        reload_success = 0
                        reload_failed = 0

                        for server in servers:
                            try:
                                url = f"http://{server.ip}:5001/api/reload_passwords"
                                response = requests.get(url, timeout=5)
                                if response.status_code == 200:
                                    result = response.json()
                                    if result.get('success'):
                                        log_message(f"✓ {server.ip} - 配置已重新加载")
                                        reload_success += 1
                                    else:
                                        log_message(f"⚠ {server.ip} - {result.get('error', '重新加载失败')}")
                                        reload_failed += 1
                                else:
                                    log_message(f"⚠ {server.ip} - HTTP {response.status_code}")
                                    reload_failed += 1
                            except Exception as e:
                                log_message(f"⚠ {server.ip} - 无法连接: {str(e)}")
                                reload_failed += 1

                        log_message(f"\n重新加载完成: 成功 {reload_success} 台，失败 {reload_failed} 台")

                    # 添加关闭按钮
                    def close_window():
                        progress_window.grab_release()
                        progress_window.destroy()

                    ctk.CTkButton(
                        progress_window,
                        text="关闭",
                        command=close_window,
                        width=100
                    ).pack(pady=10)

                    if failed_count == 0:
                        messagebox.showinfo("成功", f"密码文件已上传到所有 {success_count} 台服务器")
                    else:
                        messagebox.showwarning(
                            "部分成功",
                            f"成功上传到 {success_count} 台服务器\n失败 {failed_count} 台"
                        )

                except Exception as e:
                    log_message(f"上传失败: {str(e)}")
                    logger.error(f"上传密码文件失败: {e}")
                    import traceback
                    logger.error(traceback.format_exc())
                    messagebox.showerror("错误", f"上传失败:\n{e}")

            # 启动上传线程
            thread = threading.Thread(target=upload_thread, daemon=True)
            thread.start()

        except Exception as e:
            logger.error(f"上传密码文件失败: {e}")
            messagebox.showerror("错误", f"上传失败:\n{e}")

    def export_team_leader_urls(self):
        """导出团队长的URL列表"""
        try:
            selected_usernames = self.get_selected_usernames()

            if not selected_usernames:
                messagebox.showwarning("提示", "请先勾选要导出URL的团队长")
                return

            # 获取选中团队长的URL信息
            url_list = []
            no_binding = []
            no_password = []

            for username in selected_usernames:
                # 检查是否绑定服务器
                binding = self.config_manager.get_user_binding(username)
                if not binding:
                    no_binding.append(username)
                    continue

                server_ip = binding.server_info.ip
                team_url = f"http://{server_ip}:5001/team/{username}"

                # 获取密码信息
                password = ""
                if username in self.team_passwords:
                    password = self.team_passwords[username].get('password_plain', '')

                if not password:
                    no_password.append(username)

                # 添加到列表
                url_list.append({
                    'username': username,
                    'url': team_url,
                    'server_ip': server_ip,
                    'password': password if password else '[未设置]'
                })

            if not url_list:
                messagebox.showwarning("提示", "没有可导出的URL\n所有选中的用户都没有绑定服务器")
                return

            # 创建导出窗口
            export_window = ctk.CTkToplevel(self)
            export_window.title("团队长URL列表")
            export_window.geometry("900x600")
            export_window.transient(self)
            export_window.grab_set()

            # 标题
            title_frame = ctk.CTkFrame(export_window)
            title_frame.pack(fill="x", padx=10, pady=10)

            ctk.CTkLabel(
                title_frame,
                text=f"团队长URL列表 (共 {len(url_list)} 个)",
                font=ctk.CTkFont(size=18, weight="bold")
            ).pack(side="left", padx=10)

            # 警告信息
            if no_binding or no_password:
                warning_frame = ctk.CTkFrame(export_window)
                warning_frame.pack(fill="x", padx=10, pady=(0, 10))

                warning_text = ""
                if no_binding:
                    warning_text += f"⚠️ {len(no_binding)} 个用户未绑定服务器: {', '.join(no_binding[:5])}"
                    if len(no_binding) > 5:
                        warning_text += f" ... 等{len(no_binding)}个"
                    warning_text += "\n"

                if no_password:
                    warning_text += f"⚠️ {len(no_password)} 个用户未设置密码: {', '.join(no_password[:5])}"
                    if len(no_password) > 5:
                        warning_text += f" ... 等{len(no_password)}个"

                ctk.CTkLabel(
                    warning_frame,
                    text=warning_text,
                    font=ctk.CTkFont(size=11),
                    text_color="orange",
                    justify="left"
                ).pack(padx=10, pady=5)

            # 导出格式选择
            format_frame = ctk.CTkFrame(export_window)
            format_frame.pack(fill="x", padx=10, pady=(0, 10))

            ctk.CTkLabel(
                format_frame,
                text="导出格式:",
                font=ctk.CTkFont(size=12, weight="bold")
            ).pack(side="left", padx=10)

            format_var = ctk.StringVar(value="url_only")

            ctk.CTkRadioButton(
                format_frame,
                text="仅URL",
                variable=format_var,
                value="url_only"
            ).pack(side="left", padx=5)

            ctk.CTkRadioButton(
                format_frame,
                text="URL + 用户名",
                variable=format_var,
                value="url_username"
            ).pack(side="left", padx=5)

            ctk.CTkRadioButton(
                format_frame,
                text="URL + 用户名 + 密码",
                variable=format_var,
                value="url_full"
            ).pack(side="left", padx=5)

            ctk.CTkRadioButton(
                format_frame,
                text="详细信息",
                variable=format_var,
                value="detailed"
            ).pack(side="left", padx=5)

            # 预览文本框
            preview_frame = ctk.CTkFrame(export_window)
            preview_frame.pack(fill="both", expand=True, padx=10, pady=(0, 10))

            ctk.CTkLabel(
                preview_frame,
                text="预览:",
                font=ctk.CTkFont(size=12, weight="bold")
            ).pack(anchor="w", padx=5, pady=5)

            preview_text = ctk.CTkTextbox(preview_frame, width=850, height=350)
            preview_text.pack(padx=5, pady=5, fill="both", expand=True)

            # 更新预览内容
            def update_preview(*args):
                preview_text.delete("1.0", "end")
                format_type = format_var.get()

                content_lines = []

                for item in url_list:
                    if format_type == "url_only":
                        content_lines.append(item['url'])
                    elif format_type == "url_username":
                        content_lines.append(f"{item['url']} - {item['username']}")
                    elif format_type == "url_full":
                        content_lines.append(f"{item['url']} | 用户名: {item['username']} | 密码: {item['password']}")
                    elif format_type == "detailed":
                        content_lines.append(f"用户名: {item['username']}")
                        content_lines.append(f"服务器IP: {item['server_ip']}")
                        content_lines.append(f"团队管理URL: {item['url']}")
                        content_lines.append(f"密码: {item['password']}")
                        content_lines.append("-" * 80)

                preview_text.insert("1.0", "\n".join(content_lines))

            # 绑定格式变化事件
            format_var.trace_add("write", update_preview)

            # 初始化预览
            update_preview()

            # 按钮区域
            btn_frame = ctk.CTkFrame(export_window)
            btn_frame.pack(fill="x", padx=10, pady=10)

            def copy_to_clipboard():
                """复制到剪贴板"""
                content = preview_text.get("1.0", "end-1c")
                self.master.clipboard_clear()
                self.master.clipboard_append(content)
                messagebox.showinfo("成功", f"已复制 {len(url_list)} 个团队长的URL到剪贴板")
                logger.info(f"导出团队长URL到剪贴板: {len(url_list)} 个")

            def save_to_file():
                """保存到文件"""
                from tkinter import filedialog
                import os
                from datetime import datetime

                # 默认文件名
                default_filename = f"团队长URL列表_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"

                # 选择保存位置
                file_path = filedialog.asksaveasfilename(
                    title="保存URL列表",
                    defaultextension=".txt",
                    initialfile=default_filename,
                    filetypes=[
                        ("文本文件", "*.txt"),
                        ("所有文件", "*.*")
                    ]
                )

                if not file_path:
                    return

                try:
                    content = preview_text.get("1.0", "end-1c")
                    with open(file_path, 'w', encoding='utf-8') as f:
                        f.write(content)

                    messagebox.showinfo("成功", f"URL列表已保存到:\n{file_path}")
                    logger.info(f"导出团队长URL到文件: {file_path}, {len(url_list)} 个")
                except Exception as e:
                    messagebox.showerror("错误", f"保存文件失败:\n{e}")
                    logger.error(f"保存URL列表失败: {e}")

            ctk.CTkButton(
                btn_frame,
                text="📋 复制到剪贴板",
                command=copy_to_clipboard,
                width=150,
                fg_color="green"
            ).pack(side="left", padx=5)

            ctk.CTkButton(
                btn_frame,
                text="💾 保存到文件",
                command=save_to_file,
                width=150,
                fg_color="blue"
            ).pack(side="left", padx=5)

            ctk.CTkButton(
                btn_frame,
                text="关闭",
                command=export_window.destroy,
                width=100,
                fg_color="gray"
            ).pack(side="right", padx=5)

            logger.info(f"导出团队长URL: {len(url_list)} 个")

        except Exception as e:
            logger.error(f"导出团队长URL失败: {e}")
            messagebox.showerror("错误", f"导出失败:\n{e}")
