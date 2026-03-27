# -*- coding: utf-8 -*-
"""
2FA认证记录管理器
用于记录交易过程中需要2FA认证的用户
"""
import os
import sys
import io
import json
from datetime import datetime
from typing import List, Dict

# Windows控制台UTF-8支持
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')


class AuthRecordManager:
    """2FA认证记录管理器"""

    def __init__(self, base_dir='认证记录'):
        self.base_dir = base_dir
        self.current_batch = []  # 当前批次需要2FA的用户
        self.batch_start_time = None
        self.balance_insufficient_batch = []  # 当前批次余额不足的用户
        self.session_expiration_batch = []  # 当前批次会话过期的用户

    def start_batch(self):
        """开始新的批次记录"""
        self.current_batch = []
        self.batch_start_time = datetime.now()
        # 🚨 同时清空所有批次，避免累积旧记录
        self.balance_insufficient_batch = []
        self.session_expiration_batch = []
        if hasattr(self, 'phone_verification_batch'):
            self.phone_verification_batch = []

    def add_user(self, username: str, error_msg: str, biz_no: str = None, server_ip: str = None):
        """添加需要2FA认证的用户"""
        user_record = {
            'username': username,
            'error_msg': error_msg,
            'biz_no': biz_no,
            'server_ip': server_ip,
            'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        }
        self.current_batch.append(user_record)

    def save_batch_record(self) -> str:
        """保存批次记录到文件"""
        if not self.current_batch:
            return None

        try:
            # 获取当前日期和时间
            now = datetime.now()
            date_str = now.strftime('%Y-%m-%d')
            time_str = now.strftime('%H-%M-%S')

            # 创建目录结构：认证记录/日期/
            record_dir = os.path.join(self.base_dir, date_str)
            os.makedirs(record_dir, exist_ok=True)

            # 文件名：需要2FA认证_时间.txt
            filename = f'需要2FA认证_{time_str}.txt'
            filepath = os.path.join(record_dir, filename)

            # 写入记录
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(f'批量交易2FA认证需求记录\n')
                f.write(f'记录时间: {now.strftime("%Y-%m-%d %H:%M:%S")}\n')
                f.write('=' * 60 + '\n\n')

                f.write(f'共启动交易: {len(self.current_batch)} 个用户需要2FA认证\n')
                if self.batch_start_time:
                    f.write(f'批次开始时间: {self.batch_start_time.strftime("%Y-%m-%d %H:%M:%S")}\n')
                f.write('\n' + '=' * 60 + '\n')
                f.write('需要2FA认证的用户列表:\n')
                f.write('=' * 60 + '\n\n')

                for idx, user in enumerate(self.current_batch, 1):
                    f.write(f'{idx}. {user["username"]}\n')
                    if user.get('server_ip'):
                        f.write(f'   服务器: {user["server_ip"]}\n')
                    f.write(f'   时间: {user["timestamp"]}\n')
                    f.write(f'   错误: {user["error_msg"]}\n')
                    if user.get('biz_no'):
                        f.write(f'   BizNo: {user["biz_no"]}\n')
                    f.write('\n')

                f.write('=' * 60 + '\n')
                f.write('处理建议:\n')
                f.write('1. 请联系对应用户完成2FA双因素认证\n')
                f.write('2. 或使用GUI的Token检测面板批量处理\n')
                f.write('3. 认证完成后可重新启动交易\n')
                f.write('=' * 60 + '\n')

            # 同时保存JSON格式，便于程序读取
            json_filepath = filepath.replace('.txt', '.json')
            with open(json_filepath, 'w', encoding='utf-8') as f:
                json.dump({
                    'record_time': now.strftime('%Y-%m-%d %H:%M:%S'),
                    'batch_start_time': self.batch_start_time.strftime('%Y-%m-%d %H:%M:%S') if self.batch_start_time else None,
                    'total_users': len(self.current_batch),
                    'users': self.current_batch
                }, f, ensure_ascii=False, indent=2)

            return filepath

        except Exception as e:
            print(f"保存2FA认证记录失败: {e}")
            return None

    def get_batch_count(self) -> int:
        """获取当前批次中需要2FA的用户数量"""
        return len(self.current_batch)

    def clear_batch(self):
        """清空当前批次"""
        self.current_batch = []
        self.batch_start_time = None
        self.balance_insufficient_batch = []
        self.session_expiration_batch = []
        if hasattr(self, 'phone_verification_batch'):
            self.phone_verification_batch = []

    def add_balance_insufficient_user(self, username: str, error_msg: str, server_ip: str = None, current_volume: float = 0.0):
        """添加余额不足的用户"""
        user_record = {
            'username': username,
            'error_msg': error_msg,
            'server_ip': server_ip,
            'current_volume': current_volume,
            'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        }
        self.balance_insufficient_batch.append(user_record)

    def add_phone_verification_user(self, username: str, server_ip: str, error_msg: str):
        """添加需要手机验证的用户"""
        user_record = {
            'username': username,
            'server_ip': server_ip,
            'error_msg': error_msg,
            'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        }
        # 使用一个单独的列表存储手机验证用户
        if not hasattr(self, 'phone_verification_batch'):
            self.phone_verification_batch = []
        self.phone_verification_batch.append(user_record)

    def add_session_expiration_user(self, username: str, server_ip: str, error_msg: str):
        """添加会话过期的用户"""
        user_record = {
            'username': username,
            'server_ip': server_ip,
            'error_msg': error_msg,
            'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        }
        self.session_expiration_batch.append(user_record)

    def save_balance_insufficient_record(self) -> str:
        """保存余额不足记录到文件"""
        if not self.balance_insufficient_batch:
            return None

        try:
            # 获取当前日期和时间
            now = datetime.now()
            date_str = now.strftime('%Y-%m-%d')
            time_str = now.strftime('%H-%M-%S')

            # 创建目录结构：认证记录/日期/
            record_dir = os.path.join(self.base_dir, date_str)
            os.makedirs(record_dir, exist_ok=True)

            # 文件名：余额不足_时间.txt
            filename = f'余额不足_{time_str}.txt'
            filepath = os.path.join(record_dir, filename)

            # 写入记录
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(f'批量交易余额不足记录\n')
                f.write(f'记录时间: {now.strftime("%Y-%m-%d %H:%M:%S")}\n')
                f.write('=' * 60 + '\n\n')

                f.write(f'共发现: {len(self.balance_insufficient_batch)} 个用户余额不足\n')
                if self.batch_start_time:
                    f.write(f'批次开始时间: {self.batch_start_time.strftime("%Y-%m-%d %H:%M:%S")}\n')
                f.write('\n' + '=' * 60 + '\n')
                f.write('余额不足的用户列表:\n')
                f.write('=' * 60 + '\n\n')

                for idx, user in enumerate(self.balance_insufficient_batch, 1):
                    f.write(f'{idx}. {user["username"]}\n')
                    if user.get('server_ip'):
                        f.write(f'   服务器: {user["server_ip"]}\n')
                    f.write(f'   时间: {user["timestamp"]}\n')
                    f.write(f'   错误: {user["error_msg"]}\n')
                    f.write(f'   当前交易量: {user.get("current_volume", 0.0)}\n')
                    f.write('\n')

                f.write('=' * 60 + '\n')
                f.write('处理建议:\n')
                f.write('1. 请检查用户余额是否充足\n')
                f.write('2. 可使用GUI的交易面板查看余额详情\n')
                f.write('3. 充值后可重新启动交易\n')
                f.write('=' * 60 + '\n')

            # 同时保存JSON格式，便于程序读取
            json_filepath = filepath.replace('.txt', '.json')
            with open(json_filepath, 'w', encoding='utf-8') as f:
                json.dump({
                    'record_time': now.strftime('%Y-%m-%d %H:%M:%S'),
                    'batch_start_time': self.batch_start_time.strftime('%Y-%m-%d %H:%M:%S') if self.batch_start_time else None,
                    'total_users': len(self.balance_insufficient_batch),
                    'users': self.balance_insufficient_batch
                }, f, ensure_ascii=False, indent=2)

            return filepath

        except Exception as e:
            print(f"保存余额不足记录失败: {e}")
            return None

    def save_phone_verification_record(self) -> str:
        """保存手机验证记录到文件"""
        if not hasattr(self, 'phone_verification_batch') or not self.phone_verification_batch:
            return None

        try:
            # 获取当前日期和时间
            now = datetime.now()
            date_str = now.strftime('%Y-%m-%d')
            time_str = now.strftime('%H-%M-%S')

            # 创建目录结构：认证记录/日期/
            record_dir = os.path.join(self.base_dir, date_str)
            os.makedirs(record_dir, exist_ok=True)

            # 文件名：手机验证_时间.txt
            filename = f'手机验证_{time_str}.txt'
            filepath = os.path.join(record_dir, filename)

            # 写入记录
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(f'批量交易手机验证需求记录\n')
                f.write(f'记录时间: {now.strftime("%Y-%m-%d %H:%M:%S")}\n')
                f.write('=' * 60 + '\n\n')

                f.write(f'共发现: {len(self.phone_verification_batch)} 个用户需要手机验证\n')
                if self.batch_start_time:
                    f.write(f'批次开始时间: {self.batch_start_time.strftime("%Y-%m-%d %H:%M:%S")}\n')
                f.write('\n' + '=' * 60 + '\n')
                f.write('需要手机验证的用户列表:\n')
                f.write('=' * 60 + '\n\n')

                for idx, user in enumerate(self.phone_verification_batch, 1):
                    f.write(f'{idx}. {user["username"]}\n')
                    if user.get('server_ip'):
                        f.write(f'   服务器: {user["server_ip"]}\n')
                    f.write(f'   时间: {user["timestamp"]}\n')
                    f.write(f'   错误: {user["error_msg"]}\n')
                    f.write('\n')

                f.write('=' * 60 + '\n')
                f.write('处理建议:\n')
                f.write('1. 请使用手机扫描二维码完成验证\n')
                f.write('2. 或联系相关用户完成手机验证\n')
                f.write('3. 验证完成后可继续交易\n')
                f.write('=' * 60 + '\n')

            # 同时保存JSON格式，便于程序读取
            json_filepath = filepath.replace('.txt', '.json')
            with open(json_filepath, 'w', encoding='utf-8') as f:
                json.dump({
                    'record_time': now.strftime('%Y-%m-%d %H:%M:%S'),
                    'batch_start_time': self.batch_start_time.strftime('%Y-%m-%d %H:%M:%S') if self.batch_start_time else None,
                    'total_users': len(self.phone_verification_batch),
                    'users': self.phone_verification_batch
                }, f, ensure_ascii=False, indent=2)

            return filepath

        except Exception as e:
            print(f"保存手机验证记录失败: {e}")
            return None

    def get_balance_insufficient_count(self) -> int:
        """获取当前批次中余额不足的用户数量"""
        return len(self.balance_insufficient_batch)

    def get_phone_verification_count(self) -> int:
        """获取当前批次中手机验证的用户数量"""
        if not hasattr(self, 'phone_verification_batch'):
            return 0
        return len(self.phone_verification_batch)

    def save_session_expiration_record(self) -> str:
        """保存会话过期记录到文件"""
        if not self.session_expiration_batch:
            return None

        try:
            # 获取当前日期和时间
            now = datetime.now()
            date_str = now.strftime('%Y-%m-%d')
            time_str = now.strftime('%H-%M-%S')

            # 创建目录结构：认证记录/日期/
            record_dir = os.path.join(self.base_dir, date_str)
            os.makedirs(record_dir, exist_ok=True)

            # 文件名：会话记录_时间.txt
            filename = f'会话记录_{time_str}.txt'
            filepath = os.path.join(record_dir, filename)

            # 写入记录
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(f'批量交易会话过期记录\n')
                f.write(f'记录时间: {now.strftime("%Y-%m-%d %H:%M:%S")}\n')
                f.write('=' * 60 + '\n\n')

                f.write(f'共发现: {len(self.session_expiration_batch)} 个用户会话过期\n')
                if self.batch_start_time:
                    f.write(f'批次开始时间: {self.batch_start_time.strftime("%Y-%m-%d %H:%M:%S")}\n')
                f.write('\n' + '=' * 60 + '\n')
                f.write('会话过期的用户列表:\n')
                f.write('=' * 60 + '\n\n')

                for idx, user in enumerate(self.session_expiration_batch, 1):
                    f.write(f'{idx}. {user["username"]}\n')
                    if user.get('server_ip'):
                        f.write(f'   服务器: {user["server_ip"]}\n')
                    f.write(f'   时间: {user["timestamp"]}\n')
                    f.write(f'   错误: {user["error_msg"]}\n')
                    f.write('\n')

                f.write('=' * 60 + '\n')
                f.write('处理建议:\n')
                f.write('1. 重新登录币安账户\n')
                f.write('2. 完成必要的安全验证\n')
                f.write('3. 验证完成后可重新启动交易\n')
                f.write('=' * 60 + '\n')

            # 同时保存JSON格式，便于程序读取
            json_filepath = filepath.replace('.txt', '.json')
            with open(json_filepath, 'w', encoding='utf-8') as f:
                json.dump({
                    'record_time': now.strftime('%Y-%m-%d %H:%M:%S'),
                    'batch_start_time': self.batch_start_time.strftime('%Y-%m-%d %H:%M:%S') if self.batch_start_time else None,
                    'total_users': len(self.session_expiration_batch),
                    'users': self.session_expiration_batch
                }, f, ensure_ascii=False, indent=2)

            return filepath

        except Exception as e:
            print(f"保存会话过期记录失败: {e}")
            return None

    def get_session_expiration_count(self) -> int:
        """获取当前批次中会话过期的用户数量"""
        return len(self.session_expiration_batch)

    @staticmethod
    def load_latest_record(base_dir='认证记录') -> Dict:
        """加载最新的认证记录"""
        try:
            # 查找最新的日期目录
            if not os.path.exists(base_dir):
                return None

            dates = sorted([d for d in os.listdir(base_dir)
                          if os.path.isdir(os.path.join(base_dir, d))],
                          reverse=True)

            if not dates:
                return None

            # 在最新日期目录中查找最新的JSON文件
            latest_date_dir = os.path.join(base_dir, dates[0])
            json_files = sorted([f for f in os.listdir(latest_date_dir)
                               if f.endswith('.json')],
                               reverse=True)

            if not json_files:
                return None

            # 读取最新的JSON文件
            latest_file = os.path.join(latest_date_dir, json_files[0])
            with open(latest_file, 'r', encoding='utf-8') as f:
                return json.load(f)

        except Exception as e:
            print(f"加载认证记录失败: {e}")
            return None


# 全局实例
_auth_record_manager = None


def get_auth_record_manager() -> AuthRecordManager:
    """获取全局认证记录管理器实例"""
    global _auth_record_manager
    if _auth_record_manager is None:
        _auth_record_manager = AuthRecordManager()
    return _auth_record_manager


if __name__ == '__main__':
    # 测试代码
    manager = AuthRecordManager()
    manager.start_batch()

    # 模拟添加需要2FA的用户
    manager.add_user('测试用户1', '补充认证失败，您必须完成此认证才能进入下一步',
                    'bizno123', '192.168.1.1')
    manager.add_user('测试用户2', '补充认证失败，您必须完成此认证才能进入下一步',
                    'bizno456', '192.168.1.2')

    # 保存记录
    filepath = manager.save_batch_record()
    if filepath:
        print(f'✅ 记录已保存到: {filepath}')
    else:
        print('❌ 保存失败')

    # 测试加载
    latest = AuthRecordManager.load_latest_record()
    if latest:
        print(f'\n最新记录:')
        print(f'时间: {latest["record_time"]}')
        print(f'用户数: {latest["total_users"]}')
        print(f'用户列表: {[u["username"] for u in latest["users"]]}')
