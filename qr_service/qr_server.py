# -*- coding: utf-8 -*-
"""
币安二维码登录服务 - 服务器端
使用浏览器监听网络请求捕获登录headers
"""
import sys
import io
import os
import time
import threading
import argparse
from pathlib import Path

# Fix Windows console encoding
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

from flask import Flask, jsonify, render_template_string, render_template, request, send_file
from flask_cors import CORS
from playwright.sync_api import sync_playwright
from concurrent.futures import ThreadPoolExecutor

# 项目根目录
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

app = Flask(__name__, template_folder=str(PROJECT_ROOT / 'web' / 'templates'))
app.secret_key = os.getenv('SECRET_KEY', 'change-this-in-production')  # Session密钥

# 🎯 配置CORS，允许跨域请求（用于快捷查询不同服务器的交易量）
CORS(app, resources={
    r"/api/*": {
        "origins": "*",  # 允许所有来源
        "methods": ["GET", "POST", "OPTIONS"],
        "allow_headers": ["Content-Type"]
    }
})

# 导入团队管理器
from core.team_manager import TeamManager
team_manager = TeamManager()

# 加载团队长密码配置
team_passwords = {}
try:
    passwords_file = PROJECT_ROOT / 'config' / 'team_passwords.json'
    if passwords_file.exists():
        with open(passwords_file, 'r', encoding='utf-8') as f:
            passwords_data = json.load(f)
            team_passwords = passwords_data.get('passwords', {})
        print(f"✓ 加载团队长密码配置: {len(team_passwords)} 个团队长")
    else:
        print("⚠ 团队长密码配置文件不存在")
except Exception as e:
    print(f"⚠ 加载团队长密码配置失败: {e}")

# 加载团队备注配置（服务器端独立存储，不影响本地配置）
team_notes = {}
NOTES_FILE = PROJECT_ROOT / 'config' / 'team_notes.json'
try:
    if NOTES_FILE.exists():
        with open(NOTES_FILE, 'r', encoding='utf-8') as f:
            notes_data = json.load(f)
            team_notes = notes_data.get('notes', {})
        print(f"✓ 加载团队备注配置: {len(team_notes)} 个团队长有备注")
    else:
        print("ℹ️ 团队备注文件不存在，将自动创建")
        # 创建空的备注文件
        with open(NOTES_FILE, 'w', encoding='utf-8') as f:
            json.dump({'notes': {}}, f, ensure_ascii=False, indent=2)
        print("✓ 已创建空的团队备注文件")
except Exception as e:
    print(f"⚠ 加载团队备注配置失败: {e}")
    team_notes = {}

# 全局状态
qr_session = {
    'status': 'idle',  # idle, starting, running, scanned, completed, failed
    'username': None,
    'qr_visible': False,
    'headers': None,
    'cookies': None,
    'error': None,
    'login_started': False,
    'token_valid': None,  # None=未检测, True=有效, False=过期
    'last_check_time': None,
    'last_scan_time': None,  # 上次扫码时间
    'screenshot_path': None,
    'need_refresh': False
}

import json
import requests
import hashlib
from flask import session
from datetime import datetime

# Token状态文件
TOKEN_STATUS_FILE = Path("/root/qr_token_status.json")


