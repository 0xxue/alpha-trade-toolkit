# -*- coding: utf-8 -*-
"""
配置管理器 - 管理服务器绑定关系和系统配置
"""
import json
import os
import time
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, asdict
import logging

logger = logging.getLogger(__name__)

@dataclass
class ServerInfo:
    """服务器信息"""
    ip: str
    ssh_port: int
    ssh_user: str
    ssh_password: str

    @classmethod
    def from_string(cls, server_str: str):
        """从字符串格式创建服务器信息: IP:用户名:密码 或 IP:端口:用户名:密码"""
        parts = server_str.split(':')

        if len(parts) == 3:
            # 新格式: IP:用户名:密码 (默认端口22)
            return cls(
                ip=parts[0],
                ssh_port=22,  # 默认SSH端口
                ssh_user=parts[1],
                ssh_password=parts[2]
            )
        elif len(parts) == 4:
            # 旧格式: IP:端口:用户名:密码
            return cls(
                ip=parts[0],
                ssh_port=int(parts[1]),
                ssh_user=parts[2],
                ssh_password=parts[3]
            )
        else:
            raise ValueError(f"服务器信息格式错误，应该是 IP:用户名:密码 或 IP:端口:用户名:密码: {server_str}")

    def to_string(self) -> str:
        """转换为字符串格式"""
        return f"{self.ip}:{self.ssh_port}:{self.ssh_user}:{self.ssh_password}"

    def __str__(self):
        return f"{self.ip}:{self.ssh_port}"

@dataclass
class UserBinding:
    """用户绑定信息"""
    username: str
    server_info: ServerInfo
    bind_time: str
    status: str = "active"  # active, inactive, error

    def to_dict(self) -> Dict:
        """转换为字典"""
        return {
            "server_ip": self.server_info.ip,
            "ssh_port": self.server_info.ssh_port,
            "ssh_user": self.server_info.ssh_user,
            "ssh_password": self.server_info.ssh_password,
            "bind_time": self.bind_time,
            "status": self.status
        }

