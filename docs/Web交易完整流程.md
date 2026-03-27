# Web Alpha交易完整流程文档

## 概述

Web交易系统基于Alpha交易的完整逻辑，但使用Playwright DOM操作来执行交易操作。

**核心原则**：
- **查询操作使用API** - 查询代币信息、市价、订单状态、余额等
- **交易操作使用Web DOM** - 仅下单操作（买入/卖出）使用DOM
- **取消订单** - 可以使用API或DOM，推荐使用API更快

**重要说明**：
- ❌ 下单操作**不能**使用API
- ✅ 下单操作**必须**使用Playwright DOM操作
- ✅ 其他所有操作都使用API（更快更稳定）

---

## 一、完整交易流程（从找代币到下单）

### 1.1 查询代币信息

**目的**：验证代币存在，获取代币元数据

**方式**：使用 **API**

**接口**：
```
GET https://www.binance.com/bapi/asset/v1/public/alpha-token/query
```

**请求参数**：
```json
{
  "symbol": "ZENT"  // 用户输入的代币符号
}
```

**返回示例**：
```json
{
  "code": "000000",
  "message": null,
  "messageDetail": null,
  "data": {
    "symbol": "ZENT",
    "name": "Zentry",
    "chainId": 56,  // BSC链
    "chainName": "bsc",
    "contractAddress": "0x...",
    "currentPrice": 0.08934,  // 当前市价
    "priceChangePercent24h": 5.23,
    "volume24h": 1234567.89,
    "marketCap": 89345678.90
  },
  "success": true
}
```

**代码位置**：参考 `advanced_trading_panel.py` 中的查询逻辑

---

### 1.2 导航到代币交易页面

**目的**：打开对应代币的交易界面

**方式**：使用 **Playwright DOM 操作**

**步骤**：

1. **构建代币页面URL**：
   ```python
   chain = "bsc"  # 从查询结果获取
   contract_address = "0x..."  # 从查询结果获取
   url = f"https://www.binance.com/zh-CN/alpha/{chain}/{contract_address}"
   ```

2. **导航到页面**：
   ```python
   page.goto(url, wait_until='domcontentloaded', timeout=30000)
   page.wait_for_timeout(3000)  # 等待页面完全加载
   ```

3. **验证页面加载成功**：
   ```python
   # 检查是否存在买入/卖出按钮
   buy_button = page.locator('button.bn-button__buy')
   if buy_button.count() == 0:
       raise Exception("页面加载失败，未找到交易按钮")
   ```

---

### 1.3 获取当前市价

**目的**：计算下单价格（根据策略）

**方式**：使用 **API**（快速准确）

**接口**：
```
GET https://www.binance.com/bapi/asset/v1/public/alpha-token/price
```

**请求参数**：
```json
{
  "symbol": "ZENT"
}
```

**返回示例**：
```json
{
  "code": "000000",
  "data": {
    "symbol": "ZENT",
    "price": 0.08934,  // 当前市价
    "buyPrice": 0.08935,  // 买一价
    "sellPrice": 0.08933,  // 卖一价
    "timestamp": 1729513882000
  },
  "success": true
}
```

**备选方案**：从页面抓取价格
```python
# 如果API失败，可以从页面获取
price_element = page.locator('.current-price')  # 具体选择器需要确认
current_price = float(price_element.inner_text())
```

---

### 1.4 计算下单价格（根据策略）

**目的**：根据选择的交易策略计算买入和卖出价格

**方式**：**本地计算**

**策略映射**（与Alpha交易一致）：