def load_token_status():
    """加载token状态"""
    try:
        if TOKEN_STATUS_FILE.exists():
            with open(TOKEN_STATUS_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
                qr_session['last_scan_time'] = data.get('last_scan_time')
                print(f"📋 加载token状态: 上次扫码时间 {qr_session['last_scan_time']}")
    except Exception as e:
        print(f"⚠️ 加载token状态失败: {e}")


def save_token_status():
    """保存token状态"""
    try:
        data = {
            'last_scan_time': qr_session['last_scan_time'],
            'last_check_time': qr_session['last_check_time']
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
    """检查token状态（定时任务和手动触发）"""
    username = qr_session.get('username')
    if not username:
        return False

    print(f"\n⏰ 检查token状态...")
    qr_session['token_valid'] = verify_token(username)
    qr_session['last_check_time'] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    save_token_status()
    return qr_session['token_valid']


def start_token_check_scheduler():
    """启动token定时检查（每30分钟）"""
    def scheduler():
        while True:
            time.sleep(30 * 60)  # 30分钟
            check_token_status()

    thread = threading.Thread(target=scheduler, daemon=True)
    thread.start()
    print("⏰ Token定时检查已启动 (每30分钟)")


def format_headers_file(headers_dict, cookies_list):
    """格式化为headers.txt文件内容"""
    lines = []

    # 添加常见的HTTP头（模拟浏览器格式）
    lines.append(":authority:")
    lines.append("www.binance.com")
    lines.append(":method:")
    lines.append("POST")
    lines.append(":path:")
    lines.append("/bapi/accounts/v1/public/authcenter/auth")
    lines.append(":scheme:")
    lines.append("https")

    # 添加其他headers - 按完整顺序
    header_order = [
        'Accept', 'Accept-Encoding', 'Accept-Language',
        'Bnc-Level', 'Bnc-Location', 'Bnc-Time-Zone', 'Bnc-Uuid',
        'Cache-Control', 'Clienttype', 'Content-Length', 'Content-Type',
        'Cookie', 'Csrftoken', 'Device-Info', 'Fvideo-Id', 'Fvideo-Token',
        'Lang', 'Origin', 'Pragma', 'Referer',
        'Sec-Ch-Ua', 'Sec-Ch-Ua-Mobile', 'Sec-Ch-Ua-Platform',
        'Sec-Fetch-Dest', 'Sec-Fetch-Mode', 'Sec-Fetch-Site',
        'User-Agent', 'X-Passthrough-Token', 'X-Trace-Id', 'X-Ui-Request-Trace'
    ]

    # 处理Cookie - 从cookies列表构建Cookie字符串
    cookie_str = '; '.join([f"{c['name']}={c['value']}" for c in cookies_list])

    # 添加headers到输出
    for header_name in header_order:
        header_key = header_name.lower()

        if header_key == 'cookie':
            lines.append("Cookie:")
            lines.append(cookie_str)
        elif header_key in headers_dict:
            lines.append(f"{header_name}:")
            lines.append(headers_dict[header_key])

    return '\n'.join(lines)


def save_headers_to_file(username, headers_dict, cookies_list):
    """保存headers到文件"""
    try:
        content = format_headers_file(headers_dict, cookies_list)

        # 保存到 /root 目录（服务器运行时的当前目录）
        output_file = Path(f"/root/new_account_headers_{username}.txt")

        with open(output_file, 'w', encoding='utf-8') as f:
            f.write(content)

        print(f"✅ Headers已保存: {output_file}")
        return True
    except Exception as e:
        print(f"❌ 保存Headers失败: {e}")
        return False


def capture_binance_headers(username):
    """捕获币安登录headers - 监听网络请求版本"""
    global qr_session

    print(f"\n{'='*70}")
    print(f"🚀 为用户 [{username}] 启动QR登录服务...")
    print(f"{'='*70}\n")

    # 用于存储捕获的数据
    captured_headers = None
    captured_cookies = None
    login_started = False

    def handle_request(request):
        """监听网络请求 - 只捕获登录请求的headers（和demo版本保持一致）"""
        nonlocal captured_headers, login_started

        try:
            # 监听callback接口 - 扫码成功标志
            if '/bapi/accounts/v1/public/authcenter/callback' in request.url:
                print(f"\n✅✅✅ [{username}] 捕获到 callback 请求（登录成功）: {request.url}")
                login_started = True
                # 不要在这里捕获headers，callback的headers不完整
                print(f"📋 标记login_started=True，等待后续请求...")

            # 只有在扫码登录开始后，才捕获auth请求
            elif '/bapi/accounts/v1/public/authcenter/auth' in request.url and login_started:
                print(f"\n✅ [{username}] 捕获到登录后的 auth 请求: {request.url}")
                # 获取请求headers（覆盖之前的）
                captured_headers = request.headers
                print(f"📋 Auth Headers数量: {len(captured_headers) if hasattr(captured_headers, '__len__') else '未知'}")
                print(f"📋 关键headers:")
                for key in ['cookie', 'csrftoken', 'device-info', 'fvideo-id', 'bnc-uuid']:
                    value = captured_headers.get(key)
                    if value:
                        print(f"   {key}: {value[:50]}..." if len(value) > 50 else f"   {key}: {value}")

            # 调试：打印所有登录后的binance API请求
            elif login_started and 'binance.com/bapi/' in request.url:
                print(f"🔍 [{username}] 捕获到API请求: {request.url}")
                # 尝试捕获任何有完整cookie的请求
                cookie_value = request.headers.get('cookie', '')
                if cookie_value and len(cookie_value) > 100:
                    print(f"📋 [{username}] 该请求有完整cookie (长度: {len(cookie_value)})，捕获headers")
                    captured_headers = request.headers

        except Exception as e:
            print(f"⚠️ [{username}] 请求处理错误: {str(e)[:100]}")

    try:
        playwright = sync_playwright().start()
        qr_session['playwright'] = playwright  # 保存playwright对象

        # 启动浏览器（无头模式 - 添加更多反检测参数）
        browser = playwright.chromium.launch(
            headless=True,
            args=[
                '--no-sandbox',
                '--disable-setuid-sandbox',
                '--disable-blink-features=AutomationControlled',  # 禁用自动化控制特征
                '--disable-dev-shm-usage',
                '--disable-web-security',
                '--disable-features=IsolateOrigins,site-per-process'
            ]
        )
        qr_session['browser'] = browser

        # 创建浏览器上下文（添加更真实的浏览器特征）
        context_options = {
            'viewport': {'width': 1920, 'height': 1080},
            'user_agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
            'locale': 'zh-CN',
            'timezone_id': 'Asia/Shanghai',
            'permissions': ['geolocation'],
            'geolocation': {'latitude': 31.2304, 'longitude': 121.4737},  # 上海坐标
            'color_scheme': 'light',
            'extra_http_headers': {
                'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
                'Accept-Encoding': 'gzip, deflate, br',
                'DNT': '1',
                'Connection': 'keep-alive',
                'Upgrade-Insecure-Requests': '1'
            }
        }

        context = browser.new_context(**context_options)
        page = context.new_page()
        qr_session['page'] = page

        # 隐藏 webdriver 特征（防止被检测为自动化）- 增强版
        page.add_init_script("""
            // 隐藏 webdriver
            Object.defineProperty(navigator, 'webdriver', {
                get: () => undefined
            });

            // 添加真实的插件列表
            Object.defineProperty(navigator, 'plugins', {
                get: () => {
                    return [
                        {name: 'PDF Viewer', filename: 'internal-pdf-viewer', description: 'Portable Document Format'},
                        {name: 'Chrome PDF Viewer', filename: 'internal-pdf-viewer', description: 'Portable Document Format'},
                        {name: 'Chromium PDF Viewer', filename: 'internal-pdf-viewer', description: 'Portable Document Format'},
                        {name: 'Microsoft Edge PDF Viewer', filename: 'internal-pdf-viewer', description: 'Portable Document Format'},
                        {name: 'WebKit built-in PDF', filename: 'internal-pdf-viewer', description: 'Portable Document Format'}
                    ];
                }
            });

            // 语言设置
            Object.defineProperty(navigator, 'languages', {
                get: () => ['zh-CN', 'zh', 'en-US', 'en']
            });

            // 隐藏自动化特征
            delete window.playwright;
            delete window.__playwright;
            delete window.__pw_manual;
            delete window.__PW_inspect;

            // 覆盖 chrome 对象
            window.chrome = {
                runtime: {},
                loadTimes: function() {},
                csi: function() {},
                app: {}
            };

            // 添加真实的 permissions
            const originalQuery = window.navigator.permissions.query;
            window.navigator.permissions.query = (parameters) => (
                parameters.name === 'notifications' ?
                    Promise.resolve({state: Notification.permission}) :
                    originalQuery(parameters)
            );

            // 伪装 hardwareConcurrency
            Object.defineProperty(navigator, 'hardwareConcurrency', {
                get: () => 8
            });

            // 伪装 deviceMemory
            Object.defineProperty(navigator, 'deviceMemory', {
                get: () => 8
            });

            // 伪装 platform
            Object.defineProperty(navigator, 'platform', {
                get: () => 'Win32'
            });

            // 添加 connection 信息
            Object.defineProperty(navigator, 'connection', {
                get: () => ({
                    effectiveType: '4g',
                    rtt: 50,
                    downlink: 10,
                    saveData: false
                })
            });
        """)

        # 监听请求（只用于捕获登录headers - 和demo版本保持一致）
        page.on('request', handle_request)

        print(f"[{username}] 📱 正在打开币安登录页面...")

        # 访问登录页面（和本地版本保持一致）
        max_retries = 3
        for attempt in range(max_retries):
            try:
                print(f"   [{username}] 尝试 {attempt + 1}/{max_retries}...")
                page.goto('https://www.binance.com/zh-CN/login', wait_until='domcontentloaded', timeout=60000)
                print(f"   [{username}] ✅ 页面加载成功")
                break
            except Exception as e:
                if attempt < max_retries - 1:
                    print(f"   [{username}] ⚠️ 加载失败: {str(e)[:100]}")
                    print(f"   [{username}] 等待5秒后重试...")
                    time.sleep(5)
                else:
                    print(f"   [{username}] ❌ 页面加载失败，尝试继续...")

        print(f"[{username}] ⏳ 等待5秒让页面完全加载...")
        time.sleep(5)

        # 检查页面是否真的加载了内容
        try:
            body_text = page.inner_text('body')
            print(f"[{username}] 📝 页面内容长度: {len(body_text)} 字符")
            print(f"[{username}] 📝 页面内容预览: {body_text[:300]}")

            # 检查是否包含403错误
            if 'PRECHECK403' in body_text or 'Action failed' in body_text:
                print(f"[{username}] ❌ 检测到403错误，页面内容异常！")
            elif '二维码' in body_text or 'QR' in body_text.upper():
                print(f"[{username}] ✅ 页面包含二维码相关内容")
            else:
                print(f"[{username}] ⚠️ 页面内容可能不正确")
        except Exception as e:
            print(f"[{username}] ⚠️ 无法读取页面内容: {str(e)[:100]}")

        # 检查并处理403错误提示（多次尝试）
        print(f"[{username}] 🔍 开始检查是否有403错误提示（最多3次）...")
        for attempt in range(3):  # 尝试3次
            print(f"[{username}] 🔍 第{attempt+1}次检查...")
            try:
                # 查找包含"Action failed"或"PRECHECK403"的文本（大小写不敏感）
                error_texts = [
                    'text=/Action failed/i',
                    'text=/PRECHECK403/i',
                    'text=/请切换网络/i',
                    'text=/try again later/i'
                ]

                error_found = False
                for error_text in error_texts:
                    try:
                        error_dialog = page.locator(error_text).first
                        if error_dialog.is_visible(timeout=1000):
                            print(f"[{username}] ⚠️ 检测到错误提示: {error_text}")
                            error_found = True
                            break
                    except:
                        continue

                if error_found:
                    print(f"[{username}] 🔘 尝试点击确认按钮...")
                    # 查找并点击确认按钮（尝试多种文本）
                    confirm_selectors = [
                        'button:has-text("已知晓")',
                        'button:has-text("确定")',
                        'button:has-text("OK")',
                        'button:has-text("知道了")',
                        'button:has-text("关闭")',
                        'button:has-text("Close")',
                        'div[role="button"]:has-text("已知晓")',
                        'div[role="button"]:has-text("OK")',
                        # 尝试查找任何包含这些文本的可点击元素
                        '[data-bn-type="button"]',
                        'button[class*="button"]'
                    ]

                    clicked = False
                    for selector in confirm_selectors:
                        try:
                            confirm_btn = page.locator(selector).first
                            if confirm_btn.is_visible(timeout=1000):
                                print(f"[{username}] ✅ 找到确认按钮: {selector}")
                                confirm_btn.click()
                                time.sleep(2)
                                print(f"[{username}] ✅ 已点击确认按钮")
                                clicked = True
                                break
                        except:
                            continue

                    if not clicked:
                        print(f"[{username}] ⚠️ 未找到确认按钮，尝试按ESC键关闭弹窗")
                        page.keyboard.press('Escape')
                        time.sleep(1)

                    # 点击后再等待一下，然后重新检查
                    time.sleep(2)
                else:
                    # 没有错误，跳出循环
                    print(f"[{username}] ✅ 未检测到403错误提示")
                    break

            except Exception as e:
                print(f"[{username}] ⚠️ 检查403错误时出错: {str(e)[:100]}")
                break

        # 尝试点击"扫码登录"按钮（必须准确点击）
        print(f"[{username}] 🔍 查找扫码登录按钮...")
        button_clicked = False

        try:
            # 优先使用 .qr-login-icon（最准确）
            primary_selectors = [
                ('.qr-login-icon', '二维码图标按钮'),
                ('[aria-label="二维码登录"]', '二维码登录按钮'),
            ]

            # 多次尝试（最多10次，每次间隔1秒）
            for attempt in range(10):
                print(f"[{username}] 🔍 第 {attempt + 1}/10 次查找...")

                for selector, desc in primary_selectors:
                    try:
                        qr_btn = page.locator(selector).first
                        if qr_btn.is_visible(timeout=500):
                            print(f"[{username}] ✅ 找到{desc}: {selector}")
                            qr_btn.click()
                            print(f"[{username}] 🖱️ 已点击按钮，等待页面切换...")
                            time.sleep(3)  # 等待切换动画
                            button_clicked = True
                            break
                    except Exception as e:
                        continue

                if button_clicked:
                    break

                # 等待1秒后重试
                time.sleep(1)

            if not button_clicked:
                print(f"[{username}] ⚠️ 10次尝试后仍未找到扫码登录按钮")
                print(f"[{username}] ℹ️ 假设页面已在扫码模式，继续检查二维码...")

        except Exception as e:
            print(f"[{username}] ⚠️ 查找按钮出错: {str(e)[:100]}")

        # 更新状态
        qr_session['status'] = 'running'

        # 等待并检查二维码元素是否加载（使用最可靠的选择器）
        print(f"[{username}] ⏳ 等待二维码元素加载...")
        qr_code_loaded = False

        # 最可靠的二维码特征选择器（按优先级）
        # 参考手动刷新成功的经验：检测canvas元素
        qr_selectors = [
            ('[aria-label="QR Code status"]', 'QR状态覆盖层'),  # 二维码特有元素
            ('canvas', 'Canvas元素'),  # 二维码渲染的canvas
        ]

        # 多次尝试检查二维码元素（最多20秒）
        for attempt in range(20):
            for selector, desc in qr_selectors:
                try:
                    qr_element = page.locator(selector).first
                    if qr_element.is_visible(timeout=500):
                        print(f"[{username}] ✅ 检测到二维码元素: {desc} (尝试 {attempt + 1}/20)")
                        qr_code_loaded = True
                        break
                except:
                    continue

            if qr_code_loaded:
                # 找到二维码元素后，额外等待2秒确保完全渲染
                print(f"[{username}] ⏳ 等待二维码完全渲染...")
                time.sleep(2)

                # 模拟人类行为：随机移动鼠标
                print(f"[{username}] 🖱️ 模拟人类行为...")
                try:
                    # 随机移动鼠标几次
                    import random
                    for _ in range(3):
                        x = random.randint(100, 800)
                        y = random.randint(100, 600)
                        page.mouse.move(x, y)
                        time.sleep(random.uniform(0.1, 0.3))

                    # 轻微滚动页面
                    page.evaluate("window.scrollBy(0, 50)")
                    time.sleep(0.2)
                    page.evaluate("window.scrollBy(0, -50)")
                except Exception as e:
                    print(f"[{username}] ⚠️ 模拟行为失败: {str(e)[:50]}")

                break

            # 如果还没找到，等待1秒后继续
            time.sleep(1)

        # 调试：检查当前页面URL和标题
        current_url = page.url
        try:
            current_title = page.title()
        except:
            current_title = "无法获取标题"
        print(f"[{username}] 📍 当前页面URL: {current_url}")
        print(f"[{username}] 📄 当前页面标题: {current_title}")

        if qr_code_loaded:
            print(f"[{username}] ✅ 二维码已完全加载，开始截图...")
        else:
            print(f"[{username}] ⚠️ 20秒后仍未检测到二维码元素，但仍尝试截图...")

        # 初始截图
        print(f"[{username}] 📸 截图中...")
        take_screenshot(page, username)

        print(f"\n{'='*70}")
        print(f"📱 [{username}] 二维码已准备好")
        print(f"📍 访问地址: http://服务器IP:5000")
        print(f"{'='*70}\n")

        # 等待登录完成
        max_wait = 300  # 5分钟
        start_time = time.time()
        last_screenshot_time = time.time()

        print(f"⏳ [{username}] 等待扫码... (最多等待5分钟)\n")

        # 上次检查时间
        last_check_time = time.time()

        # 标记是否已点击"是"按钮
        yes_button_clicked = False

        # 定期更新截图的间隔（秒）- 每10秒更新一次截图，确保与页面同步
        screenshot_update_interval = 10

        while time.time() - start_time < max_wait:
            # 先检查是否出现"保持登录状态"页面
            if not yes_button_clicked:
                try:
                    # 尝试多种选择器来查找"是"按钮
                    yes_button_selectors = [
                        ('button[aria-label="是"]', 'aria-label属性'),
                        ('button.bn-button:has-text("是")', 'bn-button类+文本'),
                        ('button:has-text("是")', '按钮+文本'),
                        ('div[role="button"]:has-text("是")', 'role=button+文本'),
                        ('.bn-button__primary:has-text("是")', 'primary类+文本'),
                    ]

                    found_button = None
                    for selector, desc in yes_button_selectors:
                        try:
                            test_btn = page.locator(selector).first
                            if test_btn.is_visible(timeout=300):
                                print(f"\n✅ [{username}] 找到'是'按钮！选择器: {desc} ({selector})")
                                found_button = test_btn
                                break
                        except:
                            continue

                    if found_button:
                        print(f"\n🎉 [{username}] 检测到'保持登录状态'页面，扫码成功！")
                        print(f"🖱️ [{username}] 点击'是'按钮（保持登录5天）...")

                        # 获取按钮信息用于调试
                        try:
                            btn_text = found_button.text_content()
                            btn_html = found_button.evaluate("el => el.outerHTML")
                            print(f"📋 [{username}] 按钮文本: {btn_text}")
                            print(f"📋 [{username}] 按钮HTML: {btn_html[:200]}...")
                        except:
                            pass

                        found_button.click()
                        yes_button_clicked = True
                        print(f"✅ [{username}] 已点击'是'按钮，等待捕获长期token...")

                        # 更新状态为scanned，触发前端显示进度提示
                        qr_session['status'] = 'scanned'

                        # 点击后等待headers捕获（最多等待10秒）
                        for i in range(20):  # 20次 * 0.5秒 = 10秒
                            time.sleep(0.5)
                            if captured_headers:
                                cookie_value = captured_headers.get('cookie', '')
                                if cookie_value and len(cookie_value) > 100:
                                    print(f"✅ [{username}] 捕获到长期token（cookie长度: {len(cookie_value)}）")
                                    break
                    else:
                        # 所有选择器都没找到，尝试列出页面上所有按钮用于调试
                        try:
                            all_buttons = page.locator('button').all()
                            if len(all_buttons) > 0:
                                print(f"\n🔍 [{username}] 页面上共有 {len(all_buttons)} 个按钮，列出前5个:")
                                for idx, btn in enumerate(all_buttons[:5]):
                                    try:
                                        btn_text = btn.text_content(timeout=500)
                                        btn_aria = btn.get_attribute('aria-label', timeout=500) or 'N/A'
                                        print(f"   按钮{idx+1}: 文本='{btn_text}', aria-label='{btn_aria}'")
                                    except:
                                        pass
                        except:
                            pass

                except Exception as e:
                    if "Timeout" not in str(e):
                        print(f"🔍 [{username}] 检查'保持登录状态'出错: {str(e)[:100]}")

            # 如果已点击"是"按钮且捕获到headers，退出循环
            if yes_button_clicked and captured_headers:
                print(f"\n✅✅✅ [{username}] 成功获得5天长期token！")
                break

            # 定期更新截图（每10秒），确保截图与页面二维码保持同步
            current_time = time.time()
            if current_time - last_screenshot_time >= screenshot_update_interval:
                try:
                    # 只在还未扫码成功时更新截图
                    if not yes_button_clicked:
                        elapsed = int(current_time - start_time)
                        print(f"📸 [{username}] [{elapsed}秒] 定期更新截图，确保二维码同步...")
                        take_screenshot(page, username)
                        last_screenshot_time = current_time
                        # 标记二维码已更新（前端可以重新加载）
                        qr_session['qr_refreshed_time'] = current_time
                except Exception as e:
                    print(f"⚠️ [{username}] 定期截图更新失败: {str(e)[:100]}")

            # 每1分钟5秒检查一次是否有刷新按钮（说明二维码过期了）
            if time.time() - last_check_time >= 65:
                elapsed = int(time.time() - start_time)

                # 先重置检查时间，避免在处理过程中再次触发
                last_check_time = time.time()

                try:
                    # 检查是否出现刷新按钮（同时检查role="button"和内部文字确保是过期状态）
                    # 只有在运行超过90秒后才检测刷新按钮（避免误判）
                    if elapsed >= 90:
                        refresh_btn = page.locator('[role="button"][aria-label="刷新二维码"]:has-text("刷新二维码")')
                        if refresh_btn.is_visible(timeout=500):  # 仅等待0.5秒
                            print(f"\n⏰ [{username}] [{elapsed}秒] 检测到刷新按钮（二维码已过期）")
                            print(f"🔄 [{username}] 点击刷新二维码...")
                            refresh_btn.click()

                            # 等待二维码刷新完成（等待刷新按钮消失）
                            time.sleep(2)
                            try:
                                # 等待刷新按钮消失（最多等待10秒）
                                refresh_btn.wait_for(state='hidden', timeout=10000)
                                print(f"✅ [{username}] 二维码已刷新，刷新按钮已消失")
                            except:
                                print(f"⚠️ [{username}] 等待刷新按钮消失超时，继续...")

                            qr_session['status'] = 'running'
                            # 刷新后截图更新
                            take_screenshot(page, username)
                            # 标记二维码已刷新（用于前端检测）
                            qr_session['qr_refreshed_time'] = time.time()

                            # 刷新后再等待一段时间，确保新二维码加载完成
                            time.sleep(2)
                except Exception as e:
                    # 没有刷新按钮或检测出错，说明二维码还有效
                    pass

            # 循环延迟，避免CPU占用过高
            time.sleep(0.5)

            # 检查是否有手动刷新请求
            if qr_session.get('manual_refresh_requested'):
                print(f"\n🔄 [{username}] 执行手动刷新...")
                try:
                    # 优先尝试点击刷新按钮
                    refresh_btn = page.locator('[aria-label="刷新二维码"]')
                    if refresh_btn.is_visible(timeout=2000):
                        refresh_btn.click()
                        print(f"✅ [{username}] 已点击二维码刷新按钮")
                        time.sleep(2)
                    else:
                        # 没有刷新按钮，说明可能不在二维码页面
                        # 尝试点击二维码登录按钮
                        print(f"⚠️ [{username}] 未找到刷新按钮，尝试点击二维码登录按钮...")

                        qr_login_selectors = [
                            ('.qr-login-icon', '二维码图标'),
                            ('[aria-label="二维码登录"]', '二维码登录'),
                        ]

                        clicked = False
                        for selector, desc in qr_login_selectors:
                            try:
                                qr_btn = page.locator(selector).first
                                if qr_btn.is_visible(timeout=1000):
                                    qr_btn.click()
                                    print(f"✅ [{username}] 已点击{desc}按钮")
                                    time.sleep(3)
                                    clicked = True
                                    break
                            except:
                                continue

                        if not clicked:
                            print(f"⚠️ [{username}] 未找到二维码按钮，重新加载页面...")
                            page.reload()
                            time.sleep(3)

                            # 重新加载后再次尝试点击二维码按钮
                            for selector, desc in qr_login_selectors:
                                try:
                                    qr_btn = page.locator(selector).first
                                    if qr_btn.is_visible(timeout=2000):
                                        qr_btn.click()
                                        print(f"✅ [{username}] 重新加载后已点击{desc}按钮")
                                        time.sleep(3)
                                        break
                                except:
                                    continue

                    # 等待二维码元素加载
                    print(f"[{username}] ⏳ 等待二维码元素...")
                    qr_found = False
                    for attempt in range(5):
                        try:
                            canvas = page.locator('canvas').first
                            if canvas.is_visible(timeout=1000):
                                print(f"[{username}] ✅ 检测到二维码元素")
                                qr_found = True
                                break
                        except:
                            time.sleep(1)

                    if not qr_found:
                        print(f"[{username}] ⚠️ 未检测到二维码，但仍尝试截图")

                    # 更新截图
                    take_screenshot(page, username)
                    # 更新刷新时间戳
                    qr_session['qr_refreshed_time'] = time.time()
                    print(f"✅ [{username}] 手动刷新完成")
                except Exception as e:
                    print(f"❌ [{username}] 手动刷新失败: {str(e)[:100]}")
                finally:
                    # 清除刷新标志
                    qr_session['manual_refresh_requested'] = False

            # 成功捕获到headers
            if captured_headers:
                print(f"\n✅✅✅ [{username}] 成功捕获到登录headers！")
                break

            # 进度提示（每30秒一次）
            elapsed = int(time.time() - start_time)
            if elapsed > 0 and elapsed % 30 == 0:
                print(f"⏳ [{username}] 已等待 {elapsed} 秒，继续等待扫码...")

            time.sleep(1)

        # 获取cookies
        captured_cookies = context.cookies()
        print(f"\n📊 [{username}] 捕获到 {len(captured_cookies)} 个 cookies")

        # 如果没有捕获到headers，尝试主动触发
        if not captured_headers and captured_cookies and login_started:
            print(f"\n⚠️ [{username}] 未捕获到headers，尝试手动触发...")
            try:
                page.goto('https://www.binance.com/zh-CN/my/dashboard', wait_until='domcontentloaded', timeout=30000)
                time.sleep(5)
                if captured_headers:
                    print(f"✅ [{username}] 成功捕获到headers！")
            except Exception as e:
                print(f"⚠️ [{username}] 页面导航失败: {str(e)[:100]}")

        # 保存结果
        qr_session['headers'] = dict(captured_headers) if captured_headers else None
        qr_session['cookies'] = captured_cookies

        # 立即返回结果，浏览器稍后关闭
        result_headers = dict(captured_headers) if captured_headers else None
        result_cookies = captured_cookies

        # 延迟关闭浏览器（让前端有时间响应）
        def close_browser_delayed():
            time.sleep(1)
            print(f"\n🔄 [{username}] 关闭浏览器...")
            try:
                browser.close()
                playwright.stop()
                qr_session['browser'] = None
                qr_session['playwright'] = None
                print(f"✅ [{username}] 浏览器已关闭")
            except Exception as e:
                # 忽略线程退出异常（浏览器实际上已经关闭）
                if "cannot switch to a different thread" in str(e) or "exited" in str(e):
                    print(f"✅ [{username}] 浏览器已关闭（线程已退出）")
                    qr_session['browser'] = None
                    qr_session['playwright'] = None
                else:
                    print(f"⚠️ [{username}] 关闭浏览器失败: {e}")

        # 启动延迟关闭线程
        import threading
        threading.Thread(target=close_browser_delayed, daemon=True).start()

        return result_headers, result_cookies

    except Exception as e:
        print(f"\n❌ [{username}] 发生错误: {str(e)}")
        qr_session['error'] = str(e)
        qr_session['status'] = 'failed'

        # 清理资源
        if qr_session.get('browser'):
            try:
                qr_session['browser'].close()
            except:
                pass
        if qr_session.get('playwright'):
            try:
                qr_session['playwright'].stop()
            except:
                pass

        return None, None


def take_screenshot(page, username):
    """执行单次截图（在主线程中调用）"""
    screenshot_dir = Path(__file__).parent / "screenshots"
    screenshot_dir.mkdir(exist_ok=True)

    screenshot_path = screenshot_dir / f"{username}.png"

    try:
        page.screenshot(path=str(screenshot_path))
        qr_session['screenshot_path'] = str(screenshot_path)

        # 验证截图文件
        if os.path.exists(screenshot_path):
            file_size = os.path.getsize(screenshot_path)
            print(f"[{username}] ✅ 截图已保存: {screenshot_path} ({file_size} bytes)")
        else:
            print(f"[{username}] ⚠️ 截图文件不存在: {screenshot_path}")

        return True
    except Exception as e:
        print(f"[{username}] ⚠️ 截图失败: {str(e)[:100]}")
        return False


# ==================== Flask 路由 ====================

@app.route('/')
def index():
    """主页 - 根据token状态显示不同页面"""
    username = qr_session.get('username', '未知用户')
    status = qr_session['status']

    # 如果刚完成扫码或状态空闲，重新验证token
    if status in ['completed', 'idle'] or qr_session.get('token_valid') is None:
        qr_session['token_valid'] = verify_token(username)
        qr_session['last_check_time'] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        save_token_status()

        # 验证后，如果状态是completed，重置为idle
        if status == 'completed':
            qr_session['status'] = 'idle'
            status = 'idle'

    token_valid = qr_session.get('token_valid')

    # 如果状态是failed，直接显示失败页面（在最后处理）
    # 不要清除错误，让用户看到错误信息

    # Token有效时显示状态页
    if token_valid == True and status not in ['running', 'starting', 'scanned']:
        last_scan = qr_session.get('last_scan_time', '未知')
        last_check = qr_session.get('last_check_time', '未知')

        # 检查是否是团队长
        is_leader = team_manager.is_leader(username) if username else False

        return f"""
        <html>
        <head>
            <title>Token状态 - {username}</title>
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <style>
                body {{
                    font-family: Arial;
                    margin: 0;
                    padding: 20px;
                    background: linear-gradient(135deg, #a8b7ea 0%, #b8a4d2 100%);
                    min-height: 100vh;
                    display: flex;
                    justify-content: center;
                    align-items: center;
                    position: relative;
                }}
                #watermarkCanvas {{
                    position: fixed;
                    top: 0;
                    left: 0;
                    width: 100vw;
                    height: 100vh;
                    pointer-events: none;
                    z-index: 9999;
                }}
                .status-card {{
                    background: rgba(255, 255, 255, 0.85);
                    backdrop-filter: blur(10px);
                    padding: 40px;
                    border-radius: 20px;
                    max-width: 500px;
                    box-shadow: 0 10px 40px rgba(0,0,0,0.3);
                    position: relative;
                    z-index: 10;
                }}
                .user-badge {{
                    background: rgba(102, 126, 234, 0.85);
                    color: white;
                    padding: 10px 20px;
                    border-radius: 20px;
                    display: inline-block;
                    margin-bottom: 20px;
                    font-size: 18px;
                    font-weight: bold;
                    position: relative;
                    z-index: 1;
                    overflow: hidden;
                }}
                .user-badge::before {{
                    content: '{username} {username} {username} {username} {username} {username} {username} {username} {username} {username}';
                    position: absolute;
                    top: 50%;
                    left: 50%;
                    width: 200%;
                    height: 200%;
                    font-size: 12px;
                    font-weight: bold;
                    color: rgba(255, 255, 255, 0.15);
                    transform: translate(-50%, -50%) rotate(-45deg);
                    white-space: nowrap;
                    pointer-events: none;
                    z-index: 0;
                }}
                .status-icon {{
                    font-size: 64px;
                    margin: 20px 0;
                    position: relative;
                    z-index: 1;
                }}
                h1 {{
                    color: #27ae60;
                    margin: 10px 0;
                    position: relative;
                    z-index: 1;
                }}
                .info {{
                    text-align: left;
                    margin: 30px 0;
                    padding: 20px;
                    background: rgba(248, 249, 250, 0.7);
                    border-radius: 10px;
                    position: relative;
                    z-index: 1;
                    overflow: hidden;
                }}
                .info::before {{
                    content: '{username} {username} {username} {username} {username} {username} {username} {username} {username} {username} {username} {username} {username} {username} {username} {username} {username} {username} {username} {username}';
                    position: absolute;
                    top: 50%;
                    left: 50%;
                    width: 200%;
                    height: 200%;
                    font-size: 14px;
                    font-weight: bold;
                    color: rgba(0, 0, 0, 0.05);
                    transform: translate(-50%, -50%) rotate(-45deg);
                    white-space: pre-wrap;
                    word-wrap: break-word;
                    line-height: 40px;
                    letter-spacing: 15px;
                    pointer-events: none;
                    z-index: 0;
                }}
                .info-row {{
                    display: flex;
                    justify-content: space-between;
                    margin: 15px 0;
                    padding: 10px 0;
                    border-bottom: 1px solid #e9ecef;
                    position: relative;
                    z-index: 1;
                }}
                .info-row:last-child {{
                    border-bottom: none;
                }}
                .info-label {{
                    font-weight: bold;
                    color: #666;
                    position: relative;
                    z-index: 1;
                }}
                .info-value {{
                    color: #333;
                    position: relative;
                    z-index: 1;
                }}
                button {{
                    background: #667eea;
                    color: white;
                    border: none;
                    padding: 12px 24px;
                    border-radius: 8px;
                    font-size: 16px;
                    cursor: pointer;
                    margin: 5px;
                    position: relative;
                    z-index: 1;
                }}
                button:hover {{
                    background: #5568d3;
                }}
                .btn-force {{
                    background: #f39c12;
                }}
                .btn-force:hover {{
                    background: #e67e22;
                }}
                .twofa-section {{
                    margin: 30px 0;
                    padding: 20px;
                    background: rgba(232, 245, 233, 0.7);
                    border-radius: 10px;
                    border-left: 4px solid #4caf50;
                    position: relative;
                    z-index: 1;
                    overflow: hidden;
                }}
                .twofa-section::before {{
                    content: '{username} {username} {username} {username} {username} {username} {username} {username} {username} {username} {username} {username} {username} {username} {username} {username} {username} {username} {username} {username}';
                    position: absolute;
                    top: 50%;
                    left: 50%;
                    width: 200%;
                    height: 200%;
                    font-size: 14px;
                    font-weight: bold;
                    color: rgba(0, 0, 0, 0.05);
                    transform: translate(-50%, -50%) rotate(-45deg);
                    white-space: pre-wrap;
                    word-wrap: break-word;
                    line-height: 40px;
                    letter-spacing: 15px;
                    pointer-events: none;
                    z-index: 0;
                }}
                .twofa-section h3 {{
                    margin: 0 0 15px 0;
                    color: #2e7d32;
                    font-size: 16px;
                    position: relative;
                    z-index: 1;
                }}
                .twofa-input {{
                    width: calc(100% - 24px);
                    padding: 12px;
                    border: 2px solid #4caf50;
                    border-radius: 8px;
                    font-size: 16px;
                    margin-bottom: 10px;
                    font-family: 'Courier New', monospace;
                    text-transform: uppercase;
                }}
                .twofa-input:focus {{
                    outline: none;
                    border-color: #2e7d32;
                    box-shadow: 0 0 0 3px rgba(76, 175, 80, 0.2);
                }}
                .btn-update-2fa {{
                    background: #4caf50;
                    width: 100%;
                }}
                .btn-update-2fa:hover {{
                    background: #45a049;
                }}
                #twofa-message {{
                    margin-top: 10px;
                    padding: 10px;
                    border-radius: 5px;
                    font-size: 14px;
                    display: none;
                }}
                #twofa-message.success {{
                    background: #d4edda;
                    color: #155724;
                    border: 1px solid #c3e6cb;
                    display: block;
                }}
                #twofa-message.error {{
                    background: #f8d7da;
                    color: #721c24;
                    border: 1px solid #f5c6cb;
                    display: block;
                }}
            </style>
        </head>
        <body>
            <canvas id="watermarkCanvas"></canvas>
            <div class="status-card">
                <div style="text-align: center;">
                    <div class="user-badge">👤 {username}</div>
                    <div class="status-icon">✅</div>
                    <h1>Token 有效</h1>
                </div>

                <div class="info">
                    <div class="info-row" id="lastScanRow" style="display: {'flex' if last_scan and last_scan != '未知' else 'none'};">
                        <span class="info-label">📅 上次扫码:</span>
                        <span class="info-value">{last_scan}</span>
                    </div>
                    <div class="info-row" id="expireRow" style="display: {'flex' if last_scan and last_scan != '未知' else 'none'};">
                        <span class="info-label">⏰ Token到期:</span>
                        <span class="info-value" id="expireTime">计算中...</span>
                    </div>
                    <div class="info-row" id="countdownRow" style="display: {'flex' if last_scan and last_scan != '未知' else 'none'};">
                        <span class="info-label">⏳ 剩余时间:</span>
                        <span class="info-value" id="countdown" style="color: #27ae60; font-weight: bold;">计算中...</span>
                    </div>
                    <div class="info-row">
                        <span class="info-label">🔍 上次检查:</span>
                        <span class="info-value">{last_check}</span>
                    </div>
                </div>

                <!-- 2FA更新区域 -->
                <div class="twofa-section">
                    <h3>🔐 更新2FA验证秘钥</h3>
                    <div style="background: #e3f2fd; border: 2px solid #2196f3; border-radius: 8px; padding: 12px; margin-bottom: 10px;">
                        <strong style="color: #1976d2;">ℹ️ 用途说明：</strong>
                        <div style="color: #1565c0; font-size: 14px; margin-top: 5px; line-height: 1.6;">
                            此2FA秘钥<strong>仅用于交易过程中</strong>币安随机触发的2FA验证，不用于登录
                        </div>
                    </div>
                    <div style="background: #fff3cd; border: 2px solid #ffc107; border-radius: 8px; padding: 12px; margin-bottom: 15px;">
                        <strong style="color: #856404;">⚠️ 重要提示：</strong>
                        <div style="color: #856404; font-size: 14px; margin-top: 5px; line-height: 1.6;">
                            • 上传新秘钥会<strong style="color: #d32f2f;">覆盖</strong>服务器上的旧秘钥<br>
                            • 如果秘钥错误，将<strong style="color: #d32f2f;">无法通过2FA认证</strong><br>
                            • 请务必确认秘钥正确再上传
                        </div>
                    </div>
                    <input type="text"
                           id="twofa-input"
                           class="twofa-input"
                           placeholder="输入2FA秘钥（通常16或32位，如：ABCD1234EFGH5678）">
                    <button class="btn-update-2fa" onclick="update2FA()">📤 上传更新2FA秘钥</button>
                    <div id="twofa-message"></div>
                </div>

                <div style="text-align: center;">
                    <button onclick="checkToken()">🔍 立即检查Token</button>
                    <button class="btn-force" onclick="forceRefresh()">🔄 强制刷新Token</button>
                    <button onclick="window.location.href='/test_phone_verify_page'" style="background: linear-gradient(135deg, #e67e22 0%, #d35400 100%);">📱 测试手机验证</button>
                    {'<button class="btn-team" onclick="window.location.href=\'/team/' + username + '\'" style="background: linear-gradient(135deg, #28a745 0%, #20c997 100%);">👥 团队管理</button>' if is_leader else ''}
                </div>
            </div>

            <script>
                // 计算倒计时
                function updateCountdown() {{
                    const lastScanStr = "{last_scan}";
                    if (!lastScanStr || lastScanStr === "未知") {{
                        document.getElementById('expireTime').textContent = '未知';
                        document.getElementById('countdown').textContent = '未知';
                        return;
                    }}

                    try {{
                        // 解析上次扫码时间 (格式: 2025-10-05 12:30:45)
                        const lastScan = new Date(lastScanStr.replace(' ', 'T'));

                        // 计算到期时间 (5天 = 120小时)
                        const expireTime = new Date(lastScan.getTime() + 5 * 24 * 60 * 60 * 1000);

                        // 显示到期时间
                        const expireStr = expireTime.toLocaleString('zh-CN', {{
                            year: 'numeric',
                            month: '2-digit',
                            day: '2-digit',
                            hour: '2-digit',
                            minute: '2-digit',
                            second: '2-digit',
                            hour12: false
                        }});
                        document.getElementById('expireTime').textContent = expireStr;

                        // 计算剩余时间
                        const now = new Date();
                        const remaining = expireTime - now;

                        if (remaining <= 0) {{
                            document.getElementById('countdown').textContent = '已过期';
                            document.getElementById('countdown').style.color = '#e74c3c';
                        }} else {{
                            const days = Math.floor(remaining / (24 * 60 * 60 * 1000));
                            const hours = Math.floor((remaining % (24 * 60 * 60 * 1000)) / (60 * 60 * 1000));
                            const minutes = Math.floor((remaining % (60 * 60 * 1000)) / (60 * 1000));
                            const seconds = Math.floor((remaining % (60 * 1000)) / 1000);

                            let countdownText = '';
                            if (days > 0) countdownText += days + '天 ';
                            countdownText += hours.toString().padStart(2, '0') + ':' +
                                           minutes.toString().padStart(2, '0') + ':' +
                                           seconds.toString().padStart(2, '0');

                            document.getElementById('countdown').textContent = countdownText;

                            // 根据剩余时间改变颜色
                            const countdownEl = document.getElementById('countdown');
                            if (remaining < 24 * 60 * 60 * 1000) {{ // 小于1天
                                countdownEl.style.color = '#e74c3c'; // 红色
                            }} else if (remaining < 48 * 60 * 60 * 1000) {{ // 小于2天
                                countdownEl.style.color = '#f39c12'; // 橙色
                            }} else {{
                                countdownEl.style.color = '#27ae60'; // 绿色
                            }}
                        }}
                    }} catch (e) {{
                        console.error('计算倒计时失败:', e);
                        document.getElementById('expireTime').textContent = '解析失败';
                        document.getElementById('countdown').textContent = '计算失败';
                    }}
                }}

                // 每秒更新倒计时
                updateCountdown();
                setInterval(updateCountdown, 1000);

                async function checkToken() {{
                    const res = await fetch('/api/check_token');
                    const data = await res.json();
                    if (!data.valid) {{
                        alert('Token已过期，即将跳转到扫码页面');
                        location.reload();
                    }} else {{
                        alert('Token有效！\\n上次检查: ' + data.last_check_time);
                        location.reload();
                    }}
                }}

                function forceRefresh() {{
                    if (confirm('确定要强制刷新Token吗？')) {{
                        fetch('/force_qr').then(() => location.reload());
                    }}
                }}

                async function update2FA() {{
                    const input = document.getElementById('twofa-input');
                    const message = document.getElementById('twofa-message');
                    const btn = event.target;
                    const secret = input.value.trim().toUpperCase();

                    // 验证输入
                    if (!secret) {{
                        message.className = 'error';
                        message.textContent = '❌ 请输入2FA秘钥';
                        return;
                    }}

                    if (secret.length < 16) {{
                        message.className = 'error';
                        message.textContent = '❌ 2FA秘钥至少需要16位字符';
                        return;
                    }}

                    // 验证是否为有效的Base32字符
                    if (!/^[A-Z2-7]+$/.test(secret)) {{
                        message.className = 'error';
                        message.textContent = '❌ 2FA秘钥只能包含大写字母A-Z和数字2-7';
                        return;
                    }}

                    // 确认更新（双重确认）
                    if (!confirm('⚠️ 警告：上传新秘钥会覆盖服务器上的旧秘钥！\\n\\n秘钥: ' + secret + '\\n长度: ' + secret.length + '位\\n\\n如果秘钥错误，将无法通过2FA认证！\\n\\n确定要继续吗？')) {{
                        return;
                    }}

                    // 二次确认
                    if (!confirm('请再次确认：\\n\\n您确定秘钥是正确的吗？\\n错误的秘钥会导致2FA认证失败！')) {{
                        return;
                    }}

                    // 禁用按钮
                    btn.disabled = true;
                    btn.textContent = '📤 正在上传...';
                    message.className = '';
                    message.textContent = '';

                    try {{
                        const res = await fetch('/api/update_2fa', {{
                            method: 'POST',
                            headers: {{
                                'Content-Type': 'application/json'
                            }},
                            body: JSON.stringify({{ secret: secret }})
                        }});

                        const data = await res.json();

                        if (data.success) {{
                            message.className = 'success';
                            message.textContent = '✅ ' + data.message;
                            input.value = '';
                        }} else {{
                            message.className = 'error';
                            message.textContent = '❌ ' + data.message;
                        }}
                    }} catch (err) {{
                        console.error('更新失败:', err);
                        message.className = 'error';
                        message.textContent = '❌ 更新失败: ' + err.message;
                    }} finally {{
                        btn.disabled = false;
                        btn.textContent = '📤 上传更新2FA秘钥';
                    }}
                }}

                // Canvas水印
                (function() {{
                    const canvas = document.getElementById('watermarkCanvas');
                    const ctx = canvas.getContext('2d');

                    function drawWatermark() {{
                        canvas.width = window.innerWidth;
                        canvas.height = window.innerHeight;
                        ctx.clearRect(0, 0, canvas.width, canvas.height);

                        ctx.save();
                        ctx.font = 'bold 26px Arial';
                        ctx.fillStyle = 'rgba(0, 0, 0, 0.08)';
                        ctx.textAlign = 'center';
                        ctx.textBaseline = 'middle';
                        ctx.translate(canvas.width / 2, canvas.height / 2);
                        ctx.rotate(-45 * Math.PI / 180);
                        ctx.translate(-canvas.width / 2, -canvas.height / 2);

                        const text = '{username}';
                        const xGap = 200;
                        const yGap = 100;

                        for (let y = -canvas.height; y < canvas.height * 2; y += yGap) {{
                            for (let x = -canvas.width; x < canvas.width * 2; x += xGap) {{
                                ctx.fillText(text, x, y);
                            }}
                        }}
                        ctx.restore();
                    }}

                    drawWatermark();
                    window.addEventListener('resize', drawWatermark);

                    const observer = new MutationObserver(() => {{
                        if (!document.getElementById('watermarkCanvas')) {{
                            setTimeout(() => location.reload(), 100);
                        }}
                    }});
                    observer.observe(document.body, {{ childList: true, subtree: true }});
                }})();
            </script>
        </body>
        </html>
        """

    # Token失效时显示提示页面（需要手动点击才启动扫码）
    if token_valid == False and status == 'idle':
        last_check = qr_session.get('last_check_time', '未知')
        return f"""
        <html>
        <head>
            <title>Token失效 - {username}</title>
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <style>
                body {{
                    font-family: Arial;
                    margin: 0;
                    padding: 20px;
                    background: linear-gradient(135deg, #f5c9d6 0%, #f5a8b8 100%);
                    min-height: 100vh;
                    display: flex;
                    justify-content: center;
                    align-items: center;
                    position: relative;
                }}
                #watermarkCanvas {{
                    position: fixed;
                    top: 0;
                    left: 0;
                    width: 100vw;
                    height: 100vh;
                    pointer-events: none;
                    z-index: 9999;
                }}
                .status-card {{
                    background: rgba(255, 255, 255, 0.85);
                    backdrop-filter: blur(10px);
                    padding: 40px;
                    border-radius: 20px;
                    max-width: 500px;
                    box-shadow: 0 10px 40px rgba(0,0,0,0.3);
                    text-align: center;
                    position: relative;
                    z-index: 10;
                }}
                .user-badge {{
                    background: #f5576c;
                    color: white;
                    padding: 10px 20px;
                    border-radius: 20px;
                    display: inline-block;
                    margin-bottom: 20px;
                    font-size: 18px;
                    font-weight: bold;
                    position: relative;
                    z-index: 1;
                }}
                .status-icon {{
                    font-size: 64px;
                    margin: 20px 0;
                    position: relative;
                    z-index: 1;
                }}
                h1 {{
                    color: #e74c3c;
                    margin: 10px 0;
                    position: relative;
                    z-index: 1;
                }}
                .info {{
                    text-align: left;
                    margin: 30px 0;
                    padding: 20px;
                    background: #fff3cd;
                    border-radius: 10px;
                    border-left: 4px solid #ffc107;
                    position: relative;
                    z-index: 1;
                }}
                .info p {{
                    margin: 10px 0;
                    color: #856404;
                }}
                button {{
                    background: #667eea;
                    color: white;
                    border: none;
                    padding: 15px 30px;
                    border-radius: 8px;
                    font-size: 18px;
                    cursor: pointer;
                    margin: 10px;
                    font-weight: bold;
                    position: relative;
                    z-index: 1;
                }}
                button:hover {{
                    background: #5568d3;
                    transform: scale(1.05);
                }}
                .refresh-btn {{
                    background: #3498db;
                }}
                .refresh-btn:hover {{
                    background: #2980b9;
                }}
                .twofa-section {{
                    margin: 30px 0;
                    padding: 20px;
                    background: #e8f5e9;
                    border-radius: 10px;
                    border-left: 4px solid #4caf50;
                    text-align: left;
                    position: relative;
                    z-index: 1;
                }}
                .twofa-section h3 {{
                    margin: 0 0 15px 0;
                    color: #2e7d32;
                    font-size: 16px;
                    position: relative;
                    z-index: 1;
                }}
                .twofa-input {{
                    width: calc(100% - 24px);
                    padding: 12px;
                    border: 2px solid #4caf50;
                    border-radius: 8px;
                    font-size: 16px;
                    margin-bottom: 10px;
                    font-family: 'Courier New', monospace;
                }}
                .twofa-input:focus {{
                    outline: none;
                    border-color: #2e7d32;
                    box-shadow: 0 0 0 3px rgba(76, 175, 80, 0.2);
                }}
                .btn-update-2fa {{
                    background: #4caf50;
                    width: 100%;
                }}
                .btn-update-2fa:hover {{
                    background: #45a049;
                }}
                #twofa-message {{
                    margin-top: 10px;
                    padding: 10px;
                    border-radius: 5px;
                    font-size: 14px;
                    display: none;
                }}
                #twofa-message.success {{
                    background: #d4edda;
                    color: #155724;
                    border: 1px solid #c3e6cb;
                    display: block;
                }}
                #twofa-message.error {{
                    background: #f8d7da;
                    color: #721c24;
                    border: 1px solid #f5c6cb;
                    display: block;
                }}
            </style>
        </head>
        <body>
            <canvas id="watermarkCanvas"></canvas>
            <div class="status-card">
                <div class="user-badge">👤 {username}</div>
                <div class="status-icon">⚠️</div>
                <h1>Token 已失效</h1>

                <div class="info">
                    <p><strong>💡 提示：</strong></p>
                    <p>• 您的登录凭证已过期（超过5天未更新）</p>
                    <p>• 需要重新扫码登录以更新凭证</p>
                    <p>• 上次检查: {last_check}</p>
                </div>

                <!-- 2FA更新区域 -->
                <div class="twofa-section">
                    <h3>🔐 更新2FA验证秘钥</h3>
                    <div style="background: #e3f2fd; border: 2px solid #2196f3; border-radius: 8px; padding: 12px; margin-bottom: 10px;">
                        <strong style="color: #1976d2;">ℹ️ 用途说明：</strong>
                        <div style="color: #1565c0; font-size: 14px; margin-top: 5px; line-height: 1.6;">
                            此2FA秘钥<strong>仅用于交易过程中</strong>币安随机触发的2FA验证，不用于登录
                        </div>
                    </div>
                    <div style="background: #fff3cd; border: 2px solid #ffc107; border-radius: 8px; padding: 12px; margin-bottom: 15px;">
                        <strong style="color: #856404;">⚠️ 重要提示：</strong>
                        <div style="color: #856404; font-size: 14px; margin-top: 5px; line-height: 1.6;">
                            • 上传新秘钥会<strong style="color: #d32f2f;">覆盖</strong>服务器上的旧秘钥<br>
                            • 如果秘钥错误，将<strong style="color: #d32f2f;">无法通过2FA认证</strong><br>
                            • 请务必确认秘钥正确再上传
                        </div>
                    </div>
                    <input type="text"
                           id="twofa-input"
                           class="twofa-input"
                           placeholder="输入2FA秘钥（通常16或32位，如：ABCD1234EFGH5678）">
                    <button class="btn-update-2fa" onclick="update2FA()">📤 上传更新2FA秘钥</button>
                    <div id="twofa-message"></div>
                </div>

                <div>
                    <button onclick="startQR()">🔄 开始扫码登录</button>
                    <button class="refresh-btn" onclick="checkToken()">🔍 重新检查Token</button>
                </div>
            </div>

            <script>
                function startQR() {{
                    // 显示加载提示
                    const btn = event.target;
                    btn.disabled = true;
                    btn.textContent = '🚀 正在启动浏览器...';

                    // 启动扫码
                    fetch('/force_qr')
                        .then(res => res.json())
                        .then(data => {{
                            console.log('启动扫码响应:', data);
                            // 等待2秒确保状态更新
                            setTimeout(() => {{
                                window.location.href = '/';
                            }}, 2000);
                        }})
                        .catch(err => {{
                            console.error('启动失败:', err);
                            btn.disabled = false;
                            btn.textContent = '🔄 开始扫码登录';
                            alert('启动失败，请重试');
                        }});
                }}

                function checkToken() {{
                    // 显示加载提示
                    const btn = event.target;
                    const originalText = btn.textContent;
                    btn.disabled = true;
                    btn.textContent = '🔍 正在检查...';

                    // 重新检查token
                    fetch('/api/check_token')
                        .then(res => res.json())
                        .then(data => {{
                            console.log('Token检查结果:', data);
                            if (data.valid) {{
                                alert('✅ Token有效！\\n上次扫码: ' + (data.last_scan_time || '未知'));
                                window.location.reload();
                            }} else {{
                                alert('❌ Token仍然失效\\n需要重新扫码登录');
                                btn.disabled = false;
                                btn.textContent = originalText;
                            }}
                        }})
                        .catch(err => {{
                            console.error('检查失败:', err);
                            alert('检查失败，请重试');
                            btn.disabled = false;
                            btn.textContent = originalText;
                        }});
                }}

                async function update2FA() {{
                    const input = document.getElementById('twofa-input');
                    const message = document.getElementById('twofa-message');
                    const btn = event.target;
                    const secret = input.value.trim().toUpperCase();

                    // 验证输入
                    if (!secret) {{
                        message.className = 'error';
                        message.textContent = '❌ 请输入2FA秘钥';
                        return;
                    }}

                    if (secret.length < 16) {{
                        message.className = 'error';
                        message.textContent = '❌ 2FA秘钥至少需要16位字符';
                        return;
                    }}

                    // 验证是否为有效的Base32字符
                    if (!/^[A-Z2-7]+$/.test(secret)) {{
                        message.className = 'error';
                        message.textContent = '❌ 2FA秘钥只能包含大写字母A-Z和数字2-7';
                        return;
                    }}

                    // 确认更新（双重确认）
                    if (!confirm('⚠️ 警告：上传新秘钥会覆盖服务器上的旧秘钥！\\n\\n秘钥: ' + secret + '\\n长度: ' + secret.length + '位\\n\\n如果秘钥错误，将无法通过2FA认证！\\n\\n确定要继续吗？')) {{
                        return;
                    }}

                    // 二次确认
                    if (!confirm('请再次确认：\\n\\n您确定秘钥是正确的吗？\\n错误的秘钥会导致2FA认证失败！')) {{
                        return;
                    }}

                    // 禁用按钮
                    btn.disabled = true;
                    btn.textContent = '📤 正在上传...';
                    message.className = '';
                    message.textContent = '';

                    try {{
                        const res = await fetch('/api/update_2fa', {{
                            method: 'POST',
                            headers: {{
                                'Content-Type': 'application/json'
                            }},
                            body: JSON.stringify({{ secret: secret }})
                        }});

                        const data = await res.json();

                        if (data.success) {{
                            message.className = 'success';
                            message.textContent = '✅ ' + data.message;
                            input.value = '';
                        }} else {{
                            message.className = 'error';
                            message.textContent = '❌ ' + data.message;
                        }}
                    }} catch (err) {{
                        console.error('更新失败:', err);
                        message.className = 'error';
                        message.textContent = '❌ 更新失败: ' + err.message;
                    }} finally {{
                        btn.disabled = false;
                        btn.textContent = '📤 上传更新2FA秘钥';
                    }}
                }}

                // Canvas水印
                (function() {{
                    const canvas = document.getElementById('watermarkCanvas');
                    const ctx = canvas.getContext('2d');

                    function drawWatermark() {{
                        canvas.width = window.innerWidth;
                        canvas.height = window.innerHeight;
                        ctx.clearRect(0, 0, canvas.width, canvas.height);

                        ctx.save();
                        ctx.font = 'bold 26px Arial';
                        ctx.fillStyle = 'rgba(0, 0, 0, 0.08)';
                        ctx.textAlign = 'center';
                        ctx.textBaseline = 'middle';
                        ctx.translate(canvas.width / 2, canvas.height / 2);
                        ctx.rotate(-45 * Math.PI / 180);
                        ctx.translate(-canvas.width / 2, -canvas.height / 2);

                        const text = '{username}';
                        const xGap = 200;
                        const yGap = 100;

                        for (let y = -canvas.height; y < canvas.height * 2; y += yGap) {{
                            for (let x = -canvas.width; x < canvas.width * 2; x += xGap) {{
                                ctx.fillText(text, x, y);
                            }}
                        }}
                        ctx.restore();
                    }}

                    drawWatermark();
                    window.addEventListener('resize', drawWatermark);

                    const observer = new MutationObserver(() => {{
                        if (!document.getElementById('watermarkCanvas')) {{
                            setTimeout(() => location.reload(), 100);
                        }}
                    }});
                    observer.observe(document.body, {{ childList: true, subtree: true }});
                }})();
            </script>
        </body>
        </html>
        """

    # 其他状态显示对应页面
    if status == 'idle':
        return """
        <html>
        <head><title>QR登录服务</title></head>
        <body style="font-family: Arial; text-align: center; padding: 50px;">
            <h1>⏳ 服务未启动</h1>
            <p>请等待服务启动...</p>
            <script>setTimeout(() => location.reload(), 3000);</script>
        </body>
        </html>
        """

    elif status == 'starting':
        return """
        <html>
        <head><title>QR登录服务</title></head>
        <body style="font-family: Arial; text-align: center; padding: 50px;">
            <h1>🚀 正在启动浏览器...</h1>
            <p>请稍候...</p>
            <script>setTimeout(() => location.reload(), 2000);</script>
        </body>
        </html>
        """

    elif status == 'running' or status == 'scanned':
        return f"""
        <html>
        <head>
            <title>扫描二维码 - {username}</title>
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <style>
                * {{
                    margin: 0;
                    padding: 0;
                    box-sizing: border-box;
                }}
                html, body {{
                    width: 100%;
                    height: 100%;
                    overflow: hidden;
                }}
                body {{
                    display: flex;
                    justify-content: center;
                    align-items: center;
                    background: #000;
                    position: relative;
                    overflow: hidden;
                }}
                #qrImage {{
                    max-width: 100vw;
                    max-height: 100vh;
                    width: auto;
                    height: auto;
                    display: block;
                    cursor: zoom-in;
                    position: relative;
                    z-index: 10;
                }}
                /* 移动端二维码放大 */
                @media (max-width: 600px) {{
                    #qrImage {{
                        width: 95vw;
                        max-width: 95vw;
                        height: auto;
                        object-fit: contain;
                    }}
                    body {{
                        padding: 0;
                        margin: 0;
                    }}
                    .user-label {{
                        font-size: 12px;
                        padding: 6px 12px;
                    }}
                    .refresh-btn {{
                        font-size: 12px;
                        padding: 6px 12px;
                    }}
                }}
                .user-label {{
                    position: fixed;
                    top: 20px;
                    left: 20px;
                    background: rgba(102, 126, 234, 0.9);
                    color: white;
                    padding: 10px 20px;
                    border-radius: 20px;
                    font-size: 16px;
                    font-weight: bold;
                    box-shadow: 0 4px 15px rgba(0,0,0,0.3);
                    z-index: 1000;
                }}
                .refresh-btn {{
                    position: fixed;
                    top: 20px;
                    right: 20px;
                    background: rgba(241, 196, 15, 0.9);
                    color: white;
                    border: none;
                    padding: 12px 24px;
                    border-radius: 20px;
                    font-size: 16px;
                    font-weight: bold;
                    cursor: pointer;
                    box-shadow: 0 4px 15px rgba(0,0,0,0.3);
                    z-index: 1000;
                    transition: all 0.3s;
                }}
                .refresh-btn:hover {{
                    background: rgba(243, 156, 18, 0.9);
                    transform: scale(1.05);
                }}
                .refresh-btn:active {{
                    transform: scale(0.95);
                }}
                .error-overlay {{
                    position: fixed;
                    bottom: 20px;
                    left: 50%;
                    transform: translateX(-50%);
                    background: rgba(231, 76, 60, 0.95);
                    color: white;
                    padding: 15px 30px;
                    border-radius: 10px;
                    font-size: 14px;
                    z-index: 1001;
                    box-shadow: 0 4px 15px rgba(0,0,0,0.3);
                    max-width: 80%;
                    text-align: center;
                    display: none;
                }}
                .tips-box {{
                    position: fixed;
                    left: 20px;
                    top: 50%;
                    transform: translateY(-50%);
                    background: rgba(52, 152, 219, 0.95);
                    color: white;
                    padding: 20px 25px;
                    border-radius: 15px;
                    font-size: 15px;
                    z-index: 1000;
                    box-shadow: 0 6px 20px rgba(0,0,0,0.4);
                    max-width: 450px;
                    line-height: 1.8;
                    border-left: 5px solid #f39c12;
                }}
                .tips-box h3 {{
                    margin: 0 0 12px 0;
                    font-size: 18px;
                    color: #f1c40f;
                }}
                .tips-box ul {{
                    margin: 0;
                    padding-left: 20px;
                }}
                .tips-box li {{
                    margin: 8px 0;
                }}
                .tips-box .highlight {{
                    color: #f1c40f;
                    font-weight: bold;
                }}
                /* 进度覆盖层 */
                .progress-overlay {{
                    position: fixed;
                    top: 0;
                    left: 0;
                    width: 100%;
                    height: 100%;
                    background: rgba(0, 0, 0, 0.85);
                    z-index: 9999;
                    display: none;
                    justify-content: center;
                    align-items: center;
                    flex-direction: column;
                }}
                .progress-content {{
                    text-align: center;
                    color: white;
                }}
                .spinner {{
                    width: 80px;
                    height: 80px;
                    border: 8px solid rgba(255, 255, 255, 0.2);
                    border-top-color: #667eea;
                    border-radius: 50%;
                    animation: spin 1s linear infinite;
                    margin: 0 auto 30px auto;
                }}
                @keyframes spin {{
                    to {{ transform: rotate(360deg); }}
                }}
                .progress-text {{
                    font-size: 24px;
                    font-weight: bold;
                    margin-bottom: 15px;
                }}
                .progress-tips {{
                    font-size: 16px;
                    color: #bbb;
                    line-height: 1.8;
                }}
                .progress-tips li {{
                    margin: 8px 0;
                    list-style: none;
                }}
                /* 移动端适配 - 提示框变小且放在底部 */
                @media (max-width: 600px) {{
                    .tips-box {{
                        left: 10px;
                        right: 10px;
                        top: auto;
                        bottom: 10px;
                        transform: none;
                        padding: 10px 12px;
                        font-size: 11px;
                        line-height: 1.5;
                        max-width: none;
                        border-left: 3px solid #f39c12;
                    }}
                    .tips-box h3 {{
                        margin: 0 0 6px 0;
                        font-size: 13px;
                    }}
                    .tips-box ul {{
                        padding-left: 15px;
                    }}
                    .tips-box li {{
                        margin: 4px 0;
                    }}
                }}
            </style>
        </head>
        <body>
            <div class="user-label">👤 {username}</div>
            <button class="refresh-btn" onclick="refreshQR()" title="重新打开二维码网站">🔄 刷新二维码</button>
            <button class="refresh-btn" onclick="window.location.href='/test_phone_verify_page'" title="测试手机验证" style="background: #e67e22; right: 180px;">📱 测试手机验证</button>
            <div class="error-overlay" id="errorMsg"></div>

            <!-- 进度覆盖层 -->
            <div class="progress-overlay" id="progressOverlay">
                <div class="progress-content">
                    <div class="spinner"></div>
                    <div class="progress-text">🔐 正在获取长期Token...</div>
                    <ul class="progress-tips">
                        <li>✅ 已成功扫码并点击"是"按钮</li>
                        <li>⏳ 正在向币安请求5天长期Token</li>
                        <li>🎯 请耐心等待10-15秒...</li>
                    </ul>
                </div>
            </div>

            <!-- 扫码提示框 -->
            <div class="tips-box">
                <h3>⚠️ 扫码注意事项</h3>
                <ul>
                    <li>🔄 如果<span class="highlight">登录信息为空白</span>，请点击右上角<span class="highlight">「刷新二维码」</span>按钮</li>
                    <li>📱 扫码时需<span class="highlight">确认登录信息不为空白</span></li>
                    <li>✅ 确认有登录信息后点击<span class="highlight">「确认」按钮</span></li>
                    <li>⏱️ 点击确认后<span class="highlight">等待5-10秒</span>刷新网页</li>
                    <li>🎯 出现<span class="highlight">「Token有效」</span>代表成功</li>
                </ul>
            </div>

            <img src="/qr_image?t=0" id="qrImage" alt="QR Code" style="display:none;">
            <div id="loadingMsg" style="text-align: center; padding: 50px; color: #666;">
                ⏳ 正在生成二维码，请稍候...
            </div>

            <script>
                let lastStatus = null;  // 初始为null，首次检查不会误判状态变化
                let imageLoaded = false;  // 标记图片是否已加载
                let lastRefreshTime = null;  // 上次刷新时间

                // 页面加载后，等待二维码生成并显示
                setTimeout(() => {{
                    const img = document.getElementById('qrImage');
                    const loading = document.getElementById('loadingMsg');

                    // 尝试加载图片
                    img.src = '/qr_image?t=' + Date.now();

                    // 图片加载成功
                    img.onload = () => {{
                        img.style.display = 'block';
                        loading.style.display = 'none';
                        imageLoaded = true;
                        console.log('二维码图片加载成功');
                    }};

                    // 图片加载失败，继续尝试
                    img.onerror = () => {{
                        console.log('二维码图片尚未生成，1秒后重试...');
                        setTimeout(() => {{
                            img.src = '/qr_image?t=' + Date.now();
                        }}, 1000);
                    }};
                }}, 500);  // 延迟500ms开始加载，给后台线程一些时间

                // 刷新二维码（仅刷新，不重置计时）
                function refreshQR() {{
                    if (confirm('确定要刷新二维码吗？\\n\\n(不会重置5分钟计时)')) {{
                        // 调用refresh_qr_only接口仅刷新二维码
                        fetch('/refresh_qr_only')
                            .then(res => res.json())
                            .then(data => {{
                                console.log('刷新二维码:', data);
                                if (data.success) {{
                                    // 刷新图片
                                    document.getElementById('qrImage').src = '/qr_image?t=' + Date.now();
                                    alert('二维码已刷新');
                                }} else {{
                                    alert('刷新失败: ' + data.message);
                                }}
                            }})
                            .catch(err => {{
                                console.error('刷新失败:', err);
                                alert('刷新失败，请重试');
                            }});
                    }}
                }}

                // 显示错误提示
                function showError(msg) {{
                    const errorDiv = document.getElementById('errorMsg');
                    errorDiv.textContent = msg;
                    errorDiv.style.display = 'block';
                    setTimeout(() => {{
                        errorDiv.style.display = 'none';
                    }}, 10000);  // 10秒后自动隐藏
                }}

                // 每2秒检查一次状态（加快响应）
                setInterval(async () => {{
                    try {{
                        const res = await fetch('/status');
                        const data = await res.json();

                        console.log('[状态检查]', data.status, '上次:', lastStatus);

                        // 检查是否正在获取token（显示进度覆盖层）
                        if (data.status === 'scanned') {{
                            console.log('检测到已扫码，显示进度提示');
                            document.getElementById('progressOverlay').style.display = 'flex';
                        }}

                        // 检查是否有错误
                        if (data.error) {{
                            console.error('检测到错误:', data.error);
                            // 隐藏进度覆盖层
                            document.getElementById('progressOverlay').style.display = 'none';
                            if (data.error.includes('403') || data.error.includes('Action failed')) {{
                                showError('⚠️ 币安返回403错误，请点击右上角"刷新二维码"按钮重试，或稍后再试');
                            }} else {{
                                showError('❌ ' + data.error);
                            }}
                        }}

                        // 扫码完成或失败，刷新页面
                        if (data.status === 'completed') {{
                            console.log('扫码完成，刷新页面');
                            location.reload();
                            return;
                        }}

                        if (data.status === 'failed') {{
                            console.log('扫码失败，刷新页面显示错误信息');
                            location.reload();
                            return;
                        }}

                        // 检查二维码是否被自动刷新了（检测到过期并点击刷新）
                        if (data.qr_refreshed_time && data.qr_refreshed_time !== lastRefreshTime) {{
                            console.log('[二维码自动刷新] 检测到刷新，更新图片');
                            document.getElementById('qrImage').src = '/qr_image?t=' + Date.now();
                            lastRefreshTime = data.qr_refreshed_time;
                        }}

                        // 首次检查，只记录状态，不刷新图片
                        if (lastStatus === null) {{
                            console.log('首次状态检查，不刷新图片');
                            lastStatus = data.status;
                            lastRefreshTime = data.qr_refreshed_time;
                            return;
                        }}

                        // 状态变化时才考虑刷新图片
                        if (data.status !== lastStatus) {{
                            console.log('[状态变化]', lastStatus, '->', data.status);

                            // 只在二维码过期或已扫码时刷新图片
                            if (data.status === 'expired') {{
                                console.log('二维码已过期，刷新图片');
                                document.getElementById('qrImage').src = '/qr_image?t=' + Date.now();
                            }} else if (data.status === 'scanned') {{
                                console.log('检测到已扫码，刷新图片');
                                document.getElementById('qrImage').src = '/qr_image?t=' + Date.now();
                            }} else {{
                                console.log('状态变化但不需要刷新图片');
                            }}

                            lastStatus = data.status;
                        }}
                    }} catch (e) {{
                        console.error('状态检查失败:', e);
                    }}
                }}, 2000);  // 改为2秒检查一次，加快响应速度

                // 初始加载二维码（只加载一次）
                window.addEventListener('load', () => {{
                    if (!imageLoaded) {{
                        console.log('[页面加载] 首次加载二维码图片');
                        document.getElementById('qrImage').src = '/qr_image?t=' + Date.now();
                        imageLoaded = true;
                    }}
                }});
            </script>
        </body>
        </html>
        """

    elif status == 'completed':
        # 扫码完成后，自动跳转到首页显示token状态
        return f"""
        <html>
        <head>
            <title>登录成功</title>
            <meta http-equiv="refresh" content="2;url=/">
        </head>
        <body style="font-family: Arial; text-align: center; padding: 50px;">
            <h1 style="color: green;">✅ 登录成功！</h1>
            <p>用户 <strong>{username}</strong> 的 headers 已更新</p>
            <p style="color: #666;">2秒后自动跳转到Token状态页...</p>
        </body>
        </html>
        """

    else:  # failed
        error = qr_session.get('error', '未知错误')
        return f"""
        <html>
        <head>
            <title>扫码失败 - {username}</title>
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <style>
                body {{
                    font-family: Arial;
                    margin: 0;
                    padding: 20px;
                    background: linear-gradient(135deg, #ff6b6b 0%, #ee5a6f 100%);
                    min-height: 100vh;
                    display: flex;
                    justify-content: center;
                    align-items: center;
                }}
                .error-card {{
                    background: white;
                    padding: 40px;
                    border-radius: 20px;
                    max-width: 500px;
                    box-shadow: 0 10px 40px rgba(0,0,0,0.3);
                    text-align: center;
                }}
                .user-badge {{
                    background: #e74c3c;
                    color: white;
                    padding: 10px 20px;
                    border-radius: 20px;
                    display: inline-block;
                    margin-bottom: 20px;
                    font-size: 18px;
                    font-weight: bold;
                }}
                .error-icon {{
                    font-size: 64px;
                    margin: 20px 0;
                }}
                h1 {{
                    color: #e74c3c;
                    margin: 10px 0;
                }}
                .error-box {{
                    background: #ffe6e6;
                    border-left: 4px solid #e74c3c;
                    padding: 15px;
                    margin: 20px 0;
                    text-align: left;
                    border-radius: 5px;
                }}
                .error-box p {{
                    margin: 5px 0;
                    color: #721c24;
                    word-break: break-word;
                }}
                button {{
                    background: #667eea;
                    color: white;
                    border: none;
                    padding: 15px 30px;
                    border-radius: 8px;
                    font-size: 18px;
                    cursor: pointer;
                    margin: 10px;
                    font-weight: bold;
                }}
                button:hover {{
                    background: #5568d3;
                    transform: scale(1.05);
                }}
            </style>
        </head>
        <body>
            <div class="error-card">
                <div class="user-badge">👤 {username}</div>
                <div class="error-icon">❌</div>
                <h1>扫码失败</h1>

                <div class="error-box">
                    <p><strong>错误信息：</strong></p>
                    <p>{error}</p>
                </div>

                <p style="color: #666; margin: 20px 0;">请检查错误信息，然后重试</p>

                <div>
                    <button onclick="backToStart()">🔙 返回重试</button>
                </div>
            </div>

            <script>
                function backToStart() {{
                    // 重置状态为idle，不启动扫码
                    fetch('/reset_status')
                        .then(res => res.json())
                        .then(data => {{
                            console.log('状态已重置:', data);
                            // 返回首页（应该显示失效页面）
                            window.location.href = '/';
                        }})
                        .catch(err => {{
                            console.error('重置失败:', err);
                            alert('重置失败，请刷新页面重试');
                        }});
                }}
            </script>
        </body>
        </html>
        """


@app.route('/qr_image')
def get_qr_image():
    """获取二维码图片"""
    screenshot_path = qr_session.get('screenshot_path')

    if screenshot_path and os.path.exists(screenshot_path):
        return send_file(screenshot_path, mimetype='image/png')
    else:
        return "二维码生成中...", 404


@app.route('/status')
def get_status():
    """获取状态（JSON）"""
    return jsonify({
        'username': qr_session.get('username'),
        'status': qr_session['status'],
        'has_headers': qr_session['headers'] is not None,
        'has_cookies': qr_session['cookies'] is not None,
        'error': qr_session.get('error'),
        'qr_refreshed_time': qr_session.get('qr_refreshed_time')
    })


@app.route('/api/check_token')
def api_check_token():
    """手动检查token API"""
    valid = check_token_status()

    # 计算过期时间（扫码时间 + 5天）
    expire_time = None
    last_scan_time = qr_session.get('last_scan_time')

    if last_scan_time:
        try:
            from datetime import datetime, timedelta
            # 解析扫码时间
            scan_dt = datetime.strptime(last_scan_time, "%Y-%m-%d %H:%M:%S")
            # 加5天（Binance token有效期为5天）
            expire_dt = scan_dt + timedelta(days=5)
            # 转换为毫秒时间戳
            expire_time = int(expire_dt.timestamp() * 1000)
        except:
            pass

    return jsonify({
        'valid': valid,
        'last_check_time': qr_session.get('last_check_time'),
        'last_scan_time': last_scan_time,
        'expire_time': expire_time  # 添加过期时间（毫秒时间戳）
    })


@app.route('/api/update_2fa', methods=['POST'])
def api_update_2fa():
    """更新2FA秘钥到服务器（本地文件系统）"""
    try:
        from flask import request
        import re

        # 获取请求数据
        data = request.get_json()
        secret = data.get('secret', '').strip().upper()
        username = qr_session.get('username')

        if not secret:
            return jsonify({'success': False, 'message': '秘钥不能为空'})

        if len(secret) < 16:
            return jsonify({'success': False, 'message': '秘钥至少需要16位字符'})

        # 验证Base32格式
        if not re.match(r'^[A-Z2-7]+$', secret):
            return jsonify({'success': False, 'message': '秘钥格式错误，只能包含A-Z和2-7'})

        print(f"📤 [{username}] 开始保存2FA秘钥...")

        # 直接写入本地文件（qr_server.py运行在服务器上）
        secret_file = Path(f'/root/2fa_secret_{username}.txt')

        try:
            # 写入文件
            with open(secret_file, 'w', encoding='utf-8') as f:
                f.write(secret)

            # 设置文件权限为600
            import os
            os.chmod(secret_file, 0o600)

            print(f"✅ [{username}] 2FA秘钥已成功保存到 {secret_file}")

            return jsonify({
                'success': True,
                'message': f'2FA秘钥已成功保存到服务器'
            })

        except Exception as e:
            print(f"❌ [{username}] 保存2FA秘钥失败: {e}")
            return jsonify({'success': False, 'message': f'保存失败: {str(e)}'})

    except Exception as e:
        import traceback
        print(f"❌ 更新2FA秘钥异常: {e}")
        print(traceback.format_exc())
        return jsonify({'success': False, 'message': f'处理失败: {str(e)}'})


@app.route('/reset_status')
def reset_status():
    """重置状态为idle（不启动扫码）"""
    username = qr_session.get('username')
    print(f"🔄 [{username}] 重置状态为idle")

    # 关闭浏览器（如果有）
    if qr_session.get('browser'):
        try:
            qr_session['browser'].close()
            qr_session['browser'] = None
        except:
            pass

    if qr_session.get('playwright'):
        try:
            qr_session['playwright'].stop()
            qr_session['playwright'] = None
        except:
            pass

    # 重置为idle状态
    qr_session['status'] = 'idle'
    qr_session['error'] = None

    return jsonify({'success': True, 'message': '状态已重置'})


@app.route('/refresh_qr_only')
def refresh_qr_only():
    """仅刷新二维码（不关闭浏览器，不重置计时）"""
    username = qr_session.get('username')
    print(f"🔄 [{username}] 收到手动刷新请求（不重置计时）...")

    # 检查浏览器是否运行
    if not qr_session.get('page'):
        return jsonify({'success': False, 'message': '浏览器未运行'})

    # 设置刷新标志，让后台线程去执行刷新
    qr_session['manual_refresh_requested'] = True

    # 等待最多5秒让后台线程完成刷新
    import time
    for i in range(10):
        time.sleep(0.5)
        if not qr_session.get('manual_refresh_requested'):
            # 刷新完成
            return jsonify({'success': True, 'message': '二维码已刷新'})

    # 超时
    return jsonify({'success': False, 'message': '刷新超时'})


@app.route('/force_qr')
def force_qr():
    """强制启动QR扫码（先关闭旧浏览器）"""
    print("=" * 70)
    print("force_qr 接口被调用！版本: 2025-10-05-v2")
    print("=" * 70)
    username = qr_session.get('username')
    print(f"用户名: {username}")

    # 1. 先关闭旧的浏览器进程
    if qr_session.get('browser'):
        try:
            print(f"\n🔄 [{username}] 关闭旧的浏览器进程...")
            qr_session['browser'].close()
            qr_session['browser'] = None
        except Exception as e:
            print(f"⚠️ [{username}] 关闭浏览器失败: {e}")

    if qr_session.get('playwright'):
        try:
            qr_session['playwright'].stop()
            qr_session['playwright'] = None
        except Exception as e:
            print(f"⚠️ [{username}] 停止playwright失败: {e}")

    # 2. 重置状态并立即设置为starting（避免首页重新验证token）
    qr_session['token_valid'] = False
    qr_session['status'] = 'starting'  # 立即设置为starting
    qr_session['error'] = None

    # 3. 启动新的QR扫码
    print(f"🚀 [{username}] 重新启动QR扫码...")
    start_capture_thread(username)

    return jsonify({'success': True, 'message': '已重新启动QR扫码'})


@app.route('/download_headers')
def download_headers():
    """下载捕获的headers文件"""
    username = qr_session.get('username')
    if not username:
        return "用户名未设置", 400

    headers_file = PROJECT_ROOT / "account" / f"new_account_headers_{username}.txt"

    if headers_file.exists():
        return send_file(str(headers_file), as_attachment=True, download_name=f"new_account_headers_{username}.txt")
    else:
        return "Headers文件不存在", 404


def start_capture_thread(username):
    """在后台线程启动捕获"""
    def run_capture():
        try:
            print(f"\n🚀 [{username}] 后台线程启动...")
            qr_session['status'] = 'starting'
            qr_session['username'] = username

            print(f"📞 [{username}] 调用 capture_binance_headers...")
            headers, cookies = capture_binance_headers(username)
            print(f"📥 [{username}] capture_binance_headers 返回: headers={bool(headers)}, cookies={bool(cookies)}")

            if headers and cookies:
                # 保存到文件
                if save_headers_to_file(username, headers, cookies):
                    # 保存扫码时间
                    qr_session['last_scan_time'] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

                    # 立即验证token是否有效
                    print(f"\n🔍 [{username}] 验证Token...")
                    is_valid = verify_token(username)
                    qr_session['token_valid'] = is_valid

                    if is_valid:
                        qr_session['status'] = 'completed'
                        save_token_status()
                        print(f"\n🎉 [{username}] 完成！Token验证成功！")
                        print(f"📅 扫码时间: {qr_session['last_scan_time']}")
                    else:
                        qr_session['status'] = 'failed'
                        qr_session['error'] = 'Token验证失败，请重试'
                        print(f"\n❌ [{username}] Token验证失败！")
                else:
                    qr_session['status'] = 'failed'
                    qr_session['error'] = '保存文件失败'
            else:
                qr_session['status'] = 'failed'
                if not qr_session.get('error'):
                    qr_session['error'] = '未能捕获到headers'

        except Exception as e:
            print(f"\n❌ [{username}] 后台线程异常: {e}")
            import traceback
            traceback.print_exc()
            qr_session['status'] = 'failed'
            qr_session['error'] = f'线程异常: {str(e)[:200]}'

    thread = threading.Thread(target=run_capture)
    thread.daemon = True
    thread.start()
    print(f"✅ [{username}] 后台线程已启动")


# ==================== API Routes ====================

@app.route('/api/token_status')
def api_token_status():
    """返回当前Token状态（供其他服务器调用）"""
    return jsonify({
        'token_valid': qr_session.get('token_valid', False),
        'last_check_time': qr_session.get('last_check_time'),
        'last_scan_time': qr_session.get('last_scan_time'),
        'username': qr_session.get('username')
    })


@app.route('/api/reload_team_config')
def api_reload_team_config():
    """重新加载团队配置（不需要重启服务）"""
    try:
        team_manager.load_config()
        member_count = len(team_manager.members)
        return jsonify({
            'success': True,
            'message': f'团队配置已重新加载，当前 {member_count} 个成员'
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        })


@app.route('/api/reload_passwords')
def api_reload_passwords():
    """重新加载密码配置（不需要重启服务）"""
    global team_passwords
    try:
        passwords_file = PROJECT_ROOT / 'config' / 'team_passwords.json'
        if passwords_file.exists():
            with open(passwords_file, 'r', encoding='utf-8') as f:
                passwords_data = json.load(f)
                team_passwords = passwords_data.get('passwords', {})

            print(f"✓ 重新加载密码配置: {len(team_passwords)} 个团队长")
            return jsonify({
                'success': True,
                'message': f'密码配置已重新加载，当前 {len(team_passwords)} 个团队长'
            })
        else:
            return jsonify({
                'success': False,
                'error': '密码配置文件不存在'
            })
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        })


