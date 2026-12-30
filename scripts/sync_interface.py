# -*- coding: utf-8 -*-
"""
从仓库 whmx（单一事实源，经 whmx 目录联接读取）生成 PC 版 interface.json。

与 whmx/interface.json 的差异：resource[].path 从 {PROJECT_DIR}（手机端布局，接口与
pipeline 同目录）改写为 {PROJECT_DIR}/whmx（PC 布局，接口在工程根、资源在联接目录里）；
另注入 GitHub 更新源与 PC 发版版本号（手机端不读这两项）。
本脚本用于开发期与打包时；启动 bat/vbs 每次跑的是同逻辑的 PowerShell 版
scripts/sync_interface.ps1（它负责保留 github/version 两个字段），两者输出须一致。
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "whmx" / "interface.json"
DST = ROOT / "interface.json"

# PC 端已支持编排型任务（壳补丁四，2026-11-26：仓库识别/智能刷材料由
# Helper/OrchestratedTasks.cs 在队列里特判宿主编排）。手机端将来若再新增
# 「QueueRunner 代码特判、pipeline 无入口节点」的任务，把名字加进来即可剔除。
ORCHESTRATED_TASKS: set = set()

# GitHub 更新源：壳「检查资源/资源更新/重新下载资源全量包」读 Interface.Github（缺失则
# 弹「当前资源暂不支持 GitHub」）。格式必须严格匹配 VersionChecker.GetRepoFromUrl 的正则：
# https://github.com/{owner}/{repo}
GITHUB_URL = "https://github.com/Hya226/MaaWH-PC"


def read_release_version() -> str:
    """从 make_release.py 读 PC 发版版本号（单一事实源）。更新比较拿它与 release tag
    （vX.Y.Z）对比——若沿用任务包版本号（whmx 自己的 0.2.x），发版后会永远提示有新版。"""
    text = (ROOT / "scripts" / "make_release.py").read_text(encoding="utf-8")
    m = re.search(r'^VERSION\s*=\s*"([^"]+)"', text, re.M)
    if not m:
        raise RuntimeError("make_release.py 里找不到 VERSION")
    return m.group(1)


def main() -> int:
    data = json.loads(SRC.read_text(encoding="utf-8"))
    for r in data.get("resource", []):
        r["path"] = ["{PROJECT_DIR}/whmx"]
    # 剔除编排型任务（其专属 option 保留不删，共用 option 不受影响）
    data["task"] = [t for t in data.get("task", []) if t.get("name") not in ORCHESTRATED_TASKS]
    # PC 端组名显示转换：tools 组在 PC 上定位为「额外队列」（手机端不受影响）
    for g in data.get("group", []):
        if g.get("name") == "tools":
            g["label"] = "额外队列"
    # GitHub 更新源 + PC 发版版本号（whmx/interface.json 不写这两项，手机端不受影响）。
    # ★ 光有这两项只够「检查」：应用内更新还要求发布包过壳的校验（包内同时有 interface.json
    # 和 resource/ 目录），否则下载后报「资源包缺少 interface.json」——见 make_release.py
    data["github"] = GITHUB_URL
    data["version"] = read_release_version()
    data["description"] = (
        "MaaWH 的《物华弥新》任务包（PC 端：MaaFramework + MuMu 模拟器；"
        "与本机 E:\\MaaWH\\whmx 共享同一源，本文件由 scripts/sync_interface.py 生成，勿手改）"
    )
    DST.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已生成 {DST}（源自 {SRC}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
