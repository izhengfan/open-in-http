#Requires -Version 5.1
<#
    移除 install.ps1 添加的右键菜单。
#>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$IsZh = [System.Globalization.CultureInfo]::CurrentUICulture.TwoLetterISOLanguageName -eq 'zh'
$T = if ($IsZh) {
    @{
        Removed  = '已删除 {0}'
        NotFound = '没有找到已安装的菜单项。'
        Done     = '卸载完成。'
    }
}
else {
    @{
        Removed  = 'Removed {0}'
        NotFound = 'No installed menu entries were found.'
        Done     = 'Uninstall complete.'
    }
}

$verbKeys = @(
    'HKCU:\Software\Classes\Directory\shell\OpenInHttp',
    'HKCU:\Software\Classes\Directory\Background\shell\OpenInHttp',
    'HKCU:\Software\Classes\Drive\shell\OpenInHttp',
    'HKCU:\Software\Classes\DesktopBackground\Shell\OpenInHttp',
    'HKCU:\Software\Classes\Directory\shell\OpenInHttpShared',
    'HKCU:\Software\Classes\Directory\Background\shell\OpenInHttpShared',
    'HKCU:\Software\Classes\Drive\shell\OpenInHttpShared',
    'HKCU:\Software\Classes\DesktopBackground\Shell\OpenInHttpShared',
    'HKCU:\Software\Classes\Directory\shell\OpenInHttpSharedUpload',
    'HKCU:\Software\Classes\Directory\Background\shell\OpenInHttpSharedUpload',
    'HKCU:\Software\Classes\Drive\shell\OpenInHttpSharedUpload',
    'HKCU:\Software\Classes\DesktopBackground\Shell\OpenInHttpSharedUpload'
)

$removed = 0
foreach ($key in $verbKeys) {
    if (Test-Path -Path $key) {
        Remove-Item -Path $key -Recurse -Force
        Write-Host ($T.Removed -f $key)
        $removed++
    }
}

if ($removed -eq 0) {
    Write-Host $T.NotFound -ForegroundColor Yellow
}
else {
    Write-Host $T.Done -ForegroundColor Green
}
