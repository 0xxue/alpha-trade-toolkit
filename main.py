# -*- coding: utf-8 -*-
"""
多服务器一对一用户交易系统 - 主启动文件
"""
import os
import sys
import logging
import logging.handlers
from pathlib import Path

# 添加项目根目录到Python路径
PROJECT_ROOT = Path(__file__).parent
sys.path.insert(0, str(PROJECT_ROOT))

def setup_logging():
    """设置日志系统"""
    try:
        # 确保日志目录存在
        logs_dir = PROJECT_ROOT / "logs"
        logs_dir.mkdir(exist_ok=True)

        # 创建日志格式器
        formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )

        # 创建文件处理器
        log_file = logs_dir / "app.log"
        file_handler = logging.handlers.RotatingFileHandler(
            log_file,
            maxBytes=10*1024*1024,  # 10MB
            backupCount=5,
            encoding='utf-8'
        )
        file_handler.setFormatter(formatter)
        file_handler.setLevel(logging.DEBUG)

        # 创建控制台处理器
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        console_handler.setLevel(logging.INFO)

        # 配置根日志记录器
        root_logger = logging.getLogger()
        root_logger.setLevel(logging.DEBUG)
        root_logger.addHandler(file_handler)
        root_logger.addHandler(console_handler)

        return True

    except Exception as e:
        print(f"设置日志系统失败: {e}")
        return False

def check_dependencies():
    """检查依赖包"""
    try:
        import customtkinter
        import paramiko

        logger = logging.getLogger(__name__)
        logger.info("所有依赖包检查通过")
        return True

    except ImportError as e:
        missing_package = str(e).split("'")[1] if "'" in str(e) else str(e)
        print(f"缺少依赖包: {missing_package}")
        print("请运行: pip install customtkinter paramiko")
        return False

def create_sample_files():
    """创建示例文件"""
    try:
        logger = logging.getLogger(__name__)

        # 创建示例服务器配置文件
        config_dir = PROJECT_ROOT / "config"
        config_dir.mkdir(exist_ok=True)

        servers_file = config_dir / "servers.txt"
        if not servers_file.exists():
            sample_servers_content = """# 服务器列表配置文件
# 格式: IP:SSH端口:用户名:密码
# 示例:
"""
            with open(servers_file, 'w', encoding='utf-8') as f:
                f.write(sample_servers_content)
            logger.info(f"创建了示例服务器配置文件: {servers_file}")

        # 确保用户目录存在
        account_dir = PROJECT_ROOT / "account"
        account_dir.mkdir(exist_ok=True)

        return True

    except Exception as e:
        logger.error(f"创建示例文件失败: {e}")
        return False

def main():
    """主函数"""
    print("="*60)
    print("多服务器一对一用户交易系统启动中...")
    print("="*60)

    # 1. 设置日志系统
    if not setup_logging():
        print("日志系统初始化失败")
        return 1

    logger = logging.getLogger(__name__)
    logger.info("="*60)
    logger.info("多服务器一对一用户交易系统启动")
    logger.info(f"项目路径: {PROJECT_ROOT}")
    logger.info("="*60)

    try:
        # 2. 检查依赖包
        logger.info("检查依赖包...")
        if not check_dependencies():
            logger.error("依赖包检查失败")
            return 1


        # 4. 初始化核心管理器
        logger.info("初始化核心管理器...")
        from core.config_manager import ConfigManager
        from core.user_manager import UserManager
        from core.server_manager import ServerManager

        config_manager = ConfigManager()
        user_manager = UserManager()
        server_manager = ServerManager()

        logger.info("核心管理器初始化完成")

        # 5. 启动GUI应用
        logger.info("启动GUI界面...")
        from gui.main_window import MainWindow

        # 创建并运行主窗口
        app = MainWindow(
            config_manager=config_manager,
            user_manager=user_manager,
            server_manager=server_manager
        )
        logger.info("GUI界面已启动")

        # 运行主循环
        app.run()

        logger.info("应用程序正常退出")
        return 0

    except KeyboardInterrupt:
        logger.info("用户中断，应用程序退出")
        return 0

    except Exception as e:
        logger.error(f"应用程序异常: {e}")
        import traceback
        logger.error(f"异常详情:\n{traceback.format_exc()}")

        # 显示错误对话框
        try:
            import tkinter as tk
            from tkinter import messagebox
            root = tk.Tk()
            root.withdraw()  # 隐藏主窗口
            messagebox.showerror(
                "程序错误",
                f"程序运行时发生错误:\n\n{str(e)}\n\n详细信息请查看日志文件。"
            )
        except:
            print(f"程序运行时发生错误: {e}")

        return 1

if __name__ == "__main__":
    # 设置工作目录为脚本所在目录
    os.chdir(PROJECT_ROOT)

    # 运行主程序
    exit_code = main()

    # 等待用户按键（可选）
    if len(sys.argv) > 1 and sys.argv[1] == "--pause":
        try:
            input("\n按回车键退出...")
        except:
            pass

    sys.exit(exit_code)