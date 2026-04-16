#Requires -Version 5.1
<#
.SYNOPSIS
    평일 지정 시각에 run_scheduled.bat 을 실행하는 Windows 작업을 등록합니다.
.DESCRIPTION
    저장소 tools 폴더 기준 상위가 프로젝트 루트입니다. WakeToRun(절전 해제)을 켭니다.
    관리자 PowerShell에서 실행하는 것을 권장합니다.
.PARAMETER Time
    매일(평일) 실행 시각. 예: 07:00
.PARAMETER TaskName
    작업 스케줄러에 표시될 이름
.PARAMETER Unregister
    등록된 작업만 제거합니다.
#>
param(
    [string]$Time = '07:00',
    [string]$TaskName = 'jio_english_daily',
    [switch]$Unregister
)

$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$wrapper = Join-Path $repoRoot 'run_scheduled.bat'

if (-not (Test-Path -LiteralPath $wrapper)) {
    throw "run_scheduled.bat 없음: $wrapper"
}

if ($Unregister) {
    Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue |
        Unregister-ScheduledTask -Confirm:$false
    Write-Host "제거됨: $TaskName"
    exit 0
}

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    Write-Warning '관리자가 아닙니다. 등록은 되지만 WakeToRun 등이 무시될 수 있습니다.'
}

Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue |
    Unregister-ScheduledTask -Confirm:$false

$action = New-ScheduledTaskAction -Execute $wrapper -WorkingDirectory $repoRoot
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday -At $Time
$userId = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $userId -LogonType Interactive

$settings = New-ScheduledTaskSettingsSet `
    -WakeToRun `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries:$false `
    -DontStopIfGoingOnBatteries:$false `
    -MultipleInstances IgnoreNew

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $principal `
    -Settings $settings -Description "jio_english: $wrapper (평일 $Time, 절전 해제)"

Write-Host "등록 완료: 작업 이름=$TaskName 시각=$Time 경로=$wrapper"
Write-Host "전원 옵션에서 '타이머로 깨우기' 허용 여부를 확인하세요. (설계서 §4.1)"
