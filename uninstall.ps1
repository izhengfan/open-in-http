#Requires -Version 5.1
<#
    移除 install.ps1 添加的右键菜单。
#>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'

$verbKeys = @(
    'HKCU:\Software\Classes\Directory\shell\OpenInHttp',
    'HKCU:\Software\Classes\Directory\Background\shell\OpenInHttp',
    'HKCU:\Software\Classes\Drive\shell\OpenInHttp',
    'HKCU:\Software\Classes\DesktopBackground\Shell\OpenInHttp',
    'HKCU:\Software\Classes\Directory\shell\OpenInHttpShared',
    'HKCU:\Software\Classes\Directory\Background\shell\OpenInHttpShared',
    'HKCU:\Software\Classes\Drive\shell\OpenInHttpShared',
    'HKCU:\Software\Classes\DesktopBackground\Shell\OpenInHttpShared'
)

$removed = 0
foreach ($key in $verbKeys) {
    if (Test-Path -Path $key) {
        Remove-Item -Path $key -Recurse -Force
        Write-Host "已删除 $key"
        $removed++
    }
}

if ($removed -eq 0) {
    Write-Host '没有找到已安装的菜单项。' -ForegroundColor Yellow
}
else {
    Write-Host '卸载完成。' -ForegroundColor Green
}
