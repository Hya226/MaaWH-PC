# -*- coding: utf-8 -*-
"""
MaaWH-PC 便携版打包：组装解压即用的 zip（供 GitHub Release 上传）。

用法：python scripts/make_release.py [--installer PATH]
- 组装 _dist/MaaWH-PC/（运行必需 + 任务包实体 + 一键启动脚本）
- 压缩为 _dist/MaaWH-PC-v{VERSION}.zip（改版本号只动下方 VERSION）

运行必需目录：libs / runtimes / dotnet / assets / scripts
任务包：whmx（实体拷贝，非联接）
前提：部署根已完成构建产物部署与 exe 改名（MaaWH.exe）；打包前先跑
python scripts/sync_interface.py（interface.json 须带 github + version，main 里有自检）。

★ 这个 zip 同时是壳「资源更新」的更新包，布局受壳的校验约束（VersionChecker.cs）：
- 包内某层须同时有 interface.json 和 resource/ 目录，否则报「资源包缺少 interface.json」；
- 含 libs/ 或 runtimes/ 即被认成整包，壳会把包根下的全部文件覆盖到安装目录并重启；
- 包根只能有 MaaWH.exe 一个 exe：壳靠「MFAAvalonia.dll 同目录下的可执行文件」决定重启谁；
- 包内文件名必须是带 UTF-8 标志位的标准 zip（见 main 里的压缩步骤）。
"""
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "_dist"
STAGING = DIST / "MaaWH-PC"
INSTALLER_CACHE = DIST / "runtime-installer"
INSTALLER_NAME = "windowsdesktop-runtime-10.0.12-win-x64.exe"
INSTALLER_URL = (
    "https://builds.dotnet.microsoft.com/dotnet/WindowsDesktop/10.0.12/"
    "windowsdesktop-runtime-10.0.12-win-x64.exe"
)
# 安装器放子目录，包根只留 MaaWH.exe 一个 exe（见文件头）
INSTALLER_SUBDIR = "redist"
VERSION = "0.3.1"
ZIP = DIST / f"MaaWH-PC-v{VERSION}.zip"
# 须与 sync_interface.py 的 GITHUB_URL 一致
GITHUB_URL = "https://github.com/Hya226/MaaWH-PC"
# resource/ 的占位内容（壳自带的默认样例）。别放 mfa_layout.json——那是用户的首页布局
RESOURCE_SAMPLE = {"MFAAvalonia": {"action": "DoNothing"}}

COPY_DIRS = ["libs", "runtimes", "dotnet", "assets", "scripts"]
COPY_FILES = [
    "MaaWH.exe",
    "MFAAvalonia.dll",
    "MFAAvalonia.deps.json",
    "MFAAvalonia.runtimeconfig.json",
    "libloader.dll",
    "appsettings.json",
    "interface.json",
    "DependencySetup_依赖库安装_win.bat",
    "start_maawh.bat",
    "启动 MaaWH-PC.bat",
    "启动 MaaWH-PC（静默）.vbs",
]

NOTE = """MaaWH-PC —— 《物华弥新》PC 端自动化宿主

【启动方式（二选一）】
1. 双击「第一次启动请点我.bat」：自动安装 .NET 桌面运行时（弹 UAC 点「是」），
   之后日常直接双击 MaaWH.exe 即可
2. 双击「启动 MaaWH-PC（静默）.vbs」：无需安装任何东西（无黑窗静默启动）

【环境要求】
- MuMu 模拟器 12（物华弥新定制版），adb 端口 127.0.0.1:16384
- 模拟器内游戏已登录（官服包 com.cipaishe.laigu），保持模拟器开机

【内置】
- 任务包 whmx/（全部流程与模板）
- OCR 模型与器者名单（assets/）
- 引擎 MaaFramework v5.14.2

【小工具】
- 外勤见闻识别：游戏停在【外勤见闻】列表第一页后运行
- 抽卡识别：游戏停在【招集记录】页后运行（记录累积在 data/gacha/）
- 额外队列：博物研学、冬谷竞赛等，在主页任务列表勾选运行

【升级】
- 在线升级（推荐）：「设置 → 更新设置」里点「检查资源」，有新版时点更新；或打开
  「自动更新资源」，启动时自动完成。更新会下载整包、自动覆盖程序并重启，config/、
  data/ 与首页布局保留
- 下载源保持 GitHub。代理设置留空即跟随系统代理（能直连或已开「系统代理」时留空；
  需要在壳里单独指定本地代理端口时才填，如 127.0.0.1:7890）
- 若「检查资源」提示 rate limit exceeded：GitHub 对未登录请求按出口 IP 限流（每小时
  60 次），多人共用的代理节点很常见。在「Token」里填一个 GitHub 个人访问令牌即可
  （公开仓库不需要任何权限）；或稍后再试
- 手动升级（备用）：先关闭 MaaWH，到 GitHub Releases 下载新版 zip，打开压缩包进入
  里面的 MaaWH-PC 文件夹，把全部内容复制到原安装目录（MaaWH.exe 所在目录）并选择
  替换。不要把压缩包直接解压到安装目录里——会多出一层 MaaWH-PC 子文件夹，启动的
  仍是旧版

【注意】
- 任务运行失败后是否继续，在「设置 → 游戏设置」里切换
"""

