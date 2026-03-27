# Alpha Trade Toolkit

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white" />
  <img src="https://img.shields.io/badge/CustomTkinter-GUI-FF6F00?style=for-the-badge" />
  <img src="https://img.shields.io/badge/Playwright-Automation-2EAD33?style=for-the-badge&logo=playwright&logoColor=white" />
  <img src="https://img.shields.io/badge/Flask-API-000000?style=for-the-badge&logo=flask&logoColor=white" />
  <img src="https://img.shields.io/badge/Paramiko-SSH-DC382D?style=for-the-badge" />
</p>

<p align="center">
  Multi-server batch trading management toolkit with team hierarchy, server-user isolation, QR session management, and one-click deployment.
</p>

<p align="center">
  <a href="#features">Features</a> •
  <a href="#architecture">Architecture</a> •
  <a href="#quick-start">Quick Start</a> •
  <a href="#deployment">Deployment</a> •
  <a href="#中文说明">中文说明</a>
</p>

---

## Features

### Core Capabilities

- **One-Click Batch Deployment** — Deploy trading agents to multiple servers simultaneously (up to 10 concurrent)
- **Server-User Isolation** — One machine per user binding, ensuring complete isolation between accounts
- **Team Hierarchy Management** — Multi-level team structure (Super Leader → Team Leader → Member)
- **QR Session Management** — Automated QR code login with session capture and refresh
- **Dual Trading Mode** — API mode (fast) + Web mode (Playwright automation, stable)
- **Real-time Order Monitoring** — WebSocket orderbook + order status tracking
- **Wear Tracking** — Daily P&L recording and reporting per user
- **2FA Management** — Automated two-factor authentication handling

### GUI Application

Desktop application built with CustomTkinter:
- Deploy Panel — Batch deploy with progress tracking
- User Panel — Manage user accounts and headers
- Team Panel — Configure team hierarchy and passwords
- Trading Panel — Execute and monitor trades
- Token Panel — Check and refresh session tokens
- Binding Panel — Manage server-user bindings

---

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│                   GUI (CustomTkinter)                     │
│                                                           │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌────────────┐ │
│  │ Deploy   │ │ User     │ │ Team     │ │ Trading    │ │
│  │ Panel    │ │ Panel    │ │ Panel    │ │ Panel      │ │
│  └────┬─────┘ └────┬─────┘ └────┬─────┘ └─────┬──────┘ │
└───────┼─────────────┼───────────┼──────────────┼────────┘
        │             │           │              │
┌───────▼─────────────▼───────────▼──────────────▼────────┐
│                    Core Managers                          │
│                                                           │
│  ┌──────────────┐ ┌──────────────┐ ┌──────────────────┐ │
│  │ Config       │ │ Server       │ │ Team             │ │
│  │ Manager      │ │ Manager      │ │ Manager          │ │
│  │ (bindings)   │ │ (SSH/deploy) │ │ (hierarchy)      │ │
│  └──────────────┘ └──────────────┘ └──────────────────┘ │
│  ┌──────────────┐ ┌──────────────┐ ┌──────────────────┐ │
│  │ User         │ │ Deployment   │ │ Binance API      │ │
│  │ Manager      │ │ Mode Manager │ │ Client           │ │
│  └──────────────┘ └──────────────┘ └──────────────────┘ │
└──────────────────────────┬──────────────────────────────┘
                           │ SSH (Paramiko)
┌──────────────────────────▼──────────────────────────────┐
│                   Remote Servers                         │
│                                                          │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐    │
│  │ Server A    │  │ Server B    │  │ Server C    │    │
│  │ User: alice │  │ User: bob   │  │ User: carol │    │
│  │             │  │             │  │             │    │
│  │ trading     │  │ trading     │  │ trading     │    │
│  │ _agent.py   │  │ _agent.py   │  │ _agent.py   │    │
│  │ wear_mgr.py │  │ wear_mgr.py │  │ wear_mgr.py │    │
│  │ qr_server   │  │ qr_server   │  │ qr_server   │    │
│  └─────────────┘  └─────────────┘  └─────────────┘    │
└─────────────────────────────────────────────────────────┘
```

### Server-User Isolation

```
User Alice  ←→  Server 43.xx.xx.1   (exclusive binding)
User Bob    ←→  Server 43.xx.xx.2   (exclusive binding)
User Carol  ←→  Server 43.xx.xx.3   (exclusive binding)
```

Each user is bound to exactly one server. Trading agents, sessions, and data are completely isolated.

### Team Hierarchy

```
Super Leader (full visibility)
├── Team Leader A
│   ├── Member 1
│   ├── Member 2
│   └── Member 3
└── Team Leader B
    ├── Member 4
    └── Member 5
```

---

## Tech Stack

| Component | Technology |
|-----------|-----------|
| GUI | CustomTkinter (modern Tkinter) |
| SSH / Deployment | Paramiko |
| Web Automation | Playwright (Chromium headless) |
| API Server | Flask + Flask-CORS |
| Trading | Binance API + Web DOM automation |
| WebSocket | websocket-client (orderbook) |
| Concurrency | ThreadPoolExecutor (10 workers) |

---

## Quick Start

### Prerequisites

- Python 3.10+
- Chrome/Chromium (for Playwright)

### Install

```bash
git clone https://github.com/0xxue/alpha-trade-toolkit.git
cd alpha-trade-toolkit

