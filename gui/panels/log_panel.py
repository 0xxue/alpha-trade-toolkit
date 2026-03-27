# -*- coding: utf-8 -*-
"""
日志查看面板
"""
import customtkinter as ctk
from tkinter import messagebox, filedialog
import tkinter as tk
from tkinter import ttk
import logging
import threading
import time
from pathlib import Path

logger = logging.getLogger(__name__)

class LogPanel:
    """日志查看面板"""

    def __init__(self, parent):
        self.parent = parent
        self.log_file_path = Path("logs/app.log")
        self.auto_refresh = False
        self.refresh_thread = None

        self.create_widgets()
        self.load_log_content()

    def create_widgets(self):
        """创建组件"""
        # 主框架
        self.main_frame = ctk.CTkFrame(self.parent)
        self.main_frame.pack(fill="both", expand=True, padx=5, pady=5)

        # 顶部操作框架
        self.top_frame = ctk.CTkFrame(self.main_frame)
        self.top_frame.pack(fill="x", padx=10, pady=5)

        self.create_top_controls()

        # 日志显示框架
        self.log_frame = ctk.CTkFrame(self.main_frame)
        self.log_frame.pack(fill="both", expand=True, padx=10, pady=5)

        self.create_log_display()

        # 底部状态框架
        self.bottom_frame = ctk.CTkFrame(self.main_frame)
        self.bottom_frame.pack(fill="x", padx=10, pady=5)

        self.create_bottom_status()

    def create_top_controls(self):
        """创建顶部控制按钮"""
        title_label = ctk.CTkLabel(self.top_frame, text="日志查看", font=ctk.CTkFont(size=16, weight="bold"))
        title_label.pack(pady=5)

        # 控制按钮框架
        controls_frame = ctk.CTkFrame(self.top_frame)
        controls_frame.pack(fill="x", pady=5)

        # 第一行按钮
        btn_row1 = ctk.CTkFrame(controls_frame)
        btn_row1.pack(fill="x", pady=2)

        self.refresh_btn = ctk.CTkButton(btn_row1, text="刷新", command=self.load_log_content)
        self.refresh_btn.pack(side="left", padx=5)

        self.auto_refresh_btn = ctk.CTkButton(btn_row1, text="自动刷新", command=self.toggle_auto_refresh)
        self.auto_refresh_btn.pack(side="left", padx=5)

        self.clear_btn = ctk.CTkButton(btn_row1, text="清空显示", command=self.clear_display)
        self.clear_btn.pack(side="left", padx=5)

        self.export_btn = ctk.CTkButton(btn_row1, text="导出日志", command=self.export_log)
        self.export_btn.pack(side="left", padx=5)

        # 第二行过滤器
        filter_row = ctk.CTkFrame(controls_frame)
        filter_row.pack(fill="x", pady=2)

        ctk.CTkLabel(filter_row, text="日志级别:").pack(side="left", padx=5)
        self.level_var = tk.StringVar(value="ALL")
        self.level_combo = ctk.CTkComboBox(
            filter_row,
            variable=self.level_var,
            values=["ALL", "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
            command=self.on_level_filter_change
        )
        self.level_combo.pack(side="left", padx=5)

        ctk.CTkLabel(filter_row, text="搜索:").pack(side="left", padx=5)
        self.search_var = tk.StringVar()
        self.search_entry = ctk.CTkEntry(filter_row, textvariable=self.search_var, width=200)
        self.search_entry.pack(side="left", padx=5)
        self.search_entry.bind("<KeyRelease>", self.on_search_change)

        self.search_btn = ctk.CTkButton(filter_row, text="搜索", command=self.apply_search)
        self.search_btn.pack(side="left", padx=5)

    def create_log_display(self):
        """创建日志显示区域"""
        # 日志文本框
        self.log_text = ctk.CTkTextbox(self.log_frame, wrap="none", font=("Consolas", 10))
        self.log_text.pack(fill="both", expand=True, padx=5, pady=5)

    def create_bottom_status(self):
        """创建底部状态显示"""
        self.status_label = ctk.CTkLabel(self.bottom_frame, text="")
        self.status_label.pack(side="left", padx=5)

        self.auto_refresh_status = ctk.CTkLabel(self.bottom_frame, text="")
        self.auto_refresh_status.pack(side="right", padx=5)

    def load_log_content(self):
        """加载日志内容"""
        try:
            if not self.log_file_path.exists():
                self.log_text.delete("1.0", "end")
                self.log_text.insert("1.0", "日志文件不存在")
                self.status_label.configure(text="日志文件不存在")
                return

            # 读取日志文件
            with open(self.log_file_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()

            # 应用过滤器
            filtered_content = self.apply_filters(content)

            # 显示内容
            self.log_text.delete("1.0", "end")
            self.log_text.insert("1.0", filtered_content)

            # 滚动到底部
            self.log_text.see("end")

            # 更新状态
            lines_count = len(filtered_content.split('\n'))
            file_size = self.log_file_path.stat().st_size
            self.status_label.configure(text=f"日志行数: {lines_count} | 文件大小: {file_size} 字节")

            logger.debug("日志内容加载完成")

        except Exception as e:
            logger.error(f"加载日志内容失败: {e}")
            self.log_text.delete("1.0", "end")
            self.log_text.insert("1.0", f"加载日志失败: {e}")

    def apply_filters(self, content: str) -> str:
        """应用过滤器"""
        lines = content.split('\n')
        filtered_lines = []

        level_filter = self.level_var.get()
        search_text = self.search_var.get().strip().lower()

        for line in lines:
            # 级别过滤
            if level_filter != "ALL":
                if f" - {level_filter} - " not in line:
                    continue

            # 搜索过滤
            if search_text and search_text not in line.lower():
                continue

            filtered_lines.append(line)

        return '\n'.join(filtered_lines)

    def on_level_filter_change(self, value):
        """级别过滤器改变事件"""
        self.load_log_content()

    def on_search_change(self, event):
        """搜索文本改变事件"""
        # 延迟搜索以避免频繁更新
        if hasattr(self, '_search_timer'):
            self.parent.after_cancel(self._search_timer)
        self._search_timer = self.parent.after(500, self.apply_search)

    def apply_search(self):
        """应用搜索"""
        self.load_log_content()

    def clear_display(self):
        """清空显示"""
        self.log_text.delete("1.0", "end")
        self.status_label.configure(text="显示已清空")

    def toggle_auto_refresh(self):
        """切换自动刷新"""
        self.auto_refresh = not self.auto_refresh

        if self.auto_refresh:
            self.auto_refresh_btn.configure(text="停止自动刷新")
            self.auto_refresh_status.configure(text="自动刷新: 开启")
            self.start_auto_refresh()
        else:
            self.auto_refresh_btn.configure(text="自动刷新")
            self.auto_refresh_status.configure(text="自动刷新: 关闭")
            self.stop_auto_refresh()

    def start_auto_refresh(self):
        """开始自动刷新"""
        def refresh_loop():
            while self.auto_refresh:
                try:
                    # 在主线程中更新UI
                    self.parent.after(0, self.load_log_content)
                    time.sleep(2)  # 每2秒刷新一次
                except:
                    break

        if self.refresh_thread is None or not self.refresh_thread.is_alive():
            self.refresh_thread = threading.Thread(target=refresh_loop, daemon=True)
            self.refresh_thread.start()

    def stop_auto_refresh(self):
        """停止自动刷新"""
        self.auto_refresh = False

    def export_log(self):
        """导出日志"""
        try:
            # 选择保存位置
            file_path = filedialog.asksaveasfilename(
                title="导出日志",
                defaultextension=".txt",
                filetypes=[
                    ("Text files", "*.txt"),
                    ("Log files", "*.log"),
                    ("All files", "*.*")
                ]
            )

            if not file_path:
                return

            # 获取当前显示的内容
            content = self.log_text.get("1.0", "end")

            # 保存到文件
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(content)

            messagebox.showinfo("成功", f"日志已导出到: {file_path}")

        except Exception as e:
            logger.error(f"导出日志失败: {e}")
            messagebox.showerror("错误", f"导出日志失败:\n{e}")

    def __del__(self):
        """清理资源"""
        self.auto_refresh = False