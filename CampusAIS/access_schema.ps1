# DAO初始化脚本：只负责创建Access容器与保存查询，日常业务写入仍由Python统一办理。
# DbPath为目标账套；Mode区分新建与保存查询；QueryFile提供查询名及SQL定义。
param([string]$DbPath,[string]$Mode,[string]$QueryFile)
$ErrorActionPreference='Stop'
# 使用Access DAO引擎建立或打开.accdb，实际数据规则由后续建表程序添加。
$engine=New-Object -ComObject DAO.DBEngine.120
if($Mode -eq 'create'){
    $database=$engine.CreateDatabase($DbPath,';LANGID=0x0409;CP=1252;COUNTRY=0',128)
} else {
    $database=$engine.OpenDatabase($DbPath)
    $queries=Get-Content -Raw -Encoding UTF8 -LiteralPath $QueryFile | ConvertFrom-Json
# 逐个建立命名QueryDef；遇到错误给出具体查询名，便于定位原始SQL。
    foreach($entry in $queries.PSObject.Properties){
        try { $query=$database.CreateQueryDef($entry.Name,[string]$entry.Value); $query.Close() }
        catch { throw ("Query "+$entry.Name+" : "+$_.Exception.Message) }
    }
}
# 释放数据库句柄，避免初始化结束后继续占用文件。
$database.Close()