@app.route('/api/save_note', methods=['POST'])
def api_save_note():
    """保存团队成员备注（服务器端独立存储）"""
    global team_notes
    try:
        data = request.get_json()
        leader = data.get('leader')  # 团队长
        member = data.get('member')  # 成员
        note = data.get('note', '').strip()  # 备注内容

        if not leader or not member:
            return jsonify({
                'success': False,
                'error': '缺少必要参数'
            })

        # 验证权限：团队长只能给自己的下级添加备注
        member_info = team_manager.get_member(member)
        if not member_info:
            return jsonify({
                'success': False,
                'error': f'成员 {member} 不存在'
            })

        # 检查是否是该成员的上级
        if member_info.superior != leader:
            # 检查是否是超级团队长
            leader_info = team_manager.get_member(leader)
            if not leader_info or not leader_info.is_super_leader:
                return jsonify({
                    'success': False,
                    'error': '无权限：只能为自己的下级添加备注'
                })

        # 确保团队长有备注字典
        if leader not in team_notes:
            team_notes[leader] = {}

        # 保存或删除备注
        if note:
            team_notes[leader][member] = note
        else:
            # 空备注表示删除
            if member in team_notes[leader]:
                del team_notes[leader][member]

        # 保存到文件
        with open(NOTES_FILE, 'w', encoding='utf-8') as f:
            json.dump({'notes': team_notes}, f, ensure_ascii=False, indent=2)

        print(f"✓ 团队长 {leader} 为成员 {member} {'设置' if note else '删除'}了备注")
        return jsonify({
            'success': True,
            'message': '备注保存成功'
        })

    except Exception as e:
        print(f"⚠ 保存备注失败: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        })


@app.route('/api/trading_volume')
def api_trading_volume():
    """返回当前用户的交易量（供其他服务器调用）"""
    try:
        username = qr_session.get('username')
        if not username:
            return jsonify({'success': False, 'error': '未设置用户名'})

        query_date = request.args.get('date', datetime.now().strftime("%Y-%m-%d"))

        # 执行trading_agent.py命令查询交易量
        import subprocess

        cmd = ['python3', 'trading_agent.py', 'volume', username, query_date]

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=120,
                cwd='/root'
            )

            if result.returncode == 0:
                # 解析输出
                output = result.stdout.strip()
                lines = output.split('\n')

                # 查找包含"交易量查询结果:"的行
                for line in lines:
                    if '交易量查询结果:' in line:
                        result_str = line.split('交易量查询结果:', 1)[1].strip()

                        # 尝试解析JSON
                        try:
                            volume_data = json.loads(result_str)
                        except:
                            # 如果JSON解析失败，尝试eval（Python字典格式）
                            volume_data = eval(result_str)

                        if volume_data.get('success'):
                            total_volume = volume_data.get('volume', {}).get('total_buy_volume', 0.0)
                            return jsonify({
                                'success': True,
                                'total_volume_usdt': total_volume,
                                'date': query_date
                            })
                        else:
                            return jsonify({
                                'success': False,
                                'error': volume_data.get('error', '查询失败')
                            })

                # 如果没找到结果标记
                return jsonify({'success': False, 'error': f'未找到查询结果: {output}'})
            else:
                return jsonify({'success': False, 'error': f'命令执行失败: {result.stderr}'})

        except subprocess.TimeoutExpired:
            return jsonify({'success': False, 'error': '查询超时'})

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


