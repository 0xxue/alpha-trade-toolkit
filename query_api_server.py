# -*- coding: utf-8 -*-
"""
交易查询API服务
部署在币多多3服务器上，提供Token检测和交易量查询接口
"""
import json
import os
import re
from datetime import datetime
from flask import Flask, request, jsonify, render_template_string
import paramiko
from concurrent.futures import ThreadPoolExecutor, as_completed
import logging

# 配置日志
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.config['JSON_AS_ASCII'] = False

# 配置文件路径
CONFIG_DIR = "config"
SERVER_BINDINGS_FILE = os.path.join(CONFIG_DIR, "server_bindings.json")
DEPLOYMENT_MODE_FILE = os.path.join(CONFIG_DIR, "deployment_mode.json")
USER_NOTES_FILE = os.path.join(CONFIG_DIR, "user_notes.json")

# 全局配置缓存
_server_bindings = None
_deployment_modes = None
_user_notes = None


# ============ Dashboard HTML 模板 ============
DASHBOARD_HTML = '''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>币多多管理后台</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <style>
        body {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
            padding: 20px 0;
        }
        .card {
            border: none;
            border-radius: 15px;
            box-shadow: 0 10px 30px rgba(0,0,0,0.2);
            margin-bottom: 20px;
        }
        .btn-primary {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            border: none;
        }
        .btn-success {
            background: linear-gradient(135deg, #56ab2f 0%, #a8e063 100%);
            border: none;
        }
        .status-valid { color: #28a745; font-weight: bold; }
        .status-expired { color: #dc3545; font-weight: bold; }
        .status-unknown { color: #ffc107; font-weight: bold; }
        .header-card {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
        }
        .loading { display: none; }
        .table th { background: #f8f9fa; position: sticky; top: 0; }
        .note-input {
            border: 1px solid #dee2e6;
            border-radius: 4px;
            padding: 2px 6px;
            width: 120px;
        }
        .note-input:focus {
            border-color: #667eea;
            outline: none;
        }
        .table-container {
            max-height: 600px;
            overflow-y: auto;
        }
    </style>
</head>
<body>
    <div class="container">
        <div class="card header-card">
            <div class="card-body">
                <h2>币多多管理后台</h2>
                <p class="mb-0">Token检测 | 交易量查询 | 用户管理</p>
            </div>
        </div>

        <div class="card">
            <div class="card-body">
                <div class="row g-3 align-items-end">
                    <div class="col-md-2">
                        <label class="form-label">查询日期</label>
                        <input type="date" class="form-control" id="queryDate">
                    </div>
                    <div class="col-md-2">
                        <button class="btn btn-primary w-100" onclick="checkTokens()">
                            检测Token
                        </button>
                    </div>
                    <div class="col-md-2">
                        <button class="btn btn-success w-100" onclick="queryVolumes()">
                            查询交易量
                        </button>
                    </div>
                    <div class="col-md-2">
                        <button class="btn btn-info w-100 text-white" onclick="showAddUserModal()">
                            添加用户
                        </button>
                    </div>
                    <div class="col-md-2">
                        <button class="btn btn-secondary w-100" onclick="refreshData()">
                            刷新
                        </button>
                    </div>
                    <div class="col-md-2">
                        <small class="text-muted">每批最多5个用户</small>
                    </div>
                </div>
                <div class="loading mt-3" id="loading">
                    <div class="d-flex align-items-center">
                        <div class="spinner-border text-primary me-2" role="status"></div>
                        <span id="loadingText">处理中...</span>
                    </div>
                    <div class="progress mt-2" style="height: 20px;">
                        <div class="progress-bar" id="progressBar" style="width: 0%">0%</div>
                    </div>
                </div>
            </div>
        </div>

        <div class="card">
            <div class="card-body">
                <div class="d-flex justify-content-between align-items-center mb-3">
                    <h5 class="mb-0">
                        用户列表
                        <span class="badge bg-primary" id="totalCount">0</span>
                    </h5>
                    <div>
                        <span class="text-success fw-bold">总交易量: </span>
                        <span class="badge bg-success fs-6" id="totalVolume">0.00</span> USDT
                    </div>
                </div>
                <div class="table-container">
                    <table class="table table-hover table-sm">
                        <thead>
                            <tr>
                                <th style="width:40px"><input type="checkbox" id="selectAll" onchange="toggleSelectAll()" checked></th>
                                <th>用户名</th>
                                <th>备注</th>
                                <th>服务器IP</th>
                                <th>模式</th>
                                <th>Token状态</th>
                                <th>交易量(USDT)</th>
                                <th style="width:60px">操作</th>
                            </tr>
                        </thead>
                        <tbody id="userTable"></tbody>
                    </table>
                </div>
            </div>
        </div>
    </div>

    <!-- 添加用户弹窗 -->
    <div class="modal fade" id="addUserModal" tabindex="-1">
        <div class="modal-dialog">
            <div class="modal-content">
                <div class="modal-header">
                    <h5 class="modal-title">添加用户</h5>
                    <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
                </div>
                <div class="modal-body">
                    <div class="mb-3">
                        <label class="form-label">用户名</label>
                        <input type="text" class="form-control" id="newUsername" placeholder="如: 币多多14">
                    </div>
                    <div class="mb-3">
                        <label class="form-label">服务器IP</label>
                        <input type="text" class="form-control" id="newServerIP" placeholder="如: 43.134.xxx.xxx">
                    </div>
                    <div class="mb-3">
                        <label class="form-label">备注（可选）</label>
                        <input type="text" class="form-control" id="newNote" placeholder="如: 张三">
                    </div>
                </div>
                <div class="modal-footer">
                    <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">取消</button>
                    <button type="button" class="btn btn-primary" onclick="addUser()">添加</button>
                </div>
            </div>
        </div>
    </div>

    <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js"></script>
    <script>
        let users = [];
        let notes = {};
        let addUserModal;

        document.addEventListener('DOMContentLoaded', function() {
            // 设置今天日期
            document.getElementById('queryDate').value = new Date().toISOString().split('T')[0];
            // 初始化弹窗
            addUserModal = new bootstrap.Modal(document.getElementById('addUserModal'));
            // 加载数据
            loadData();
        });

        async function loadData() {
            await Promise.all([loadUsers(), loadNotes()]);
            renderTable();
        }

        async function loadUsers() {
            try {
                const response = await fetch('/api/users');
                const data = await response.json();
                if (data.success) {
                    users = data.users;
                    document.getElementById('totalCount').textContent = users.length;
                }
            } catch (e) {
                console.error('加载用户失败:', e);
            }
        }

        async function loadNotes() {
            try {
                const response = await fetch('/api/notes');
                const data = await response.json();
                if (data.success) {
                    notes = data.notes || {};
                }
            } catch (e) {
                console.error('加载备注失败:', e);
            }
        }

        function renderTable() {
            const tbody = document.getElementById('userTable');
            tbody.innerHTML = users.map(user => `
                <tr data-username="${user.username}">
                    <td><input type="checkbox" class="user-cb" value="${user.username}" checked></td>
                    <td><strong>${user.username}</strong></td>
                    <td>
                        <input type="text" class="note-input"
                               value="${notes[user.username] || ''}"
                               placeholder="添加备注"
                               onchange="saveNote('${user.username}', this.value)">
                    </td>
                    <td><a href="http://${user.server_ip}:5003" target="_blank">${user.server_ip}</a></td>
                    <td><span class="badge ${user.mode === 'web' ? 'bg-info' : 'bg-secondary'}">${user.mode}</span></td>
                    <td class="token-status">-</td>
                    <td class="volume-data">-</td>
                    <td><button class="btn btn-sm btn-outline-danger" onclick="deleteUser('${user.username}')">删除</button></td>
                </tr>
            `).join('');
        }

        function toggleSelectAll() {
            const checked = document.getElementById('selectAll').checked;
            document.querySelectorAll('.user-cb').forEach(cb => cb.checked = checked);
        }

        function getSelectedUsers() {
            return Array.from(document.querySelectorAll('.user-cb:checked')).map(cb => cb.value);
        }

        function showLoading(text) {
            document.getElementById('loading').style.display = 'block';
            document.getElementById('loadingText').textContent = text;
            updateProgress(0, 1);
        }

        function hideLoading() {
            document.getElementById('loading').style.display = 'none';
        }

        function updateProgress(current, total) {
            const pct = Math.round((current / total) * 100);
            document.getElementById('progressBar').style.width = pct + '%';
            document.getElementById('progressBar').textContent = `${current}/${total}`;
        }

        async function saveNote(username, note) {
            try {
                await fetch('/api/notes', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({username, note})
                });
                notes[username] = note;
            } catch (e) {
                console.error('保存备注失败:', e);
            }
        }

        async function deleteUser(username) {
            if (!confirm(`确定要删除用户 "${username}" 吗？`)) {
                return;
            }
            try {
                const response = await fetch('/api/users/delete', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({username})
                });
                const data = await response.json();
                if (data.success) {
                    alert('删除成功');
                    loadData();
                } else {
                    alert('删除失败: ' + data.error);
                }
            } catch (e) {
                console.error('删除用户失败:', e);
                alert('删除失败');
            }
        }

        async function checkTokens() {
            const selected = getSelectedUsers();
            if (selected.length === 0) {
                alert('请选择用户');
                return;
            }

            showLoading('正在检测Token...');
            const batchSize = 5;
            let completed = 0;

            for (let i = 0; i < selected.length; i += batchSize) {
                const batch = selected.slice(i, i + batchSize);
                const usersParam = batch.join(',');

                try {
                    const response = await fetch(`/api/token/check?users=${encodeURIComponent(usersParam)}`);
                    const data = await response.json();

                    if (data.success) {
                        for (const [username, result] of Object.entries(data.results)) {
                            const row = document.querySelector(`tr[data-username="${username}"]`);
                            if (row) {
                                const cell = row.querySelector('.token-status');
                                if (result.status === 'valid') {
                                    cell.innerHTML = '<span class="status-valid">✓ 有效</span>';
                                } else if (result.status === 'expired') {
                                    cell.innerHTML = '<span class="status-expired">✗ 过期</span>';
                                } else {
                                    cell.innerHTML = '<span class="status-unknown">? 未知</span>';
                                }
                            }
                        }
                    }
                } catch (e) {
                    console.error('检测失败:', e);
                }

                completed += batch.length;
                updateProgress(completed, selected.length);
            }

            hideLoading();
        }

        async function queryVolumes() {
            const selected = getSelectedUsers();
            if (selected.length === 0) {
                alert('请选择用户');
                return;
            }

            const date = document.getElementById('queryDate').value;
            if (!date) {
                alert('请选择日期');
                return;
            }

            showLoading('正在查询交易量...');
            const batchSize = 5;
            let completed = 0;
            let totalVolume = 0;

            // 先清空之前的数据
            document.querySelectorAll('.volume-data').forEach(cell => cell.textContent = '-');

            for (let i = 0; i < selected.length; i += batchSize) {
                const batch = selected.slice(i, i + batchSize);
                const usersParam = batch.join(',');

                try {
                    const response = await fetch(`/api/volume?users=${encodeURIComponent(usersParam)}&date=${date}`);
                    const data = await response.json();

                    if (data.success) {
                        for (const [username, result] of Object.entries(data.results)) {
                            const row = document.querySelector(`tr[data-username="${username}"]`);
                            if (row) {
                                const cell = row.querySelector('.volume-data');
                                if (result.success) {
                                    const vol = result.volume?.total_buy_volume || 0;
                                    totalVolume += vol;
                                    cell.innerHTML = `<span class="text-success fw-bold">${vol.toFixed(2)}</span>`;
                                } else {
                                    cell.innerHTML = `<span class="text-danger">失败</span>`;
                                }
                            }
                        }
                    }
                } catch (e) {
                    console.error('查询失败:', e);
                }

                completed += batch.length;
                updateProgress(completed, selected.length);
            }

            document.getElementById('totalVolume').textContent = totalVolume.toFixed(2);
            hideLoading();
        }

        function showAddUserModal() {
            document.getElementById('newUsername').value = '';
            document.getElementById('newServerIP').value = '';
            document.getElementById('newNote').value = '';
            addUserModal.show();
        }

        async function addUser() {
            const username = document.getElementById('newUsername').value.trim();
            const serverIP = document.getElementById('newServerIP').value.trim();
            const note = document.getElementById('newNote').value.trim();

            if (!username || !serverIP) {
                alert('请填写用户名和服务器IP');
                return;
            }

            try {
                const response = await fetch('/api/users/add', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({username, server_ip: serverIP, note})
                });
                const data = await response.json();

                if (data.success) {
                    alert('添加成功');
                    addUserModal.hide();
                    refreshData();
                } else {
                    alert('添加失败: ' + data.error);
                }
            } catch (e) {
                alert('添加失败: ' + e.message);
            }
        }

        async function refreshData() {
            // 清除缓存
            await fetch('/api/refresh');
            await loadData();
        }
    </script>
</body>
</html>
'''