pip install -r requirements.txt
playwright install chromium
```

### Run

```bash
python main.py
```

The GUI will launch. Configure your servers in the Deploy panel.

---

## Deployment

### 1. Configure Servers

Edit `config/servers.txt`:
```
SERVER_IP:SSH_PORT:SSH_USER:SSH_PASSWORD
```

### 2. Add Users

Place user header files in `account/`:
```
account/new_account_headers_USERNAME.txt
```

### 3. Bind Users to Servers

Use the Binding Panel in GUI to assign each user to a server.

### 4. One-Click Deploy

Click "Batch Deploy" in the Deploy Panel. The system will:
1. Connect to each server via SSH
2. Upload trading agent + dependencies
3. Upload user-specific configurations
4. Start the trading agent

### 5. QR Login (Session Refresh)

When sessions expire:
1. Deploy QR server to target server
2. Access `http://SERVER_IP:5000`
3. Scan QR code with Binance app
4. Headers are automatically captured and synced

---

## Configuration

### Environment Variables

```env
SECRET_KEY=your-random-secret-key    # Flask session secret
```

### Directory Structure

```
config/
├── servers.txt            # Server list (IP:port:user:pass)
├── server_bindings.json   # User ↔ Server bindings
├── team_config.json       # Team hierarchy
├── team_passwords.json    # Team access passwords
├── deployment_mode.json   # API or Web mode per user
└── proxy.txt              # Proxy configuration (optional)

account/
└── new_account_headers_*.txt  # User session headers
```

---

## Project Structure

```
alpha-trade-toolkit/
├── core/                          # Core managers
│   ├── config_manager.py         # Server binding & config
│   ├── user_manager.py           # User account management
│   ├── server_manager.py         # SSH deployment engine
│   ├── team_manager.py           # Team hierarchy
│   ├── deployment_mode_manager.py
│   └── binance_api_client.py     # Exchange API client
├── gui/                           # Desktop GUI
│   ├── main_window.py
│   └── panels/                   # Feature panels (8+)
├── qr_service/                    # QR login server
│   ├── qr_server.py             # Playwright + Flask
│   └── qr_server_api.py
├── web_service/                   # Web trading server
├── docs/                          # Documentation
├── trading_agent.py               # Core trading engine
├── web_trading_agent.py           # Web mode trading
├── server_trading_agent.py        # Server-side agent
├── wear_manager.py                # P&L tracking
├── order_manager.py               # Order management
├── alpha_order_monitor.py         # Order monitoring
├── websocket_orderbook.py         # Real-time orderbook
├── main.py                        # Entry point
└── requirements.txt
```

---

## License

MIT

---

# 中文说明

## Alpha 交易工具箱

多服务器批量交易管理工具，支持团队层级管理、一机一人隔离、扫码登录、一键部署。

### 核心功能

| 功能 | 说明 |
|------|------|
| **一键批量部署** | 并发部署交易程序到多台服务器（最多 10 并发） |
| **一机一人绑定** | 每个用户独占一台服务器，完全隔离 |
| **团队层级管理** | 超级团队长 → 团队长 → 普通成员，多级权限 |
| **扫码登录管理** | Playwright 自动捕获二维码，手机扫码后自动提取 headers |
| **双交易模式** | API 模式（快速）+ Web 模式（Playwright 自动化，稳定） |
| **实时订单监控** | WebSocket 订单簿 + 订单状态追踪 |
| **磨损记录** | 每日盈亏自动记录和汇总 |
| **2FA 管理** | 自动处理双因素认证 |

### 使用步骤

```bash
# 安装
pip install -r requirements.txt
playwright install chromium

# 启动
python main.py
```

1. 在"部署面板"配置服务器列表
2. 在"用户面板"添加用户 headers
3. 在"绑定面板"将用户绑定到服务器
4. 点击"批量部署"一键部署
5. 在"交易面板"开始交易

### 技术架构

- **GUI**：CustomTkinter 桌面应用
- **部署**：Paramiko SSH 远程部署
- **交易**：API + Playwright 双模式
- **扫码**：Playwright + Flask 自动捕获
- **并发**：ThreadPoolExecutor 10 并发

### 团队管理

支持多级团队结构：
```
超级团队长（全局可见）
├── 团队长 A
│   ├── 成员 1
│   └── 成员 2
└── 团队长 B
    ├── 成员 3
    └── 成员 4
```

### 一机一人机制

每个用户绑定一台独立服务器：
- 交易隔离：不同用户的交易互不干扰
- 会话隔离：每台服务器独立的登录状态
- 数据隔离：磨损记录、订单数据独立存储

---

<p align="center">
  <sub>Built with ❤️ by <a href="https://github.com/0xxue">0xxuebao</a></sub>
</p>
