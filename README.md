# Lumarcade 官网

Lumarcade 是 LibrePhotos 的 Windows 本地定制版。本仓库是官网的纯静态源码：没有构建步骤、没有第三方统计、没有 Cookie，也不依赖 CDN。

## 本地预览

在本目录运行任意静态文件服务器，例如：

```powershell
python -m http.server 8090 --bind 127.0.0.1
```

然后打开 <http://127.0.0.1:8090/>。直接双击 HTML 文件也能阅读，但浏览器对 `file://` 的限制可能影响部分交互。

## 文件结构

- `index.html`：中文首页
- `changelog.html`：更新日志与版本一览
- `en/`：英文页面
- `404.html`：GitHub Pages 自定义 404
- `assets/`：样式、脚本、截图和分享图
- `robots.txt`、`sitemap.xml`：搜索引擎收录
- `CNAME`：自定义域名

## 部署到 GitHub Pages

1. 将本目录推送到公开仓库 `YuQueMAX/lumarcade-site` 的 `main` 分支根目录。
2. 在仓库 **Settings → Pages** 中选择 **Deploy from a branch**，分支为 `main`、目录为 `/ (root)`。
3. 在 **Custom domain** 填入 `1lywmpokzfs.cn` 并保存。
4. DNS 生效后，勾选 **Enforce HTTPS**。

### 阿里云 DNS

| 主机记录 | 类型 | 记录值 |
|---|---|---|
| `@` | `A` | `185.199.108.153` |
| `@` | `A` | `185.199.109.153` |
| `@` | `A` | `185.199.110.153` |
| `@` | `A` | `185.199.111.153` |
| `www` | `CNAME` | `yuquemax.github.io` |

不要同时给 `@` 添加 CNAME 或与上面冲突的 A 记录。若改用 Cloudflare Pages，则按其项目给出的地址配置 CNAME；境内服务器或 CDN 才涉及 ICP 备案。

## 更新下载信息

站点版本号、ZIP 链接、文件大小、完成时间、SHA256、首页更新摘要、更新日志和版本一览，全部由发布脚本统一更新，避免多处漏改：

```powershell
python tools/update_release.py 1.7.0.19 --notes-file ..\发布\1.7.0.19\发行说明-简.md
```

若已经准备好英文公开说明，再加 `--notes-en-file`：

```powershell
python tools/update_release.py 1.7.0.19 `
  --notes-file ..\发布\1.7.0.19\发行说明-简.md `
  --notes-en-file ..\发布\1.7.0.19\RELEASE_NOTES.en.md
```

脚本默认到 `..\发布\<版本>\` 查找 `librephotos-<版本>-windows-x64.zip` 和 `SHA256SUMS`；目录不同时用 `--release-dir`、`--zip`、`--sha256sums` 指定。执行时会：

- 校验 ZIP 内 `librephotos/build_info.json` 的版本；
- 计算真实字节数，并核对 `SHA256SUMS` 中**对应该 ZIP 文件名**的那一行；
- 拒绝含本机路径、内网 IP、库统计数字或令牌的说明文件；
- 以 ZIP 修改时间（北京时间，精确到分钟）作为完成时间，可用 `--completed-at` 覆盖；
- 同步更新中英文首页、更新日志、版本一览和 `data/releases.json`；
- 无英文说明时不虚构翻译：英文表格改为链接中文更新日志，英文首页提示以中文说明为准。

先预演或核对，不写文件：

```powershell
python tools/update_release.py 1.7.0.19 --notes-file <说明.md> --dry-run
python tools/update_release.py 1.7.0.18 --notes-file <说明.md> --check
```

`--check` 在站点与发布信息不一致时返回 1，适合提交前或 CI 检查。运行脚本自带测试：

```powershell
python tools/test_update_release.py
```

脚本只修改本仓库中的页面，不会上传 Release。发布程序 ZIP、`SHA256SUMS` 和 `RELEASE_NOTES.md` 仍按项目发布流程单独上传。

## 截图与隐私

页面截图来自演示图库，图片由程序生成，不含真实个人照片。公开发布前仍应检查截图与页面文本，确保没有真实库统计、账户、局域网地址、本机绝对路径或其他私人信息。

## 许可证

代码与文档沿用上游项目的 MIT 协议；Lumarcade 名称、标识及页面素材的权利归项目方所有。
