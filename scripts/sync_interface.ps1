# PC 端清单同步：whmx/interface.json -> interface.json（相对脚本目录）
# 与 scripts/sync_interface.py 同逻辑：resource path 改写 + tools 组名转换 + 保留 github/version
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$src = Join-Path $root "whmx\interface.json"
$dst = Join-Path $root "interface.json"
$data = Get-Content $src -Raw -Encoding UTF8 | ConvertFrom-Json
foreach ($r in $data.resource) { $r.path = @("{PROJECT_DIR}/whmx") }
foreach ($g in $data.group) { if ($g.name -eq "tools") { $g.label = "额外队列" } }
# 保留 GitHub 更新源与 PC 版本号：这两项不在 whmx/interface.json 里，由打包时的 sync_interface.py
# 注入、应用内更新后由壳写回。丢了壳会提示「暂不支持 GitHub」，或把版本当成任务包版本而永远认为有新版
try {
    $old = Get-Content $dst -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($k in @("github", "version")) {
        $p = $old.PSObject.Properties[$k]
        if ($p -and $p.Value) { $data | Add-Member -NotePropertyName $k -NotePropertyValue $p.Value -Force }
    }
} catch { }
$data | ConvertTo-Json -Depth 100 | Set-Content $dst -Encoding UTF8
Write-Host "synced -> $dst"
