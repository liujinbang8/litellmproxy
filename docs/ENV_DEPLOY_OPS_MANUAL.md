# LiteLLM Proxy（AD/本地双通道）环境搭建、部署与运维手册

> 适用对象：实施工程师、运维工程师、安全管理员。  
> 目标：在企业内网中稳定运行 `LiteLLM Proxy + AD/本地认证网关`，并具备可观测、可回滚、可审计能力。

---

## 1. 系统概览

本项目在 LiteLLM Proxy 前增加认证层，支持以下登录模式：

- `AUTH_MODE=ad`：只允许 AD 域用户登录；
- `AUTH_MODE=local`：只允许本地账号登录；
- `AUTH_MODE=both`：两种都可用（`/auth/login` 默认 `auth_channel=auto` 时会先本地后 AD）。

核心接口：

- 健康检查：`GET /health`
- 统一登录：`POST /auth/login`
- AD 登录：`POST /auth/ad/login`
- 本地登录：`POST /auth/local/login`

---

## 2. 架构与流量路径

```text
Client
  └─> Nginx / LB (TLS)
        └─> FastAPI Auth Gateway (本项目)
              ├─ 本地认证：LOCAL_USERS
              ├─ AD认证：LDAP(s) -> 域控
              └─ 签发JWT
                    └─> 持JWT访问 LiteLLM Proxy API
```

建议组件：

1. **入口层**：Nginx/SLB，做 TLS 终止、限流、WAF；
2. **应用层**：本项目 Uvicorn/Gunicorn 进程；
3. **认证层**：AD 域控（建议 LDAPS 636）；
4. **监控层**：Prometheus + Grafana + Loki/ELK。

---

## 3. 环境要求

## 3.1 硬件建议（单实例）

- CPU：2 vCPU（建议 4 vCPU）
- 内存：4GB（建议 8GB）
- 磁盘：20GB（日志多建议 50GB+）

## 3.2 软件版本建议

- Linux：Ubuntu 22.04 / CentOS 7+ / Rocky 8+
- Python：3.10+
- 反向代理：Nginx 1.20+
- 进程托管：systemd

## 3.3 网络与防火墙

- 对客户端开放：`443`（建议）或 `4000`
- 应用到 AD：`389`（LDAP）或 `636`（LDAPS，推荐）
- 应用到模型供应商/API 网关：按实际开放

---

## 4. 目录规划与账号规范

推荐目录：

```bash
/opt/litellmproxy/
  ├─ app/
  ├─ docs/
  ├─ .env
  ├─ requirements.txt
  └─ logs/
```

系统账号建议：

- 运行账号：`litellm`（禁止 root 直接跑服务）
- 日志目录：`/var/log/litellmproxy`
- 数据/配置权限：`640`（最小权限原则）

---

## 5. 安装部署（源码方式）

## 5.1 获取代码

```bash
git clone <your_repo_url> /opt/litellmproxy
cd /opt/litellmproxy
```

## 5.2 创建 Python 虚拟环境

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

> 如内网无公网，使用企业 PyPI 镜像源（如 Nexus/Artifactory）。

## 5.3 配置环境变量

```bash
cp .env.example .env
```

关键配置说明：

- `AUTH_MODE=local|ad|both`：认证模式；
- `LOCAL_AUTH_ENABLED=true|false`：是否允许本地认证；
- `LOCAL_USERS=user1:pass1,user2:sha256$<hash>`：本地账号；
- `LDAP_SERVERS=10.253.47.115:389,10.253.47.120:389`：域控地址；
- `LDAP_BASE_DN=DC=kingstar,DC=com`；
- `LDAP_BIND_USER=ldap@kingstar.com`；
- `LDAP_BIND_PASSWORD=<强口令>`；
- `JWT_SECRET=<高强度随机串>`；
- `JWT_EXP_MINUTES=480`：Token 时长。

## 5.4 启动验证

```bash
source .venv/bin/activate
uvicorn app.main:app --host 0.0.0.0 --port 4000
```

健康检查：

```bash
curl http://127.0.0.1:4000/health
```

---

## 6. 生产部署（systemd）

创建服务文件 `/etc/systemd/system/litellmproxy.service`：

```ini
[Unit]
Description=LiteLLM Proxy Auth Gateway
After=network.target

[Service]
User=litellm
Group=litellm
WorkingDirectory=/opt/litellmproxy
EnvironmentFile=/opt/litellmproxy/.env
ExecStart=/opt/litellmproxy/.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 4000 --workers 2
Restart=always
RestartSec=5
LimitNOFILE=65535

[Install]
WantedBy=multi-user.target
```

加载并启动：

```bash
sudo systemctl daemon-reload
sudo systemctl enable litellmproxy
sudo systemctl start litellmproxy
sudo systemctl status litellmproxy
```

查看日志：

```bash
journalctl -u litellmproxy -f
```

---

## 7. Nginx 反向代理与 TLS

示例 `/etc/nginx/conf.d/litellmproxy.conf`：

