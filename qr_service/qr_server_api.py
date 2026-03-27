# -*- coding: utf-8 -*-
"""
币安二维码登录服务 - API版本
不使用浏览器，直接通过API获取二维码和监听登录状态
"""
import sys
import io
import os
import time
import uuid
import json
import argparse
from pathlib import Path

# Fix Windows console encoding
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

from flask import Flask, jsonify, render_template_string, request, render_template
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading
from datetime import date

# 项目根目录
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

app = Flask(__name__, template_folder=str(PROJECT_ROOT / 'web' / 'templates'))

# 导入团队管理器
from core.team_manager import TeamManager
team_manager = TeamManager()

# 导入配置管理器（用于查询用户绑定信息）
config_manager = None  # 由启动时设置

def set_config_manager(cm):
    """设置配置管理器"""
    global config_manager
    config_manager = cm

# 全局状态
qr_session = {
    'status': 'idle',  # idle, running, completed, failed
    'username': None,
    'session_id': None,
    'qr_code': None,  # 二维码URL
    'original_qr_code': None,  # 原始qrCode用于查询
    'random': None,
    'headers': None,
    'cookies': None,
    'error': None
}

# 基础headers模板
BASE_HEADERS = {
    "accept": "*/*",
    "accept-language": "zh-CN",
    "bnc-location": "",
    "bnc-time-zone": "Asia/Shanghai",
    "bnc-uuid": str(uuid.uuid4()),
    "clienttype": "web",
    "content-type": "application/json",
    "csrftoken": "d41d8cd98f00b204e9800998ecf8427e",
    "device-info": "eyJzY3JlZW5fcmVzb2x1dGlvbiI6IjE5MjAsMTA4MCIsImF2YWlsYWJsZV9zY3JlZW5fcmVzb2x1dGlvbiI6IjE5MjAsMTA0MCIsInN5c3RlbV92ZXJzaW9uIjoiV2luZG93cyAxMCIsImJyYW5kX21vZGVsIjoidW5rbm93biIsInN5c3RlbV9sYW5nIjoiemgtQ04iLCJ0aW1lem9uZSI6IkdNVCswODowMCIsInRpbWV6b25lT2Zmc2V0IjotNDgwLCJ1c2VyX2FnZW50IjoiTW96aWxsYS81LjAgKFdpbmRvd3MgTlQgMTAuMDsgV2luNjQ7IHg2NCkgQXBwbGVXZWJLaXQvNTM3LjM2IChLSFRNTCwgbGlrZSBHZWNrbykgQ2hyb21lLzEyMS4wLjYxNjcuODUgU2FmYXJpLzUzNy4zNiIsImxpc3RfcGx1Z2luIjoiUERGIFZpZXdlcixDaHJvbWUgUERGIFZpZXdlcixDaHJvbWl1bSBQREYgVmlld2VyLE1pY3Jvc29mdCBFZGdlIFBERiBWaWV3ZXIsV2ViS2l0IGJ1aWx0LWluIFBERiIsImNhbnZhc19jb2RlIjoiY2M0ZGVlZWIiLCJ3ZWJnbF92ZW5kb3IiOiJHb29nbGUgSW5jLiAoSW50ZWwpIiwid2ViZ2xfcmVuZGVyZXIiOiJBTkdMRSIsImF1ZGlvIjoiNDMxLjM0OTMzODUzMTQ5NDE0IiwicGxhdGZvcm0iOiJXaW4zMiIsIndlYl90aW1lem9uZSI6IkFzaWEvU2hhbmdoYWkiLCJkZXZpY2VfbmFtZSI6IkNocm9tZSBWMTIxLjAuNjE2Ny44NSAoV2luZG93cykiLCJmaW5nZXJwcmludCI6IjgxZDUzYTU0NjQ5NWIxODE1YzFhZjQ1MWFjN2I2Njc0IiwiZGV2aWNlX2lkIjoiIiwicmVsYXRlZF9kZXZpY2VfaWRzIjoiIn0=",
    "lang": "zh-CN",
    "sec-ch-ua": "\"Chromium\";v=\"121\", \"Not?A_Brand\";v=\"24\"",
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": "\"Windows\"",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-origin",
    "x-passthrough-token": "",
    "x-trace-id": str(uuid.uuid4()),
    "x-ui-request-trace": str(uuid.uuid4())
}