| 策略名称 | 买入价格 | 卖出价格 | 说明 |
|---------|---------|---------|------|
| 基于市价策略 | 市价 + 滑点 | 市价 + 滑点 | 市价+万一买，市价+万一卖 |
| 基于买入价策略 | 市价 + 滑点 | 买入价 + 滑点 | 市价+万一买，买入价+万一卖 |
| 上涨趋势快速策略 | 市价 - 0.05% | 买入价 + 0.15% | 市价-万5买，买入价+万1.5卖 |
| 快速刷单策略 | 市价 - 0.01% | 买入价 + 0.01% | 市价-万1买，买入价+万1卖 |
| 市价差价策略 | 市价 + 1% | 市价 - 0.3% | 市价+1%买，市价-0.3%卖 |
| 市价同价买卖 | 市价 | 市价 | 刷量策略 |
| 固定价格买卖 | 市价 | 买入价 | 同价刷量 |
| 市价高买市价卖 | 市价 + 滑点 | 市价 | 市价+滑点买，市价卖 |

**代码示例**：
```python
def calculate_buy_price(market_price, strategy, slippage_level):
    """计算买入价格"""
    slippage = parse_slippage(slippage_level)  # 万一 = 0.0001

    if strategy == "基于市价策略":
        return market_price * (1 + slippage)
    elif strategy == "基于买入价策略":
        return market_price * (1 + slippage)
    elif strategy == "上涨趋势快速策略":
        return market_price * (1 - 0.0005)  # 市价-万5
    elif strategy == "快速刷单策略":
        return market_price * (1 - 0.0001)  # 市价-万1
    elif strategy == "市价差价策略":
        return market_price * 1.01  # 市价+1%
    elif strategy == "市价同价买卖":
        return market_price
    elif strategy == "固定价格买卖":
        return market_price
    elif strategy == "市价高买市价卖":
        return market_price * (1 + slippage)
    else:
        return market_price * (1 + slippage)

def calculate_sell_price(market_price, buy_price, strategy, slippage_level):
    """计算卖出价格"""
    slippage = parse_slippage(slippage_level)

    if strategy == "基于市价策略":
        return market_price * (1 + slippage)
    elif strategy == "基于买入价策略":
        return buy_price * (1 + slippage)
    elif strategy == "上涨趋势快速策略":
        return buy_price * (1 + 0.0015)  # 买入价+万1.5
    elif strategy == "快速刷单策略":
        return buy_price * (1 + 0.0001)  # 买入价+万1
    elif strategy == "市价差价策略":
        return market_price * 0.997  # 市价-0.3%
    elif strategy == "市价同价买卖":
        return market_price
    elif strategy == "固定价格买卖":
        return buy_price  # 买入价卖出
    elif strategy == "市价高买市价卖":
        return market_price
    else:
        return buy_price * (1 + slippage)

def parse_slippage(slippage_level):
    """解析滑点级别"""
    mapping = {
        "万一": 0.0001,
        "万二": 0.0002,
        "万三": 0.0003,
        "万四": 0.0004,
        "万五": 0.0005,
        "万十": 0.0010
    }
    return mapping.get(slippage_level, 0.0001)
```

---

### 1.5 执行买入操作

**目的**：通过页面DOM操作下买单

**方式**：使用 **Playwright DOM 操作**

**详细步骤**：

#### Step 1: 切换到买入标签
```python
# 点击"买入"标签
buy_tab = page.locator('div[role="tab"].bn-tab__buySell:has-text("买入")')
if buy_tab.count() > 0:
    buy_tab.first.click()
    page.wait_for_timeout(500)
```

#### Step 2: 输入买入价格
```python
# 定位价格输入框 (id="limitPrice")
price_input = page.locator('input#limitPrice')
price_input.first.fill('')  # 清空
price_input.first.fill(str(buy_price))  # 填入计算好的价格
```

#### Step 3: 输入买入数量
```python
# 定位数量输入框 (id="limitAmount")
quantity_input = page.locator('input#limitAmount')
quantity_input.first.fill('')  # 清空
quantity_input.first.fill(str(quantity))  # 填入数量
```

#### Step 4: 处理反向订单（如果启用）

**GUI界面需要添加**：
```python
# 在统一模式配置中添加反向订单选项
self.enable_reverse_order_var = tk.BooleanVar(value=False)
reverse_checkbox = ctk.CTkCheckBox(
    params_frame,
    text="启用反向订单（买入后自动挂卖单）",
    variable=self.enable_reverse_order_var,
    font=self.font_normal
)
reverse_checkbox.pack(anchor="w", padx=10, pady=5)
```