class ConfigManager:
    """配置管理器"""

    def __init__(self, config_dir: str = "config"):
        self.config_dir = config_dir
        self.bindings_file = os.path.join(config_dir, "server_bindings.json")
        # 优先使用machine目录下的servers.txt，如果不存在则使用config目录
        machine_servers_file = "machine/servers.txt"
        if os.path.exists(machine_servers_file):
            self.servers_file = machine_servers_file
        else:
            self.servers_file = os.path.join(config_dir, "servers.txt")

        # 确保目录存在
        os.makedirs(config_dir, exist_ok=True)

        # 加载配置
        self.bindings: Dict[str, UserBinding] = {}
        self.available_servers: List[ServerInfo] = []

        self.load_servers()
        self.load_bindings()

        logger.info(f"配置管理器初始化完成，加载{len(self.available_servers)}台服务器，{len(self.bindings)}个绑定")

    def reload_servers(self):
        """重新加载服务器列表"""
        self.available_servers.clear()
        self.load_servers()
        logger.info(f"重新加载了{len(self.available_servers)}台服务器")

    def reload_bindings(self):
        """重新加载绑定关系"""
        self.bindings.clear()
        self.load_bindings()
        logger.info(f"重新加载了{len(self.bindings)}个用户绑定")

    def load_servers(self):
        """加载服务器列表"""
        try:
            if os.path.exists(self.servers_file):
                with open(self.servers_file, 'r', encoding='utf-8') as f:
                    for line_num, line in enumerate(f, 1):
                        line = line.strip()
                        if line and not line.startswith('#'):
                            try:
                                # 注意：不要去掉末尾的点号，因为密码可能包含点号
                                server = ServerInfo.from_string(line)
                                self.available_servers.append(server)
                                logger.debug(f"加载服务器: {server}")
                            except ValueError as e:
                                logger.warning(f"跳过无效服务器配置 (第{line_num}行): {line} - {e}")
                logger.info(f"从 {self.servers_file} 加载了{len(self.available_servers)}台服务器")
            else:
                logger.warning(f"服务器配置文件不存在: {self.servers_file}")
                # 创建示例文件
                self.create_sample_servers_file()

        except Exception as e:
            logger.error(f"加载服务器列表失败: {e}")

    def create_sample_servers_file(self):
        """创建示例服务器文件"""
        sample_content = """# 服务器列表配置文件
# 格式: IP:SSH端口:用户名:密码
# 示例:
"""
        with open(self.servers_file, 'w', encoding='utf-8') as f:
            f.write(sample_content)
        logger.info(f"创建了示例服务器配置文件: {self.servers_file}")

    def load_bindings(self):
        """加载绑定关系"""
        try:
            if os.path.exists(self.bindings_file):
                with open(self.bindings_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)

                bindings_data = data.get('bindings', {})
                for username, binding_info in bindings_data.items():
                    try:
                        server_info = ServerInfo(
                            ip=binding_info['server_ip'],
                            ssh_port=binding_info['ssh_port'],
                            ssh_user=binding_info['ssh_user'],
                            ssh_password=binding_info['ssh_password']
                        )

                        user_binding = UserBinding(
                            username=username,
                            server_info=server_info,
                            bind_time=binding_info['bind_time'],
                            status=binding_info.get('status', 'active')
                        )

                        self.bindings[username] = user_binding

                    except KeyError as e:
                        logger.warning(f"跳过无效绑定配置: {username} - 缺少字段: {e}")

                logger.info(f"加载了{len(self.bindings)}个用户绑定")
            else:
                # 创建默认配置文件
                self.save_bindings()

        except Exception as e:
            logger.error(f"加载绑定关系失败: {e}")

    def save_bindings(self):
        """保存绑定关系"""
        try:
            # 构建保存数据
            bindings_data = {}
            for username, binding in self.bindings.items():
                bindings_data[username] = binding.to_dict()

            # 获取可用服务器列表
            available_servers = []
            bound_servers = {binding.server_info.to_string() for binding in self.bindings.values()}

            for server in self.available_servers:
                if server.to_string() not in bound_servers:
                    available_servers.append(server.to_string())

            data = {
                "bindings": bindings_data,
                "available_servers": available_servers
            }

            with open(self.bindings_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)

            logger.info("绑定关系保存成功")

        except Exception as e:
            logger.error(f"保存绑定关系失败: {e}")
            raise

    def get_user_binding(self, username: str) -> Optional[UserBinding]:
        """获取用户绑定信息"""
        return self.bindings.get(username)

    def get_all_bindings(self) -> Dict[str, UserBinding]:
        """获取所有绑定关系"""
        return self.bindings.copy()

    def get_available_servers(self) -> List[ServerInfo]:
        """获取可用服务器列表（未绑定的）"""
        bound_servers = {binding.server_info.to_string() for binding in self.bindings.values()}
        return [server for server in self.available_servers if server.to_string() not in bound_servers]

    def get_all_servers(self) -> List[ServerInfo]:
        """获取所有服务器列表"""
        return self.available_servers.copy()

    def bind_user_to_server(self, username: str, server_info: ServerInfo) -> bool:
        """绑定用户到服务器"""
        try:
            # 检查服务器是否已被绑定
            for existing_username, binding in self.bindings.items():
                if binding.server_info.to_string() == server_info.to_string():
                    if existing_username != username:
                        logger.error(f"服务器{server_info}已被用户{existing_username}绑定")
                        return False

            # 创建绑定
            binding = UserBinding(
                username=username,
                server_info=server_info,
                bind_time=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                status="active"
            )

            self.bindings[username] = binding
            self.save_bindings()

            logger.info(f"用户{username}绑定到服务器{server_info}成功")
            return True

        except Exception as e:
            logger.error(f"绑定用户到服务器失败: {e}")
            return False

    def unbind_user(self, username: str) -> bool:
        """解绑用户"""
        try:
            if username in self.bindings:
                binding = self.bindings[username]
                del self.bindings[username]
                self.save_bindings()

                logger.info(f"用户{username}从服务器{binding.server_info}解绑成功")
                return True
            else:
                logger.warning(f"用户{username}未找到绑定关系")
                return False

        except Exception as e:
            logger.error(f"解绑用户失败: {e}")
            return False

    def save_servers(self):
        """保存服务器列表到servers.txt"""
        try:
            with open(self.servers_file, 'w', encoding='utf-8') as f:
                for server in self.available_servers:
                    # 格式：IP:SSH用户:SSH密码
                    f.write(f"{server.ip}:{server.ssh_user}:{server.ssh_password}\n")
            logger.info(f"服务器列表已保存到 {self.servers_file}，共 {len(self.available_servers)} 台")
            return True
        except Exception as e:
            logger.error(f"保存服务器列表失败: {e}")
            return False

    def remove_server_by_ip(self, server_ip: str) -> bool:
        """根据IP删除服务器配置（仅删除未绑定用户的服务器）"""
        try:
            # 检查是否有用户绑定到这个IP
            bound_users = [username for username, binding in self.bindings.items()
                          if binding.server_info.ip == server_ip]

            if bound_users:
                logger.warning(f"服务器 {server_ip} 仍有 {len(bound_users)} 个用户绑定，无法删除")
                return False

            # 从服务器列表中删除
            initial_count = len(self.available_servers)
            self.available_servers = [s for s in self.available_servers if s.ip != server_ip]
            removed_count = initial_count - len(self.available_servers)

            if removed_count > 0:
                self.save_servers()
                logger.info(f"服务器 {server_ip} 配置已删除")
                return True
            else:
                logger.warning(f"服务器 {server_ip} 不存在于配置中")
                return False

        except Exception as e:
            logger.error(f"删除服务器配置失败: {e}")
            return False

    def update_binding_status(self, username: str, status: str) -> bool:
        """更新绑定状态"""
        try:
            if username in self.bindings:
                self.bindings[username].status = status
                self.save_bindings()
                logger.info(f"用户{username}状态更新为{status}")
                return True
            else:
                logger.warning(f"用户{username}未找到绑定关系")
                return False

        except Exception as e:
            logger.error(f"更新绑定状态失败: {e}")
            return False

    def auto_bind_user(self, username: str) -> Optional[ServerInfo]:
        """自动绑定用户到可用服务器"""
        available_servers = self.get_available_servers()
        if not available_servers:
            logger.warning("没有可用的服务器进行自动绑定")
            return None

        # 选择第一个可用服务器
        server = available_servers[0]
        if self.bind_user_to_server(username, server):
            return server

        return None

    def get_server_stats(self) -> Dict:
        """获取服务器统计信息"""
        total_servers = len(self.available_servers)
        bound_servers = len(self.bindings)
        available_servers = total_servers - bound_servers

        status_counts = {}
        for binding in self.bindings.values():
            status = binding.status
            status_counts[status] = status_counts.get(status, 0) + 1

        return {
            "total_servers": total_servers,
            "bound_servers": bound_servers,
            "available_servers": available_servers,
            "status_counts": status_counts
        }