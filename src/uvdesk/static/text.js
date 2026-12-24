// Every sentence of the interface, English and Chinese.
const words = {
  projects: ["Projects", "项目"], tools: ["Tools", "工具"], pythons: ["Python versions", "Python 版本"], disk: ["Disk space", "磁盘空间"],
  folders: ["Folders", "文件夹"], filter: ["Filter projects", "筛选项目"], looking: ["Looking for projects…", "正在查找项目…"],
  noProjects: ["No Python projects found here. Add the folder that holds your code.", "这里没有找到 Python 项目。请添加存放代码的文件夹。"],
  addFolder: ["Add folder", "添加文件夹"], folderHint: ["Full path, for example ~/code", "完整路径，例如 ~/code"],
  folderText: ["uvdesk looks for projects in these folders.", "uvdesk 会在这些文件夹里查找项目。"],
  remove: ["Remove", "移除"], close: ["Close", "关闭"], cancel: ["Cancel", "取消"], packages: ["packages", "个包"], noEnvironment: ["no environment", "没有虚拟环境"],
  sync: ["Sync", "同步"], syncHint: ["Install exactly what uv.lock says", "按 uv.lock 安装"], upgradeAll: ["Upgrade all", "全部升级"],
  check: ["Security check", "安全检查"], checking: ["Checking…", "检查中…"], safe: ["No known vulnerabilities", "没有已知漏洞"],
  holes: ["known vulnerabilities", "个已知漏洞"], addPackage: ["Add a package", "添加包"],
  packageHint: ["Package name, for example httpx or httpx[http2]>=0.27", "包名，例如 httpx 或 httpx[http2]>=0.27"],
  add: ["Add", "添加"], normalPlace: ["dependencies", "普通依赖"], group: ["group", "组"], extra: ["extra", "可选"], latest: ["Latest", "最新"],
  notFound: ["Not found on PyPI", "PyPI 上没有这个包"], direct: ["Yours", "你添加的"], brought: ["Brought in by others", "被其他包带入"], all: ["All", "全部"],
  outdated: ["Outdated", "可升级"], package: ["Package", "包"], version: ["Version", "版本"], range: ["Asked for", "要求"], size: ["Size", "大小"],
  upgrade: ["Upgrade", "升级"], held: ["held back by", "被限制："], raise: ["Raise limit", "放宽限制"],
  sizes: ["What fills this environment", "这个环境的空间占用"], none: ["Nothing to show.", "没有内容。"], notInstalled: ["not installed", "未安装"],
  working: ["Working", "执行中"], done: ["Done", "完成"], failed: ["Failed", "失败"], undo: ["Undo", "撤销"], stop: ["Stop", "停止"],
  why: ["Why is it here?", "为什么会有它？"], own: ["You added it yourself", "你自己添加的"], needs: ["It needs", "它依赖"], versions: ["Other version", "其他版本"], use: ["Use this version", "使用这个版本"],
  installTool: ["Install a tool", "安装工具"], toolHint: ["Tool name, for example ruff", "工具名，例如 ruff"], install: ["Install", "安装"], uninstall: ["Uninstall", "卸载"], commands: ["Commands", "命令"],
  toolText: ["Command line programs installed with uv, each in its own environment.", "用 uv 安装的命令行程序，各自有独立环境。"], noTools: ["No tools installed yet.", "还没有安装工具。"],
  pythonText: ["Installed on this computer, and what uv can download.", "这台电脑上已有的，以及 uv 可以下载的。"], installed: ["Installed", "已安装"], available: ["Available", "可下载"], system: ["not managed by uv", "不由 uv 管理"], path: ["Path", "路径"],
  diskText: ["Environments can be deleted safely when the project has a uv.lock: Sync brings them back.", "有 uv.lock 的项目可以放心删除环境，点“同步”就能恢复。"],
  cache: ["uv cache", "uv 缓存"], prune: ["Remove unused", "清理无用部分"], clean: ["Empty cache", "清空缓存"], environments: ["Environments", "虚拟环境"], project: ["Project", "项目"], used: ["Last built", "上次构建"],
  deleteEnvironment: ["Delete", "删除"], total: ["in total", "合计"], shared: ["Files shared with the cache are counted in both places.", "与缓存共享的文件在两处都会计算。"],
  confirmDelete: ["Delete the environment of", "删除这个项目的环境："], confirmLock: ["Sync brings it back.", "点“同步”就能恢复。"], confirmNoLock: ["This project has no uv.lock, so the exact versions may be lost.", "这个项目没有 uv.lock，具体版本可能无法恢复。"],
  confirmClean: ["Empty the whole cache? The next installs have to download everything again.", "清空整个缓存？之后安装需要重新下载。"], confirmUninstall: ["Uninstall", "卸载"],
  noLock: ["This project has no uv.lock yet. Sync creates it.", "这个项目还没有 uv.lock，点“同步”即可生成。"], notManaged: ["This folder has an environment but no project in a pyproject.toml, so packages are only shown.", "这个文件夹有虚拟环境，但没有 pyproject.toml 项目，因此只能查看。"],
  stopped: ["uvdesk does not answer. Was it stopped? Start it again in the terminal.", "uvdesk 没有响应。它是不是已经停止？请在终端里重新启动。"],
  alsoRemoves: ["This can remove packages", "这会移除一些包"], goOn: ["Continue", "继续"],
  alsoRemovesText: ["uv removes what a plain sync of the project does not include, for example packages installed by hand, or for an extra or a group:", "uv 会移除普通同步不包含的包，例如手动安装的包，或属于可选依赖、依赖组的包："],
  dark: ["Dark", "深色"], light: ["Light", "浅色"], other: ["中文", "English"], upToDate: ["Everything is up to date", "全部是最新版本"], fixedIn: ["fixed in", "修复于"],
};
let language = localStorage.language || (navigator.language.startsWith("zh") ? "zh" : "en");
export const t = (key) => words[key][language === "zh" ? 1 : 0];
export const isChinese = () => language === "zh";
export function switchLanguage() { language = localStorage.language = isChinese() ? "en" : "zh"; }