```nginx
server {
    listen 443 ssl;
    server_name llm.example.com;

    ssl_certificate     /etc/nginx/certs/fullchain.pem;
    ssl_certificate_key /etc/nginx/certs/privkey.pem;

    client_max_body_size 20m;

    location / {
        proxy_pass http://127.0.0.1:4000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 300s;
    }
}
```

验证并重载：

```bash
nginx -t
systemctl reload nginx
```

---

## 8. 登录与调用流程

## 8.1 统一登录（自动模式）

```bash
curl -X POST 'https://llm.example.com/auth/login' \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"ChangeMe123","auth_channel":"auto"}'
```

## 8.2 强制 AD 登录

```bash
curl -X POST 'https://llm.example.com/auth/ad/login' \
  -H 'Content-Type: application/json' \
  -d '{"username":"your_ad_user","password":"your_password"}'
```

## 8.3 强制本地登录

```bash
curl -X POST 'https://llm.example.com/auth/local/login' \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"ChangeMe123"}'
```

## 8.4 携带 JWT 调用代理

```bash
curl 'https://llm.example.com/v1/models' \
  -H "Authorization: Bearer <JWT>"
```

---

## 9. 运维日常操作手册（Runbook）

## 9.1 服务启停

```bash
systemctl start litellmproxy
systemctl stop litellmproxy
systemctl restart litellmproxy
systemctl status litellmproxy
```

## 9.2 配置变更发布

1. 修改 `.env`（保留备份）；
2. 执行语法/配置检查；
3. 重启服务；
4. 运行健康检查和登录冒烟测试；
5. 观察 10~15 分钟错误率。

## 9.3 密码/密钥轮换

- 每 90 天轮换：`LDAP_BIND_PASSWORD`、`JWT_SECRET`；
- 轮换后强制重启服务；
- 必要时使历史 token 失效（改 `JWT_SECRET` 即可）。

## 9.4 日志管理

- 应用日志：`journalctl -u litellmproxy`；
- Nginx 访问日志：`/var/log/nginx/access.log`；
- Nginx 错误日志：`/var/log/nginx/error.log`。

建议增加日志字段：

- 请求ID、用户、`auth_source`、状态码、耗时、上游错误原因。

---

## 10. 监控与告警建议

关键指标：

- `5xx` 比例 > 1%
- 登录失败率突增
- AD 连接失败次数
- P95/P99 延迟
- 进程 CPU、内存、FD 使用率

建议告警规则：

- 连续 5 分钟健康检查失败；
- 5 分钟内 AD 认证失败率 > 30%；
- 突发大量 401（可能爆破/配置异常）。

---

## 11. 故障排查指南

## 11.1 401 Token 无效

排查：

1. 检查请求头是否带 `Bearer <JWT>`；
2. 检查 `JWT_SECRET` 是否改动；
3. 检查 token 是否过期（`JWT_EXP_MINUTES`）。

## 11.2 AD 登录失败

排查：

1. `nc -vz 10.253.47.115 389`（网络连通）
2. 校验 `LDAP_BASE_DN`、`LDAP_BIND_USER`、`LDAP_BIND_PASSWORD`
3. 检查服务端日志中的 LDAP 错误描述
4. 如可用，建议切 LDAPS 并检查证书链

## 11.3 本地登录失败

排查：

1. `AUTH_MODE` 是否允许本地；
2. `LOCAL_AUTH_ENABLED=true`；
3. `LOCAL_USERS` 格式是否正确（逗号分隔、冒号分隔）。

## 11.4 服务无法启动

排查：

1. `journalctl -u litellmproxy -n 200`
2. Python 依赖是否完整
3. 端口冲突：`ss -lntp | rg 4000`

---

## 12. 备份与恢复

需备份：

- `.env`（加密存储）
- systemd service 文件
- Nginx 配置文件
- 发布版本号（Git commit/tag）

恢复流程：

1. 恢复代码版本；
2. 恢复 `.env` 与系统服务配置；
3. 重装依赖；
4. 启动并执行健康检查与登录验证。

---

## 13. 升级与回滚策略

## 13.1 升级

1. 新版本预发布环境验证；
2. 生产灰度（单节点）
3. 观察指标后全量。

## 13.2 回滚

1. `git checkout <last_stable_tag>`
2. 恢复旧 `.env`
3. `systemctl restart litellmproxy`
4. 验证关键接口。

---

## 14. 安全基线检查清单

- [ ] 使用 HTTPS 暴露服务；
- [ ] `JWT_SECRET` 强随机且定期轮换；
- [ ] 禁止将真实账号口令提交到仓库；
- [ ] 最小权限运行账号；
- [ ] 打开访问日志与审计日志；
- [ ] 优先使用 LDAPS；
- [ ] 对登录接口加限流与爆破防护。

---

## 15. 附录：常用命令速查

```bash
# 服务状态
systemctl status litellmproxy

# 实时日志
journalctl -u litellmproxy -f

# 健康检查
curl -s http://127.0.0.1:4000/health

# 端口占用
ss -lntp | rg 4000

# Nginx 检查
nginx -t
```