def get_session_id():
    """获取sessionId - 步骤1: 预检查"""
    try:
        url = "https://accounts.binance.com/bapi/accounts/v1/public/account/security/request/precheck"
        headers = BASE_HEADERS.copy()
        headers["x-trace-id"] = str(uuid.uuid4())
        headers["x-ui-request-trace"] = headers["x-trace-id"]

        payload = {"bizType": "qrcode_login"}

        response = requests.post(url, headers=headers, json=payload, timeout=10)
        result = response.json()

        if result.get('success'):
            session_id = result['data']['sessionId']
            print(f"✅ 获取sessionId成功: {session_id}")
            return session_id
        else:
            print(f"❌ 获取sessionId失败: {result}")
            return None
    except Exception as e:
        print(f"❌ 获取sessionId异常: {e}")
        return None

def get_qr_code(session_id):
    """获取二维码 - 步骤2: 获取QR码"""
    try:
        url = "https://accounts.binance.com/bapi/accounts/v2/public/qrcode/login/get"
        headers = BASE_HEADERS.copy()
        headers["x-trace-id"] = str(uuid.uuid4())
        headers["x-ui-request-trace"] = headers["x-trace-id"]

        payload = {
            "random": str(uuid.uuid4()),
            "sessionId": session_id
        }

        response = requests.post(url, headers=headers, json=payload, timeout=10)
        result = response.json()

        if result.get('success'):
            qr_url = result['data']['qrCode']
            original_qr = result['data']['originalQrCode']
            print(f"✅ 获取二维码成功")
            print(f"   二维码URL: {qr_url}")
            print(f"   原始码: {original_qr}")
            return qr_url, original_qr, payload['random']
        else:
            print(f"❌ 获取二维码失败: {result}")
            return None, None, None
    except Exception as e:
        print(f"❌ 获取二维码异常: {e}")
        return None, None, None

def query_qr_status(session_id, qr_code, random_id):
    """查询二维码扫码状态 - 步骤3: 轮询状态"""
    try:
        url = "https://accounts.binance.com/bapi/accounts/v1/public/qrcode/login/query"
        headers = BASE_HEADERS.copy()
        headers["x-trace-id"] = str(uuid.uuid4())
        headers["x-ui-request-trace"] = headers["x-trace-id"]

        payload = {
            "qrCode": qr_code,
            "random": random_id,
            "sessionId": session_id
        }

        response = requests.post(url, headers=headers, json=payload, timeout=10)
        result = response.json()

        if result.get('success'):
            status = result['data']['status']
            code = result['data'].get('code')
            bnc_location = result['data'].get('bncLocation')

            # 获取cookies
            cookies = response.cookies.get_dict()

            return status, code, bnc_location, cookies, headers
        else:
            print(f"⚠️ 查询状态失败: {result}")
            return None, None, None, None, None
    except Exception as e:
        print(f"❌ 查询状态异常: {e}")
        return None, None, None, None, None

def check_result(session_id):
    """检查登录结果 - 步骤4: 确认登录"""
    try:
        url = "https://accounts.binance.com/bapi/accounts/v1/public/account/security/check/result"
        headers = BASE_HEADERS.copy()
        headers["x-trace-id"] = str(uuid.uuid4())
        headers["x-ui-request-trace"] = headers["x-trace-id"]

        payload = {
            "sessionId": session_id,
            "validateCodeType": "random"
        }

        response = requests.post(url, headers=headers, json=payload, timeout=10)
        result = response.json()

        if result.get('success'):
            print(f"✅ 登录检查成功")
            # 获取最终的cookies
            cookies = response.cookies.get_dict()
            return True, cookies, headers
        else:
            print(f"⚠️ 登录检查失败: {result}")
            return False, None, None
    except Exception as e:
        print(f"❌ 登录检查异常: {e}")
        return False, None, None