**Web DOM操作**：
```python
if enable_reverse_order:
    # 定位反向订单checkbox
    reverse_checkbox = page.locator('div[role="checkbox"]:near(:text("反向订单"))')

    # 检查当前状态
    is_checked = reverse_checkbox.first.get_attribute('aria-checked')

    # 如果未选中，则点击
    if is_checked != 'true':
        reverse_checkbox.first.click()
        page.wait_for_timeout(500)

    # 输入反向订单价格 (卖出价格)
    reverse_price_input = page.locator('input#limitTotal')
    if reverse_price_input.count() > 0 and reverse_price_input.first.is_visible():
        reverse_price_input.first.fill('')
        reverse_price_input.first.fill(str(sell_price))
```

#### Step 5: 点击买入按钮
```python
# 点击"买入"按钮
buy_button = page.locator('button.bn-button__buy')
buy_button.first.click()
page.wait_for_timeout(1000)  # 等待确认弹窗出现
```

#### Step 6: 确认订单
```python
# 点击确认按钮
confirm_button = page.locator('button.bn-button__primary:has-text("确认")')
if confirm_button.count() > 0:
    confirm_button.first.click()
    page.wait_for_timeout(2000)  # 等待订单提交
```

#### Step 7: 处理2FA验证（如果需要）
```python
# 检查是否出现2FA输入框
totp_input = page.locator('input[placeholder*="验证码"], input[autocomplete="one-time-code"]')

if totp_input.count() > 0 and totp_input.first.is_visible():
    # 生成2FA验证码
    import pyotp
    totp = pyotp.TOTP(totp_secret)
    code = totp.now()

    # 输入验证码
    totp_input.first.fill(code)
    page.wait_for_timeout(500)

    # 点击提交按钮
    submit_btn = page.locator('button:has-text("提交"), button:has-text("确认")').first
    if submit_btn.is_visible():
        submit_btn.click()
        page.wait_for_timeout(1000)
```

---

### 1.6 查询订单状态

**目的**：确认买单是否成交

**方式**：使用 **API**（更快更准确）

**接口**：
```
POST https://www.binance.com/bapi/asset/v1/private/alpha-trade/order/query-history
```

**请求Headers**：
```
csrftoken: <从cookie获取>
cookie: <完整cookie>
```

**请求参数**：
```json
{
  "symbol": "ZENT",
  "page": 1,
  "size": 10,
  "startTime": 0,  // 可选，开始时间
  "endTime": 0     // 可选，结束时间
}
```

**返回示例**：
```json
{
  "code": "000000",
  "data": {
    "total": 1,
    "rows": [
      {
        "orderId": "123456789",
        "symbol": "ZENT",
        "side": "BUY",  // BUY 或 SELL
        "type": "LIMIT",
        "price": "0.08944",
        "quantity": "100",
        "executedQty": "100",  // 已成交数量
        "status": "FILLED",  // NEW, PARTIALLY_FILLED, FILLED, CANCELED
        "createTime": 1729513882000,
        "updateTime": 1729513890000
      }
    ]
  },
  "success": true
}
```

**订单状态说明**：
- `NEW` - 新订单（未成交）
- `PARTIALLY_FILLED` - 部分成交
- `FILLED` - 完全成交
- `CANCELED` - 已取消

**轮询逻辑**：
```python
def wait_for_order_filled(username, symbol, order_side, timeout=30):
    """等待订单成交"""
    start_time = time.time()

    while time.time() - start_time < timeout:
        # 查询最近订单
        orders = query_order_history(username, symbol)

        # 找到最新的对应方向的订单
        for order in orders['rows']:
            if order['side'] == order_side:
                if order['status'] == 'FILLED':
                    return {
                        'success': True,
                        'order': order,
                        'filled_price': float(order['price']),
                        'filled_quantity': float(order['executedQty'])
                    }
                elif order['status'] == 'CANCELED':
                    return {
                        'success': False,
                        'error': '订单已被取消'
                    }

        # 等待0.5秒后重试
        time.sleep(0.5)

    # 超时
    return {
        'success': False,
        'error': f'订单超时({timeout}秒)'
    }
```