# ==================== Team Management Routes ====================

def _build_subordinate_tree(username, server_bindings, depth=0, parent_username=None):
    """递归构建下级树结构

    Args:
        username: 用户名
        server_bindings: 服务器绑定配置
        depth: 当前深度（用于前端显示缩进）
        parent_username: 父级用户名

    Returns:
        用户数据字典，包含层级信息
    """
    member = team_manager.get_member(username)
    is_leader = team_manager.is_leader(username)

    # 查找对应的服务器QR网址
    qr_url = None
    if username in server_bindings:
        server_ip = server_bindings[username].get('server_ip')
        if server_ip:
            qr_url = f"http://{server_ip}:5001"

    user_data = {
        'username': username,
        'is_leader': is_leader,
        'qr_url': qr_url,
        'depth': depth,
        'parent': parent_username,
        'has_children': is_leader,
        'children': []
    }

    # 如果是团队长，递归获取其下级
    if is_leader and member:
        direct_subs = member.subordinates
        for sub in direct_subs:
            child_data = _build_subordinate_tree(sub, server_bindings, depth + 1, username)
            user_data['children'].append(child_data)

    return user_data


def _flatten_tree(tree_node, result_list):
    """将树结构展平为列表（用于前端渲染）

    Args:
        tree_node: 树节点
        result_list: 结果列表（会被修改）
    """
    result_list.append({
        'username': tree_node['username'],
        'is_leader': tree_node['is_leader'],
        'qr_url': tree_node['qr_url'],
        'depth': tree_node['depth'],
        'parent': tree_node['parent'],
        'has_children': tree_node['has_children']
    })

    # 递归处理子节点
    for child in tree_node.get('children', []):
        _flatten_tree(child, result_list)


