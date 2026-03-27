# -*- coding: utf-8 -*-
"""
批量目标设置对话框
"""
import customtkinter as ctk
from tkinter import messagebox
import logging
from typing import Callable, Optional

logger = logging.getLogger(__name__)

class BatchTargetDialog:
    """批量目标设置对话框"""

    def __init__(self, parent, callback: Callable[[float], None]):
        """
        初始化对话框

        Args:
            parent: 父窗口
            callback: 回调函数，参数为目标交易量
        """
        self.parent = parent
        self.callback = callback
        self.dialog: Optional[ctk.CTkToplevel] = None

        # 创建对话框
        self.create_dialog()

    def create_dialog(self):
        """创建对话框"""
        # 创建顶级窗口
        self.dialog = ctk.CTkToplevel(self.parent)
        self.dialog.title("批量设置目标交易量")
        self.dialog.geometry("400x200")
        self.dialog.transient(self.parent)
        self.dialog.grab_set()

        # 居中显示
        self.center_dialog()

        # 创建内容框架
        content_frame = ctk.CTkFrame(self.dialog)
        content_frame.pack(fill="both", expand=True, padx=20, pady=20)

        # 标题
        title_label = ctk.CTkLabel(
            content_frame,
            text="批量设置目标交易量",
            font=ctk.CTkFont(size=18, weight="bold")
        )
        title_label.pack(pady=(0, 20))

        # 输入框架
        input_frame = ctk.CTkFrame(content_frame)
        input_frame.pack(fill="x", pady=(0, 20))

        # 输入标签
        input_label = ctk.CTkLabel(
            input_frame,
            text="目标交易量 (USDT):",
            font=ctk.CTkFont(size=14)
        )
        input_label.pack(pady=(10, 5))

        # 输入框
        self.target_entry = ctk.CTkEntry(
            input_frame,
            placeholder_text="请输入目标交易量，例如: 5000",
            font=ctk.CTkFont(size=14),
            width=300
        )
        self.target_entry.pack(pady=(0, 10))
        self.target_entry.focus()

        # 按钮框架
        button_frame = ctk.CTkFrame(content_frame)
        button_frame.pack(fill="x")

        # 确认按钮
        confirm_btn = ctk.CTkButton(
            button_frame,
            text="确认",
            command=self.on_confirm,
            font=ctk.CTkFont(size=14),
            width=100
        )
        confirm_btn.pack(side="left", padx=(0, 10), pady=10)

        # 取消按钮
        cancel_btn = ctk.CTkButton(
            button_frame,
            text="取消",
            command=self.on_cancel,
            font=ctk.CTkFont(size=14),
            width=100,
            fg_color="gray",
            hover_color="darkgray"
        )
        cancel_btn.pack(side="left", pady=10)

        # 绑定回车键
        self.dialog.bind('<Return>', lambda e: self.on_confirm())
        self.dialog.bind('<Escape>', lambda e: self.on_cancel())

    def center_dialog(self):
        """对话框居中显示"""
        self.dialog.update_idletasks()

        # 获取对话框尺寸
        dialog_width = self.dialog.winfo_width()
        dialog_height = self.dialog.winfo_height()

        # 获取父窗口位置和尺寸
        parent_x = self.parent.winfo_x()
        parent_y = self.parent.winfo_y()
        parent_width = self.parent.winfo_width()
        parent_height = self.parent.winfo_height()

        # 计算居中位置
        x = parent_x + (parent_width - dialog_width) // 2
        y = parent_y + (parent_height - dialog_height) // 2

        self.dialog.geometry(f"{dialog_width}x{dialog_height}+{x}+{y}")

    def on_confirm(self):
        """确认按钮点击事件"""
        try:
            # 获取输入值
            target_text = self.target_entry.get().strip()

            if not target_text:
                messagebox.showerror("输入错误", "请输入目标交易量")
                return

            # 转换为浮点数
            try:
                target_volume = float(target_text)
            except ValueError:
                messagebox.showerror("输入错误", "目标交易量必须是数字")
                return

            # 验证范围
            if target_volume <= 0:
                messagebox.showerror("输入错误", "目标交易量必须大于0")
                return

            if target_volume > 1000000:  # 100万限制
                messagebox.showerror("输入错误", "目标交易量不能超过1,000,000 USDT")
                return

            # 调用回调函数
            if self.callback:
                self.callback(target_volume)

            # 关闭对话框
            self.dialog.destroy()

        except Exception as e:
            logger.error(f"确认批量目标设置失败: {e}")
            messagebox.showerror("错误", f"设置失败: {e}")

    def on_cancel(self):
        """取消按钮点击事件"""
        self.dialog.destroy()