---

### 1.7 执行卖出操作

**目的**：买单成交后，下卖单

**方式**：使用 **Playwright DOM 操作**

**步骤**（与买入类似）：

1. **切换到卖出标签**：
   ```python
   sell_tab = page.locator('div[role="tab"].bn-tab__buySell:has-text("卖出")')
   sell_tab.first.click()
   page.wait_for_timeout(500)
   ```

2. **输入卖出价格**：
   ```python
   price_input = page.locator('input#limitPrice')
   price_input.first.fill('')
   price_input.first.fill(str(sell_price))
   ```

3. **输入卖出数量**：
   ```python
   quantity_input = page.locator('input#limitAmount')
   quantity_input.first.fill('')
   quantity_input.first.fill(str(filled_quantity))  # 使用实际成交的数量
   ```

4. **点击卖出按钮**：
   ```python
   sell_button = page.locator('button.bn-button__sell')
   sell_button.first.click()
   page.wait_for_timeout(1000)
   ```

5. **确认订单**：
   ```python
   confirm_button = page.locator('button.bn-button__primary:has-text("确认")')
   confirm_button.first.click()
   page.wait_for_timeout(2000)
   ```

6. **处理2FA**（同买入）

---

### 1.8 等待卖单成交

**方式**：使用 **API 查询订单状态**（同1.6）

```python
sell_result = wait_for_order_filled(username, symbol, 'SELL', timeout=30)

if sell_result['success']:
    # 一轮交易完成
    volume = filled_quantity * buy_price  # 计算交易量
    logger.info(f"一轮交易完成，交易量: {volume} USDT")
else:
    # 卖单超时或失败
    logger.warning(f"卖单失败: {sell_result['error']}")
```

---

## 二、查询相关接口汇总

### 2.1 查询代币信息
```
GET /bapi/asset/v1/public/alpha-token/query
参数: { "symbol": "ZENT" }
```

### 2.2 查询当前价格
```
GET /bapi/asset/v1/public/alpha-token/price
参数: { "symbol": "ZENT" }
```

### 2.3 查询订单历史
```
POST /bapi/asset/v1/private/alpha-trade/order/query-history
参数: {
  "symbol": "ZENT",
  "page": 1,
  "size": 10
}
需要认证: csrftoken + cookie
```

### 2.4 查询余额
```
GET /bapi/asset/v1/private/alpha-trade/balance
参数: {}
需要认证: csrftoken + cookie
```

### 2.5 查询当前挂单
```
GET /bapi/asset/v1/private/alpha-trade/open-orders
参数: { "symbol": "ZENT" }
需要认证: csrftoken + cookie
```

---

## 三、取消订单操作

### 3.1 取消单个订单

**推荐方式：使用API**（更快更稳定）
```
POST /bapi/asset/v1/private/alpha-trade/order/cancel
参数: {
  "orderId": "123456789",
  "symbol": "ZENT"
}
```

**备选方式：使用Web DOM**（点击订单列表中的删除图标）
```python
# 定位订单列表
order_row = page.locator('tr[data-row-key="订单ID"]')

# 点击删除图标
delete_icon = order_row.locator('svg.bn-svg')
delete_icon.click()
page.wait_for_timeout(500)

# 确认取消
confirm_btn = page.locator('button:has-text("确认")')
if confirm_btn.count() > 0:
    confirm_btn.click()
```

### 3.2 取消所有订单

**推荐方式：使用API**（更快）
```
POST /bapi/asset/v1/private/alpha-trade/order/cancel-all
参数: { "symbol": "ZENT" }
```

