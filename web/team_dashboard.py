# -*- coding: utf-8 -*-
"""
团队管理Web服务
提供团队长查看下级的Token状态和交易量的Web界面
"""
import sys
import os
from pathlib import Path

# 添加项目根目录到路径
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from flask import Flask, render_template, jsonify, request
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading
from datetime import datetime, date

logger = logging.getLogger(__name__)

# 创建Flask应用
app = Flask(__name__)
app.config['JSON_AS_ASCII'] = False  # 支持中文

# 全局管理器实例（由GUI传入）
team_manager = None
config_manager = None
user_manager = None
server_manager = None

def set_managers(tm, cm, um, sm):
    """设置管理器实例"""
    global team_manager, config_manager, user_manager, server_manager
    team_manager = tm
    config_manager = cm
    user_manager = um
    server_manager = sm
    logger.info("团队管理Web服务：管理器已设置")

@app.route('/')
def index():
    """首页 - 显示所有团队长"""
    try:
        all_leaders = team_manager.get_all_leaders()
        leaders_info = []

        for leader in sorted(all_leaders):
            stats = team_manager.get_stats(leader)
            leaders_info.append({
                'username': leader,
                'direct_subordinates': stats['direct_subordinates'],
                'total_subordinates': stats['total_subordinates']
            })

        return render_template('index.html', leaders=leaders_info)
    except Exception as e:
        logger.error(f"首页加载失败: {e}")
        return f"错误: {e}", 500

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

            # 获取QR扫码网址
            qr_url = None
            user_binding = config_manager.get_user_binding(sub)
            if user_binding:
                server_ip = user_binding.server_info.ip
                qr_url = f"http://{server_ip}:5001"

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
        logger.error(f"团队页面加载失败: {e}")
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
                # 复用token_check的逻辑
                result = verify_user_token(username)
                with lock:
                    results[username] = result
            except Exception as e:
                logger.error(f"检测{username}的token失败: {e}")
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
        logger.error(f"检测Token失败: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/query_volumes', methods=['POST'])
def query_volumes():
    """查询交易量（并发）"""
    try:
        data = request.get_json()
        usernames = data.get('usernames', [])
        date = data.get('date', datetime.now().strftime('%Y-%m-%d'))

        if not usernames:
            return jsonify({'success': False, 'error': '用户列表为空'})

        results = {}
        lock = threading.Lock()

        def query_single_volume(username):
            """查询单个用户的交易量"""
            try:
                # 复用volume_panel的逻辑
                result = query_user_volume(username, date)
                with lock:
                    results[username] = result
            except Exception as e:
                logger.error(f"查询{username}的交易量失败: {e}")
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
        logger.error(f"查询交易量失败: {e}")
        return jsonify({'success': False, 'error': str(e)})

def verify_user_token(username: str) -> dict:
    """验证用户token是否有效（复用token_check_panel的逻辑）"""
    try:
        # 读取用户headers文件
        headers_file = Path(f"account/new_account_headers_{username}.txt")
        if not headers_file.exists():
            return {'success': False, 'status': 'unknown', 'error': 'Headers文件不存在'}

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
                parts = line.split(':', 1)
                key = parts[0].strip()
                value = parts[1].strip() if len(parts) > 1 else ''

                if key.lower() == 'cookie':
                    # 解析cookie
                    cookie_parts = value.split(';')
                    for cookie_part in cookie_parts:
                        if '=' in cookie_part:
                            cookie_key, cookie_value = cookie_part.strip().split('=', 1)
                            cookies[cookie_key] = cookie_value
                else:
                    headers_dict[key] = value
            i += 1

        if not headers_dict:
            return {'success': False, 'status': 'unknown', 'error': 'Headers解析失败'}

        # 测试token有效性
        import requests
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
        logger.error(f"验证token异常: {e}")
        return {'success': False, 'status': 'unknown', 'error': str(e)}

def query_user_volume(username: str, date: str) -> dict:
    """查询用户交易量（复用volume_panel的逻辑）"""
    try:
        # 获取用户绑定信息
        user_binding = config_manager.get_user_binding(username)
        if not user_binding:
            return {"success": False, "error": "用户未绑定服务器"}

        # 获取最新的服务器信息
        current_server_info = None
        for server in config_manager.available_servers:
            if server.ip == user_binding.server_info.ip:
                current_server_info = server
                break

        if not current_server_info:
            return {"success": False, "error": "未找到服务器配置"}

        # 执行查询命令（Web交易）
        command = f'python3 web_trading_agent.py volume "{username}" {date}' if date else f'python3 web_trading_agent.py volume "{username}"'

        # 临时修改超时时间
        original_timeout = server_manager.command_timeout
        server_manager.command_timeout = 120

        try:
            success, output, error = server_manager.execute_command(
                current_server_info,
                command
            )
        finally:
            server_manager.command_timeout = original_timeout

        if success:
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
            return {"success": False, "error": f"命令执行失败: {error}"}

    except Exception as e:
        logger.error(f"查询交易量异常: {e}")
        return {"success": False, "error": str(e)}

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5001, debug=True)
