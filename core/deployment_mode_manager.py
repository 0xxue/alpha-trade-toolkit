# -*- coding: utf-8 -*-
"""
部署模式管理器
管理用户的部署模式（API或Web）
"""
import json
import os
import logging
from datetime import datetime
from typing import Optional, List, Dict

logger = logging.getLogger(__name__)


class DeploymentModeManager:
    """用户部署模式管理器"""

    def __init__(self, config_dir: str = "config"):
        self.config_dir = config_dir
        self.config_file = os.path.join(config_dir, "deployment_mode.json")
        self.modes: Dict[str, dict] = {}  # {username: mode_info}

        # 确保目录存在
        os.makedirs(config_dir, exist_ok=True)

        # 加载配置
        self.load_modes()

    def load_modes(self):
        """加载部署模式配置"""
        try:
            if os.path.exists(self.config_file):
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    self.modes = json.load(f)
                logger.info(f"加载了 {len(self.modes)} 个用户的部署模式")
            else:
                self.modes = {}
                self.save_modes()
                logger.info("创建了新的部署模式配置文件")
        except Exception as e:
            logger.error(f"加载部署模式失败: {e}")
            self.modes = {}

    def reload_modes(self):
        """重新加载部署模式配置"""
        self.modes.clear()
        self.load_modes()
        logger.info(f"重新加载了 {len(self.modes)} 个用户的部署模式")

    def save_modes(self):
        """保存部署模式配置"""
        try:
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(self.modes, f, indent=2, ensure_ascii=False)
            logger.debug("部署模式配置已保存")
        except Exception as e:
            logger.error(f"保存部署模式失败: {e}")
            raise

    def set_mode(
        self,
        username: str,
        mode: str,
        server_ip: str,
        browser_headless: Optional[bool] = None,
        test_mode: Optional[bool] = None,
        web_port: Optional[int] = None
    ):
        """
        设置用户部署模式

        Args:
            username: 用户名
            mode: 'api' 或 'web'
            server_ip: 服务器IP
            browser_headless: 是否无头模式（仅Web模式有效）
            test_mode: 是否测试模式（仅Web模式有效，True=扫码后保持显示页面）
            web_port: Web服务端口（仅Web模式有效，自动分配）
        """
        if mode not in ['api', 'web']:
            raise ValueError(f"无效的模式: {mode}，只能是 'api' 或 'web'")

        # 如果是Web模式且未指定端口，自动分配
        if mode == 'web' and web_port is None:
            web_port = self._allocate_port(server_ip)

        self.modes[username] = {
            'mode': mode,
            'deployed_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'server_ip': server_ip,
            'browser_headless': browser_headless if mode == 'web' else None,
            'test_mode': test_mode if mode == 'web' else None,
            'web_port': web_port if mode == 'web' else None
        }

        self.save_modes()
        logger.info(f"用户 {username} 的部署模式已设置为: {mode}" + (f", 端口: {web_port}" if web_port else ""))

    def get_mode(self, username: str) -> Optional[str]:
        """
        获取用户部署模式

        Args:
            username: 用户名

        Returns:
            'api', 'web', 或 None（未部署）
        """
        if username in self.modes:
            return self.modes[username]['mode']
        return None

    def get_mode_info(self, username: str) -> Optional[dict]:
        """
        获取用户部署模式详细信息

        Args:
            username: 用户名

        Returns:
            模式详细信息字典，或None
        """
        return self.modes.get(username)

    def get_web_port(self, username: str) -> Optional[int]:
        """
        获取用户的Web服务端口

        Args:
            username: 用户名

        Returns:
            端口号，或None（未部署或不是Web模式）
        """
        info = self.modes.get(username)
        if info and info.get('mode') == 'web':
            return info.get('web_port')
        return None

    def _allocate_port(self, server_ip: str) -> int:
        """
        为指定服务器上的用户分配一个可用端口

        Args:
            server_ip: 服务器IP

        Returns:
            分配的端口号(从5002开始)
        """
        # 获取该服务器上已使用的端口
        used_ports = set()
        for username, info in self.modes.items():
            if info.get('server_ip') == server_ip and info.get('mode') == 'web':
                port = info.get('web_port')
                if port:
                    used_ports.add(port)

        # 从5002开始查找可用端口
        port = 5002
        while port in used_ports:
            port += 1

        return port

    def is_api_mode(self, username: str) -> bool:
        """判断是否为API模式"""
        return self.get_mode(username) == 'api'

    def is_web_mode(self, username: str) -> bool:
        """判断是否为Web模式"""
        return self.get_mode(username) == 'web'

    def is_deployed(self, username: str) -> bool:
        """判断用户是否已部署"""
        return username in self.modes

    def get_all_api_users(self) -> List[str]:
        """获取所有API模式用户"""
        return [u for u, m in self.modes.items() if m['mode'] == 'api']

    def get_all_web_users(self) -> List[str]:
        """获取所有Web模式用户"""
        return [u for u, m in self.modes.items() if m['mode'] == 'web']

    def get_all_deployed_users(self) -> List[str]:
        """获取所有已部署用户"""
        return list(self.modes.keys())

    def clear_mode(self, username: str):
        """
        清除用户部署模式

        Args:
            username: 用户名
        """
        if username in self.modes:
            del self.modes[username]
            self.save_modes()
            logger.info(f"用户 {username} 的部署模式已清除")

    def get_stats(self) -> dict:
        """
        获取部署统计信息

        Returns:
            {
                'total': 总部署数,
                'api_count': API模式数量,
                'web_count': Web模式数量,
                'web_headless': Web无头模式数量,
                'web_headed': Web有头模式数量
            }
        """
        api_users = self.get_all_api_users()
        web_users = self.get_all_web_users()

        web_headless_count = sum(
            1 for u in web_users
            if self.modes[u].get('browser_headless', False)
        )
        web_headed_count = len(web_users) - web_headless_count

        return {
            'total': len(self.modes),
            'api_count': len(api_users),
            'web_count': len(web_users),
            'web_headless': web_headless_count,
            'web_headed': web_headed_count
        }

    def switch_mode(
        self,
        username: str,
        new_mode: str,
        server_ip: str,
        browser_headless: Optional[bool] = None,
        test_mode: Optional[bool] = None,
        web_port: Optional[int] = None
    ):
        """
        切换用户的部署模式

        Args:
            username: 用户名
            new_mode: 新模式 ('api' 或 'web')
            server_ip: 服务器IP
            browser_headless: 是否无头模式（仅Web模式）
            test_mode: 是否测试模式（仅Web模式）
            web_port: Web服务端口（仅Web模式，自动分配）
        """
        old_mode = self.get_mode(username)

        if old_mode == new_mode:
            logger.warning(f"用户 {username} 已经是 {new_mode} 模式")
            return

        self.set_mode(username, new_mode, server_ip, browser_headless, test_mode, web_port)
        logger.info(f"用户 {username} 的模式已从 {old_mode} 切换到 {new_mode}")

    def get_mode_by_server(self, server_ip: str) -> List[dict]:
        """
        获取指定服务器上的所有用户部署信息

        Args:
            server_ip: 服务器IP

        Returns:
            用户列表，每项包含 username 和 mode
        """
        result = []
        for username, info in self.modes.items():
            if info.get('server_ip') == server_ip:
                result.append({
                    'username': username,
                    'mode': info['mode'],
                    'deployed_at': info.get('deployed_at'),
                    'browser_headless': info.get('browser_headless'),
                    'test_mode': info.get('test_mode')
                })
        return result

    def export_to_file(self, export_path: str):
        """
        导出配置到文件

        Args:
            export_path: 导出文件路径
        """
        try:
            with open(export_path, 'w', encoding='utf-8') as f:
                json.dump(self.modes, f, indent=2, ensure_ascii=False)
            logger.info(f"配置已导出到: {export_path}")
        except Exception as e:
            logger.error(f"导出配置失败: {e}")
            raise

    def import_from_file(self, import_path: str):
        """
        从文件导入配置

        Args:
            import_path: 导入文件路径
        """
        try:
            with open(import_path, 'r', encoding='utf-8') as f:
                imported_modes = json.load(f)

            # 合并配置
            self.modes.update(imported_modes)
            self.save_modes()

            logger.info(f"已从 {import_path} 导入 {len(imported_modes)} 个配置")
        except Exception as e:
            logger.error(f"导入配置失败: {e}")
            raise