@app.route('/api/team/verify_password', methods=['POST'])
def verify_team_password():
    """验证团队长密码"""
    try:
        data = request.json
        username = data.get('username')
        password = data.get('password')

        if not username or not password:
            return jsonify({'success': False, 'message': '用户名或密码不能为空'})

        # 检查是否为团队长
        if not team_manager.is_leader(username):
            return jsonify({'success': False, 'message': '该用户不是团队长'})

        # 检查密码配置
        if username not in team_passwords:
            return jsonify({'success': False, 'message': '未找到该团队长的密码配置'})

        # 检查是否需要密码验证（默认为True）
        password_required = team_passwords[username].get('password_required', True)

        if not password_required:
            # 不需要密码验证，直接通过
            session['authenticated_leader'] = username
            session.permanent = True
            return jsonify({'success': True, 'message': '验证成功（无需密码）'})

        # 需要密码验证
        password_hash = hashlib.sha256(password.encode()).hexdigest()
        stored_hash = team_passwords[username].get('password_hash')

        if password_hash == stored_hash:
            # 密码正确，保存到session
            session['authenticated_leader'] = username
            session.permanent = True  # 使session持久化
            return jsonify({'success': True, 'message': '验证成功'})
        else:
            return jsonify({'success': False, 'message': '密码错误'})

    except Exception as e:
        return jsonify({'success': False, 'message': f'验证失败: {str(e)}'})