def format_headers_file(headers_dict, cookies_dict):
    """格式化为headers.txt文件内容"""
    lines = []

    # 添加常见的HTTP头
    lines.append(":authority:")
    lines.append("www.binance.com")
    lines.append(":method:")
    lines.append("POST")
    lines.append(":path:")
    lines.append("/bapi/accounts/v1/public/authcenter/auth")
    lines.append(":scheme:")
    lines.append("https")

    # 处理Cookie
    cookie_str = '; '.join([f"{k}={v}" for k, v in cookies_dict.items()])

    # 添加headers
    lines.append("Cookie:")
    lines.append(cookie_str)

    for key in ['csrftoken', 'device-info', 'lang', 'clienttype', 'bnc-uuid']:
        if key in headers_dict:
            lines.append(f"{key.title()}:")
            lines.append(headers_dict[key])

    return '\n'.join(lines)

def save_headers_to_file(username, headers_dict, cookies_dict):
    """保存headers到文件"""
    try:
        content = format_headers_file(headers_dict, cookies_dict)

        # 保存到account目录
        account_dir = PROJECT_ROOT / "account"
        account_dir.mkdir(exist_ok=True)

        output_file = account_dir / f"new_account_headers_{username}.txt"

        with open(output_file, 'w', encoding='utf-8') as f:
            f.write(content)

        print(f"✅ Headers已保存: {output_file}")
        return True
    except Exception as e:
        print(f"❌ 保存Headers失败: {e}")
        return False

# HTML模板
HTML_TEMPLATE = """
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>币安扫码登录 - {{ username }}</title>
    <style>
        body {
            font-family: Arial, sans-serif;
            display: flex;
            justify-content: center;
            align-items: center;
            min-height: 100vh;
            margin: 0;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        }
        .container {
            background: white;
            border-radius: 20px;
            padding: 40px;
            box-shadow: 0 10px 40px rgba(0,0,0,0.2);
            text-align: center;
            max-width: 400px;
        }
        h1 {
            color: #333;
            margin-bottom: 10px;
        }
        .username {
            color: #667eea;
            font-size: 24px;
            margin-bottom: 20px;
        }
        .qr-container {
            margin: 30px 0;
            padding: 20px;
            background: #f5f5f5;
            border-radius: 10px;
        }
        .qr-code {
            max-width: 280px;
            height: auto;
            margin: 0 auto;
        }
        .status {
            font-size: 18px;
            margin: 20px 0;
            padding: 15px;
            border-radius: 8px;
        }
        .status.waiting {
            background: #fff3cd;
            color: #856404;
        }
        .status.scanned {
            background: #d1ecf1;
            color: #0c5460;
        }
        .status.success {
            background: #d4edda;
            color: #155724;
        }
        .status.error {
            background: #f8d7da;
            color: #721c24;
        }
        .refresh-btn {
            background: #667eea;
            color: white;
            border: none;
            padding: 12px 30px;
            border-radius: 8px;
            font-size: 16px;
            cursor: pointer;
            margin-top: 20px;
        }
        .refresh-btn:hover {
            background: #5568d3;
        }
        .tips {
            color: #666;
            font-size: 14px;
            margin-top: 20px;
            line-height: 1.6;
        }
    </style>
</head>
<body>
    <div class="container">
        <h1>📱 币安扫码登录</h1>
        <div class="username">{{ username }}</div>

        <div class="qr-container" id="qrContainer">
            <p>正在加载二维码...</p>
        </div>

        <div class="status waiting" id="status">
            等待扫码...
        </div>

        <button class="refresh-btn" onclick="refreshQR()" id="refreshBtn">
            🔄 刷新二维码
        </button>

        {% if is_leader %}
        <button class="refresh-btn" onclick="window.location.href='/team/{{ username }}'" style="background: #28a745; margin-left: 10px;">
            👥 团队管理
        </button>
        {% endif %}

        <div class="tips">
            <p>1. 打开币安APP</p>
            <p>2. 扫描上方二维码</p>
            <p>3. 在APP上确认登录</p>
            <p style="color: #999; font-size: 12px; margin-top: 15px;">
                页面每3秒自动检查状态
            </p>
        </div>
    </div>

    <script>
        let checkInterval;

        function updateQR() {
            fetch('/api/qr_url')
                .then(r => r.json())
                .then(data => {
                    if (data.qr_url) {
                        document.getElementById('qrContainer').innerHTML =
                            `<img src="${data.qr_url}" class="qr-code" alt="QR Code">`;
                    }
                });
        }

        function checkStatus() {
            fetch('/api/status')
                .then(r => r.json())
                .then(data => {
                    const statusEl = document.getElementById('status');

                    if (data.status === 'completed') {
                        statusEl.className = 'status success';
                        statusEl.textContent = '✅ 登录成功！Headers已保存';
                        clearInterval(checkInterval);
                        document.getElementById('refreshBtn').disabled = true;
                    } else if (data.status === 'scanned') {
                        statusEl.className = 'status scanned';
                        statusEl.textContent = '👀 已扫码，请在APP上确认...';
                    } else if (data.status === 'expired') {
                        statusEl.className = 'status error';
                        statusEl.textContent = '⏰ 二维码已过期，请刷新';
                        clearInterval(checkInterval);
                    } else if (data.error) {
                        statusEl.className = 'status error';
                        statusEl.textContent = '❌ ' + data.error;
                    }
                });
        }

        function refreshQR() {
            document.getElementById('status').className = 'status waiting';
            document.getElementById('status').textContent = '正在刷新二维码...';

            fetch('/api/refresh')
                .then(r => r.json())
                .then(data => {
                    if (data.success) {
                        updateQR();
                        document.getElementById('status').textContent = '等待扫码...';
                        if (checkInterval) clearInterval(checkInterval);
                        checkInterval = setInterval(checkStatus, 3000);
                    }
                });
        }

        // 初始化
        updateQR();
        checkInterval = setInterval(checkStatus, 3000);
    </script>
</body>
</html>
"""

