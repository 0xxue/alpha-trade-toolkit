# -*- coding: utf-8 -*-
"""
币安API客户端 - 用于本地直接调用币安API
从服务器上读取用户的headers文件并构建请求
"""
import requests
import paramiko
import logging
from typing import Dict, Optional, Any
from datetime import datetime

logger = logging.getLogger(__name__)


class BinanceAPIClient:
    """币安API客户端"""

    def __init__(self, username: str, server_ip: str, ssh_password: str = ""):
        self.username = username
        self.server_ip = server_ip
        self.ssh_password = ssh_password
        self.headers = {}
        self.session = requests.Session()

    def load_headers_from_server(self) -> bool:
        """从服务器加载用户的headers"""
        try:
            # SSH连接到服务器
            ssh = paramiko.SSHClient()
            ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            ssh.connect(
                hostname=self.server_ip,
                port=22,
                username='root',
                password=self.ssh_password,
                timeout=10
            )

            # 读取headers文件
            headers_file = f"/root/new_account_headers_{self.username}.txt"
            stdin, stdout, stderr = ssh.exec_command(f"cat {headers_file}")
            content = stdout.read().decode('utf-8')
            error = stderr.read().decode('utf-8')

            ssh.close()

            if error and "No such file" in error:
                logger.error(f"用户 {self.username} 的headers文件不存在")
                return False

            # 解析headers
            self.headers = self._parse_headers(content)
            logger.info(f"成功加载用户 {self.username} 的headers，共 {len(self.headers)} 个字段")
            return True

        except Exception as e:
            logger.error(f"从服务器加载headers失败: {e}")
            return False

    def _parse_headers(self, content: str) -> Dict[str, str]:
        """解析headers文件内容"""
        headers = {}
        lines = content.strip().split('\n')

        i = 0
        while i < len(lines):
            line = lines[i].strip()

            # 跳过空行
            if not line:
                i += 1
                continue

            # 检查是否是header名称（下一行是值）
            if i + 1 < len(lines):
                next_line = lines[i + 1].strip()

                # 如果当前行以冒号结尾，说明是header名称
                if line.endswith(':'):
                    header_name = line[:-1]  # 去掉末尾的冒号

                    # 跳过HTTP/2伪头（:authority, :method等）
                    if header_name.startswith(':'):
                        i += 2
                        continue

                    # 转换header名称为标准格式
                    header_name = self._normalize_header_name(header_name)

                    # 值可能跨多行，持续读取直到遇到下一个header或文件末尾
                    header_value = next_line
                    i += 2

                    # 检查是否有多行值（Cookie等可能很长）
                    while i < len(lines):
                        peek_line = lines[i].strip()
                        # 如果下一行不以字母开头且不为空，可能是continuation
                        # 但在这个格式中，每个header都是独立的两行，所以直接跳出
                        break

                    headers[header_name] = header_value
                else:
                    i += 1
            else:
                i += 1

        return headers

    def _normalize_header_name(self, name: str) -> str:
        """标准化header名称"""
        # 将header名称转换为标准HTTP格式
        # Bnc-Uuid -> bnc-uuid
        # Csrftoken -> csrftoken
        # Device-Info -> device-info
        return name.lower()

    def query_balance(self) -> Optional[Dict[str, Any]]:
        """查询账户余额"""
        try:
            url = "https://www.binance.com/bapi/asset/v2/private/asset-service/wallet/balance"
            params = {
                "quoteAsset": "USDT",
                "needBalanceDetail": "true",
                "needEuFuture": "true"
            }

            # 构建请求headers
            request_headers = {
                'accept': '*/*',
                'accept-language': self.headers.get('accept-language', 'zh-CN,zh;q=0.9'),
                'bnc-uuid': self.headers.get('bnc-uuid', ''),
                'clienttype': self.headers.get('clienttype', 'web'),
                'content-type': 'application/json',
                'cookie': self.headers.get('cookie', ''),
                'csrftoken': self.headers.get('csrftoken', ''),
                'device-info': self.headers.get('device-info', ''),
                'fvideo-id': self.headers.get('fvideo-id', ''),
                'fvideo-token': self.headers.get('fvideo-token', ''),
                'lang': self.headers.get('lang', 'zh-CN'),
                'user-agent': self.headers.get('user-agent', 'Mozilla/5.0'),
                'x-passthrough-token': self.headers.get('x-passthrough-token', ''),
            }

            # 添加可选的headers
            if 'bnc-level' in self.headers:
                request_headers['bnc-level'] = self.headers['bnc-level']
            if 'bnc-location' in self.headers:
                request_headers['bnc-location'] = self.headers['bnc-location']
            if 'bnc-time-zone' in self.headers:
                request_headers['bnc-time-zone'] = self.headers['bnc-time-zone']

            logger.info(f"查询用户 {self.username} 的余额...")
            response = requests.get(url, params=params, headers=request_headers, timeout=10)

            if response.status_code == 200:
                data = response.json()
                if data.get('success'):
                    logger.info(f"用户 {self.username} 余额查询成功")
                    return data.get('data', [])
                else:
                    logger.error(f"用户 {self.username} 余额查询失败: {data.get('message')}")
                    return None
            else:
                logger.error(f"用户 {self.username} 余额查询HTTP错误: {response.status_code}")
                return None

        except Exception as e:
            logger.error(f"查询用户 {self.username} 余额异常: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return None

    def get_balance_summary(self, balance_data: list) -> Dict[str, float]:
        """从余额数据中提取汇总信息"""
        summary = {
            'spot': 0.0,      # 现货
            'funding': 0.0,   # 资金
            'futures': 0.0,   # 合约
            'total': 0.0      # 总计
        }

        if not balance_data:
            return summary

        for account in balance_data:
            account_type = account.get('accountType', '')
            balance = float(account.get('balance', 0))

            if account_type == 'MAIN':  # 现货账户
                summary['spot'] = balance
            elif account_type == 'CARD':  # 资金账户
                summary['funding'] = balance
            elif account_type == 'FUTURE':  # U本位合约
                summary['futures'] = balance

            summary['total'] += balance

        return summary
