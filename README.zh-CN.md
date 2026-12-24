<div align="center">
<img src="src/uvdesk/static/icon.svg" width="76" alt="">

# uvdesk

**给 [uv](https://github.com/astral-sh/uv) 补上图形界面。**<br>
电脑上有哪些 Python 项目、装了什么、哪些过时、哪些有漏洞、谁占了硬盘，一个窗口看完。

[English](README.md) | 简体中文

<img src="docs/project-zh.png" width="900" alt="uvdesk 的项目页：包大小分布图，以及版本、可升级版本和已知漏洞的表格">
</div>

## 启动

有 uv 就能直接运行，不用安装：

```sh
uvx --from git+https://github.com/Vist233/uvdesk uvdesk ~/code
```

`~/code` 换成你存放项目的文件夹。想长期使用：`uv tool install git+https://github.com/Vist233/uvdesk`，之后运行 `uvdesk ~/code`。在窗口里添加的文件夹会被记住，以后直接运行 `uvdesk` 即可。

## 能做什么

- **项目**：自动找出文件夹下的项目（最多六层，包括 workspace），点一下就能添加、移除、升级包，支持依赖组。
- **“为什么会有它？”**：点开一个包，看到是谁把它带进来的，例如 `httpx → httpcore`。
- **过时的包**：哪些能升级，哪些被你自己写的版本范围卡住了。
- **安全检查**：已知漏洞，以及修复它的版本（`uv audit`）。
- **环境大小分布图**：一眼看出哪个包最占空间。
- **磁盘空间**：列出每个 `.venv` 的大小，不用的直接删，之后点“同步”就能按 `uv.lock` 恢复。
- **工具和 Python 版本**：安装、升级、卸载。
- **撤销**：刚对项目做的改动可以撤回，`pyproject.toml` 和 `uv.lock` 恢复原样。
- **显示命令**：每次点击都会显示实际执行的 `uv` 命令和输出，可以照着学，也可以放进脚本。

<div align="center"><img src="docs/disk-zh.png" width="900" alt="磁盘空间页：uv 缓存和每个虚拟环境的大小"></div>

## 说明

- 一个没有依赖的小 Python 程序，所有操作都交给 `uv` 执行。只有“撤销”和你主动删除环境时，它才会自己改动文件。
- 数据都留在本机：只监听 `127.0.0.1`，每次启动更换访问令牌，没有任何统计上报。查询包信息时连接 PyPI；uv 自己会连接包索引，安全检查时连接 [OSV](https://osv.dev)。
- 支持 Linux、macOS、Windows，需要 Python 3.11 以上（没有的话 uv 会自动下载）。界面有中文和英文。
- 部分数据来自 uv 标为实验性的输出（`audit`、JSON 列表）。如果新版 uv 导致出错，请提 issue。
- 需要较新的 uv。旧版缺少部分命令（例如 `uv audit`），这时 uvdesk 会显示 uv 的报错，更新 uv 即可。
- 同步、升级、移除和撤销使用普通的 `uv sync`，它会移除手动安装的包，以及属于可选依赖或非默认依赖组的包。uvdesk 会先列出这些包并询问。
- 用 `uvx` 启动时，uvdesk 自己就在 uv 缓存里运行，因此无法清空缓存，它会告诉你退出后该执行的命令。
- 缓存和环境共享的文件，在两处都会计入大小。
- 不管理 pip、Poetry、Conda 项目。只有 `.venv` 的文件夹可以查看其中的包，不能修改。

uvdesk 是独立项目，与 Astral 无关。

## 参与开发

```sh
uv sync && uv run playwright install chromium
uv run pytest                       # 真实的 uv、真实的浏览器、临时项目
uv run uvdesk ~/code
```

界面是 `src/uvdesk/static` 里的原生 JavaScript，不需要构建。它能执行的全部命令都列在 `src/uvdesk/commands.py`。

MIT 许可证。
