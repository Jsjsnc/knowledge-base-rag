[CmdletBinding(SupportsShouldProcess = $true, ConfirmImpact = 'High')]
param(
    [string]$BaseUrl = 'http://127.0.0.1:8080/api/v1',
    [string]$Username = 'knowledge_demo',
    [string]$Password,
    [string]$KnowledgeBaseName
)

$ErrorActionPreference = 'Stop'
$BaseUrl = $BaseUrl.TrimEnd('/')
if ([string]::IsNullOrWhiteSpace($KnowledgeBaseName)) {
    $KnowledgeBaseName = -join [char[]]@(
        0x4F01, 0x4E1A, 0x5236, 0x5EA6, 0x6F14, 0x793A, 0x5E93
    )
}
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$statePath = Join-Path $projectRoot '.demo\demo-state.json'

Write-Output 'Knowledge Base RAG demo cleanup plan'
Write-Output "  API: $BaseUrl"
Write-Output "  User retained: $Username"
Write-Output "  Knowledge base deleted: $KnowledgeBaseName"
Write-Output "  Local state: $statePath"

if ($WhatIfPreference) {
    $null = $PSCmdlet.ShouldProcess($KnowledgeBaseName, 'Delete demo knowledge base')
    $null = $PSCmdlet.ShouldProcess($statePath, 'Delete local demo state')
    return
}

if ([string]::IsNullOrWhiteSpace($Password)) {
    $Password = $env:DEMO_PASSWORD
}
if ([string]::IsNullOrWhiteSpace($Password)) {
    throw 'A demo password is required. Pass -Password or set DEMO_PASSWORD.'
}

$loginBody = 'username={0}&password={1}' -f @(
    [Uri]::EscapeDataString($Username),
    [Uri]::EscapeDataString($Password)
)
$login = Invoke-RestMethod `
    -Method Post `
    -Uri "$BaseUrl/auth/login" `
    -UseBasicParsing `
    -ContentType 'application/x-www-form-urlencoded' `
    -Body $loginBody
$headers = @{ Authorization = "Bearer $($login.access_token)" }
$knowledgeBases = @(
    Invoke-RestMethod `
        -Method Get `
        -Uri "$BaseUrl/knowledge-bases?limit=100" `
        -UseBasicParsing `
        -Headers $headers
)
$targets = @($knowledgeBases | Where-Object { $_.name -eq $KnowledgeBaseName })

if ($targets.Count -eq 0) {
    Write-Output 'No matching demo knowledge base was found.'
}
else {
    foreach ($target in $targets) {
        if ($PSCmdlet.ShouldProcess(
            "$KnowledgeBaseName ($($target.id))",
            'Delete knowledge base, documents, chunks, conversations, and stored files'
        )) {
            Invoke-RestMethod `
                -Method Delete `
                -Uri "$BaseUrl/knowledge-bases/$($target.id)" `
                -UseBasicParsing `
                -Headers $headers
            Write-Output "Deleted demo knowledge base: $($target.id)"
        }
    }
}

if ((Test-Path -LiteralPath $statePath) -and
    $PSCmdlet.ShouldProcess($statePath, 'Delete local demo state')) {
    Remove-Item -LiteralPath $statePath
    Write-Output "Deleted local state: $statePath"
}

Write-Output "Demo account retained: $Username"
