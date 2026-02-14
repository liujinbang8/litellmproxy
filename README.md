# LiteLLM Proxy + Windows AD/本地账号双通道登录

> 完整环境搭建、部署、运维手册请见：`docs/ENV_DEPLOY_OPS_MANUAL.md`

本项目为 LiteLLM Proxy 增加统一认证层，支持两种登录渠道：

- **AD 域账号登录（LDAP）**
- **本地账号登录（配置在环境变量）**

客户可以根据实际情况选择：只开本地、只开AD、或两者并行。

## 已实现能力

- 统一登录入口 `POST /auth/login`
- 兼容入口：`POST /auth/ad/login`、`POST /auth/local/login`
- 支持 `AUTH_MODE=local|ad|both`
- AD 多 LDAP 服务器故障切换
- 本地账号支持明文密码与 `sha256$...` 哈希密码
- 登录成功签发 JWT（Bearer Token）并保护 LiteLLM Proxy 接口

## 关键配置

```env
AUTH_MODE=both
LOCAL_AUTH_ENABLED=true
LOCAL_USERS=admin:ChangeMe123
LDAP_SERVERS=10.253.47.115:389,10.253.47.120:389
LDAP_BASE_DN=DC=kingstar,DC=com
LDAP_BIND_USER=ldap@kingstar.com
LDAP_BIND_PASSWORD=Kayak2018!
JWT_SECRET=PLEASE_CHANGE_ME
```

## 启动

```bash
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --host 0.0.0.0 --port 4000
```

## 登录示例

### 1) 自动渠道（根据 AUTH_MODE）

```bash
curl -X POST 'http://127.0.0.1:4000/auth/login' \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"ChangeMe123","auth_channel":"auto"}'
```

### 2) 强制本地用户登录

```bash
curl -X POST 'http://127.0.0.1:4000/auth/local/login' \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"ChangeMe123"}'
```

### 3) 强制 AD 域用户登录

```bash
curl -X POST 'http://127.0.0.1:4000/auth/ad/login' \
  -H 'Content-Type: application/json' \
  -d '{"username":"your_ad_user","password":"your_password"}'
```

## 访问 LiteLLM Proxy

登录成功后使用：

```bash
-H "Authorization: Bearer <JWT>"
```

## 安全建议

- 生产环境请改用 LDAPS（636）并启用证书校验。
- 不要在仓库里保存真实 LDAP 账号密码。
- `LOCAL_USERS` 建议使用 `sha256$...` 哈希而非明文。
- `JWT_SECRET` 必须使用高强度随机字符串。
