# 币安二维码登录服务 - 使用文档

## 功能简介

本系统为多服务器环境下的用户提供便捷的 Token 刷新功能。当用户的币安 Token 过期时，可以通过扫描二维码快速刷新登录凭证。

---

## 完整工作流程

### 1. 部署QR服务到服务器

**操作步骤：**
1. 打开 GUI 主程序
2. 进入【批量部署】标签页
3. 勾选需要部署QR服务的用户
4. 点击【批量部署QR扫码程序】按钮
5. 等待部署完成

**执行内容：**
- 上传 `qr_server.py` 到服务器
- 上传 `requirements.txt`
- 安装 Python 依赖（Flask、Playwright）
- 安装 Chromium 浏览器

---

### 2. 检测过期用户

**操作步骤：**
1. 打开 GUI 主程序
2. 进入【Token检测】标签页
3. 点击【批量加载用户】按钮
4. 勾选要检测的用户（或点击【检测所有用户Token】）
5. 点击【检测选中用户Token】

**结果显示：**
- ✅ 正常：Token 有效
- ❌ 过期：Token 已过期，需要刷新

---

### 3. 启动QR扫码服务

**操作步骤：**
1. 在【Token检测】页面，过期用户会显示为红色
2. 点击【为过期用户启动QR扫码】按钮
3. 等待服务启动
4. 系统会显示每个用户的扫码链接

**示例链接：**
```
http://YOUR_SERVER_IP:5000  （用户A）
http://YOUR_SERVER_IP:5000  （用户B）
```

---

### 4. 用户扫码登录

**操作步骤：**
1. 把对应的链接发送给用户（微信/短信/邮件）
2. 用户用**手机浏览器**打开链接
3. 页面显示二维码（每3秒自动刷新）
4. 用户打开**币安APP**，扫描二维码
5. 在APP上确认登录

**用户端界面：**
```
┌─────────────────────────────┐
│  📱 请使用币安APP扫描二维码  │
│                               │
│  ┌───────────────────────┐   │
│  │                       │   │
│  │     二维码图片        │   │
│  │                       │   │
│  └───────────────────────┘   │
│                               │
│  页面每3秒自动刷新            │
└─────────────────────────────┘
```

---

### 5. 自动更新Headers

**自动执行流程：**
1. 用户扫码成功后，服务器自动检测到登录
2. 自动捕获完整的登录 headers 和 cookies
3. 自动格式化为标准格式
4. 自动保存到服务器：`~/trading/account/new_account_headers_用户名.txt`
5. 网页显示：**✅ 登录成功！**

---

### 6. 下载Headers到本地（可选）

**操作步骤：**
1. 在【Token检测】页面
2. 点击【下载已刷新的Headers到本地】
3. 自动覆盖本地 `account/new_account_headers_用户名.txt`

---

## 服务器端命令

### 手动启动QR服务

如果需要手动在服务器上启动QR服务：

```bash
# 进入项目目录
cd ~/trading

# 启动QR服务（指定用户名）
python qr_service/qr_server.py --username=用户名 --port=5000

# 示例
python qr_service/qr_server.py --username=张三 --port=5000
```

### 查看服务状态

```bash
# 查看是否在运行
ps aux | grep qr_server

# 停止服务
pkill -f qr_server.py
```

### 查看日志

QR服务的日志会输出到终端。如果需要后台运行并记录日志：

```bash
nohup python qr_service/qr_server.py --username=用户名 > qr.log 2>&1 &
```

---

## 访问接口

QR服务启动后，提供以下接口：

### 主页（显示二维码）
```
http://服务器IP:5000/
```

### 二维码图片
```
http://服务器IP:5000/qr_image
```

### 状态查询（JSON）
```
http://服务器IP:5000/status
```

返回示例：
```json
{
  "username": "张三",
  "status": "running",  // idle/starting/running/completed/failed
  "has_headers": false,
  "has_cookies": false,
  "error": null
}
```

### 下载Headers文件
```
http://服务器IP:5000/download_headers
```

---

## 技术细节

### 工作原理

1. **无头浏览器**：使用 Playwright 启动 Chromium（headless模式）
2. **截图循环**：每2秒截取页面生成二维码图片
3. **请求监听**：监听浏览器的网络请求
4. **登录检测**：
   - 检测 callback 请求（扫码成功）
   - 检测 /private/ API 请求（登录完成）
   - 检测 URL 变化（跳转到用户中心）
5. **Headers捕获**：从登录后的API请求中提取完整headers
6. **自动保存**：格式化后保存为标准 headers.txt 格式

### 捕获的Headers内容

```
:authority:
www.binance.com
:method:
POST
:path:
/bapi/accounts/v1/public/authcenter/auth
:scheme:
https
Cookie:
[完整的cookie字符串，包含 r20t, r30t, cr00, d1og等]
Csrftoken:
[CSRF令牌]
Device-Info:
[设备指纹，Base64编码]
Fvideo-Id:
[视频验证ID]
Fvideo-Token:
[视频验证令牌]
...
```

---

## 常见问题

### Q1: 二维码一直不更新？
**A:** 检查服务器网络连接，确保能访问 binance.com

### Q2: 扫码后显示登录成功，但没有捕获到headers？
**A:** 这可能是因为：
- 网络请求被拦截
- 登录流程发生变化
- 可以查看服务器日志获取详细错误信息

### Q3: 多个用户同时扫码会不会冲突？
**A:** 不会。每个用户在独立的服务器上运行独立的QR服务实例

### Q4: 二维码过期了怎么办？
**A:** 网页会自动刷新二维码，无需手动操作

### Q5: 可以在手机上直接打开链接扫码吗？
**A:** 可以！在手机浏览器打开链接，然后用币安APP扫描网页上的二维码

---

## 安全建议

1. **防火墙配置**：建议只允许特定IP访问5000端口
2. **HTTPS**：生产环境建议配置HTTPS证书
3. **临时使用**：扫码完成后建议停止QR服务
4. **定期清理**：定期清理 `qr_service/screenshots/` 目录

---

## 文件结构

```
oneserver-binance/
├── qr_service/              # QR服务目录
│   ├── qr_server.py        # 主服务程序
│   ├── requirements.txt    # Python依赖
│   ├── screenshots/        # 二维码截图目录
│   └── README.md           # 本文档
├── account/                 # 用户配置目录
│   └── new_account_headers_*.txt  # 用户headers文件
└── gui/                     # GUI程序
    └── panels/
        ├── deploy_panel.py      # 部署面板
        └── token_check_panel.py # Token检测面板
```

---

## 更新日志

### v1.0.0 (2025-10-03)
- ✅ 初始版本
- ✅ 支持无头浏览器
- ✅ 支持自动截图
- ✅ 支持网页显示二维码
- ✅ 支持自动捕获headers
- ✅ 支持GUI批量部署
- ✅ 支持GUI批量检测Token
- ✅ 支持GUI一键启动QR服务

---

## 技术支持

如遇问题，请查看：
1. 服务器日志：`qr.log`
2. GUI程序日志：`logs/app.log`
3. 浏览器开发者工具（F12）

---

**祝使用愉快！🎉**
