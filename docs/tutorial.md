# Alpha Trade Toolkit — 完整使用教程

---

## 一、环境准备

### 1.1 系统要求
- Python 3.10+
- Windows / macOS / Linux
- 至少一台远程服务器（Linux，可通过 SSH 连接）

### 1.2 安装

```bash
git clone https://github.com/0xxue/alpha-trade-toolkit.git
cd alpha-trade-toolkit

# 安装 Python 依赖
pip install -r requirements.txt

# 安装 Playwright 浏览器（用于扫码登录和 Web 交易）
playwright install chromium
```

### 1.3 启动

```bash
python main.py
```

启动后会打开 GUI 桌面应用。

---

## 二、服务器配置

### 2.1 添加服务器

编辑 `config/servers.txt`，每行一台服务器：

```
IP地址:SSH端口:用户名:密码
```

示例：
```
43.xx.xx.1:22:root:your_password
43.xx.xx.2:22:root:your_password
43.xx.xx.3:22:root:your_password
```

### 2.2 服务器要求
- Linux 系统（Ubuntu 20.04+ 推荐）
- Python 3.10+ 已安装
- 开放端口：22（SSH）、5000（QR 服务）、5001（交易 API）

---

## 三、用户管理

### 3.1 获取用户 Headers

登录币安后，从浏览器开发者工具（F12）复制请求 Headers，保存到：

```
account/new_account_headers_用户名.txt
```

或者使用 QR 扫码服务自动获取（见第六节）。

### 3.2 用户面板操作

在 GUI 的"用户面板"：
- 查看所有用户列表
- 检查 Headers 文件是否存在
- 查看用户绑定状态

---

## 四、一机一人绑定

### 4.1 绑定原理

每个用户独占一台服务器，保证：
- 交易隔离（不同用户互不干扰）
- 会话隔离（独立的登录状态）
- IP 隔离（每个用户不同出口 IP）

### 4.2 操作步骤

1. 打开"绑定面板"
2. 选择用户
3. 选择要绑定的服务器
4. 点击"绑定"
5. 状态变为 `active`

绑定后信息保存在 `config/server_bindings.json`。

### 4.3 解绑 / 重新绑定

- 选择用户 → 点击"解绑"
- 或选择用户 → 选择新服务器 → 点击"重新绑定"

---

## 五、一键批量部署

### 5.1 部署流程

```
选择用户（支持全选）→ 点击"批量部署"
    │
    ▼ 并发（最多 10 个同时）
对每台服务器执行：
    ① SSH 连接服务器
    ② 清除旧程序文件
    ③ 上传交易程序（trading_agent.py）
    ④ 上传磨损管理器（wear_manager.py）
    ⑤ 上传认证管理器（auth_record_manager.py）
    ⑥ 上传 2FA 秘钥文件
    ⑦ 安装 Python 依赖
    ⑧ 启动交易程序
```

### 5.2 部署内容

| 文件 | 用途 |
|------|------|
| trading_agent.py | 核心交易引擎 |
| wear_manager.py | 每日磨损（盈亏）记录 |
| auth_record_manager.py | 2FA 认证记录 |
| websocket_orderbook.py | 实时订单簿 |
| strategy_test_record.py | 策略回测 |

### 5.3 查看部署状态

部署面板实时显示：
- 进度条（已部署 / 总数）
- 每台服务器的状态（成功 / 失败 / 进行中）
- 错误日志

---

## 六、QR 扫码登录

### 6.1 原理

```
部署 QR 服务到服务器 → 服务器启动 Flask + Playwright
→ 打开币安登录页面 → 截取二维码
→ 用户用手机币安 APP 扫码
→ 系统自动捕获 Headers 和 Cookies
→ 保存为 headers 文件
```

### 6.2 使用步骤

1. 在部署面板点击"部署 QR 服务"
2. 等待服务启动
3. 浏览器访问 `http://服务器IP:5000`
4. 用手机币安 APP 扫描二维码
5. 扫码成功后系统自动提取 Headers
6. Headers 自动同步到本地 `account/` 目录

### 6.3 QR 自动刷新

二维码每 3 秒自动刷新，避免过期。登录成功后 QR 服务自动停止。

---

## 七、交易模式

### 7.1 API 模式

直接调用交易所 API：
- 速度快（毫秒级）
- 需要 API Key
- 适合标准交易

### 7.2 Web 模式

使用 Playwright 自动化浏览器：
- 模拟真实用户操作
- 不需要 API Key（使用 Headers）
- 适合需要 Web 界面验证的操作

### 7.3 切换模式

在"部署模式面板"选择每个用户的交易模式：
- `api` — API 模式
- `web` — Web 模式

配置保存在 `config/deployment_mode.json`。

---

## 八、团队管理

### 8.1 团队结构

```
超级团队长
├── 团队长 A（管理成员 1-3）
│   ├── 成员 1
│   ├── 成员 2
│   └── 成员 3
└── 团队长 B（管理成员 4-5）
    ├── 成员 4
    └── 成员 5
```

### 8.2 权限

| 角色 | 权限 |
|------|------|
| 超级团队长 | 查看所有层级、管理所有人 |
| 团队长 | 查看和管理直属下级 |
| 普通成员 | 只能查看自己的数据 |

### 8.3 配置

在"团队面板"操作：
- 添加/删除成员
- 设置上下级关系
- 设置超级团队长

配置保存在 `config/team_config.json`。

### 8.4 团队密码

每个团队可以设置独立密码，成员需要输入密码才能访问。

---

## 九、磨损管理（P&L）

### 9.1 功能

- 自动记录每日交易盈亏
- 按用户汇总
- 按团队汇总
- 支持导出

### 9.2 数据格式

```json
{
    "user": "alice",
    "date": "2025-12-01",
    "trades": 45,
    "volume": 12500.00,
    "pnl": -23.50,
    "fees": 12.50
}
```

---

## 十、常见问题

### Q：部署失败怎么办？
> 检查：① 服务器 SSH 是否能连上 ② Python 是否安装 ③ 端口是否开放

### Q：扫码后 Headers 没保存？
> 检查：① QR 服务是否在运行 ② 浏览器是否正确打开了二维码页面 ③ 网络是否通畅

### Q：交易没有执行？
> 检查：① Headers 是否过期（可用 Token 检测面板） ② 账户是否有余额 ③ 是否触发了人脸验证

### Q：如何更新交易程序？
> 在部署面板选择用户 → 点击"批量部署"即可覆盖更新

---

## 十一、安全建议

1. **不要将 config/ 目录提交到 Git**（已在 .gitignore 中排除）
2. **定期更换服务器密码**
3. **使用代理（proxy.txt）隐藏真实 IP**
4. **不要在公共网络操作**
5. **启用 2FA**
