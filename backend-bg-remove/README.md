# 在线抠图后端服务

这是 `tools/bg-remove/` 的独立抠图 API 服务，不作为 `privacy.hnchpower.cn` 静态页面部署。

## 本地启动

```bash
cd backend-bg-remove
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
```

健康检查：

```bash
curl http://localhost:8000/health
```

抠图接口：

```bash
curl -X POST http://localhost:8000/api/remove-background \
  -F "file=@/path/to/image.png" \
  -F "mode=standard" \
  --output bg-removed.png
```

`mode` 可选：

- `standard`：U2NETP 轻量模型，免费实例默认；最长边 2048 像素（仍可能因内存保护而拒绝大图）。
- `fine`：启用 alpha matting，适合发丝、半透明边缘；仅独立高内存服务支持。
- `anime`：插画/二次元/游戏海报素材优先；仅独立高内存服务支持。

## Docker 启动

```bash
cd backend-bg-remove
docker build -t hn-bg-remove .
docker run --rm -p 8000:8000 hn-bg-remove
```

## Render 一键部署（推荐）

仓库根目录已有 **`render.yaml`**（Blueprint）。

1. 打开 [Render Dashboard](https://dashboard.render.com) → **New** → **Blueprint**。
2. 连接 GitHub 仓库 **`wangmiao033/privacy.hnchpower.cn`**（或你 fork 的地址），选中分支 **`main`**。
3. **Apply**，等待 Docker 构建完毕（首次约 10～20 分钟，镜像较大）。
4. 服务就绪后会得到 **`https://xxxx.onrender.com`**，浏览器访问 `https://xxxx.onrender.com/health` 应看见 `{"status":"ok"}`。
5. 打开本站 **`tools/bg-remove/bg-remove-config.js`**，设置：
   ```javascript
   global.BG_REMOVE_API_BASE_URL = "https://xxxx.onrender.com";
   ```
6. 提交并部署静态站；抠图页即可使用该 API。

说明：免费实例冷启动可能较慢；轻量模型在 Docker 镜像构建时下载校验。旧客户端预热接口不加载模型，只有真实抠图操作才启动独立进程。

### Vercel 托管前端时（推荐做法）

仓库根目录已提供 **`npm run build`**（执行 `scripts/inject-bg-remove-config.js`），构建时会按环境变量写入抠图 API 地址。

1. 在 [Vercel](https://vercel.com) 打开本项目 → **Settings → Environment Variables**。
2. 新增 **`BG_REMOVE_API_BASE_URL`**，值为抠图服务的 HTTPS 根地址（无末尾 `/`），作用域勾选 **Production**（Preview 如需单独测试可再加）。
3. **Save** 后在 **Deployments** 里对最新部署 **Redeploy**。

勿把带真实 API 地址的 `bg-remove-config.js` 生成结果误提交到 Git；本地跑 `npm run build` 前若未设置该变量，会写入空字符串（与开发默认一致）。

## 部署说明

- 静态站继续部署到 `privacy.hnchpower.cn`。
- 本目录需要单独部署到 **Render、Koyeb、Railway、自有 VPS + Docker** 等，并确保公网 **HTTPS** 可访问健康检查 `GET /health`。
- 部署完成后，在静态站仓库里编辑 **`tools/bg-remove/bg-remove-config.js`**，将 `BG_REMOVE_API_BASE_URL` 设为你的服务根地址（无末尾斜杠），例如 `https://hn-bg-remove.onrender.com`。
- 公网用户浏览器**不能**访问你个人电脑上的 `http://localhost:8000`；未配置时，线上页面会显示「未配置」而不是误连本机。

### 同域反代（可选）

若希望 API 与主站同域（如 `https://privacy.hnchpower.cn/bg-api`），在 Nginx 等反代到本服务后，将 `bg-remove-config.js` 中地址写成该前缀即可（仍须为 HTTPS）。

### 浏览器报 CORS，控制台又有 502？

**502 Bad Gateway** 表示请求往往还没进到 FastAPI（容器未就绪、崩溃或内存不足等），网关返回的错误页**不带** `Access-Control-Allow-Origin`，浏览器会同时报「被 CORS 拦截」。应先排除 Render 侧问题，而不是只改 CORS。

1. 新标签打开：`https://你的服务.onrender.com/health`，应得到 `{"status":"ok"}`；若此处也是 502，打开 Render → **Logs** 看启动/崩溃原因（常见：内存不够、首次拉模型超时）。
2. 确认镜像入口为 **`uvicorn main:app`**，且进程监听 **`PORT`**（见根目录 `Dockerfile`）。
3. 前端发起的抠图地址应为 **`{API根}/api/remove-background`**，API 根不要带多余路径。

### Render 部署「要等很久」？

正常现象：**Docker 镜像**里要 `apt` 装系统库、`pip` 装 **rembg / onnxruntime** 等，镜像体积大，**单次构建常需十几分钟**。首次或缓存失效时更明显。

**注意**：若 Git 提交只改了 **`tools/bg-remove/`、`account.js` 等前端静态文件**，一般**只需让 Vercel（或你的静态托管）重新部署前端**，**不必**在 Render 上反复手动 Deploy 抠图后端——否则每次都完整跑一遍 Docker 构建，体感就会「一直卡在部署」。

只有改了 **`backend-bg-remove/`**（Python、Dockerfile、依赖）时，才需要重新部署 Render 服务。

### 内存不足（Events 里提示超过 512MB）

免费实例 **512MB**：不要自动升级。后台只允许一个重型任务；标准抠图通过独立短生命周期进程执行，400 MiB 父子 RSS 防护阈值达到上限会终止该任务并返回 503（不是硬内存保证）；结束后不保留 ONNX 内存。大图最高 2048px，其他并发返回 429。PDF 接口保持原转换引擎。

如确实需要精细边缘或插画模型，应单独部署高内存服务（不要对免费服务开启 full）。构建参数 `--build-arg BG_REMOVE_FULL=true`，运行环境 `BG_REMOVE_PROFILE=full`、`BG_REMOVE_RSS_LIMIT_MIB` 按该服务的可用内存合理设置；前端构建变量 `BG_REMOVE_HIGH_QUALITY_API_BASE_URL` 指向该独立服务。未配置时对应选项明确提示不可用，不会请求免费 API。这是可选部署路径，不自动开通付费资源。
