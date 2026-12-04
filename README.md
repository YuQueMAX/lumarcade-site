# Lumarcade 官网

Lumarcade 是 LibrePhotos 的 Windows 本地定制版。本仓库是官网的纯静态页面：无构建步骤、无第三方统计、无 Cookie，也不依赖 CDN。

## 本地预览

```powershell
python -m http.server 8090 --bind 127.0.0.1
```

打开 <http://127.0.0.1:8090/>。

## 结构

- `index.html`、`en/`：中英文首页
- `changelog.html`、`en/changelog.html`：更新日志与版本一览
- `assets/`：样式、脚本和图片
- `404.html`、`en/404.html`：自定义 404
- `robots.txt`、`sitemap.xml`、`CNAME`

## 截图与隐私

页面截图使用程序生成的示例图片，不含真实个人照片。公开发布前应检查页面文本和图片，确保没有真实库统计、账户、局域网地址、本机路径或其他私人信息。

## 许可

代码与文档沿用上游项目的 MIT 协议；Lumarcade 名称、标识及页面素材的权利归项目方所有。
