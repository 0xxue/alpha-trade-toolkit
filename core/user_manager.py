# -*- coding: utf-8 -*-
"""
用户管理器 - 管理用户文件和用户信息
"""
import os
import shutil
import json
from pathlib import Path
from typing import Dict, List, Optional
from dataclasses import dataclass
import logging

logger = logging.getLogger(__name__)

@dataclass
class UserInfo:
    """用户信息"""
    username: str
    file_path: str
    file_exists: bool
    file_size: int = 0
    last_modified: str = ""

    def __str__(self):
        return f"{self.username} ({'存在' if self.file_exists else '不存在'})"

class UserManager:
    """用户管理器"""

    def __init__(self, account_dir: str = "account"):
        self.account_dir = account_dir
        self.users: Dict[str, UserInfo] = {}

        # 确保目录存在
        os.makedirs(account_dir, exist_ok=True)

        # 加载用户信息
        self.reload_users()

        logger.info(f"用户管理器初始化完成，加载{len(self.users)}个用户")

    def reload_users(self):
        """重新加载用户信息"""
        self.users.clear()

        try:
            account_path = Path(self.account_dir)
            if not account_path.exists():
                logger.warning(f"用户目录不存在: {self.account_dir}")
                return

            # 扫描用户文件
            for file_path in account_path.glob("new_account_headers_*.txt"):
                username = self.extract_username_from_filename(file_path.name)
                if username:
                    try:
                        stat = file_path.stat()
                        user_info = UserInfo(
                            username=username,
                            file_path=str(file_path),
                            file_exists=True,
                            file_size=stat.st_size,
                            last_modified=stat.st_mtime
                        )
                        self.users[username] = user_info
                    except Exception as e:
                        logger.warning(f"读取用户文件信息失败: {file_path} - {e}")

            logger.info(f"重新加载了{len(self.users)}个用户")

        except Exception as e:
            logger.error(f"重新加载用户信息失败: {e}")

    def extract_username_from_filename(self, filename: str) -> Optional[str]:
        """从文件名提取用户名"""
        try:
            # 文件名格式: new_account_headers_用户名.txt
            if filename.startswith("new_account_headers_") and filename.endswith(".txt"):
                username = filename[20:-4]  # 去掉前缀和后缀
                return username
            return None
        except Exception:
            return None

    def generate_filename(self, username: str) -> str:
        """生成用户文件名"""
        return f"new_account_headers_{username}.txt"

    def get_user_file_path(self, username: str) -> str:
        """获取用户文件完整路径"""
        filename = self.generate_filename(username)
        return os.path.join(self.account_dir, filename)

    def get_all_users(self) -> Dict[str, UserInfo]:
        """获取所有用户信息"""
        return self.users.copy()

    def get_user(self, username: str) -> Optional[UserInfo]:
        """获取指定用户信息"""
        return self.users.get(username)

    def user_exists(self, username: str) -> bool:
        """检查用户是否存在"""
        return username in self.users and self.users[username].file_exists

    def add_empty_user(self, username: str) -> bool:
        """添加空用户（创建空的头文件）"""
        try:
            target_file_path = self.get_user_file_path(username)

            # 检查用户是否已存在
            if os.path.exists(target_file_path):
                logger.warning(f"用户{username}已存在")
                return False

            # 创建空文件
            with open(target_file_path, 'w', encoding='utf-8') as f:
                f.write("")  # 空文件

            # 🚨 同时添加用户到team_config.json（如果不存在）
            try:
                team_config_file = "config/team_config.json"

                # 确保配置目录存在
                os.makedirs("config", exist_ok=True)

                # 读取现有配置
                if os.path.exists(team_config_file):
                    with open(team_config_file, 'r', encoding='utf-8') as f:
                        team_config = json.load(f)
                else:
                    team_config = {"members": {}}

                # 如果用户不在team_config中，添加进去
                if username not in team_config.get("members", {}):
                    team_config.setdefault("members", {})[username] = {
                        "superior": None,
                        "subordinates": [],
                        "is_super_leader": False
                    }

                    # 保存配置
                    with open(team_config_file, 'w', encoding='utf-8') as f:
                        json.dump(team_config, f, ensure_ascii=False, indent=2)

                    logger.info(f"已添加用户到team_config.json: {username}")
            except Exception as e:
                logger.warning(f"添加用户到team_config.json失败（不影响用户创建）: {e}")

            # 重新加载用户信息
            self.reload_users()

            logger.info(f"成功添加空用户: {username}")
            return True

        except Exception as e:
            logger.error(f"添加空用户失败: {e}")
            return False

    def add_user_from_file(self, source_file_path: str, username: str) -> bool:
        """从源文件添加用户（保留此方法以防其他地方使用）"""
        try:
            if not os.path.exists(source_file_path):
                logger.error(f"源文件不存在: {source_file_path}")
                return False

            target_file_path = self.get_user_file_path(username)

            # 检查用户是否已存在
            if os.path.exists(target_file_path):
                logger.warning(f"用户{username}已存在")
                return False

            # 复制文件
            shutil.copy2(source_file_path, target_file_path)

            # 重新加载用户信息
            self.reload_users()

            logger.info(f"成功添加用户{username}，源文件: {source_file_path}")
            return True

        except Exception as e:
            logger.error(f"添加用户失败: {e}")
            return False

    def rename_user(self, old_username: str, new_username: str,
                   config_manager=None, team_manager=None, server_manager=None) -> bool:
        """重命名用户

        Args:
            old_username: 旧用户名
            new_username: 新用户名
            config_manager: 配置管理器（用于更新服务器绑定配置文件）
            team_manager: 团队管理器（用于更新团队关系）
            server_manager: 服务器管理器（用于重命名服务器上的2FA文件）

        Returns:
            是否重命名成功

        注意：
            此操作会重命名本地文件、更新配置文件，并重命名服务器上的2FA文件。
            不会删除或重新创建服务器绑定关系，只是更新绑定配置中的用户名。
        """
        try:
            if old_username not in self.users:
                logger.error(f"用户{old_username}不存在")
                return False

            if new_username in self.users:
                logger.error(f"用户{new_username}已存在")
                return False

            old_file_path = self.get_user_file_path(old_username)
            new_file_path = self.get_user_file_path(new_username)

            if not os.path.exists(old_file_path):
                logger.error(f"用户文件不存在: {old_file_path}")
                return False

            renamed_items = []

            # 1. 重命名用户头文件
            os.rename(old_file_path, new_file_path)
            renamed_items.append(f"用户头文件: {old_file_path} -> {new_file_path}")

            # 2. 重命名2FA秘钥文件（如果存在）
            old_secret_file = os.path.join("2fa验证秘钥", f"{old_username}.txt")
            new_secret_file = os.path.join("2fa验证秘钥", f"{new_username}.txt")
            if os.path.exists(old_secret_file):
                os.rename(old_secret_file, new_secret_file)
                renamed_items.append(f"2FA秘钥: {old_secret_file} -> {new_secret_file}")

            # 3. 更新服务器绑定配置（直接修改JSON，不删除重建）
            if config_manager:
                try:
                    import json
                    bindings_file = config_manager.bindings_file

                    if os.path.exists(bindings_file):
                        with open(bindings_file, 'r', encoding='utf-8') as f:
                            data = json.load(f)

                        bindings = data.get('bindings', {})

                        if old_username in bindings:
                            # 直接重命名key，保留所有绑定信息（包括绑定时间等）
                            bindings[new_username] = bindings.pop(old_username)

                            # 保存
                            data['bindings'] = bindings
                            with open(bindings_file, 'w', encoding='utf-8') as f:
                                json.dump(data, f, indent=2, ensure_ascii=False)

                            # 重新加载config_manager
                            config_manager.load_bindings()

                            renamed_items.append(f"服务器绑定配置: {old_username} -> {new_username}")
                            logger.info(f"✅ 服务器绑定配置已更新: {old_username} -> {new_username}")
                        else:
                            logger.info(f"ℹ️ 用户 {old_username} 未绑定服务器")
                except Exception as e:
                    logger.warning(f"更新服务器绑定配置失败: {e}")
                    import traceback
                    logger.warning(f"异常堆栈: {traceback.format_exc()}")

            # 4. 更新团队配置
            if team_manager:
                try:
                    import json
                    team_config_file = "config/team_config.json"

                    if os.path.exists(team_config_file):
                        with open(team_config_file, 'r', encoding='utf-8') as f:
                            data = json.load(f)

                        members = data.get('members', {})

                        # 如果旧用户存在于团队配置中
                        if old_username in members:
                            # 1. 重命名成员键名
                            member_data = members.pop(old_username)
                            members[new_username] = member_data

                            # 2. 更新所有引用旧用户名的地方
                            for username, member_info in members.items():
                                # 更新superior字段
                                if member_info.get('superior') == old_username:
                                    member_info['superior'] = new_username

                                # 更新subordinates列表
                                subordinates = member_info.get('subordinates', [])
                                if old_username in subordinates:
                                    idx = subordinates.index(old_username)
                                    subordinates[idx] = new_username

                            # 保存更新后的配置
                            data['members'] = members
                            with open(team_config_file, 'w', encoding='utf-8') as f:
                                json.dump(data, f, ensure_ascii=False, indent=2)

                            renamed_items.append(f"团队配置: {old_username} -> {new_username}")

                            # 重新加载团队管理器
                            team_manager.load_config()
                except Exception as e:
                    logger.warning(f"更新团队配置失败: {e}")

            # 5. 重命名服务器上的文件（用户头文件和2FA文件）
            if server_manager and config_manager:
                try:
                    binding = config_manager.get_user_binding(new_username)  # 使用new_username因为绑定已更新
                    if binding:
                        server_info = binding.server_info

                        # 5.1 重命名服务器上的用户头文件
                        old_remote_header = f"/root/new_account_headers_{old_username}.txt"
                        new_remote_header = f"/root/new_account_headers_{new_username}.txt"

                        header_rename_cmd = f"if [ -f '{old_remote_header}' ]; then mv '{old_remote_header}' '{new_remote_header}' && echo 'SUCCESS'; else echo 'NOT_FOUND'; fi"

                        success, output, error = server_manager.execute_command(server_info, header_rename_cmd)
                        if success and 'SUCCESS' in output:
                            renamed_items.append(f"服务器用户头文件: {old_remote_header} -> {new_remote_header}")
                            logger.info(f"✅ 服务器 {server_info.ip} 上的用户头文件已重命名")
                        elif 'NOT_FOUND' in output:
                            logger.info(f"ℹ️ 服务器 {server_info.ip} 上未找到旧用户头文件，跳过")
                        else:
                            logger.warning(f"⚠️ 服务器 {server_info.ip} 上重命名用户头文件失败: {error if error else output}")

                        # 5.2 重命名服务器上的2FA文件
                        old_remote_2fa = f"/root/2fa_secret_{old_username}.txt"
                        new_remote_2fa = f"/root/2fa_secret_{new_username}.txt"

                        tfa_rename_cmd = f"if [ -f '{old_remote_2fa}' ]; then mv '{old_remote_2fa}' '{new_remote_2fa}' && echo 'SUCCESS'; else echo 'NOT_FOUND'; fi"

                        success, output, error = server_manager.execute_command(server_info, tfa_rename_cmd)
                        if success and 'SUCCESS' in output:
                            renamed_items.append(f"服务器2FA文件: {old_remote_2fa} -> {new_remote_2fa}")
                            logger.info(f"✅ 服务器 {server_info.ip} 上的2FA文件已重命名")
                        elif 'NOT_FOUND' in output:
                            logger.info(f"ℹ️ 服务器 {server_info.ip} 上未找到旧2FA文件，跳过")
                        else:
                            logger.warning(f"⚠️ 服务器 {server_info.ip} 上重命名2FA文件失败: {error if error else output}")

                        # 5.3 重命名服务器上的交易状态文件
                        old_status_file = f"/root/trading_status_{old_username}.json"
                        new_status_file = f"/root/trading_status_{new_username}.json"

                        status_rename_cmd = f"if [ -f '{old_status_file}' ]; then mv '{old_status_file}' '{new_status_file}' && echo 'SUCCESS'; else echo 'NOT_FOUND'; fi"

                        success, output, error = server_manager.execute_command(server_info, status_rename_cmd)
                        if success and 'SUCCESS' in output:
                            renamed_items.append(f"服务器交易状态文件: {old_status_file} -> {new_status_file}")
                            logger.info(f"✅ 服务器 {server_info.ip} 上的交易状态文件已重命名")
                        elif 'NOT_FOUND' in output:
                            logger.info(f"ℹ️ 服务器 {server_info.ip} 上未找到旧交易状态文件，跳过")
                        else:
                            logger.warning(f"⚠️ 服务器 {server_info.ip} 上重命名交易状态文件失败: {error if error else output}")

                        # 5.4 重命名服务器上的交易日志文件（使用通配符匹配所有日期的日志）
                        # 注意：日志文件可能有多个（每天一个），需要批量重命名
                        log_rename_cmd = f"for f in /root/trading_{old_username}_*.log; do [ -f \"$f\" ] && mv \"$f\" \"$(echo $f | sed 's/trading_{old_username}_/trading_{new_username}_/')\" && echo \"RENAMED: $f\"; done; [ ! -f /root/trading_{old_username}_*.log ] && echo 'NOT_FOUND' || true"

                        success, output, error = server_manager.execute_command(server_info, log_rename_cmd)
                        if success and 'RENAMED:' in output:
                            # 统计重命名了多少个日志文件
                            log_count = output.count('RENAMED:')
                            renamed_items.append(f"服务器交易日志文件: trading_{old_username}_*.log -> trading_{new_username}_*.log ({log_count}个文件)")
                            logger.info(f"✅ 服务器 {server_info.ip} 上重命名了 {log_count} 个交易日志文件")
                        elif 'NOT_FOUND' in output:
                            logger.info(f"ℹ️ 服务器 {server_info.ip} 上未找到旧交易日志文件，跳过")
                        else:
                            logger.info(f"ℹ️ 服务器 {server_info.ip} 上没有交易日志文件需要重命名")

                        # 5.5 重启QR服务（更新服务中的用户名）
                        logger.info(f"🔄 准备重启服务器 {server_info.ip} 上的QR服务...")

                        # 检查QR服务是否存在
                        check_service_cmd = f"systemctl list-units --all | grep -q 'qr-{old_username}.service' && echo 'EXISTS' || echo 'NOT_FOUND'"
                        success, output, error = server_manager.execute_command(server_info, check_service_cmd)

                        if success and 'EXISTS' in output:
                            # 停止旧服务
                            stop_cmd = f"systemctl stop qr-{old_username}.service"
                            success, output, error = server_manager.execute_command(server_info, stop_cmd)
                            if success:
                                logger.info(f"✅ 已停止旧QR服务: qr-{old_username}.service")

                            # 删除旧服务文件
                            remove_service_cmd = f"rm -f /etc/systemd/system/qr-{old_username}.service && systemctl daemon-reload"
                            success, output, error = server_manager.execute_command(server_info, remove_service_cmd)
                            if success:
                                logger.info(f"✅ 已删除旧QR服务配置文件")
                                renamed_items.append(f"QR服务: qr-{old_username}.service -> (已停止，需重新部署)")

                            logger.info(f"💡 提示: 请重新部署用户 {new_username} 以创建新的QR服务")
                        else:
                            logger.info(f"ℹ️ 服务器 {server_info.ip} 上未找到旧QR服务，跳过")
                    else:
                        logger.info(f"ℹ️ 用户 {new_username} 未绑定服务器，跳过服务器文件重命名")
                except Exception as e:
                    logger.warning(f"重命名服务器文件失败: {e}")
                    import traceback
                    logger.warning(f"异常堆栈: {traceback.format_exc()}")

            # 重新加载用户信息
            self.reload_users()

            logger.info(f"✅ 成功重命名用户: {old_username} -> {new_username}")
            logger.info(f"已更新 {len(renamed_items)} 项:")
            for item in renamed_items:
                logger.info(f"  - {item}")

            return True

        except Exception as e:
            logger.error(f"重命名用户失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return False

    def delete_user(self, username: str) -> bool:
        """删除用户及其所有相关文件"""
        try:
            if username not in self.users:
                logger.error(f"用户{username}不存在")
                return False

            deleted_files = []

            # 1. 删除用户头文件
            file_path = self.get_user_file_path(username)
            if os.path.exists(file_path):
                os.remove(file_path)
                deleted_files.append(f"用户头文件: {file_path}")

            # 2. 删除2FA秘钥文件
            secret_file = os.path.join("2fa验证秘钥", f"{username}.txt")
            if os.path.exists(secret_file):
                os.remove(secret_file)
                deleted_files.append(f"2FA秘钥: {secret_file}")

            # 3. 删除token每日记录中的用户相关文件
            import glob
            token_record_dirs = glob.glob("token每日记录/*")
            for record_dir in token_record_dirs:
                if os.path.isdir(record_dir):
                    # 查找包含用户名的文件
                    for file in os.listdir(record_dir):
                        if username in file:
                            file_path = os.path.join(record_dir, file)
                            try:
                                os.remove(file_path)
                                deleted_files.append(f"Token记录: {file_path}")
                            except Exception as e:
                                logger.warning(f"删除token记录失败 {file_path}: {e}")

            # 4. 删除交易量记录中的用户相关文件
            volume_record_dirs = glob.glob("交易量记录/*")
            for record_dir in volume_record_dirs:
                if os.path.isdir(record_dir):
                    for file in os.listdir(record_dir):
                        if username in file:
                            file_path = os.path.join(record_dir, file)
                            try:
                                os.remove(file_path)
                                deleted_files.append(f"交易量记录: {file_path}")
                            except Exception as e:
                                logger.warning(f"删除交易量记录失败 {file_path}: {e}")

            # 5. 删除每日查询交易量记录
            daily_volume_dirs = glob.glob("每日查询交易量记录/*")
            for record_dir in daily_volume_dirs:
                if os.path.isdir(record_dir):
                    for file in os.listdir(record_dir):
                        if username in file:
                            file_path = os.path.join(record_dir, file)
                            try:
                                os.remove(file_path)
                                deleted_files.append(f"每日交易量查询: {file_path}")
                            except Exception as e:
                                logger.warning(f"删除每日交易量查询失败 {file_path}: {e}")

            # 6. 删除每日余额查询记录
            daily_balance_dirs = glob.glob("每日余额查询记录/*")
            for record_dir in daily_balance_dirs:
                if os.path.isdir(record_dir):
                    for file in os.listdir(record_dir):
                        if username in file:
                            file_path = os.path.join(record_dir, file)
                            try:
                                os.remove(file_path)
                                deleted_files.append(f"每日余额查询: {file_path}")
                            except Exception as e:
                                logger.warning(f"删除每日余额查询失败 {file_path}: {e}")

            # 7. 删除认证记录
            auth_record_dirs = glob.glob("认证记录/*")
            for record_dir in auth_record_dirs:
                if os.path.isdir(record_dir):
                    for file in os.listdir(record_dir):
                        if username in file:
                            file_path = os.path.join(record_dir, file)
                            try:
                                os.remove(file_path)
                                deleted_files.append(f"认证记录: {file_path}")
                            except Exception as e:
                                logger.warning(f"删除认证记录失败 {file_path}: {e}")

            # 8. 删除部署日志中的用户相关记录
            deploy_logs = glob.glob("部署日志/*")
            for log_file in deploy_logs:
                if os.path.isfile(log_file):
                    try:
                        # 读取日志内容，检查是否包含该用户
                        with open(log_file, 'r', encoding='utf-8', errors='ignore') as f:
                            content = f.read()
                            if username in content:
                                os.remove(log_file)
                                deleted_files.append(f"部署日志: {log_file}")
                    except Exception as e:
                        logger.warning(f"删除部署日志失败 {log_file}: {e}")

            # 9. 从team_config.json中删除用户
            try:
                team_config_file = "config/team_config.json"
                if os.path.exists(team_config_file):
                    with open(team_config_file, 'r', encoding='utf-8') as f:
                        team_config = json.load(f)

                    if username in team_config.get("members", {}):
                        # 删除该成员
                        del team_config["members"][username]

                        # 从其他成员的subordinates列表中删除该用户
                        for member_name, member_data in team_config.get("members", {}).items():
                            if "subordinates" in member_data and username in member_data["subordinates"]:
                                member_data["subordinates"].remove(username)

                        # 保存配置
                        with open(team_config_file, 'w', encoding='utf-8') as f:
                            json.dump(team_config, f, ensure_ascii=False, indent=2)

                        deleted_files.append(f"团队配置: team_config.json (移除成员 {username})")
                        logger.info(f"已从team_config.json中删除用户: {username}")
            except Exception as e:
                logger.warning(f"从team_config.json删除用户失败（可忽略）: {e}")

            # 10. 从server_bindings.json中删除用户
            try:
                bindings_file = "config/server_bindings.json"
                if os.path.exists(bindings_file):
                    with open(bindings_file, 'r', encoding='utf-8') as f:
                        bindings_data = json.load(f)

                    if username in bindings_data.get("bindings", {}):
                        del bindings_data["bindings"][username]

                        # 保存配置
                        with open(bindings_file, 'w', encoding='utf-8') as f:
                            json.dump(bindings_data, f, ensure_ascii=False, indent=2)

                        deleted_files.append(f"服务器绑定: server_bindings.json (移除绑定 {username})")
                        logger.info(f"已从server_bindings.json中删除用户: {username}")
            except Exception as e:
                logger.warning(f"从server_bindings.json删除用户失败（可忽略）: {e}")

            # 11. 从deployment_mode.json中删除用户
            try:
                deployment_file = "config/deployment_mode.json"
                if os.path.exists(deployment_file):
                    with open(deployment_file, 'r', encoding='utf-8') as f:
                        deployment_data = json.load(f)

                    if username in deployment_data:
                        del deployment_data[username]

                        # 保存配置
                        with open(deployment_file, 'w', encoding='utf-8') as f:
                            json.dump(deployment_data, f, ensure_ascii=False, indent=2)

                        deleted_files.append(f"部署模式: deployment_mode.json (移除部署 {username})")
                        logger.info(f"已从deployment_mode.json中删除用户: {username}")
            except Exception as e:
                logger.warning(f"从deployment_mode.json删除用户失败（可忽略）: {e}")

            # 12. 清理服务器上的Web相关文件
            try:
                # 检查用户是否有绑定的服务器
                from core.config_manager import ConfigManager
                config_manager = ConfigManager()
                binding = config_manager.get_user_binding(username)

                if binding:
                    logger.info(f"检测到用户 {username} 绑定了服务器，开始清理服务器文件...")
                    server_info = binding.server_info

                    try:
                        import paramiko
                        import hashlib

                        # SSH连接
                        ssh = paramiko.SSHClient()
                        ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                        ssh.connect(
                            server_info.ip,
                            port=server_info.ssh_port,
                            username=server_info.ssh_user,
                            password=server_info.ssh_password,
                            timeout=10
                        )

                        # 生成service名称（与部署时一致）
                        safe_service_name = hashlib.md5(username.encode('utf-8')).hexdigest()[:16]
                        service_name = f"web-qr-service-{safe_service_name}"

                        # 清理命令
                        cleanup_script = f"""
                        # 1. 停止并删除systemd服务
                        systemctl stop {service_name} 2>/dev/null || true
                        systemctl disable {service_name} 2>/dev/null || true
                        rm -f /etc/systemd/system/{service_name}.service
                        systemctl daemon-reload

                        # 2. 清理浏览器缓存
                        rm -rf /root/.browser_data/{username}/ 2>/dev/null || true
                        rm -rf /root/.browser_data/*{username}*/ 2>/dev/null || true

                        # 3. 清理account目录的headers文件
                        rm -f /root/account/new_account_headers_{username}.txt 2>/dev/null || true
                        rm -f /root/account/new_account_headers_*{username}*.txt 2>/dev/null || true

                        # 4. 清理Web交易日志
                        rm -f /root/web_trading_{username}_*.log 2>/dev/null || true

                        # 5. 清理磨损记录
                        find /root/磨损记录/ -name "*{username}*" -type f -delete 2>/dev/null || true

                        # 6. 清理状态文件和信号文件
                        rm -f /root/web_trading_status_{username}.json 2>/dev/null || true
                        rm -f /root/stop_signal_{username}.flag 2>/dev/null || true

                        # 7. 杀掉相关进程
                        pkill -9 -f "web_qr_server.py.*{username}" 2>/dev/null || true
                        pkill -9 -f "web_trading_agent.py.*{username}" 2>/dev/null || true

                        echo "清理完成"
                        """

                        stdin, stdout, stderr = ssh.exec_command(cleanup_script)
                        exit_status = stdout.channel.recv_exit_status()
                        output = stdout.read().decode()

                        if exit_status == 0:
                            logger.info(f"✅ 已清理服务器 {server_info.ip} 上的用户 {username} 相关文件")
                            deleted_files.append(f"服务器清理: {server_info.ip} (浏览器缓存、日志、配置等)")
                        else:
                            error_output = stderr.read().decode()
                            logger.warning(f"⚠️ 服务器清理部分失败: {error_output}")

                        ssh.close()

                    except Exception as e:
                        logger.warning(f"清理服务器文件失败: {e}")
                        logger.debug(f"如需手动清理，请连接服务器 {server_info.ip} 执行清理命令")

            except Exception as e:
                logger.warning(f"服务器文件清理失败（可忽略）: {e}")

            # 重新加载用户信息
            self.reload_users()

            logger.info(f"成功删除用户: {username}")
            logger.info(f"已删除 {len(deleted_files)} 个相关文件")
            for file_info in deleted_files:
                logger.debug(f"  - {file_info}")

            return True

        except Exception as e:
            logger.error(f"删除用户失败: {e}")
            return False

    def get_user_file_content(self, username: str) -> Optional[str]:
        """读取用户文件内容"""
        try:
            if username not in self.users:
                logger.error(f"用户{username}不存在")
                return None

            file_path = self.get_user_file_path(username)

            if not os.path.exists(file_path):
                logger.error(f"用户文件不存在: {file_path}")
                return None

            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()

            return content

        except Exception as e:
            logger.error(f"读取用户文件内容失败: {e}")
            return None

    def update_user_file_content(self, username: str, content: str) -> bool:
        """更新用户文件内容"""
        try:
            file_path = self.get_user_file_path(username)

            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(content)

            # 重新加载用户信息
            self.reload_users()

            logger.info(f"成功更新用户{username}的文件内容")
            return True

        except Exception as e:
            logger.error(f"更新用户文件内容失败: {e}")
            return False

    def get_user_stats(self) -> Dict:
        """获取用户统计信息"""
        total_users = len(self.users)
        existing_files = sum(1 for user in self.users.values() if user.file_exists)
        total_size = sum(user.file_size for user in self.users.values() if user.file_exists)

        return {
            "total_users": total_users,
            "existing_files": existing_files,
            "missing_files": total_users - existing_files,
            "total_size_bytes": total_size
        }

    def validate_user_files(self) -> Dict[str, List[str]]:
        """验证用户文件完整性"""
        results = {
            "valid": [],
            "missing": [],
            "empty": [],
            "invalid": []
        }

        for username, user_info in self.users.items():
            if not user_info.file_exists:
                results["missing"].append(username)
                continue

            try:
                content = self.get_user_file_content(username)
                if not content or content.strip() == "":
                    results["empty"].append(username)
                elif len(content) < 100:  # 简单的文件大小检查
                    results["invalid"].append(username)
                else:
                    results["valid"].append(username)

            except Exception:
                results["invalid"].append(username)

        return results