# 交易查询API文档

**服务地址**: `http://YOUR_SERVER_IP:5555`

---

## 接口列表

| 接口 | 方法 | 说明 |
|------|------|------|
| `/api/volume` | GET | 查询交易量 |
| `/api/token/check` | GET | Token有效性检测 |

---

## 1. 查询交易量

查询指定用户在指定日期的交易量。

### 请求

```
GET /api/volume?users=用户名&date=日期
```

### 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| users | string | 是 | 用户名，多个用逗号分隔 |
| date | string | 否 | 查询日期，格式 `YYYY-MM-DD`，默认当天 |

### 返回

```json
{
  "success": true,
  "date": "2026-01-07",
  "summary": {
    "total_users": 2,
    "success_count": 2,
    "total_volume": 27941.79
  },
  "results": {
    "币多多1": {
      "success": true,
      "volume": {
        "total_buy_volume": 16407.04
      }
    },
    "币多多2": {
      "success": true,
      "volume": {
        "total_buy_volume": 11534.74
      }
    }
  }
}
```

### 示例

```bash
curl "http://YOUR_SERVER_IP:5555/api/volume?users=币多多1&date=2026-01-07"

curl "http://YOUR_SERVER_IP:5555/api/volume?users=币多多1,币多多2&date=2026-01-07"
```

---

## 2. Token有效性检测

检测用户Token是否有效。

### 请求

```
GET /api/token/check?users=用户名
```

### 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| users | string | 是 | 用户名，多个用逗号分隔 |

### 返回

```json
{
  "success": true,
  "summary": {
    "total": 2,
    "valid": 2,
    "expired": 0
  },
  "results": {
    "币多多1": {
      "status": "valid"
    },
    "币多多2": {
      "status": "valid"
    }
  }
}
```

### Token状态

| 状态 | 说明 |
|------|------|
| valid | Token有效 |
| expired | Token已过期 |
| error | 查询出错 |

### 示例

```bash
curl "http://YOUR_SERVER_IP:5555/api/token/check?users=币多多1,币多多2"
```

---

## 用户名参数格式

| 格式 | 示例 | 说明 |
|------|------|------|
| 单个用户 | `币多多1` | 查询单个用户 |
| 多个用户 | `币多多1,币多多2` | 逗号分隔多个用户 |
| 范围展开 | `币多多1-5` | 展开为币多多1到币多多5 |
| 混合格式 | `币多多1,3,5` | 展开为币多多1,币多多3,币多多5 |
