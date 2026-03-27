# -*- coding: utf-8 -*-
"""
Web浏览器查看器
用于查看部署了Web服务的用户的浏览器页面截图
"""
import customtkinter as ctk
from tkinter import messagebox
import requests
from PIL import Image
import io
import logging

logger = logging.getLogger(__name__)


class WebBrowserViewer:
    """Web浏览器查看器"""

    def __init__(self):
        self.window = ctk.CTkToplevel()
        self.window.title("Web浏览器页面查看器")
        self.window.geometry("1200x800")

        self.create_widgets()

    def create_widgets(self):
        """创建界面组件"""
        # 顶部控制区域
        control_frame = ctk.CTkFrame(self.window)
        control_frame.pack(fill="x", padx=10, pady=10)

        # 服务器IP输入
        ctk.CTkLabel(control_frame, text="服务器IP:", font=ctk.CTkFont(size=14)).pack(side="left", padx=5)
        self.ip_entry = ctk.CTkEntry(control_frame, width=200, placeholder_text="例如: 192.168.1.100")
        self.ip_entry.pack(side="left", padx=5)

        # 端口输入
        ctk.CTkLabel(control_frame, text="端口:", font=ctk.CTkFont(size=14)).pack(side="left", padx=5)
        self.port_entry = ctk.CTkEntry(control_frame, width=80, placeholder_text="5002")
        self.port_entry.insert(0, "5002")
        self.port_entry.pack(side="left", padx=5)

        # 获取截图按钮
        self.refresh_btn = ctk.CTkButton(
            control_frame,
            text="🔄 刷新页面",
            command=self.refresh_screenshot,
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color="#2563eb"
        )
        self.refresh_btn.pack(side="left", padx=10)

        # 自动刷新复选框
        self.auto_refresh_var = ctk.BooleanVar(value=False)
        self.auto_refresh_check = ctk.CTkCheckBox(
            control_frame,
            text="自动刷新(5秒)",
            variable=self.auto_refresh_var,
            command=self.toggle_auto_refresh
        )
        self.auto_refresh_check.pack(side="left", padx=5)

        # 状态标签
        self.status_label = ctk.CTkLabel(
            control_frame,
            text="",
            font=ctk.CTkFont(size=12)
        )
        self.status_label.pack(side="left", padx=10)

        # 图片显示区域
        image_frame = ctk.CTkFrame(self.window)
        image_frame.pack(fill="both", expand=True, padx=10, pady=10)

        # 使用Label显示图片
        self.image_label = ctk.CTkLabel(image_frame, text="点击'刷新页面'获取浏览器截图")
        self.image_label.pack(fill="both", expand=True)

        self.auto_refresh_active = False

    def refresh_screenshot(self):
        """刷新页面截图"""
        try:
            ip = self.ip_entry.get().strip()
            port = self.port_entry.get().strip()

            if not ip:
                messagebox.showwarning("提示", "请输入服务器IP")
                return

            url = f"http://{ip}:{port}/api/browser_screenshot"
            self.status_label.configure(text="正在获取截图...")
            self.window.update()

            # 发送请求获取截图
            response = requests.get(url, timeout=10)

            if response.status_code == 200:
                # 加载图片
                image_data = io.BytesIO(response.content)
                pil_image = Image.open(image_data)

                # 调整图片大小以适应窗口
                window_width = self.image_label.winfo_width()
                window_height = self.image_label.winfo_height()

                if window_width > 1 and window_height > 1:  # 确保窗口已经渲染
                    # 计算缩放比例
                    width_ratio = window_width / pil_image.width
                    height_ratio = window_height / pil_image.height
                    ratio = min(width_ratio, height_ratio, 1.0)  # 不放大，只缩小

                    new_width = int(pil_image.width * ratio)
                    new_height = int(pil_image.height * ratio)

                    pil_image = pil_image.resize((new_width, new_height), Image.Resampling.LANCZOS)

                # 转换为CTkImage
                ctk_image = ctk.CTkImage(
                    light_image=pil_image,
                    dark_image=pil_image,
                    size=(pil_image.width, pil_image.height)
                )

                self.image_label.configure(image=ctk_image, text="")
                self.image_label.image = ctk_image  # 保持引用

                self.status_label.configure(text=f"✅ 截图已更新 ({datetime.now().strftime('%H:%M:%S')})")

            else:
                # 尝试解析JSON错误
                try:
                    error_data = response.json()
                    error_msg = error_data.get('error', '未知错误')
                except:
                    error_msg = f"HTTP {response.status_code}"

                self.status_label.configure(text=f"❌ 获取失败: {error_msg}")
                messagebox.showerror("错误", f"获取截图失败:\n{error_msg}")

        except requests.exceptions.Timeout:
            self.status_label.configure(text="❌ 请求超时")
            messagebox.showerror("错误", "请求超时，请检查服务器是否正常运行")
        except requests.exceptions.ConnectionError:
            self.status_label.configure(text="❌ 连接失败")
            messagebox.showerror("错误", f"无法连接到 {ip}:{port}\n请检查:\n1. 服务器IP是否正确\n2. Web服务是否正常运行\n3. 网络是否畅通")
        except Exception as e:
            self.status_label.configure(text=f"❌ 错误: {str(e)}")
            messagebox.showerror("错误", f"发生错误:\n{e}")

    def toggle_auto_refresh(self):
        """切换自动刷新"""
        if self.auto_refresh_var.get():
            self.auto_refresh_active = True
            self.auto_refresh_loop()
        else:
            self.auto_refresh_active = False

    def auto_refresh_loop(self):
        """自动刷新循环"""
        if self.auto_refresh_active and self.auto_refresh_var.get():
            self.refresh_screenshot()
            self.window.after(5000, self.auto_refresh_loop)  # 5秒后再次执行


def show_browser_viewer():
    """显示浏览器查看器"""
    viewer = WebBrowserViewer()
    return viewer


if __name__ == "__main__":
    # 测试
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")

    root = ctk.CTk()
    root.withdraw()  # 隐藏主窗口

    viewer = show_browser_viewer()
    root.mainloop()