@app.route('/')
def index():
    """主页"""
    username = qr_session['username']
    is_leader = team_manager.is_leader(username) if username else False
    return render_template_string(HTML_TEMPLATE, username=username, is_leader=is_leader)

@app.route('/api/qr_url')
def get_qr_url():
    """获取二维码URL"""
    return jsonify({
        'qr_url': qr_session.get('qr_code'),
        'status': qr_session.get('status')
    })

@app.route('/api/status')
def get_status():
    """获取状态"""
    return jsonify({
        'status': qr_session.get('status'),
        'error': qr_session.get('error'),
        'username': qr_session.get('username')
    })

@app.route('/api/refresh')
def refresh_qr():
    """刷新二维码"""
    try:
        # 重新获取QR码
        qr_url, original_qr, random_id = get_qr_code(qr_session['session_id'])
        if qr_url:
            qr_session['qr_code'] = qr_url
            qr_session['original_qr_code'] = original_qr
            qr_session['random'] = random_id
            qr_session['status'] = 'running'
            return jsonify({'success': True})
        else:
            return jsonify({'success': False, 'error': '刷新失败'})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

def start_qr_login(username):
    """启动QR登录流程（后台线程）"""
    import threading

    def login_thread():
        global qr_session

        print(f"\n{'='*70}")
        print(f"🚀 为用户 [{username}] 启动QR登录服务（API版本）...")
        print(f"{'='*70}\n")

        # 步骤1: 获取sessionId
        session_id = get_session_id()
        if not session_id:
            qr_session['status'] = 'failed'
            qr_session['error'] = '获取sessionId失败'
            return

        qr_session['session_id'] = session_id
        qr_session['username'] = username

        # 步骤2: 获取二维码
        qr_url, original_qr, random_id = get_qr_code(session_id)
        if not qr_url:
            qr_session['status'] = 'failed'
            qr_session['error'] = '获取二维码失败'
            return

        qr_session['qr_code'] = qr_url
        qr_session['original_qr_code'] = original_qr
        qr_session['random'] = random_id
        qr_session['status'] = 'running'

        print(f"\n{'='*70}")
        print(f"📱 [{username}] 二维码已准备好")
        print(f"📍 访问地址: http://服务器IP:5000")
        print(f"{'='*70}\n")

        # 步骤3: 轮询扫码状态
        max_wait = 300  # 5分钟
        start_time = time.time()
        last_status = None

        while time.time() - start_time < max_wait:
            status, code, bnc_location, cookies, headers = query_qr_status(
                session_id, original_qr, random_id
            )

            if status != last_status:
                if status == 'EXPIRED':
                    print(f"\n⏰ [{username}] 二维码已过期")
                    qr_session['status'] = 'expired'
                    break
                elif status == 'SCAN':
                    print(f"\n👀 [{username}] 用户已扫码，等待确认...")
                    qr_session['status'] = 'scanned'
                elif status == 'CONFIRM':
                    print(f"\n🎉 [{username}] 用户已确认！")
                    print(f"   Code: {code}")
                    print(f"   Location: {bnc_location}")

                    # 步骤4: 检查登录结果
                    success, final_cookies, final_headers = check_result(session_id)

                    if success:
                        # 合并cookies
                        all_cookies = {**cookies, **final_cookies} if final_cookies else cookies

                        # 保存headers
                        if save_headers_to_file(username, final_headers or headers, all_cookies):
                            qr_session['status'] = 'completed'
                            qr_session['headers'] = final_headers or headers
                            qr_session['cookies'] = all_cookies
                            print(f"\n✅✅✅ [{username}] 登录成功，Headers已保存！")
                        else:
                            qr_session['status'] = 'failed'
                            qr_session['error'] = '保存Headers失败'
                    break

                last_status = status

            time.sleep(3)  # 每3秒查询一次

        if qr_session['status'] == 'running':
            print(f"\n⏰ [{username}] 登录超时")
            qr_session['status'] = 'failed'
            qr_session['error'] = '登录超时'

    thread = threading.Thread(target=login_thread, daemon=True)
    thread.start()