**备选方式：使用Web DOM**（点击"全部取消"按钮）
```python
# 点击"全部取消"按钮
cancel_all_btn = page.locator('div.text-TextLink.cursor-pointer:has-text("全部取消")')
if cancel_all_btn.count() > 0:
    cancel_all_btn.first.click()
    page.wait_for_timeout(1000)

    # 确认
    confirm_btn = page.locator('button:has-text("确认")')
    if confirm_btn.count() > 0:
        confirm_btn.click()
```

---

## 四、完整交易循环流程图

```
┌─────────────────────────────────────────────────────────┐
│                    启动Web交易                           │
│          (用户点击"启动Web交易"按钮)                      │
└────────────────────┬────────────────────────────────────┘
                     │
                     ▼
         ┌───────────────────────┐
         │  1. 查询代币信息 (API) │
         │     验证代币是否存在    │
         └───────────┬───────────┘
                     │
                     ▼
         ┌───────────────────────┐
         │  2. 导航到交易页面     │
         │     (Playwright DOM)   │
         └───────────┬───────────┘
                     │
                     ▼
    ┌────────────────────────────────────┐
    │         开始交易循环                │
    │  (直到达到目标交易量或手动停止)     │
    └────────────┬───────────────────────┘
                 │
                 ▼
    ┌────────────────────────┐
    │  3. 获取当前市价 (API) │
    └────────────┬───────────┘
                 │
                 ▼
    ┌────────────────────────┐
    │  4. 计算买入价格       │
    │     (根据策略)         │
    └────────────┬───────────┘
                 │
                 ▼
    ┌────────────────────────────┐
    │  5. 执行买入操作           │
    │     - 切换到买入标签       │
    │     - 填入价格和数量       │
    │     - 勾选反向订单(可选)   │
    │     - 填入卖出价格(可选)   │
    │     - 点击买入 → 确认      │
    │     - 处理2FA(如需要)      │
    │     (Playwright DOM)       │
    └────────────┬───────────────┘
                 │
                 ▼
    ┌────────────────────────────┐
    │  6. 等待买单成交           │
    │     - 轮询查询订单状态     │
    │     - 检查是否FILLED       │
    │     (API查询)              │
    └────────────┬───────────────┘
                 │
                 ▼
    ┌────────────────────────────┐
    │  买单成交？                │
    └─────┬──────────────────┬───┘
          │ 是               │ 否(超时)
          ▼                  ▼
    ┌─────────────┐    ┌──────────────┐
    │ 7. 计算卖出 │    │  取消买单    │
    │    价格     │    │  重新开始    │
    └─────┬───────┘    └──────────────┘
          │
          ▼
    ┌────────────────────────────┐
    │  8. 执行卖出操作           │
    │     (如果未启用反向订单)   │
    │     - 切换到卖出标签       │
    │     - 填入价格和数量       │
    │     - 点击卖出 → 确认      │
    │     - 处理2FA(如需要)      │
    │     (Playwright DOM)       │
    └────────────┬───────────────┘
                 │
                 ▼
    ┌────────────────────────────┐
    │  9. 等待卖单成交           │
    │     (API查询)              │
    └────────────┬───────────────┘
                 │
                 ▼
    ┌────────────────────────────┐
    │  卖单成交？                │
    └─────┬──────────────────┬───┘
          │ 是               │ 否(超时)
          ▼                  ▼
    ┌─────────────┐    ┌──────────────┐
    │ 一轮完成    │    │  取消卖单    │
    │ 累计交易量  │    │  重新开始    │
    └─────┬───────┘    └──────────────┘
          │
          ▼
    ┌────────────────────────────┐
    │  检查是否达到目标交易量     │
    └─────┬──────────────────┬───┘
          │ 否               │ 是
          │                  ▼
          │            ┌──────────────┐
          │            │  交易完成    │
          │            │  显示结果    │
          │            └──────────────┘
          │
          └──────► 返回步骤3，继续下一轮
```

---

## 五、GUI界面需要添加的组件

### 5.1 反向订单配置（在统一模式配置中）

