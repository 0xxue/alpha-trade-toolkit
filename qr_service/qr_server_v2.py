# -*- coding: utf-8 -*-
"""
币安二维码登录服务 V2 - 带Token验证和自动刷新
使用浏览器监听网络请求捕获登录headers
"""
import sys
import io
import os
import time
import json
import threading
import argparse
from pathlib import Path
from datetime import datetime
import requests

# Fix Windows console encoding
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

from flask import Flask, jsonify, render_template_string, send_file
from playwright.sync_api import sync_playwright

# 项目根目录
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

app = Flask(__name__)

# 全局状态
app_state = {
    'username': None,
    'token_valid': None,  # None=未检测, True=有效, False=过期
    'last_check_time': None,
    'last_scan_time': None,  # 上次扫码时间
    'qr_session': {
        'status': 'idle',  # idle, starting, running, scanned, completed, failed
        'qr_visible': False,
        'headers': None,
        'cookies': None,
        'error': None,
        'login_started': False,
        'screenshot_path': None,
        'need_refresh': False
    }
}

# Token状态文件
TOKEN_STATUS_FILE = Path("/root/token_status.json")


def load_token_status():
    """加载token状态"""
    try:
        if TOKEN_STATUS_FILE.exists():
            with open(TOKEN_STATUS_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
                app_state['last_scan_time'] = data.get('last_scan_time')
                print(f"📋 加载token状态: 上次扫码时间 {app_state['last_scan_time']}")
    except Exception as e:
        print(f"⚠️ 加载token状态失败: {e}")


def save_token_status():
    """保存token状态"""
    try:
        data = {
            'last_scan_time': app_state['last_scan_time'],
            'last_check_time': app_state['last_check_time']
        }
        with open(TOKEN_STATUS_FILE, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        print(f"💾 保存token状态成功")
    except Exception as e:
        print(f"⚠️ 保存token状态失败: {e}")


def verify_token(username: str) -> bool:
    """验证token是否有效"""
    try:
        print(f"\n🔍 [{username}] 开始验证token...")

        # 读取用户headers文件
        headers_file = Path(f"/root/new_account_headers_{username}.txt")
        if not headers_file.exists():
            print(f"❌ [{username}] Headers文件不存在")
            return False

        with open(headers_file, 'r', encoding='utf-8') as f:
            content = f.read()

        # 解析headers
        headers_dict = {}
        cookies = {}
        lines = content.strip().split('\n')

        i = 0
        while i < len(lines):
            line = lines[i].strip()
            if line and ':' in line and not line.startswith(':'):
                key = line.rstrip(':').strip()
                i += 1
                if i < len(lines):
                    value = lines[i].strip()
                    if key.lower() == 'cookie':
                        cookie_pairs = value.split(';')
                        for pair in cookie_pairs:
                            if '=' in pair:
                                cookie_name, cookie_value = pair.split('=', 1)
                                cookies[cookie_name.strip()] = cookie_value.strip()
                    else:
                        headers_dict[key.lower()] = value
            i += 1

        # 构建验证请求
        url = "https://www.binance.com/bapi/accounts/v1/private/account/get-user-base-info"

        request_headers = {
            "accept": "*/*",
            "bnc-uuid": headers_dict.get('bnc-uuid', ''),
            "clienttype": "web",
            "content-type": "application/json",
            "csrftoken": headers_dict.get('csrftoken', ''),
            "device-info": headers_dict.get('device-info', ''),
            "lang": "zh-CN",
            "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }

        # 创建session并设置cookies
        session = requests.Session()
        for name, value in cookies.items():
            session.cookies.set(name, value)

        response = session.get(url, headers=request_headers, timeout=10)

        if response.status_code == 401:
            print(f"❌ [{username}] Token已过期 (401)")
            return False
        elif response.status_code == 200:
            data = response.json()
            if data.get("code") == "000000" and data.get("success"):
                print(f"✅ [{username}] Token有效")
                return True
            else:
                print(f"❌ [{username}] Token验证失败: {data.get('message', '未知错误')}")
                return False
        else:
            print(f"⚠️ [{username}] 验证请求失败 (状态码: {response.status_code})")
            return False

    except Exception as e:
        print(f"❌ [{username}] Token验证异常: {e}")
        return False


def check_token_status():
    """检查token状态（定时任务）"""
    username = app_state['username']
    if not username:
        return

    print(f"\n⏰ 定时检查token状态...")
    app_state['token_valid'] = verify_token(username)
    app_state['last_check_time'] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    save_token_status()


def start_token_check_scheduler():
    """启动token定时检查（每30分钟）"""
    def scheduler():
        while True:
            time.sleep(30 * 60)  # 30分钟
            check_token_status()

    thread = threading.Thread(target=scheduler, daemon=True)
    thread.start()
    print("⏰ Token定时检查已启动 (每30分钟)")


# 保留原有的QR扫码相关函数...
# (这里插入原来的format_headers_file, save_headers_to_file, capture_binance_headers等函数)