FIRST_RUN_BAT = (
    "@echo off\r\n"
    "chcp 936 >nul\r\n"
    "title MaaWH 首次启动\r\n"
    'cd /d "%~dp0"\r\n'
    "set FOUND=\r\n"
    "for /f \"tokens=*\" %%i in ('dotnet --list-runtimes 2^>nul ^| findstr /c:\"Microsoft.WindowsDesktop.App 10.\"') do set FOUND=1\r\n"
    "if defined FOUND goto :sync\r\n"
    "echo ==============================================\r\n"
    "echo  首次运行：需要安装 .NET 桌面运行时（微软官方组件）\r\n"
    "echo  弹出的用户账户控制窗口请点「是」，安装约 30 秒\r\n"
    "echo ==============================================\r\n"
    "powershell -NoProfile -Command \"Start-Process -FilePath '%~dp0"
    + INSTALLER_SUBDIR + "\\" + INSTALLER_NAME
    + "' -ArgumentList '/install','/quiet','/norestart' -Verb RunAs -Wait\"\r\n"
    "if errorlevel 1 (\r\n"
    "    echo 安装未完成。若取消了授权，可改用「启动 MaaWH-PC（静默）.vbs」启动（无需安装）。\r\n"
    "    pause\r\n"
    ")\r\n"
    ":sync\r\n"
    'powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\\sync_interface.ps1"\r\n'
    "echo 正在启动 MaaWH...\r\n"
    'start "" "%~dp0MaaWH.exe"\r\n'
    "exit /b 0\r\n"
)


def main() -> int:
    installer = Path(sys.argv[sys.argv.index("--installer") + 1]) if "--installer" in sys.argv \
        else INSTALLER_CACHE / INSTALLER_NAME
    if not installer.exists():
        print(f"下载运行时安装器 -> {installer}")
        installer.parent.mkdir(parents=True, exist_ok=True)
        r = subprocess.run(["curl", "-sL", "-o", str(installer), INSTALLER_URL])
        if r.returncode != 0 or not installer.exists() or installer.stat().st_size < 10_000_000:
            print("安装器下载失败", file=sys.stderr)
            return 1

    # 重建 staging
    if STAGING.exists():
        shutil.rmtree(STAGING)
    STAGING.mkdir(parents=True)
    for d in COPY_DIRS:
        # __pycache__ 是本地跑脚本产生的缓存，不进发布包
        shutil.copytree(ROOT / d, STAGING / d, ignore=shutil.ignore_patterns("__pycache__"))
    for f in COPY_FILES:
        shutil.copy2(ROOT / f, STAGING / f)

    # 清单自检：壳的更新检查靠 github 找更新源、靠 version 对比 release 标签。
    # 漏跑 sync_interface.py（或部署了旧清单）就在这里拦下，别发出一个查不到更新的包
    iface = json.loads((STAGING / "interface.json").read_text(encoding="utf-8-sig"))
    if iface.get("github") != GITHUB_URL or str(iface.get("version")) != VERSION:
        print(
            f"interface.json 的更新信息不对：github={iface.get('github')!r} "
            f"version={iface.get('version')!r}，应为 {GITHUB_URL} / {VERSION}。"
            "先跑 python scripts/sync_interface.py 再打包",
            file=sys.stderr,
        )
        return 1

    # 任务包实体拷贝（联接会自动展开为内容）
    shutil.copytree(ROOT / "whmx", STAGING / "whmx")
    # resource/ 占位：过壳的更新校验用（见文件头）
    sample = STAGING / "resource" / "base" / "pipeline" / "sample.json"
    sample.parent.mkdir(parents=True)
    sample.write_text(json.dumps(RESOURCE_SAMPLE, indent=2) + "\n", encoding="utf-8")

    # 一键启动与说明
    (STAGING / "第一次启动请点我.bat").write_bytes(FIRST_RUN_BAT.encode("gbk"))
    (STAGING / INSTALLER_SUBDIR).mkdir(exist_ok=True)
    shutil.copy2(installer, STAGING / INSTALLER_SUBDIR / INSTALLER_NAME)
    (STAGING / "使用说明.txt").write_text(NOTE, encoding="utf-8")

    # 压缩：用 zipfile 写——非 ASCII 文件名按 UTF-8 存并置 UTF-8 标志位。别用 tar.exe：它把中文名
    # 按 GBK 存且不置标志，壳的更新器（SharpCompress）会按 UTF-8 解成乱码，应用内更新后中文名文件
    # 全部变成乱码副本（原文件没被覆盖），流程节点重名、任务包加载失败
    if ZIP.exists():
        ZIP.unlink()
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for dirpath, _, filenames in os.walk(STAGING):
            for name in sorted(filenames):
                fp = Path(dirpath) / name
                zf.write(fp, arcname="MaaWH-PC/" + fp.relative_to(STAGING).as_posix())
    mb = ZIP.stat().st_size / 1024 / 1024
    print(f"完成：{ZIP}（{mb:.1f} MB，{sum(len(f) for _, _, f in os.walk(STAGING))} 个文件）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