@app.route('/api/team/logout', methods=['POST'])
def logout_team():
    """退出登录"""
    session.pop('authenticated_leader', None)
    return jsonify({'success': True, 'message': '已退出登录'})


@app.route('/team/<leader_username>')
def team_dashboard(leader_username):
    """团队管理页面"""
    # 检查是否为团队长
    if not team_manager.is_leader(leader_username):
        return f"<h1>错误</h1><p>{leader_username} 不是团队长</p>", 403

    # 检查是否已认证
    authenticated_leader = session.get('authenticated_leader')
    if authenticated_leader != leader_username:
        # 未认证或认证用户不匹配，检查是否需要密码验证
        password_required = True
        if leader_username in team_passwords:
            password_required = team_passwords[leader_username].get('password_required', True)

        if not password_required:
            # 不需要密码验证，直接自动登录
            session['authenticated_leader'] = leader_username
            session.permanent = True
            # 继续执行，显示团队管理页面
        else:
            # 需要密码验证，显示密码输入页面
            return render_template('team_login.html', leader_username=leader_username)

    # 获取下级列表
    member = team_manager.get_member(leader_username)
    is_super_leader = member.is_super_leader if member else False
    subordinates = team_manager.get_subordinates(leader_username)

    # 加载服务器绑定配置
    server_bindings = {}
    try:
        bindings_file = PROJECT_ROOT / 'config' / 'server_bindings.json'
        with open(bindings_file, 'r', encoding='utf-8') as f:
            bindings_data = json.load(f)
            server_bindings = bindings_data.get('bindings', {})
    except Exception as e:
        print(f"⚠️ 加载服务器绑定配置失败: {e}")

    # 准备成员信息
    sub_data = []

    # 先添加团队长自己
    leader_qr_url = None
    if leader_username in server_bindings:
        server_ip = server_bindings[leader_username].get('server_ip')
        if server_ip:
            leader_qr_url = f"http://{server_ip}:5001"

    sub_data.append({
        'username': leader_username,
        'is_leader': True,
        'qr_url': leader_qr_url,
        'is_self': True,
        'depth': 0,
        'parent': None,
        'has_children': len(member.subordinates) > 0 if member else False
    })

    # 如果是超级团队长，构建层级树结构
    if is_super_leader and member:
        # 获取直接下级，为每个下级构建完整的子树
        for sub in member.subordinates:
            tree = _build_subordinate_tree(sub, server_bindings, depth=1, parent_username=leader_username)
            # 将树展平添加到列表中
            _flatten_tree(tree, sub_data)
    else:
        # 普通团队长，只显示直接下级（扁平列表）
        for sub in subordinates:
            sub_member = team_manager.get_member(sub)
            is_sub_leader = team_manager.is_leader(sub)

            # 查找对应的服务器QR网址
            qr_url = None
            if sub in server_bindings:
                server_ip = server_bindings[sub].get('server_ip')
                if server_ip:
                    qr_url = f"http://{server_ip}:5001"

            sub_data.append({
                'username': sub,
                'is_leader': is_sub_leader,
                'qr_url': qr_url,
                'is_self': False,
                'depth': 1,
                'parent': leader_username,
                'has_children': False  # 普通团队长不展示下级的下级
            })

    # 统计信息
    stats = {
        'direct_subordinates': len(member.subordinates) if member else 0,
        'total_subordinates': len(subordinates),
        'sub_leaders': sum(1 for s in subordinates if team_manager.is_leader(s))
    }

    # 获取该团队长的备注
    leader_notes = team_notes.get(leader_username, {})

    # 渲染模板
    return render_template('team.html',
                         leader_username=leader_username,
                         is_super_leader=is_super_leader,
                         subordinates=sub_data,
                         stats=stats,
                         notes=leader_notes,
                         today=datetime.now().strftime("%Y-%m-%d"))