# ============ 配置加载函数 ============
def load_server_bindings(force_reload=False):
    """加载用户-服务器绑定配置"""
    global _server_bindings
    if _server_bindings is None or force_reload:
        try:
            with open(SERVER_BINDINGS_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
                _server_bindings = data.get('bindings', {})
        except Exception as e:
            logger.error(f"加载服务器绑定配置失败: {e}")
            _server_bindings = {}
    return _server_bindings


def load_deployment_modes(force_reload=False):
    """加载用户部署模式配置"""
    global _deployment_modes
    if _deployment_modes is None or force_reload:
        try:
            with open(DEPLOYMENT_MODE_FILE, 'r', encoding='utf-8') as f:
                _deployment_modes = json.load(f)
        except Exception as e:
            logger.error(f"加载部署模式配置失败: {e}")
            _deployment_modes = {}
    return _deployment_modes


def load_user_notes(force_reload=False):
    """加载用户备注"""
    global _user_notes
    if _user_notes is None or force_reload:
        try:
            if os.path.exists(USER_NOTES_FILE):
                with open(USER_NOTES_FILE, 'r', encoding='utf-8') as f:
                    _user_notes = json.load(f)
            else:
                _user_notes = {}
        except Exception as e:
            logger.error(f"加载用户备注失败: {e}")
            _user_notes = {}
    return _user_notes


def save_user_notes():
    """保存用户备注"""
    global _user_notes
    try:
        with open(USER_NOTES_FILE, 'w', encoding='utf-8') as f:
            json.dump(_user_notes, f, ensure_ascii=False, indent=2)
        return True
    except Exception as e:
        logger.error(f"保存用户备注失败: {e}")
        return False


def get_user_info(username):
    """获取用户的服务器信息和部署模式"""
    bindings = load_server_bindings()
    modes = load_deployment_modes()

    if username not in bindings:
        return None, None

    server_info = bindings[username]
    # 默认是api模式，如果在deployment_mode里有配置则使用配置的模式
    mode = modes.get(username, {}).get('mode', 'api')

    return server_info, mode


def parse_users_param(users_param):
    """
    解析用户名参数
    支持格式：
    - 币多多1
    - 币多多1,币多多2
    - 币多多1,2,5 -> 币多多1, 币多多2, 币多多5
    - 币多多1-5 -> 币多多1到币多多5
    """
    if not users_param:
        return []

    users = []
    parts = users_param.split(',')

    for part in parts:
        part = part.strip()
        if not part:
            continue

        # 检查是否是范围格式 (如 币多多1-5)
        range_match = re.match(r'^(.+?)(\d+)-(\d+)$', part)
        if range_match:
            prefix = range_match.group(1)
            start = int(range_match.group(2))
            end = int(range_match.group(3))
            for i in range(start, end + 1):
                users.append(f"{prefix}{i}")
        # 检查是否只是数字 (需要和前一个用户名组合)
        elif part.isdigit() and users:
            # 从最后一个用户名提取前缀
            last_user = users[-1]
            prefix_match = re.match(r'^(.+?)\d+$', last_user)
            if prefix_match:
                prefix = prefix_match.group(1)
                users.append(f"{prefix}{part}")
            else:
                users.append(part)
        else:
            users.append(part)

    return users


def ssh_execute(server_info, command, timeout=60):
    """通过SSH执行命令"""
    try:
        ssh = paramiko.SSHClient()
        ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        ssh.connect(
            server_info['server_ip'],
            port=server_info.get('ssh_port', 22),
            username=server_info['ssh_user'],
            password=server_info['ssh_password'],
            timeout=15,
            banner_timeout=10
        )

        stdin, stdout, stderr = ssh.exec_command(command, timeout=timeout)
        output = stdout.read().decode('utf-8')
        error = stderr.read().decode('utf-8')

        ssh.close()
        return True, output, error

    except Exception as e:
        logger.error(f"SSH执行失败: {e}")
        return False, "", str(e)


def check_token_for_user(username):
    """检查单个用户的Token有效性"""
    server_info, mode = get_user_info(username)

    if not server_info:
        return {"username": username, "status": "error", "message": "用户未绑定服务器"}

    # 根据模式选择脚本
    script = "web_trading_agent.py" if mode == "web" else "trading_agent.py"
    command = f'cd /root && python3 {script} verify_token "{username}"'

    success, output, error = ssh_execute(server_info, command, timeout=30)

    if success:
        # 解析输出判断token状态
        output_lower = output.lower()
        if "Token有效" in output or "token is valid" in output_lower or '"success": true' in output_lower or "验证通过" in output or "Token验证通过" in output:
            return {"username": username, "status": "valid"}
        elif "Token已过期" in output or "expired" in output_lower or "401" in output or "过期" in output:
            return {"username": username, "status": "expired"}
        else:
            return {"username": username, "status": "unknown", "message": output[:200]}
    else:
        return {"username": username, "status": "error", "message": error[:200]}


def query_volume_for_user(username, date):
    """查询单个用户的交易量"""
    server_info, mode = get_user_info(username)

    if not server_info:
        return {"username": username, "success": False, "error": "用户未绑定服务器"}

    # 根据模式选择脚本
    script = "web_trading_agent.py" if mode == "web" else "trading_agent.py"
    command = f'cd /root && python3 {script} volume "{username}" {date}'

    success, output, error = ssh_execute(server_info, command, timeout=120)

    if success:
        # 解析输出中的JSON结果
        try:
            # 查找 "交易量查询结果:" 后面的内容
            if '交易量查询结果:' in output:
                result_str = output.split('交易量查询结果:', 1)[1].strip()
                # 尝试找到JSON部分
                result_str = result_str.split('\n')[0]

                # 尝试多种解析方式
                result = None
                # 方式1: 直接JSON解析
                try:
                    result = json.loads(result_str)
                except:
                    pass

                # 方式2: 替换单引号为双引号
                if result is None:
                    try:
                        result = json.loads(result_str.replace("'", '"'))
                    except:
                        pass

                # 方式3: 使用eval（Python字典格式）
                if result is None:
                    try:
                        result = eval(result_str)
                    except:
                        pass

                if result:
                    result['username'] = username
                    return result
                else:
                    return {"username": username, "success": False, "error": "无法解析结果", "raw": output[:500]}
            else:
                return {"username": username, "success": False, "error": "无法解析输出", "raw": output[:500]}
        except Exception as e:
            return {"username": username, "success": False, "error": f"解析失败: {e}", "raw": output[:500]}
    else:
        return {"username": username, "success": False, "error": error[:200]}


# ============ 页面路由 ============
@app.route('/')
def dashboard():
    """管理后台首页"""
    return render_template_string(DASHBOARD_HTML)


# ============ API路由 ============
@app.route('/api/token/check', methods=['GET'])
def api_check_token():
    """
    检查Token有效性
    GET /api/token/check?users=币多多1,币多多2
    """
    users_param = request.args.get('users', '')
    users = parse_users_param(users_param)

    if not users:
        return jsonify({"success": False, "error": "请提供users参数"}), 400

    results = {}

    # 并发查询（限制5个）
    with ThreadPoolExecutor(max_workers=5) as executor:
        future_to_user = {executor.submit(check_token_for_user, user): user for user in users}

        for future in as_completed(future_to_user):
            user = future_to_user[future]
            try:
                result = future.result()
                results[user] = result
            except Exception as e:
                results[user] = {"username": user, "status": "error", "message": str(e)}

    # 统计
    valid_count = sum(1 for r in results.values() if r.get('status') == 'valid')
    expired_count = sum(1 for r in results.values() if r.get('status') == 'expired')
    error_count = sum(1 for r in results.values() if r.get('status') == 'error')

    return jsonify({
        "success": True,
        "query_time": datetime.now().isoformat(),
        "summary": {
            "total": len(users),
            "valid": valid_count,
            "expired": expired_count,
            "error": error_count
        },
        "results": results
    })


@app.route('/api/volume', methods=['GET'])
def api_query_volume():
    """
    查询交易量
    GET /api/volume?users=币多多1,币多多2&date=2026-01-07
    """
    users_param = request.args.get('users', '')
    date = request.args.get('date', datetime.now().strftime('%Y-%m-%d'))

    users = parse_users_param(users_param)

    if not users:
        return jsonify({"success": False, "error": "请提供users参数"}), 400

    results = {}

    # 并发查询（限制5个）
    with ThreadPoolExecutor(max_workers=5) as executor:
        future_to_user = {executor.submit(query_volume_for_user, user, date): user for user in users}

        for future in as_completed(future_to_user):
            user = future_to_user[future]
            try:
                result = future.result()
                results[user] = result
            except Exception as e:
                results[user] = {"username": user, "success": False, "error": str(e)}

    # 统计
    success_count = sum(1 for r in results.values() if r.get('success'))
    total_volume = sum(
        r.get('volume', {}).get('total_buy_volume', 0)
        for r in results.values()
        if r.get('success')
    )

    return jsonify({
        "success": True,
        "query_time": datetime.now().isoformat(),
        "date": date,
        "summary": {
            "total_users": len(users),
            "success_count": success_count,
            "failed_count": len(users) - success_count,
            "total_volume": round(total_volume, 2)
        },
        "results": results
    })


@app.route('/api/users', methods=['GET'])
def api_list_users():
    """
    列出所有已绑定的用户（只显示币多多用户）
    GET /api/users
    """
    bindings = load_server_bindings()
    modes = load_deployment_modes()

    users = []
    for username, info in bindings.items():
        # 只显示币多多用户
        if not username.startswith('币多多'):
            continue
        mode = modes.get(username, {}).get('mode', 'api')
        users.append({
            "username": username,
            "server_ip": info['server_ip'],
            "mode": mode,
            "status": info.get('status', 'unknown')
        })

    return jsonify({
        "success": True,
        "total": len(users),
        "users": sorted(users, key=lambda x: x['username'])
    })


@app.route('/api/users/add', methods=['POST'])
def api_add_user():
    """
    添加用户
    POST /api/users/add
    {username, server_ip, note}
    """
    global _server_bindings, _deployment_modes, _user_notes

    data = request.get_json()
    username = data.get('username', '').strip()
    server_ip = data.get('server_ip', '').strip()
    note = data.get('note', '').strip()

    if not username or not server_ip:
        return jsonify({"success": False, "error": "用户名和服务器IP不能为空"}), 400

    # 加载现有配置
    bindings = load_server_bindings()

    if username in bindings:
        return jsonify({"success": False, "error": "用户已存在"}), 400

    # 添加到server_bindings
    try:
        with open(SERVER_BINDINGS_FILE, 'r', encoding='utf-8') as f:
            bindings_data = json.load(f)
    except:
        bindings_data = {"bindings": {}, "available_servers": []}

    bindings_data['bindings'][username] = {
        "server_ip": server_ip,
        "ssh_port": 22,
        "ssh_user": "root",
        "ssh_password": "",
        "bind_time": datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        "status": "active"
    }

    with open(SERVER_BINDINGS_FILE, 'w', encoding='utf-8') as f:
        json.dump(bindings_data, f, ensure_ascii=False, indent=2)

    # 添加到deployment_mode（默认web模式）
    try:
        with open(DEPLOYMENT_MODE_FILE, 'r', encoding='utf-8') as f:
            modes_data = json.load(f)
    except:
        modes_data = {}

    modes_data[username] = {
        "mode": "web",
        "deployed_at": datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        "server_ip": server_ip,
        "browser_headless": True,
        "test_mode": False,
        "web_port": 5002
    }

    with open(DEPLOYMENT_MODE_FILE, 'w', encoding='utf-8') as f:
        json.dump(modes_data, f, ensure_ascii=False, indent=2)

    # 添加备注
    if note:
        notes = load_user_notes()
        notes[username] = note
        _user_notes = notes
        save_user_notes()

    # 清除缓存
    _server_bindings = None
    _deployment_modes = None

    logger.info(f"添加用户成功: {username} -> {server_ip}")
    return jsonify({"success": True, "message": "添加成功"})


@app.route('/api/users/delete', methods=['POST'])
def api_delete_user():
    """
    删除用户
    POST /api/users/delete
    {username}
    """
    global _server_bindings, _deployment_modes, _user_notes

    data = request.get_json()
    username = data.get('username', '').strip()

    if not username:
        return jsonify({"success": False, "error": "用户名不能为空"}), 400

    # 从 server_bindings 删除
    try:
        with open(SERVER_BINDINGS_FILE, 'r', encoding='utf-8') as f:
            bindings_data = json.load(f)

        if username in bindings_data.get('bindings', {}):
            del bindings_data['bindings'][username]
            with open(SERVER_BINDINGS_FILE, 'w', encoding='utf-8') as f:
                json.dump(bindings_data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"从server_bindings删除失败: {e}")

    # 从 deployment_mode 删除
    try:
        with open(DEPLOYMENT_MODE_FILE, 'r', encoding='utf-8') as f:
            modes_data = json.load(f)

        if username in modes_data:
            del modes_data[username]
            with open(DEPLOYMENT_MODE_FILE, 'w', encoding='utf-8') as f:
                json.dump(modes_data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"从deployment_mode删除失败: {e}")

    # 从备注删除
    try:
        notes = load_user_notes()
        if username in notes:
            del notes[username]
            _user_notes = notes
            save_user_notes()
    except Exception as e:
        logger.error(f"从notes删除失败: {e}")

    # 清除缓存
    _server_bindings = None
    _deployment_modes = None

    logger.info(f"删除用户成功: {username}")
    return jsonify({"success": True, "message": "删除成功"})


@app.route('/api/notes', methods=['GET'])
def api_get_notes():
    """获取所有备注"""
    notes = load_user_notes()
    return jsonify({"success": True, "notes": notes})


@app.route('/api/notes', methods=['POST'])
def api_save_note():
    """保存备注"""
    global _user_notes

    data = request.get_json()
    username = data.get('username', '').strip()
    note = data.get('note', '').strip()

    if not username:
        return jsonify({"success": False, "error": "用户名不能为空"}), 400

    notes = load_user_notes()

    if note:
        notes[username] = note
    elif username in notes:
        del notes[username]

    _user_notes = notes

    if save_user_notes():
        return jsonify({"success": True})
    else:
        return jsonify({"success": False, "error": "保存失败"}), 500


@app.route('/api/refresh', methods=['GET'])
def api_refresh():
    """刷新配置缓存"""
    global _server_bindings, _deployment_modes, _user_notes
    _server_bindings = None
    _deployment_modes = None
    _user_notes = None
    load_server_bindings(force_reload=True)
    load_deployment_modes(force_reload=True)
    load_user_notes(force_reload=True)
    return jsonify({"success": True, "message": "缓存已刷新"})


@app.route('/health', methods=['GET'])
def health_check():
    """健康检查"""
    return jsonify({"status": "ok", "time": datetime.now().isoformat()})


if __name__ == '__main__':
    # 确保配置目录存在
    os.makedirs(CONFIG_DIR, exist_ok=True)

    logger.info("启动币多多管理后台...")
    logger.info("访问地址: http://0.0.0.0:5555")
    logger.info("API端点:")
    logger.info("  GET  /                - 管理后台")
    logger.info("  GET  /api/token/check - Token检测")
    logger.info("  GET  /api/volume      - 交易量查询")
    logger.info("  GET  /api/users       - 用户列表")
    logger.info("  POST /api/users/add   - 添加用户")
    logger.info("  GET  /api/notes       - 获取备注")
    logger.info("  POST /api/notes       - 保存备注")

    app.run(host='0.0.0.0', port=5555, debug=False)