```python
# 在 create_trading_config() 中添加
reverse_order_frame = ctk.CTkFrame(params_frame)
reverse_order_frame.pack(fill="x", pady=5)

self.enable_reverse_order_var = tk.BooleanVar(value=False)
reverse_checkbox = ctk.CTkCheckBox(
    reverse_order_frame,
    text="启用反向订单（买入后自动挂卖单，无需等待成交）",
    variable=self.enable_reverse_order_var,
    font=self.font_normal
)
reverse_checkbox.pack(anchor="w", padx=10, pady=5)

# 提示信息
reverse_info = ctk.CTkLabel(
    reverse_order_frame,
    text="注意：启用反向订单后，买单会同时挂上卖单，卖出价格根据策略自动计算",
    font=self.font_small,
    text_color="gray"
)
reverse_info.pack(anchor="w", padx=30, pady=2)
```

---

## 六、错误处理

### 6.1 常见错误场景

| 错误场景 | 处理方式 |
|---------|---------|
| 代币不存在 | API查询失败，提示用户检查代币符号 |
| 浏览器崩溃 | 捕获异常，尝试重启浏览器 |
| 页面加载超时 | 重试3次，失败后跳过该用户 |
| 元素定位失败 | 等待更长时间，或刷新页面 |
| 订单超时未成交 | 取消订单，重新下单 |
| 余额不足 | 跳过该用户，记录日志 |
| 2FA验证失败 | 重新生成验证码，最多重试3次 |
| 网络错误 | 等待5秒后重试 |

### 6.2 异常处理示例

```python
def execute_buy_order_with_retry(page, buy_price, quantity, max_retries=3):
    """执行买入订单（带重试）"""
    for attempt in range(max_retries):
        try:
            # 执行买入操作
            execute_buy_order(page, buy_price, quantity)
            return {'success': True}

        except TimeoutError:
            logger.warning(f"买入超时，第 {attempt + 1} 次重试")
            if attempt < max_retries - 1:
                time.sleep(2)
                continue
            else:
                return {'success': False, 'error': '买入超时'}

        except ElementNotFoundError as e:
            logger.error(f"元素定位失败: {e}")
            # 尝试刷新页面
            page.reload()
            page.wait_for_timeout(3000)
            if attempt < max_retries - 1:
                continue
            else:
                return {'success': False, 'error': '页面元素定位失败'}

        except Exception as e:
            logger.error(f"未知错误: {e}")
            return {'success': False, 'error': str(e)}
```

---

## 七、与Alpha交易的对比

| 功能 | Alpha交易 (API) | Web交易 (混合模式) |
|-----|----------------|-------------------|
| 查询代币信息 | API | **API** (相同) |
| 获取市价 | API | **API** (相同) |
| 下买单 | API POST请求 | **Playwright填表+点击** ⚠️ |
| 下卖单 | API POST请求 | **Playwright填表+点击** ⚠️ |
| 查询订单状态 | API | **API** (相同) |
| 查询余额 | API | **API** (相同) |
| 取消订单 | API | **API**（推荐）或DOM |
| 反向订单 | API参数传递 | Playwright勾选checkbox |
| 2FA验证 | 不需要 | 需要自动填入 |
| 执行速度 | 快（~100ms） | 中（下单~3秒，查询~100ms） |
| 稳定性 | 高 | 中（下单依赖页面结构，查询稳定） |

**标注说明**：
- ⚠️ = 必须使用DOM操作，不能使用API
- 其他功能都优先使用API

---

## 八、总结

Web交易的核心思路：

1. **查询用API** - 快速、稳定、准确
2. **下单用DOM** - 模拟真实用户操作
3. **策略逻辑相同** - 与Alpha交易完全一致
4. **流程相同** - 查代币 → 获取价格 → 下买单 → 等成交 → 下卖单 → 等成交 → 循环

**关键差异**：
- Alpha交易：一个API调用完成下单
- Web交易：需要7-8个DOM操作步骤完成下单

**优势**：
- 不受API限制
- 更接近真实用户行为

**劣势**：
- 速度较慢
- 依赖页面结构稳定性
- 需要处理2FA