@app.route('/api/check_tokens', methods=['POST'])
def check_tokens():
    """批量检查Token状态（并发）"""
    data = request.get_json()
    usernames = data.get('usernames', [])

    if not usernames:
        return jsonify({'success': False, 'error': '没有提供用户名列表'})

    # 加载服务器绑定配置
    server_bindings = {}
    try:
        bindings_file = PROJECT_ROOT / 'config' / 'server_bindings.json'
        with open(bindings_file, 'r', encoding='utf-8') as f:
            bindings_data = json.load(f)
            server_bindings = bindings_data.get('bindings', {})
    except Exception as e:
        print(f"⚠️ 加载服务器绑定配置失败: {e}")

    results = {}

    def check_one_token(username):
        """检查单个用户的Token - 通过HTTP请求调用对应服务器"""
        try:
            # 获取用户对应的服务器IP
            if username not in server_bindings:
                return username, {'success': False, 'status': 'error', 'error': '未绑定服务器'}

            server_ip = server_bindings[username].get('server_ip')
            if not server_ip:
                return username, {'success': False, 'status': 'error', 'error': '服务器IP不存在'}

            # 请求对应服务器的token检查接口
            url = f"http://{server_ip}:5001/api/check_token"
            response = requests.get(url, timeout=10)

            if response.status_code == 200:
                data = response.json()
                if data.get('valid'):
                    result = {'success': True, 'status': 'ok'}

                    # 计算剩余天数和详细时间
                    if data.get('expire_time'):
                        try:
                            from datetime import datetime
                            expire_time = datetime.fromtimestamp(data['expire_time'] / 1000)  # 毫秒转秒
                            now = datetime.now()
                            remaining = (expire_time - now).total_seconds()

                            if remaining >= 0:
                                # 计算天、小时、分钟
                                remaining_days = int(remaining / 86400)
                                remaining_hours = int((remaining % 86400) / 3600)
                                remaining_minutes = int((remaining % 3600) / 60)

                                result['remaining_days'] = remaining_days
                                result['remaining_hours'] = remaining_hours
                                result['remaining_minutes'] = remaining_minutes
                                result['total_seconds'] = int(remaining)
                            else:
                                result['remaining_days'] = 0
                                result['remaining_hours'] = 0
                                result['remaining_minutes'] = 0
                                result['total_seconds'] = 0
                        except:
                            pass

                    return username, result
                else:
                    return username, {'success': True, 'status': 'expired', 'remaining_days': 0}
            else:
                return username, {'success': False, 'status': 'error', 'error': f'HTTP {response.status_code}'}

        except requests.exceptions.Timeout:
            return username, {'success': False, 'status': 'error', 'error': '请求超时'}
        except requests.exceptions.ConnectionError:
            return username, {'success': False, 'status': 'error', 'error': '无法连接服务器'}
        except Exception as e:
            return username, {'success': False, 'status': 'error', 'error': str(e)}

    # 使用线程池并发检查
    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = [executor.submit(check_one_token, u) for u in usernames]
        for future in futures:
            username, result = future.result()
            results[username] = result

    return jsonify({'success': True, 'results': results})


@app.route('/api/check_remaining_time', methods=['POST'])
def check_remaining_time():
    """批量查询Token剩余时间（并发）"""
    data = request.get_json()
    usernames = data.get('usernames', [])

    if not usernames:
        return jsonify({'success': False, 'error': '没有提供用户名列表'})

    # 加载服务器绑定配置
    server_bindings = {}
    try:
        bindings_file = PROJECT_ROOT / 'config' / 'server_bindings.json'
        with open(bindings_file, 'r', encoding='utf-8') as f:
            bindings_data = json.load(f)
            server_bindings = bindings_data.get('bindings', {})
    except Exception as e:
        print(f"⚠️ 加载服务器绑定配置失败: {e}")

    results = {}

    def check_one_remaining(username):
        """查询单个用户的剩余时间"""
        try:
            # 获取用户对应的服务器IP
            if username not in server_bindings:
                return username, {'success': False, 'error': '未绑定服务器'}

            server_ip = server_bindings[username].get('server_ip')
            if not server_ip:
                return username, {'success': False, 'error': '服务器IP不存在'}

            # 请求对应服务器的token检查接口
            url = f"http://{server_ip}:5001/api/check_token"
            response = requests.get(url, timeout=10)

            if response.status_code == 200:
                data = response.json()

                # 计算剩余天数和详细时间
                if data.get('expire_time'):
                    try:
                        from datetime import datetime
                        expire_time = datetime.fromtimestamp(data['expire_time'] / 1000)  # 毫秒转秒
                        now = datetime.now()
                        remaining = (expire_time - now).total_seconds()

                        if remaining >= 0:
                            # 计算天、小时、分钟
                            remaining_days = int(remaining / 86400)
                            remaining_hours = int((remaining % 86400) / 3600)
                            remaining_minutes = int((remaining % 3600) / 60)

                            return username, {
                                'success': True,
                                'remaining_days': remaining_days,
                                'remaining_hours': remaining_hours,
                                'remaining_minutes': remaining_minutes,
                                'total_seconds': int(remaining)
                            }
                        else:
                            return username, {
                                'success': True,
                                'remaining_days': 0,
                                'remaining_hours': 0,
                                'remaining_minutes': 0,
                                'total_seconds': 0
                            }
                    except Exception as e:
                        return username, {'success': False, 'error': f'时间计算失败: {str(e)}'}
                else:
                    return username, {'success': False, 'error': '服务器未返回过期时间'}
            else:
                return username, {'success': False, 'error': f'HTTP {response.status_code}'}

        except requests.exceptions.Timeout:
            return username, {'success': False, 'error': '请求超时'}
        except requests.exceptions.ConnectionError:
            return username, {'success': False, 'error': '无法连接服务器'}
        except Exception as e:
            return username, {'success': False, 'error': str(e)}

    # 使用线程池并发查询
    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = [executor.submit(check_one_remaining, u) for u in usernames]
        for future in futures:
            username, result = future.result()
            results[username] = result

    return jsonify({'success': True, 'results': results})


@app.route('/api/query_volumes', methods=['POST'])
def query_volumes():
    """批量查询交易量（并发）"""
    data = request.get_json()
    usernames = data.get('usernames', [])
    query_date = data.get('date', datetime.now().strftime("%Y-%m-%d"))

    if not usernames:
        return jsonify({'success': False, 'error': '没有提供用户名列表'})

    # 加载服务器绑定配置
    server_bindings = {}
    try:
        bindings_file = PROJECT_ROOT / 'config' / 'server_bindings.json'
        with open(bindings_file, 'r', encoding='utf-8') as f:
            bindings_data = json.load(f)
            server_bindings = bindings_data.get('bindings', {})
    except Exception as e:
        print(f"⚠️ 加载服务器绑定配置失败: {e}")

    results = {}

    def query_one_volume(username):
        """查询单个用户的交易量 - 通过HTTP请求调用对应服务器"""
        try:
            # 获取用户对应的服务器IP
            if username not in server_bindings:
                return username, {'success': False, 'error': '未绑定服务器'}

            server_ip = server_bindings[username].get('server_ip')
            if not server_ip:
                return username, {'success': False, 'error': '服务器IP不存在'}

            # 请求对应服务器的交易量查询接口（增加超时时间到120秒）
            url = f"http://{server_ip}:5001/api/trading_volume"
            response = requests.get(url, params={'date': query_date}, timeout=120)

            if response.status_code == 200:
                # 检查响应内容是否为空
                if not response.text or response.text.strip() == '':
                    return username, {'success': False, 'error': '服务器返回空内容'}

                try:
                    data = response.json()
                    if data.get('success'):
                        volume = data.get('total_volume_usdt', 0.0)
                        return username, {'success': True, 'total_volume_usdt': volume}
                    else:
                        return username, {'success': False, 'error': data.get('error', '未知错误')}
                except ValueError as json_error:
                    return username, {'success': False, 'error': f'JSON解析失败: {str(json_error)}'}
            else:
                return username, {'success': False, 'error': f'HTTP {response.status_code}'}

        except requests.exceptions.Timeout:
            return username, {'success': False, 'error': '请求超时'}
        except requests.exceptions.ConnectionError:
            return username, {'success': False, 'error': '无法连接服务器'}
        except Exception as e:
            return username, {'success': False, 'error': str(e)}

    # 使用线程池并发查询
    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = [executor.submit(query_one_volume, u) for u in usernames]
        for future in futures:
            username, result = future.result()
            results[username] = result

    return jsonify({'success': True, 'results': results})


