# 卫戍协议：侵略 v1.2.0 Linux 私网部署

GitHub 源码未包含 `game_ops/`。此部署使用上游 v1.2.0 发布包内的两套 JavaScript 游戏和数据，为两个阵营加入对局聊天，并覆盖 WebSocket 修复与依赖锁。构建不使用包里的 Windows 运行时与依赖目录，也不执行 npm 安装脚本。

## 构建和启动

需要 Docker Compose v2、Python 3.11+、curl、Git，以及一个可访问 GitHub Releases 和 Docker Hub 的 Linux 主机。在仓库根目录运行：

```sh
mkdir -p build-4v4
curl -fL -o build-4v4/game.zip 'https://github.com/lanxi-whale/weishu-invasion/releases/download/v1.2.0/4v4-windows-v1.2.0.zip'
python3 deploy/prepare.py build-4v4/game.zip build-4v4/app
cp deploy/Dockerfile build-4v4/Dockerfile
docker build -t weishu-invasion:1.2.0-hardened build-4v4
export WEISHU_IMAGE=weishu-invasion:1.2.0-hardened
docker compose -p weishu-invasion -f deploy/compose.yaml up -d
```

可选的图像和音频约占 2 GB 下载空间。需要素材时，用以下命令重新创建容器；素材会以只读方式挂载，版权说明见[上游文档](https://github.com/lanxi-whale/weishu-invasion#素材)。

```sh
curl -fL -o build-4v4/assets.zip 'https://github.com/lanxi-whale/weishu-invasion/releases/download/v1.2.0/4v4-assets-v1.2.0.zip'
python3 deploy/prepare.py --assets-only build-4v4/assets.zip build-4v4/assets
export WEISHU_ASSETS_DIR="$PWD/build-4v4/assets"
docker compose -p weishu-invasion -f deploy/compose.yaml -f deploy/compose.assets.yaml up -d
```

准备脚本会核对两个发布包的 SHA-256。更新版本时，先核对上游包、校验值和补丁适用性，再重新构建。运行时关闭插件工作室和插件脚本；外部 AI 在上游发布版中已禁用。容器以非 root 用户运行，两个宿主机端口都只绑定 `127.0.0.1`。

## 玩家访问

在已经允许 SSH 访问的设备上，先连私网，再建立本机端口转发，把 `<服务器>` 换成自己的 SSH 主机名：

```sh
ssh -NT -o ExitOnForwardFailure=yes \
  -L 127.0.0.1:3100:127.0.0.1:3100 \
  -L 127.0.0.1:3101:127.0.0.1:3101 '<服务器>'
```

从 `http://localhost:3100/` 输入昵称进入大厅。单人选「个人模拟」；联机选「联合模拟 → 同盟模拟」，再选择阵营和「创建同盟」。队友在「密钥加入」输入四位同盟密钥，也可以打开邀请链接。密钥不提供网络访问权限。

选侵略阵营时，浏览器会跳到 `monster.localhost:3100`；直接访问裸地址会回到公共大厅。若浏览器无法解析该子域名，可把侵略阵营邀请链接的主机和端口替换成 `localhost:3101`，保留链接其余部分。

联机对局中点击左下角聊天图标或按 **Y** 打开，按 **Enter** 发送，按 **Esc** 收起。「我方」仅向同阵营发送；「全部」向同一局的两个阵营发送。重连会分别恢复两个频道的历史。

### 私网 HTTPS 与 QQ 群

服务器也可以使用[卫戍协议共用中转](https://github.com/Sagiri777/Stronghold-Protocol/tree/master/deploy/qq-relay)和 [AstrBot 插件](https://github.com/Sagiri777/Stronghold-Protocol/tree/master/deploy/astrbot)，通过 Tailscale Serve 提供私网 HTTPS 和 QQ 群验证。玩家从中转主机的 HTTPS `:8443` 打开大厅，选侵略阵营后会自动跳到同一主机的 `:10000`。两个入口都应转发到中转服务，以便验证和阵营切换使用同一浏览器会话。

## 运维

- `curl -fsS http://127.0.0.1:3100/healthz` 和 `curl -fsS http://127.0.0.1:3101/healthz` 检查两个阵营。
- 用启动时相同的 `docker compose` 参数执行 `ps`、`logs --tail=100`、`restart` 或 `stop`。
- 房间和进行中的对局保存在内存中。更新、重启或停止前先结束对局。
- 浏览器的 WebSocket 来源必须匹配请求的 `Host`。如另行配置反向代理，请保持对外 Host（包括端口）并转发 `/ws` 升级请求。