# ==================== 团队管理路由 ====================

@app.route('/team/<leader_username>')
def team_dashboard(leader_username):
    """团队管理页面"""
    try:
        # 检查是否是团队长
        if not team_manager.is_leader(leader_username):
            return "该用户不是团队长", 404

        # 获取团队长信息
        member = team_manager.get_member(leader_username)
        is_super = member.is_super_leader if member else False

        # 获取下级列表（超级团队长自动获取所有层级）
        subordinates = team_manager.get_subordinates(leader_username)
        stats = team_manager.get_stats(leader_username)

        # 获取下级的详细信息
        subordinates_info = []
        for sub in subordinates:
            is_leader = team_manager.is_leader(sub)

            # 获取QR扫码网址（需要config_manager）
            qr_url = None
            if config_manager:
                try:
                    user_binding = config_manager.get_user_binding(sub)
                    if user_binding:
                        server_ip = user_binding.server_info.ip
                        qr_url = f"http://{server_ip}:5001"
                except:
                    pass

            subordinates_info.append({
                'username': sub,
                'is_leader': is_leader,
                'qr_url': qr_url
            })

        return render_template('team.html',
                             leader_username=leader_username,
                             subordinates=subordinates_info,
                             stats=stats,
                             is_super_leader=is_super,
                             today=date.today().isoformat())
    except Exception as e:
        print(f"团队页面加载失败: {e}")
        return f"错误: {e}", 500

