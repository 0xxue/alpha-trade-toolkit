# -*- coding: utf-8 -*-
"""
服务器管理器 - 管理服务器连接和操作
"""
import paramiko
import time
import threading
from typing import Dict, List, Optional, Callable, Tuple
from dataclasses import dataclass
from concurrent.futures import ThreadPoolExecutor, as_completed
import logging

from core.config_manager import ServerInfo

logger = logging.getLogger(__name__)

@dataclass
class ServerTestResult:
    """服务器测试结果"""
    server_info: ServerInfo
    success: bool
    response_time_ms: float
    error_message: str = ""
    test_time: str = ""

    def __str__(self):
        status = "成功" if self.success else f"失败: {self.error_message}"
        return f"{self.server_info} - {status} ({self.response_time_ms:.0f}ms)"

@dataclass
class DeployResult:
    """部署结果"""
    server_info: ServerInfo
    username: str
    success: bool
    error_message: str = ""
    deploy_time: str = ""

class ServerManager:
    """服务器管理器"""

    def __init__(self):
        self.ssh_timeout = 10  # SSH连接超时时间
        self.command_timeout = 30  # 命令执行超时时间
        self._test_results: Dict[str, ServerTestResult] = {}
        self._deploy_results: Dict[str, List[DeployResult]] = {}

        logger.info("服务器管理器初始化完成")

    def test_server_connection(self, server_info: ServerInfo) -> ServerTestResult:
        """测试单个服务器连接"""
        start_time = time.time()
        test_time = time.strftime("%Y-%m-%d %H:%M:%S")

        try:
            # 创建SSH客户端
            ssh = paramiko.SSHClient()
            ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())

            # 连接服务器 - 参考批量脚本的优化
            ssh.connect(
                server_info.ip,
                username=server_info.ssh_user,
                password=server_info.ssh_password,
                timeout=15,
                banner_timeout=10,
                auth_timeout=10
            )

            # 执行简单命令测试
            stdin, stdout, stderr = ssh.exec_command('echo "connection_test"', timeout=self.command_timeout)
            output = stdout.read().decode().strip()

            ssh.close()

            response_time = (time.time() - start_time) * 1000

            if output == "connection_test":
                result = ServerTestResult(
                    server_info=server_info,
                    success=True,
                    response_time_ms=response_time,
                    test_time=test_time
                )
                logger.info(f"服务器连接测试成功: {server_info} ({response_time:.0f}ms)")
            else:
                result = ServerTestResult(
                    server_info=server_info,
                    success=False,
                    response_time_ms=response_time,
                    error_message="命令执行异常",
                    test_time=test_time
                )
                logger.warning(f"服务器连接测试失败: {server_info} - 命令执行异常")

        except paramiko.AuthenticationException:
            response_time = (time.time() - start_time) * 1000
            result = ServerTestResult(
                server_info=server_info,
                success=False,
                response_time_ms=response_time,
                error_message="认证失败",
                test_time=test_time
            )
            logger.error(f"服务器连接测试失败: {server_info} - 认证失败")

        except paramiko.SSHException as e:
            response_time = (time.time() - start_time) * 1000
            result = ServerTestResult(
                server_info=server_info,
                success=False,
                response_time_ms=response_time,
                error_message=f"SSH连接失败: {str(e)}",
                test_time=test_time
            )
            logger.error(f"服务器连接测试失败: {server_info} - SSH异常: {e}")

        except Exception as e:
            response_time = (time.time() - start_time) * 1000
            result = ServerTestResult(
                server_info=server_info,
                success=False,
                response_time_ms=response_time,
                error_message=f"连接失败: {str(e)}",
                test_time=test_time
            )
            logger.error(f"服务器连接测试失败: {server_info} - {e}")

        # 保存测试结果
        self._test_results[server_info.to_string()] = result
        return result

    def test_multiple_servers(self, server_list: List[ServerInfo],
                            progress_callback: Optional[Callable] = None,
                            max_workers: int = 10) -> Dict[str, ServerTestResult]:
        """批量测试服务器连接"""
        results = {}
        total_servers = len(server_list)

        logger.info(f"开始批量测试{total_servers}台服务器")

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            # 提交所有测试任务
            future_to_server = {
                executor.submit(self.test_server_connection, server): server
                for server in server_list
            }

            # 收集结果
            completed = 0
            for future in as_completed(future_to_server):
                server = future_to_server[future]
                try:
                    result = future.result()
                    results[server.to_string()] = result
                    completed += 1

                    # 调用进度回调
                    if progress_callback:
                        progress_callback(completed, total_servers, result)

                except Exception as e:
                    logger.error(f"测试服务器{server}时发生异常: {e}")
                    results[server.to_string()] = ServerTestResult(
                        server_info=server,
                        success=False,
                        response_time_ms=0,
                        error_message=f"测试异常: {str(e)}",
                        test_time=time.strftime("%Y-%m-%d %H:%M:%S")
                    )
                    completed += 1

                    if progress_callback:
                        progress_callback(completed, total_servers, results[server.to_string()])

        success_count = sum(1 for result in results.values() if result.success)
        logger.info(f"批量测试完成: {success_count}/{total_servers} 台服务器连接成功")

        return results

    def deploy_user_file(self, server_info: ServerInfo, username: str,
                        local_file_path: str, remote_dir: str = "/root/", retries: int = 3) -> DeployResult:
        """部署用户文件到服务器，完全复制批量脚本的连接逻辑"""
        deploy_time = time.strftime("%Y-%m-%d %H:%M:%S")

        attempt = 0
        ssh = None
        while attempt < retries:
            try:
                # 调试信息：显示部署参数
                logger.info(f"[调试] 尝试部署文件 - 服务器: {server_info.ip}, 用户: {username}")
                logger.info(f"[调试] 部署参数 - IP: '{server_info.ip}', SSH用户: '{server_info.ssh_user}', 密码长度: {len(server_info.ssh_password)}")
                logger.info(f"[调试] 密码内容: {repr(server_info.ssh_password)}")
                logger.info(f"[调试] 本地文件: {local_file_path}")

                # 创建 SSH 客户端 - 完全按照批量脚本
                ssh = paramiko.SSHClient()
                ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                logger.info(f"开始部署文件到服务器 {server_info.ip} (第 {attempt + 1} 次尝试)")

                # 连接服务器 - 完全按照批量脚本的方式
                logger.info(f"[调试] 开始SSH连接到 {server_info.ip}")
                ssh.connect(
                    server_info.ip,
                    username=server_info.ssh_user,
                    password=server_info.ssh_password,
                    timeout=15,  # 降低连接超时时间
                    banner_timeout=10,  # 设置banner读取超时
                    auth_timeout=10  # 设置认证超时
                )
                logger.info(f"[调试] SSH连接成功到 {server_info.ip}")

                # 上传文件 - 按照批量脚本的SFTP方式
                sftp = ssh.open_sftp()
                sftp.get_channel().settimeout(10)  # 设置SFTP通道超时

                # 生成远程文件路径
                if username == "trading_agent":
                    filename = "trading_agent.py"
                elif username == "wear_manager":
                    filename = "wear_manager.py"
                elif username == "auth_record_manager":
                    filename = "auth_record_manager.py"
                elif username == "strategy_test_record":
                    filename = "strategy_test_record.py"
                elif username == "websocket_orderbook":
                    filename = "websocket_orderbook.py"
                elif username.startswith("2fa_secret_"):
                    # 2FA秘钥文件，保持文件名
                    filename = f"{username}.txt"
                else:
                    filename = f"new_account_headers_{username}.txt"

                remote_file_path = f"{remote_dir.rstrip('/')}/{filename}"

                # 上传文件
                sftp.put(local_file_path, remote_file_path)

                # 设置文件权限
                if username == "trading_agent":
                    sftp.chmod(remote_file_path, 0o755)  # 可执行权限
                elif username == "wear_manager":
                    sftp.chmod(remote_file_path, 0o644)  # Python模块，读写权限
                elif username == "auth_record_manager":
                    sftp.chmod(remote_file_path, 0o644)  # Python模块，读写权限
                elif username == "strategy_test_record":
                    sftp.chmod(remote_file_path, 0o644)  # Python模块，读写权限
                elif username == "websocket_orderbook":
                    sftp.chmod(remote_file_path, 0o644)  # Python模块，读写权限
                elif username.startswith("2fa_secret_"):
                    sftp.chmod(remote_file_path, 0o600)  # 2FA秘钥文件，只读权限（安全考虑）
                else:
                    sftp.chmod(remote_file_path, 0o644)  # 读写权限

                sftp.close()
                ssh.close()

                logger.info(f"文件部署成功: {username} -> {server_info.ip}:{remote_file_path}")
                return DeployResult(
                    server_info=server_info,
                    username=username,
                    success=True,
                    deploy_time=deploy_time
                )

            except Exception as e:
                # 捕获异常并进行重试 - 完全按照批量脚本
                attempt += 1
                error_msg = str(e)
                logger.warning(f"{server_info.ip} 失败: {error_msg} (第 {attempt} 次重试)")
                if attempt == retries:
                    logger.error(f"{server_info.ip} 最终失败")
                    return DeployResult(
                        server_info=server_info,
                        username=username,
                        success=False,
                        error_message=error_msg,
                        deploy_time=deploy_time
                    )
                else:
                    time.sleep(2)  # 减少失败后等待时间

            finally:
                if ssh:
                    try:
                        ssh.close()
                    except:
                        pass  # 忽略关闭连接时可能发生的错误

        # 理论上不会到达这里，但为了安全起见
        return DeployResult(
            server_info=server_info,
            username=username,
            success=False,
            error_message="未知错误",
            deploy_time=deploy_time
        )

    def remove_user_file(self, server_info: ServerInfo, username: str,
                        remote_dir: str = "/root/") -> bool:
        """从服务器删除用户文件 - 完全按照批量脚本连接方式"""
        ssh = None
        try:
            # 调试信息：显示服务器连接参数
            logger.info(f"[调试] 尝试删除文件 - 服务器: {server_info.ip}, 用户: {username}")
            logger.info(f"[调试] 连接参数 - IP: '{server_info.ip}', SSH用户: '{server_info.ssh_user}', 密码长度: {len(server_info.ssh_password)}")
            logger.info(f"[调试] 密码内容: {repr(server_info.ssh_password)}")

            # 创建 SSH 客户端 - 完全按照批量脚本
            ssh = paramiko.SSHClient()
            ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())

            # 连接服务器 - 完全按照批量脚本的方式
            logger.info(f"[调试] 开始SSH连接到 {server_info.ip}")
            ssh.connect(
                server_info.ip,
                username=server_info.ssh_user,
                password=server_info.ssh_password,
                timeout=15,  # 降低连接超时时间
                banner_timeout=10,  # 设置banner读取超时
                auth_timeout=10  # 设置认证超时
            )
            logger.info(f"[调试] SSH连接成功到 {server_info.ip}")

            # 生成远程文件路径
            if username == "trading_agent":
                filename = "trading_agent.py"
            elif username == "wear_manager":
                filename = "wear_manager.py"
            elif username == "auth_record_manager":
                filename = "auth_record_manager.py"
            elif username == "strategy_test_record":
                filename = "strategy_test_record.py"
            elif username == "websocket_orderbook":
                filename = "websocket_orderbook.py"
            elif username.startswith("2fa_secret_"):
                # 2FA秘钥文件
                filename = f"{username}.txt"
            elif username.startswith("trading_"):
                # 日志文件，格式为 trading_用户名.log
                filename = f"{username}.log"
            else:
                # 用户头文件
                filename = f"new_account_headers_{username}.txt"
            remote_file_path = f"{remote_dir.rstrip('/')}/{filename}"

            # 删除文件 - 按照批量脚本的SFTP方式
            sftp = ssh.open_sftp()
            sftp.get_channel().settimeout(10)  # 设置SFTP通道超时
            try:
                sftp.remove(remote_file_path)
                logger.info(f"用户文件删除成功: {username} from {server_info}:{remote_file_path}")
                success = True
            except FileNotFoundError:
                logger.warning(f"用户文件不存在: {username} on {server_info}:{remote_file_path}")
                success = True  # 文件不存在也算成功
            finally:
                sftp.close()

            return success

        except Exception as e:
            logger.error(f"删除用户文件失败: {username} from {server_info} - {e}")
            return False
        finally:
            if ssh:
                try:
                    ssh.close()
                except:
                    pass  # 忽略关闭连接时可能发生的错误

    def execute_command(self, server_info: ServerInfo, command: str, timeout: int = None) -> Tuple[bool, str, str]:
        """在服务器上执行命令 - 完全按照批量脚本连接方式

        Args:
            server_info: 服务器信息
            command: 要执行的命令
            timeout: 命令执行超时时间（秒），默认使用 self.command_timeout (30秒)
        """
        ssh = None
        try:
            # 创建 SSH 客户端 - 完全按照批量脚本
            ssh = paramiko.SSHClient()
            ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())

            # 连接服务器 - 完全按照批量脚本的方式
            ssh.connect(
                server_info.ip,
                username=server_info.ssh_user,
                password=server_info.ssh_password,
                timeout=15,  # 降低连接超时时间
                banner_timeout=10,  # 设置banner读取超时
                auth_timeout=10  # 设置认证超时
            )

            # 使用传入的timeout或默认的command_timeout
            cmd_timeout = timeout if timeout is not None else self.command_timeout
            stdin, stdout, stderr = ssh.exec_command(command, timeout=cmd_timeout)

            output = stdout.read().decode('utf-8', errors='ignore')
            error = stderr.read().decode('utf-8', errors='ignore')
            exit_status = stdout.channel.recv_exit_status()

            success = exit_status == 0
            logger.info(f"命令执行{'成功' if success else '失败'}: {server_info} - {command}")

            # 调试信息：显示命令输出
            logger.info(f"[调试] 命令退出状态: {exit_status}")
            logger.info(f"[调试] 标准输出: {repr(output)}")
            if error:
                logger.info(f"[调试] 错误输出: {repr(error)}")

            return success, output, error

        except Exception as e:
            logger.error(f"执行命令失败: {server_info} - {command} - {e}")
            return False, "", str(e)
        finally:
            if ssh:
                try:
                    ssh.close()
                except:
                    pass  # 忽略关闭连接时可能发生的错误

    def get_server_info(self, server_info: ServerInfo) -> Dict:
        """获取服务器基本信息"""
        try:
            success, output, error = self.execute_command(server_info,
                "uname -a && free -h && df -h / && uptime")

            if success:
                return {
                    "success": True,
                    "system_info": output,
                    "error": ""
                }
            else:
                return {
                    "success": False,
                    "system_info": "",
                    "error": error
                }

        except Exception as e:
            return {
                "success": False,
                "system_info": "",
                "error": str(e)
            }

    def get_test_results(self) -> Dict[str, ServerTestResult]:
        """获取测试结果"""
        return self._test_results.copy()

    def get_deploy_results(self, server_info: ServerInfo = None) -> Dict[str, List[DeployResult]]:
        """获取部署结果"""
        if server_info:
            server_key = server_info.to_string()
            return {server_key: self._deploy_results.get(server_key, [])}
        return self._deploy_results.copy()

    def clear_test_results(self):
        """清空测试结果"""
        self._test_results.clear()

    def clear_deploy_results(self):
        """清空部署结果"""
        self._deploy_results.clear()