# -*- coding: utf-8 -*-
"""
多服务器控制中心 - 主窗口GUI
"""
import customtkinter as ctk
from tkinter import messagebox
import logging
from typing import Optional

from core.config_manager import ConfigManager
from core.user_manager import UserManager
from core.server_manager import ServerManager
from core.deployment_mode_manager import DeploymentModeManager

# 配置CustomTkinter主题
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

# 全局字体大小配置
FONT_SIZE_SMALL = 12
FONT_SIZE_NORMAL = 14
FONT_SIZE_LARGE = 16
FONT_SIZE_TITLE = 18

logger = logging.getLogger(__name__)

class MainWindow:
    """主窗口类"""

    def __init__(self, config_manager: ConfigManager, user_manager: UserManager, server_manager: ServerManager):
        # 核心管理器
        self.config_manager = config_manager
        self.user_manager = user_manager
        self.server_manager = server_manager
        self.mode_manager = DeploymentModeManager()

        # 初始化主窗口
        self.root = ctk.CTk()
        self.setup_window()

        # GUI组件
        self.notebook: Optional[ctk.CTkTabview] = None

        # 面板延迟加载标记
        self.panels_loaded = {
            "用户管理": False,
            "服务器管理": False,
            "绑定关系": False,
            "批量部署": False,
            "批量部署(Web)": False,
            "团队密码": False,
            "订单监控": False,
            # "Token检测": False,  # ❌ 已移除
            "交易功能": False,
            "交易功能(Web)": False,
            "每日交易量": False,
            "磨损统计": False,
            "Alpha交易": False,
            "账户交易": False,
            "日志查看": False
        }

        # 创建界面
        self.create_widgets()

        logger.info("主窗口初始化完成")

    def setup_window(self):
        """设置主窗口属性"""
        self.root.title("多服务器一对一用户交易控制中心")

        # 设置全屏
        self.root.state('zoomed')  # Windows全屏
        self.root.minsize(1000, 600)

        # 窗口关闭事件
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)

    def center_window(self):
        """窗口居中显示"""
        self.root.update_idletasks()
        width = self.root.winfo_width()
        height = self.root.winfo_height()
        x = (self.root.winfo_screenwidth() // 2) - (width // 2)
        y = (self.root.winfo_screenheight() // 2) - (height // 2)
        self.root.geometry(f'{width}x{height}+{x}+{y}')

    def create_widgets(self):
        """创建GUI组件"""
        try:
            # 创建主框架 - 移除padding，直接使用整个窗口空间
            self.main_frame = ctk.CTkFrame(self.root)
            self.main_frame.pack(fill="both", expand=True)

            # 创建标签页 - 统一使用5px padding
            self.notebook = ctk.CTkTabview(self.main_frame)
            self.notebook.pack(fill="both", expand=True, padx=5, pady=5)

            # 添加标签页（但不立即创建内容）
            self.create_tabs()

            # 绑定标签页切换事件
            self.notebook._segmented_button.configure(command=self.on_tab_change)

        except Exception as e:
            logger.error(f"创建GUI组件失败: {e}")
            messagebox.showerror("界面错误", f"创建界面失败:\n{e}")

    def create_tabs(self):
        """创建标签页（延迟加载）"""
        # 只创建标签页容器，不创建内容
        self.users_tab = self.notebook.add("用户管理")
        self.servers_tab = self.notebook.add("服务器管理")
        self.bindings_tab = self.notebook.add("绑定关系")
        self.deploy_tab = self.notebook.add("批量部署")
        self.web_deploy_tab = self.notebook.add("批量部署(Web)")
        self.team_password_tab = self.notebook.add("团队密码")
        self.monitor_tab = self.notebook.add("订单监控")
        # self.token_check_tab = self.notebook.add("Token检测")  # ❌ 已移除
        self.trading_tab = self.notebook.add("交易功能")
        self.web_trading_tab = self.notebook.add("交易功能(Web)")
        self.volume_tab = self.notebook.add("每日交易量")
        self.wear_tab = self.notebook.add("磨损统计")
        self.alpha_trading_tab = self.notebook.add("Alpha交易")
        self.account_trading_tab = self.notebook.add("账户交易")
        self.logs_tab = self.notebook.add("日志查看")

        # 立即加载第一个标签页（用户管理）
        self.create_users_tab()
        self.panels_loaded["用户管理"] = True

    def on_tab_change(self, tab_name: str):
        """标签页切换时的回调"""
        try:
            # 如果该标签页还没加载，则加载它
            if not self.panels_loaded.get(tab_name, False):
                logger.info(f"延迟加载标签页: {tab_name}")

                if tab_name == "用户管理":
                    self.create_users_tab()
                elif tab_name == "服务器管理":
                    self.create_servers_tab()
                elif tab_name == "绑定关系":
                    self.create_bindings_tab()
                elif tab_name == "批量部署":
                    self.create_deploy_tab()
                elif tab_name == "批量部署(Web)":
                    self.create_web_deploy_tab()
                elif tab_name == "团队密码":
                    self.create_team_password_tab()
                elif tab_name == "订单监控":
                    self.create_monitor_tab()
                # elif tab_name == "Token检测":  # ❌ 已移除
                #     self.create_token_check_tab()
                elif tab_name == "交易功能":
                    self.create_trading_tab()
                elif tab_name == "交易功能(Web)":
                    self.create_web_trading_tab()
                elif tab_name == "每日交易量":
                    self.create_volume_tab()
                elif tab_name == "磨损统计":
                    self.create_wear_tab()
                elif tab_name == "Alpha交易":
                    self.create_alpha_trading_tab()
                elif tab_name == "账户交易":
                    self.create_account_trading_tab()
                elif tab_name == "日志查看":
                    self.create_logs_tab()

                self.panels_loaded[tab_name] = True
                logger.info(f"标签页 {tab_name} 加载完成")

            # 调用原始的标签页切换逻辑
            self.notebook.set(tab_name)

        except Exception as e:
            logger.error(f"切换标签页 {tab_name} 失败: {e}")
            import traceback
            logger.error(traceback.format_exc())

    def create_users_tab(self):
        """创建用户管理标签页"""
        # 创建用户管理面板
        try:
            from gui.panels.user_panel import UserPanel
            self.user_panel = UserPanel(self.users_tab, self.user_manager, self.config_manager)
        except Exception as e:
            logger.error(f"创建用户管理面板失败: {e}")
            error_label = ctk.CTkLabel(self.users_tab, text=f"加载失败: {e}")
            error_label.pack(pady=20)

    def create_servers_tab(self):
        """创建服务器管理标签页"""
        # 创建服务器管理面板
        try:
            from gui.panels.server_panel import ServerPanel
            self.server_panel = ServerPanel(self.servers_tab, self.server_manager, self.config_manager)
        except Exception as e:
            logger.error(f"创建服务器管理面板失败: {e}")
            error_label = ctk.CTkLabel(self.servers_tab, text=f"加载失败: {e}")
            error_label.pack(pady=20)

    def create_bindings_tab(self):
        """创建绑定关系标签页"""
        # 创建绑定关系面板
        try:
            from gui.panels.binding_panel import BindingPanel
            self.binding_panel = BindingPanel(self.bindings_tab, self.config_manager, self.user_manager, self.server_manager)
        except Exception as e:
            logger.error(f"创建绑定关系面板失败: {e}")
            error_label = ctk.CTkLabel(self.bindings_tab, text=f"加载失败: {e}")
            error_label.pack(pady=20)

    def create_deploy_tab(self):
        """创建批量部署标签页"""
        # 创建批量部署面板
        try:
            from gui.panels.deploy_panel import DeployPanel
            self.deploy_panel = DeployPanel(self.deploy_tab, self.config_manager, self.user_manager, self.server_manager)
        except Exception as e:
            logger.error(f"创建批量部署面板失败: {e}")
            error_label = ctk.CTkLabel(self.deploy_tab, text=f"加载失败: {e}")
            error_label.pack(pady=20)

    def create_web_deploy_tab(self):
        """创建批量部署(Web)标签页"""
        # 创建Web批量部署面板
        try:
            from gui.panels.web_deploy_panel import WebDeployPanel
            self.web_deploy_panel = WebDeployPanel(self.web_deploy_tab, self.config_manager, self.user_manager, self.server_manager, self.mode_manager)
        except Exception as e:
            logger.error(f"创建批量部署(Web)面板失败: {e}")
            error_label = ctk.CTkLabel(self.web_deploy_tab, text=f"加载失败: {e}")
            error_label.pack(pady=20)

    def create_team_password_tab(self):
        """创建团队密码管理标签页"""
        # 创建团队密码管理面板
        try:
            from gui.panels.team_password_panel import TeamPasswordPanel
            self.team_password_panel = TeamPasswordPanel(self.team_password_tab, self.config_manager, self.user_manager, self.server_manager)
        except Exception as e:
            logger.error(f"创建团队密码管理面板失败: {e}")
            error_label = ctk.CTkLabel(self.team_password_tab, text=f"加载失败: {e}")
            error_label.pack(pady=20)

    def create_monitor_tab(self):
        """创建订单监控标签页"""
        # 创建订单监控面板
        try:
            from gui.panels.monitor_manager_panel import MonitorManagerPanel
            self.monitor_panel = MonitorManagerPanel(self.monitor_tab)
            self.monitor_panel.pack(fill="both", expand=True)
        except Exception as e:
            logger.error(f"创建订单监控面板失败: {e}")
            error_label = ctk.CTkLabel(self.monitor_tab, text=f"加载失败: {e}")
            error_label.pack(pady=20)

    # ❌ Token检测面板已移除
    # def create_token_check_tab(self):
    #     """创建Token检测标签页"""
    #     # 创建Token检测面板
    #     try:
    #         from gui.panels.token_check_panel import TokenCheckPanel
    #         self.token_check_panel = TokenCheckPanel(self.token_check_tab, self.config_manager, self.user_manager, self.server_manager)
    #     except Exception as e:
    #         logger.error(f"创建Token检测面板失败: {e}")
    #         error_label = ctk.CTkLabel(self.token_check_tab, text=f"加载失败: {e}")
    #         error_label.pack(pady=20)

    def create_trading_tab(self):
        """创建交易功能标签页"""
        # 创建交易功能面板
        try:
            from gui.panels.trading_panel import TradingPanel
            self.trading_panel = TradingPanel(self.trading_tab, self.config_manager, self.user_manager, self.server_manager, self.mode_manager)
        except Exception as e:
            logger.error(f"创建交易功能面板失败: {e}")
            error_label = ctk.CTkLabel(self.trading_tab, text=f"加载失败: {e}")
            error_label.pack(pady=20)

    def create_web_trading_tab(self):
        """创建交易功能(Web)标签页"""
        # 创建Web交易功能面板
        try:
            from gui.panels.web_trading_panel import WebTradingPanel
            self.web_trading_panel = WebTradingPanel(self.web_trading_tab, self.config_manager, self.user_manager, self.server_manager, self.mode_manager)
        except Exception as e:
            logger.error(f"创建交易功能(Web)面板失败: {e}")
            error_label = ctk.CTkLabel(self.web_trading_tab, text=f"加载失败: {e}")
            error_label.pack(pady=20)

    def create_volume_tab(self):
        """创建每日交易量标签页"""
        # 创建每日交易量面板
        try:
            from gui.panels.volume_panel import VolumePanel
            self.volume_panel = VolumePanel(self.volume_tab, self.config_manager, self.user_manager, self.server_manager)
        except Exception as e:
            logger.error(f"创建每日交易量面板失败: {e}")
            error_label = ctk.CTkLabel(self.volume_tab, text=f"加载失败: {e}")
            error_label.pack(pady=20)

    def create_wear_tab(self):
        """创建磨损统计标签页"""
        # 创建磨损统计面板
        try:
            from gui.panels.wear_panel import WearPanel
            self.wear_panel = WearPanel(self.wear_tab, self.config_manager, self.user_manager, self.server_manager)
        except Exception as e:
            logger.error(f"创建磨损统计面板失败: {e}")
            error_label = ctk.CTkLabel(self.wear_tab, text=f"加载失败: {e}")
            error_label.pack(pady=20)

    def create_alpha_trading_tab(self):
        """创建Alpha交易标签页"""
        # 创建Alpha交易面板
        try:
            from gui.panels.advanced_trading_panel import AdvancedTradingPanel
            self.alpha_trading_panel = AdvancedTradingPanel(self.alpha_trading_tab, self.config_manager, self.user_manager, self.server_manager, self.mode_manager)
        except Exception as e:
            logger.error(f"创建Alpha交易面板失败: {e}")
            error_label = ctk.CTkLabel(self.alpha_trading_tab, text=f"加载失败: {e}")
            error_label.pack(pady=20)

    def create_account_trading_tab(self):
        """创建账户交易标签页"""
        # 创建账户交易面板
        try:
            from gui.panels.account_trading_panel import AccountTradingPanel
            self.account_trading_panel = AccountTradingPanel(self.account_trading_tab, self.config_manager, self.user_manager, self.server_manager)
        except Exception as e:
            logger.error(f"创建账户交易面板失败: {e}")
            error_label = ctk.CTkLabel(self.account_trading_tab, text=f"加载失败: {e}")
            error_label.pack(pady=20)

    def create_logs_tab(self):
        """创建日志查看标签页"""
        # 创建日志查看面板
        try:
            from gui.panels.log_panel import LogPanel
            self.log_panel = LogPanel(self.logs_tab)
        except Exception as e:
            logger.error(f"创建日志查看面板失败: {e}")
            error_label = ctk.CTkLabel(self.logs_tab, text=f"加载失败: {e}")
            error_label.pack(pady=20)

    def on_closing(self):
        """窗口关闭事件处理"""
        try:
            logger.info("用户关闭窗口，应用程序退出")
            self.root.destroy()
        except Exception as e:
            logger.error(f"关闭窗口时发生错误: {e}")

    def run(self):
        """运行主循环"""
        try:
            self.root.mainloop()
        except Exception as e:
            logger.error(f"GUI主循环异常: {e}")
            raise