@app.route('/api/quick_query_volumes', methods=['POST'])
def quick_query_volumes():
    """快速查询交易量 - 直接返回本服务器上所有用户的最新交易记录"""
    import json
    import os
    from datetime import datetime, timedelta

    # 获取交易量记录目录（使用绝对路径 /root/交易量记录）
    from pathlib import Path
    records_dir = Path('/root/交易量记录')

    if not records_dir.exists():
        return jsonify({'success': False, 'error': '交易量记录目录不存在', 'all_users': {}})

    all_users = {}  # 存储本服务器上所有用户的交易记录

    try:
        # 🎯 改进：直接读取最新的日期目录，而不是计算交易日
        # 这样可以避免日期计算错误导致找不到记录的问题

        # 获取所有日期目录（格式: YYYY-MM-DD）
        date_dirs = [d for d in records_dir.iterdir() if d.is_dir() and d.name.count('-') == 2]

        if not date_dirs:
            print(f"⚠️ 交易量记录目录为空: {records_dir}")
            return jsonify({'success': True, 'all_users': all_users, 'trading_date': ''})

        # 按日期排序，获取最新的目录
        date_dirs.sort(reverse=True)
        date_dir = date_dirs[0]
        trading_date = date_dir.name

        now = datetime.now()
        print(f"🔍 快捷查询 - 使用最新日期目录: {trading_date} (当前时间: {now.strftime('%Y-%m-%d %H:%M:%S')})")
        print(f"📁 记录目录: {date_dir}")

        # 优先查找每日累加汇总文件
        summary_file = date_dir / f'每日累加汇总_{trading_date}.json'

        if summary_file.exists():
            try:
                with open(summary_file, 'r', encoding='utf-8') as f:
                    summary_data = json.load(f)

                users_data = summary_data.get('users', {})
                print(f"✓ 找到累加汇总文件，包含 {len(users_data)} 个用户")
                print(f"📋 服务器上的所有用户: {list(users_data.keys())}")

                # 🎯 直接返回服务器上所有用户的交易记录
                for username, user_summary in users_data.items():
                    total_volume = user_summary.get('total_volume', 0.0)
                    batch_count = user_summary.get('batch_count', 1)
                    last_record = user_summary.get('last_record', '')

                    all_users[username] = {
                        'success': True,
                        'total_volume_usdt': total_volume,
                        'record_time': last_record,
                        'record_date': trading_date,
                        'batch_count': batch_count,
                        'is_accumulated': batch_count > 1,
                        'trading_date': trading_date
                    }

                print(f"✅ 成功读取 {len(all_users)} 个用户的交易记录")

            except Exception as e:
                print(f"⚠️ 读取累加汇总失败 {summary_file}: {e}")

        # 如果汇总文件不存在，尝试查找批次记录
        if not all_users:
            batch_files = sorted([f for f in date_dir.glob('批次交易记录_*.json')], reverse=True)
            print(f"📄 汇总文件不存在，查找批次记录，共 {len(batch_files)} 个文件")

            for batch_file in batch_files:
                try:
                    with open(batch_file, 'r', encoding='utf-8') as f:
                        batch_data = json.load(f)

                    # 遍历批次中的所有用户
                    for user_data in batch_data.get('users', []):
                        username = user_data.get('username')
                        current_volume = user_data.get('current', 0.0)

                        # 如果该用户还没记录过，添加到结果
                        if username and username not in all_users and current_volume > 0:
                            all_users[username] = {
                                'success': True,
                                'total_volume_usdt': current_volume,
                                'record_time': batch_data.get('record_time', ''),
                                'record_date': trading_date,
                                'batch_count': 1,
                                'is_accumulated': False,
                                'trading_date': trading_date
                            }

                except Exception as e:
                    print(f"⚠️ 读取批次记录失败 {batch_file}: {e}")
                    continue

        print(f"✅ 查询完成: 服务器上共有 {len(all_users)} 个用户的交易记录")

        return jsonify({
            'success': True,
            'all_users': all_users,
            'trading_date': trading_date
        })

    except Exception as e:
        print(f"⚠️ 快速查询交易量失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'error': f'查询失败: {str(e)}', 'all_users': {}})


@app.route('/api/upload_trading_record', methods=['POST'])
def upload_trading_record():
    """接收并保存交易记录（智能累加同一用户的多次交易）"""
    import json
    import os
    from datetime import datetime

    try:
        data = request.get_json()

        if not data:
            return jsonify({'success': False, 'error': '没有接收到数据'})

        # 获取上传的记录数据
        record_time = data.get('record_time', '')
        completion_type = data.get('completion_type', '')
        trading_mode = data.get('trading_mode', '')
        users = data.get('users', [])

        if not users:
            return jsonify({'success': False, 'error': '没有用户数据'})

        # 解析日期并计算交易日
        try:
            record_datetime = datetime.strptime(record_time, '%Y-%m-%d %H:%M:%S')
            time_str = record_datetime.strftime('%H-%M-%S')

            # 计算交易日（交易日定义：从早上8点到次日早上8点）
            # 如果记录时间在0:00-7:59之间，交易日是前一天
            # 如果记录时间在8:00-23:59之间，交易日是当天
            from datetime import timedelta
            current_hour = record_datetime.hour
            if current_hour < 8:
                date_str = (record_datetime - timedelta(days=1)).strftime('%Y-%m-%d')
            else:
                date_str = record_datetime.strftime('%Y-%m-%d')

            print(f"📅 计算交易日: {date_str} (记录时间: {record_time})")
        except:
            # 如果解析失败，使用当前时间并计算交易日
            now = datetime.now()
            time_str = now.strftime('%H-%M-%S')
            current_hour = now.hour
            if current_hour < 8:
                date_str = (now - timedelta(days=1)).strftime('%Y-%m-%d')
            else:
                date_str = now.strftime('%Y-%m-%d')

        # 创建目录结构：/root/交易量记录/日期/
        from pathlib import Path
        records_dir = Path('/root/交易量记录') / date_str
        records_dir.mkdir(parents=True, exist_ok=True)

        # 文件名：批次交易记录_时间_类型.json
        filename = f'批次交易记录_{time_str}_{completion_type}.json'
        filepath = records_dir / filename

        # 保存原始上传记录
        upload_data = {
            'record_time': record_time,
            'completion_type': completion_type,
            'trading_mode': trading_mode,
            'total_users': data.get('total_users', len(users)),
            'completed_users': data.get('completed_users', 0),
            'total_volume': data.get('total_volume', 0),
            'average_volume': data.get('average_volume', 0),
            'users': users
        }

        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(upload_data, f, ensure_ascii=False, indent=2)

        print(f"✓ 接收到交易记录上传")
        print(f"  📁 保存路径: {filepath}")
        print(f"  📅 日期目录: {records_dir}")
        print(f"  ⏰ 时间: {record_time}")
        print(f"  👤 用户数: {len(users)}")
        print(f"  💰 总交易量: {data.get('total_volume', 0):.2f} USDT")

        # 生成或更新当天的累加汇总文件
        summary_filename = f'每日累加汇总_{date_str}.json'
        summary_filepath = records_dir / summary_filename

        # 读取现有汇总（如果存在）
        if summary_filepath.exists():
            with open(summary_filepath, 'r', encoding='utf-8') as f:
                summary_data = json.load(f)
        else:
            summary_data = {
                'date': date_str,
                'last_update': record_time,
                'total_batches': 0,
                'users': {}
            }

        # 累加每个用户的交易量
        for user_data in users:
            username = user_data.get('username')
            current_volume = user_data.get('current', 0.0)
            target_volume = user_data.get('target', 0.0)

            if username not in summary_data['users']:
                # 新用户，直接添加
                summary_data['users'][username] = {
                    'username': username,
                    'total_volume': current_volume,
                    'latest_target': target_volume,
                    'batch_count': 1,
                    'first_record': record_time,
                    'last_record': record_time,
                    'batches': [{
                        'time': record_time,
                        'volume': current_volume,
                        'target': target_volume,
                        'completion_type': completion_type
                    }]
                }
            else:
                # 已存在用户，累加交易量
                summary_data['users'][username]['total_volume'] += current_volume
                summary_data['users'][username]['latest_target'] = target_volume
                summary_data['users'][username]['batch_count'] += 1
                summary_data['users'][username]['last_record'] = record_time
                summary_data['users'][username]['batches'].append({
                    'time': record_time,
                    'volume': current_volume,
                    'target': target_volume,
                    'completion_type': completion_type
                })

        # 更新汇总信息
        summary_data['last_update'] = record_time
        summary_data['total_batches'] += 1

        # 保存汇总文件
        with open(summary_filepath, 'w', encoding='utf-8') as f:
            json.dump(summary_data, f, ensure_ascii=False, indent=2)

        print(f"✓ 已更新每日累加汇总")
        print(f"  📁 汇总文件: {summary_filepath}")
        print(f"  📊 累计批次: {summary_data['total_batches']}")
        print(f"  👥 累计用户: {len(summary_data['users'])}")

        return jsonify({
            'success': True,
            'message': '交易记录上传成功',
            'filepath': str(filepath),
            'date': date_str,
            'users_count': len(users)
        })

    except Exception as e:
        print(f"⚠️ 上传交易记录失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'error': f'上传失败: {str(e)}'})


@app.route('/api/check_2fa', methods=['POST'])
def check_2fa():
    """批量检查2FA秘钥状态（并发）"""
    data = request.get_json()
    usernames = data.get('usernames', [])

    if not usernames:
        return jsonify({'success': False, 'error': '没有提供用户名列表'})

    # 加载服务器绑定配置
    server_bindings = {}
    try:
        bindings_file = PROJECT_ROOT / 'config' / 'server_bindings.json'
        with open(bindings_file, 'r', encoding='utf-8') as f:
            bindings_data = json.load(f)
            server_bindings = bindings_data.get('bindings', {})
    except Exception as e:
        print(f"⚠️ 加载服务器绑定配置失败: {e}")

    results = {}

    def check_one_2fa(username):
        """检查单个用户的2FA秘钥 - 通过HTTP请求调用对应服务器"""
        try:
            # 获取用户对应的服务器IP
            if username not in server_bindings:
                return username, {'success': False, 'status': 'error', 'error': '未绑定服务器'}

            server_ip = server_bindings[username].get('server_ip')
            if not server_ip:
                return username, {'success': False, 'status': 'error', 'error': '服务器IP不存在'}

            # 请求对应服务器的2FA检查接口
            url = f"http://{server_ip}:5001/api/check_2fa_file"
            response = requests.get(url, params={'username': username}, timeout=10)

            if response.status_code == 200:
                data = response.json()
                if data.get('success'):
                    return username, {'success': True, 'status': data.get('status')}
                else:
                    return username, {'success': False, 'status': 'error', 'error': data.get('error', '未知错误')}
            else:
                return username, {'success': False, 'status': 'error', 'error': f'HTTP {response.status_code}'}

        except requests.exceptions.Timeout:
            return username, {'success': False, 'status': 'error', 'error': '请求超时'}
        except requests.exceptions.ConnectionError:
            return username, {'success': False, 'status': 'error', 'error': '无法连接服务器'}
        except Exception as e:
            return username, {'success': False, 'status': 'error', 'error': str(e)}

    # 使用线程池并发检查
    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = [executor.submit(check_one_2fa, u) for u in usernames]
        for future in futures:
            username, result = future.result()
            results[username] = result

    return jsonify({'success': True, 'results': results})


@app.route('/api/check_2fa_file')
def check_2fa_file():
    """检查当前服务器用户的2FA秘钥文件"""
    try:
        username = request.args.get('username')
        if not username:
            return jsonify({'success': False, 'error': '未提供用户名'})

        # 去除空格并检查文件
        clean_username = username.strip()
        secret_file = Path(f"/root/2fa_secret_{clean_username}.txt")

        # 如果清理后的文件名不存在，检查原始文件名
        if not secret_file.exists():
            secret_file = Path(f"/root/2fa_secret_{username}.txt")

        if not secret_file.exists():
            return jsonify({'success': True, 'status': 'no_file'})

        # 检查文件内容
        content = secret_file.read_text().strip()
        if not content:
            return jsonify({'success': True, 'status': 'empty'})

        return jsonify({'success': True, 'status': 'has_secret'})

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


# ==================== 手机验证功能 ====================

@app.route('/api/test_phone_verify', methods=['POST'])
def api_test_phone_verify():
    """
    测试手机验证功能 - 通过命令执行
    真实点击买入 → 检测安全验证弹窗 → 点击手机验证 → 截图二维码
    """
    try:
        data = request.get_json()
        username = qr_session.get('username')

        symbol = data.get('symbol', '').upper()
        amount = float(data.get('amount', 1))

        if not symbol:
            return jsonify({'success': False, 'error': '请输入币种symbol'})

        print(f"\n{'='*70}")
        print(f"🧪 [{username}] 测试手机验证: {symbol}, 金额: {amount} USDT")
        print(f"{'='*70}")

        # 执行命令
        import subprocess
        cmd = f"cd /root && python3 web_trading_agent.py test_phone_verify {username} {symbol} {amount}"
        print(f"执行命令: {cmd}")

        result = subprocess.run(
            cmd,
            shell=True,
            capture_output=True,
            text=True,
            timeout=150
        )

        combined_output = result.stdout + result.stderr
        print(f"命令输出:\n{combined_output}")

        # 解析JSON输出
        import re
        json_match = re.search(r'\{"success".*?\}', combined_output)

        if json_match:
            cmd_result = json.loads(json_match.group(0))

            if cmd_result.get('success') and cmd_result.get('has_verification'):
                # 截图成功
                screenshot_path = cmd_result.get('screenshot_path', f'/root/phone_verify_qr_{username}.png')

                # 复制到face_qr路径（保持兼容）
                import shutil
                face_qr_path = f"/root/face_qr_{username}.png"
                shutil.copy(screenshot_path, face_qr_path)

                qr_session['face_qr_time'] = time.time()

                return jsonify({
                    'success': True,
                    'has_verification': True,
                    'message': '已触发手机验证，二维码已截图',
                    'qr_url': f'/api/get_face_qr',
                    'timestamp': qr_session['face_qr_time']
                })
            else:
                return jsonify(cmd_result)
        else:
            # 没有找到JSON，返回错误
            return jsonify({
                'success': False,
                'error': '命令执行失败或未返回有效结果',
                'output': combined_output[-500:]
            })

    except Exception as e:
        print(f"❌ 测试手机验证失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'error': str(e)})


@app.route('/api/refresh_face_qr', methods=['POST'])
def api_refresh_face_qr():
    """刷新二维码 - 暂不支持"""
    return jsonify({
        'success': False,
        'error': '刷新功能暂不支持。请重新测试生成新的二维码。'
    })


@app.route('/api/get_face_qr')
def api_get_face_qr():
    """获取二维码截图文件"""
    try:
        username = qr_session.get('username')
        screenshot_path = f"/root/face_qr_{username}.png"

        if not os.path.exists(screenshot_path):
            return "二维码文件不存在", 404

        return send_file(screenshot_path, mimetype='image/png')

    except Exception as e:
        print(f"❌ 获取二维码失败: {e}")
        return str(e), 500


@app.route('/api/check_phone_verify_status', methods=['GET'])
def api_check_phone_verify_status():
    """查询手机验证测试的状态"""
    try:
        username = qr_session.get('username')
        status_file = f"/root/phone_verify_status_{username}.json"

        if not os.path.exists(status_file):
            return jsonify({
                'status': 'not_found',
                'message': '尚未开始测试或状态文件不存在'
            })

        with open(status_file, 'r', encoding='utf-8') as f:
            status_data = json.load(f)

        if status_data.get('has_verification'):
            status_data['timestamp'] = int(time.time() * 1000)

        return jsonify(status_data)

    except Exception as e:
        print(f"❌ 查询状态失败: {e}")
        return jsonify({'status': 'error', 'error': str(e)})


@app.route('/api/get_phone_verify_qr')
def api_get_phone_verify_qr():
    """获取手机验证二维码图片"""
    try:
        username = qr_session.get('username')
        screenshot_path = f"/root/phone_verify_qr_{username}.png"

        if not os.path.exists(screenshot_path):
            return "二维码文件不存在", 404

        return send_file(screenshot_path, mimetype='image/png')

    except Exception as e:
        print(f"❌ 获取手机验证二维码失败: {e}")
        return str(e), 500


@app.route('/test_phone_verify_page')
def test_phone_verify_page():
    """测试手机验证的专用页面"""
    username = qr_session.get('username', '未知用户')

    html_content = """
    <!DOCTYPE html>
    <html lang="zh-CN">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>测试手机验证 - """ + username + """</title>
        <style>
            body { font-family: Arial, sans-serif; margin: 0; padding: 20px; background: linear-gradient(135deg, #a8b7ea 0%, #b8a4d2 100%); min-height: 100vh; }
            .container { max-width: 800px; margin: 0 auto; background: white; border-radius: 15px; padding: 30px; box-shadow: 0 10px 40px rgba(0,0,0,0.3); }
            h1 { color: #667eea; text-align: center; margin-bottom: 10px; }
            .user-badge { background: #667eea; color: white; padding: 8px 16px; border-radius: 20px; display: inline-block; margin-bottom: 20px; font-size: 14px; }
            .input-group { margin: 20px 0; }
            .input-group label { display: block; font-weight: bold; color: #666; margin-bottom: 8px; }
            .input-group input { width: calc(100% - 24px); padding: 12px; border: 2px solid #667eea; border-radius: 8px; font-size: 16px; }
            .buttons { text-align: center; margin: 30px 0; }
            button { background: #667eea; color: white; border: none; padding: 14px 28px; border-radius: 8px; font-size: 16px; cursor: pointer; margin: 0 10px; transition: all 0.3s; }
            button:hover { background: #5568d3; }
            button:disabled { background: #ccc; cursor: not-allowed; }
            .btn-back { background: #6c757d; }
            .qr-area { margin: 30px 0; padding: 30px; background: #f8f9fa; border-radius: 10px; text-align: center; min-height: 400px; display: flex; flex-direction: column; align-items: center; justify-content: center; }
            .qr-img { max-width: 100%; border-radius: 8px; box-shadow: 0 5px 20px rgba(0,0,0,0.2); }
            .status-msg { margin: 15px 0; padding: 15px; border-radius: 8px; font-size: 15px; }
            .status-msg.info { background: #e3f2fd; color: #1565c0; border: 1px solid #2196f3; }
            .status-msg.success { background: #d4edda; color: #155724; border: 1px solid #c3e6cb; }
            .status-msg.error { background: #f8d7da; color: #721c24; border: 1px solid #f5c6cb; }
            .status-msg.loading { background: #fff3cd; color: #856404; border: 1px solid #ffc107; }
            .loading-spinner { border: 4px solid #f3f3f3; border-top: 4px solid #667eea; border-radius: 50%; width: 40px; height: 40px; animation: spin 1s linear infinite; margin: 20px auto; }
            @keyframes spin { 0% { transform: rotate(0deg); } 100% { transform: rotate(360deg); } }
            .warning-box { background: #fff3cd; border: 2px solid #ffc107; border-radius: 8px; padding: 15px; margin: 20px 0; }
        </style>
    </head>
    <body>
        <div class="container">
            <div style="text-align: center;"><span class="user-badge">👤 """ + username + """</span></div>
            <h1>🔬 测试手机验证</h1>

            <div class="input-group">
                <label for="symbol">代币符号 (Symbol)</label>
                <input type="text" id="symbol" placeholder="例如: BTG, PEPE, DOGE" value="BTG">
            </div>

            <div class="input-group">
                <label for="amount">金额 (USDT)</label>
                <input type="number" id="amount" placeholder="5-11" min="5" max="11" step="0.1" value="10">
            </div>

            <div class="warning-box">
                <strong>⚠️ 重要提示</strong>
                <ul style="margin: 10px 0 0 0; padding-left: 20px;">
                    <li>二维码有效期仅60秒，过期后会自动刷新</li>
                    <li>仅用于测试人脸验证问题</li>
                </ul>
            </div>

            <div class="buttons">
                <button id="testBtn" onclick="startTest()">🚀 开始测试</button>
                <button class="btn-back" onclick="window.location.href='/'">◀ 返回主页</button>
            </div>

            <div class="qr-area" id="qrArea">
                <p style="color: #888;">👆 点击"开始测试"触发手机验证</p>
            </div>
        </div>

        <script>
            let testing = false;
            let pollInterval = null;

            async function startTest() {
                if (testing) return;
                const symbol = document.getElementById('symbol').value.trim().toUpperCase();
                const amount = parseFloat(document.getElementById('amount').value);
                if (!symbol) { alert('请输入代币symbol'); return; }
                if (amount < 5 || amount > 11) { alert('金额必须在 5-11 USDT 之间'); return; }

                testing = true;
                document.getElementById('testBtn').disabled = true;
                document.getElementById('qrArea').innerHTML = '<div class="status-msg loading"><div class="loading-spinner"></div><p>⏳ 正在执行...</p></div>';

                try {
                    const response = await fetch('/api/test_phone_verify', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ symbol, amount })
                    });
                    const result = await response.json();

                    if (result.success && result.has_verification) {
                        showQR(result.timestamp);
                    } else if (result.success && !result.has_verification) {
                        document.getElementById('qrArea').innerHTML = '<div class="status-msg info"><p>✅ 买入成功，未触发手机验证</p></div>';
                    } else {
                        document.getElementById('qrArea').innerHTML = '<div class="status-msg error"><p>❌ ' + (result.error || '执行失败') + '</p></div>';
                    }
                } catch (error) {
                    document.getElementById('qrArea').innerHTML = '<div class="status-msg error"><p>❌ 请求失败: ' + error.message + '</p></div>';
                } finally {
                    testing = false;
                    document.getElementById('testBtn').disabled = false;
                }
            }

            function showQR(timestamp) {
                document.getElementById('qrArea').innerHTML = `
                    <div class="status-msg success"><p>✅ 已触发手机验证</p></div>
                    <img class="qr-img" id="qrImage" src="/api/get_phone_verify_qr?t=${timestamp}" alt="手机验证二维码">
                    <p style="color: #888; margin-top: 15px;">📱 请使用币安APP扫描上方二维码</p>
                `;
                // 自动刷新二维码
                let count = 0;
                setInterval(() => {
                    count++;
                    if (count < 5) {
                        const img = document.getElementById('qrImage');
                        if (img) img.src = '/api/get_phone_verify_qr?t=' + Date.now();
                    }
                }, 65000);
            }
        </script>
    </body>
    </html>
    """
    return html_content


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='币安QR登录服务 V2 - 带Token验证')
    parser.add_argument('--username', '-u', type=str, required=True, help='用户名')
    parser.add_argument('--port', '-p', type=int, default=5001, help='端口号（默认5001）')
    parser.add_argument('--host', type=str, default='0.0.0.0', help='监听地址（默认0.0.0.0）')

    args = parser.parse_args()

    qr_session['username'] = args.username

    print("="*70)
    print("🚀 币安QR登录服务启动 (带Token验证)")
    print("📅 版本: 2025-10-05-v2 (修复监听 + 调试日志)")
    print("="*70)
    print(f"👤 用户: {args.username}")
    print(f"🌐 监听: {args.host}:{args.port}")
    print("="*70)
    print()

    # 加载token状态
    load_token_status()

    # 验证token
    qr_session['token_valid'] = verify_token(args.username)
    qr_session['last_check_time'] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # 启动定时检查
    start_token_check_scheduler()

    # 不再自动启动QR扫码，等待用户手动点击
    if not qr_session['token_valid']:
        print("\n⚠️ Token已过期或不存在")
        print("💡 请访问网页并点击'开始扫码'按钮来刷新Token")
    else:
        print("\n✅ Token有效，服务已就绪")
        print(f"📅 上次扫码: {qr_session.get('last_scan_time', '未知')}")
        print(f"🔍 上次检查: {qr_session.get('last_check_time')}")

    # 启动Flask服务器 - 使用自定义启动方式，避免端口冲突时自动切换端口
    from werkzeug.serving import run_simple

    print(f"\n🌐 启动Flask服务器: {args.host}:{args.port}")
    print(f"📡 访问地址: http://{args.host if args.host != '0.0.0.0' else 'localhost'}:{args.port}")

    try:
        # use_reloader=False 防止重启，use_debugger=False 防止调试模式
        run_simple(args.host, args.port, app,
                   use_reloader=False,
                   use_debugger=False,
                   threaded=True)
    except OSError as e:
        if "Address already in use" in str(e) or "Only one usage" in str(e):
            print(f"\n❌ 错误: 端口 {args.port} 已被占用!")
            print(f"💡 请先停止占用端口的程序，或使用其他端口")
            sys.exit(1)
        else:
            raise