@app.route('/api/check_tokens', methods=['POST'])
def check_tokens():
    """检测Token状态（并发）"""
    try:
        data = request.get_json()
        usernames = data.get('usernames', [])

        if not usernames:
            return jsonify({'success': False, 'error': '用户列表为空'})

        results = {}
        lock = threading.Lock()

        def check_single_token(username):
            """检测单个用户的token"""
            try:
                result = verify_user_token(username)
                with lock:
                    results[username] = result
            except Exception as e:
                print(f"检测{username}的token失败: {e}")
                with lock:
                    results[username] = {'success': False, 'status': 'unknown', 'error': str(e)}

        # 并发检测（最多10个并发）
        max_workers = min(10, len(usernames))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [executor.submit(check_single_token, username) for username in usernames]
            for future in as_completed(futures):
                pass  # 结果已在回调中处理

        return jsonify({'success': True, 'results': results})

    except Exception as e:
        print(f"检测Token失败: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/query_volumes', methods=['POST'])
def query_volumes():
    """查询交易量（并发）"""
    try:
        data = request.get_json()
        usernames = data.get('usernames', [])
        query_date = data.get('date', date.today().strftime('%Y-%m-%d'))

        if not usernames:
            return jsonify({'success': False, 'error': '用户列表为空'})

        results = {}
        lock = threading.Lock()

        def query_single_volume(username):
            """查询单个用户的交易量"""
            try:
                result = query_user_volume(username, query_date)
                with lock:
                    results[username] = result
            except Exception as e:
                print(f"查询{username}的交易量失败: {e}")
                with lock:
                    results[username] = {'success': False, 'error': str(e)}

        # 并发查询（最多10个并发）
        max_workers = min(10, len(usernames))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [executor.submit(query_single_volume, username) for username in usernames]
            for future in as_completed(futures):
                pass  # 结果已在回调中处理

        return jsonify({'success': True, 'results': results})

    except Exception as e:
        print(f"查询交易量失败: {e}")
        return jsonify({'success': False, 'error': str(e)})

def verify_user_token(username: str) -> dict:
    """验证用户token是否有效"""
    try:
        # 读取用户headers文件
        headers_file = Path(PROJECT_ROOT / f"account/new_account_headers_{username}.txt")
        if not headers_file.exists():
            return {'success': False, 'status': 'unknown', 'error': 'Headers文件不存在'}

        with open(headers_file, 'r', encoding='utf-8') as f:
            content = f.read()

        # 解析headers
        headers_dict = {}
        lines = content.strip().split('\n')

        i = 0
        while i < len(lines):
            line = lines[i].strip()
            if line and ':' in line and not line.startswith(':'):
                parts = line.split(':', 1)
                key = parts[0].strip()
                value = parts[1].strip() if len(parts) > 1 else ''

                if key.lower() != 'cookie':
                    headers_dict[key] = value
            i += 1

        if not headers_dict:
            return {'success': False, 'status': 'unknown', 'error': 'Headers解析失败'}

        # 测试token有效性
        test_url = "https://www.binance.com/bapi/asset/v1/private/asset-service/wallet/balance"
        payload = {"needBalanceDetail": True}

        response = requests.post(
            test_url,
            headers=headers_dict,
            json=payload,
            timeout=10
        )

        if response.status_code == 200:
            data = response.json()
            if data.get('code') == '000000':
                return {'success': True, 'status': 'ok', 'message': 'Token有效'}
            else:
                return {'success': False, 'status': 'expired', 'error': f"Token无效: {data.get('message', '未知错误')}"}
        elif response.status_code == 401:
            return {'success': False, 'status': 'expired', 'error': 'Token已过期(401)'}
        else:
            return {'success': False, 'status': 'unknown', 'error': f'HTTP {response.status_code}'}

    except Exception as e:
        print(f"验证token异常: {e}")
        return {'success': False, 'status': 'unknown', 'error': str(e)}

def query_user_volume(username: str, query_date: str) -> dict:
    """查询用户交易量（Web交易）"""
    try:
        # 在服务器上，直接执行本地命令
        import subprocess

        command = f'python3 web_trading_agent.py volume "{username}" {query_date}' if query_date else f'python3 web_trading_agent.py volume "{username}"'

        result = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=120,
            cwd=str(PROJECT_ROOT)
        )

        if result.returncode == 0:
            output = result.stdout
            try:
                import json
                # 查找输出中的JSON部分
                lines = output.strip().split('\n')
                result_line = None

                for line in lines:
                    if '交易量查询结果:' in line:
                        result_line = line.split('交易量查询结果:', 1)[1].strip()
                        break

                if result_line:
                    try:
                        result_data = json.loads(result_line)
                    except json.JSONDecodeError:
                        try:
                            result_data = eval(result_line)
                        except:
                            return {"success": False, "error": "结果解析失败"}

                    return result_data
                else:
                    return {"success": False, "error": "未找到查询结果"}

            except Exception as e:
                return {"success": False, "error": f"解析结果失败: {str(e)}"}
        else:
            return {"success": False, "error": f"命令执行失败: {result.stderr}"}

    except Exception as e:
        print(f"查询交易量异常: {e}")
        return {"success": False, "error": str(e)}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='币安QR登录服务（API版本）')
    parser.add_argument('--username', required=True, help='用户名')
    parser.add_argument('--port', type=int, default=5000, help='端口号')

    args = parser.parse_args()

    # 启动登录流程
    start_qr_login(args.username)

    # 启动Flask服务
    app.run(host='0.0.0.0', port=args.port, debug=False)
