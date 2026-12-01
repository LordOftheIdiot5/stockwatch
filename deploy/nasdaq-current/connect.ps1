param(
 [switch]$Setup,
 [string[]]$Csv,
 [switch]$Visible,
 [ValidateSet('msedge','chrome')][string]$Browser='msedge',
 [ValidateRange(1,10)][int]$Count=5
)
$ErrorActionPreference='Stop'
$Root=(Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$State=Join-Path $env:LOCALAPPDATA 'NordlNasdaqCurrent'
New-Item -ItemType Directory -Force $State | Out-Null
$Config=Join-Path $State 'wrangler.json'
$Snapshot=Join-Path $State 'current.tmp.json'
$Wrangler='wrangler@4.164.0'
function Run-Wrangler {
 & npx.cmd $Wrangler @args
 if($LASTEXITCODE -ne 0){throw 'Wrangler operation failed'}
}
if($Setup -and !(Test-Path $Config)){
 $cfg=@{name='stockwatch-nasdaq-display';main=(Join-Path $PSScriptRoot 'current-worker.mjs');compatibility_date='2026-12-01';workers_dev=$true}
 [IO.File]::WriteAllText($Config,($cfg|ConvertTo-Json -Depth 8),[Text.UTF8Encoding]::new($false))
 Run-Wrangler kv namespace create NASDAQ_CURRENT --config $Config --update-config
}
if(!(Test-Path $Config)){throw 'Run once with -Setup'}
$cfg=Get-Content $Config -Raw | ConvertFrom-Json
if(!($cfg.kv_namespaces | Where-Object {$_.binding -eq 'NASDAQ_CURRENT' -and $_.id -match '^[a-f0-9]{32}$'})){throw 'KV binding missing: inspect namespace creation output; do not create duplicates'}
if(!$Csv){
 & python -c "import playwright; import tzdata"
 if($LASTEXITCODE -ne 0){& python -m pip install playwright tzdata; if($LASTEXITCODE -ne 0){throw 'Browser dependency install failed'}}
}else{
 & python -c "from zoneinfo import ZoneInfo; ZoneInfo('Europe/Stockholm')"
 if($LASTEXITCODE -ne 0){& python -m pip install tzdata; if($LASTEXITCODE -ne 0){throw 'Timezone dependency install failed'}}
}
try{
 $py=@((Join-Path $Root 'scripts/nasdaq_csv_connect.py'),'--out',$Snapshot,'--count',"$Count",'--channel',$Browser)
 if($Visible){$py+='--visible'}
 if($Csv){$py+='--csv';$py+=$Csv}
 & python @py
 if($LASTEXITCODE -ne 0){throw 'CSV acquisition/validation failed; existing display unchanged'}
 # The CLI is the only writer. The Worker has no public ingestion endpoint.
 Run-Wrangler kv key put current --path $Snapshot --binding NASDAQ_CURRENT --remote --ttl 172800 --config $Config
 if($Setup){Run-Wrangler deploy --config $Config}
 Write-Host 'Snapshot uploaded; inspect https://stockwatch-nasdaq-display.gauchovidar.workers.dev/'
}finally{Remove-Item $Snapshot -ErrorAction SilentlyContinue}
