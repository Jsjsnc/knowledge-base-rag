[CmdletBinding()]
param(
    [string]$BaseUrl = 'http://127.0.0.1:8080/api/v1',
    [string]$Username = 'knowledge_demo',
    [string]$Password,
    [string]$KnowledgeBaseName,
    [switch]$ConfirmModelCalls,
    [switch]$DryRun,
    [ValidateRange(10, 1800)]
    [int]$IngestionTimeoutSeconds = 300,
    [ValidateRange(1, 30)]
    [int]$PollIntervalSeconds = 2
)

$ErrorActionPreference = 'Stop'
$BaseUrl = $BaseUrl.TrimEnd('/')
if ([string]::IsNullOrWhiteSpace($KnowledgeBaseName)) {
    $KnowledgeBaseName = -join [char[]]@(
        0x4F01, 0x4E1A, 0x5236, 0x5EA6, 0x6F14, 0x793A, 0x5E93
    )
}
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$sampleRoot = Join-Path $projectRoot 'data\samples'
$stateRoot = Join-Path $projectRoot '.demo'
$statePath = Join-Path $stateRoot 'demo-state.json'
$sampleFiles = @(
    Get-ChildItem -LiteralPath $sampleRoot -File -Filter 'synthetic-*.md' |
        Sort-Object Name
)

if ($sampleFiles.Count -eq 0) {
    throw "No synthetic Markdown files were found in $sampleRoot"
}

Write-Output 'Knowledge Base RAG demo seed plan'
Write-Output "  API: $BaseUrl"
Write-Output "  User: $Username"
Write-Output "  Knowledge base: $KnowledgeBaseName"
Write-Output "  Synthetic documents: $($sampleFiles.Count)"
$sampleFiles | ForEach-Object { Write-Output "    - $($_.Name)" }

if ($DryRun) {
    Write-Output 'DRY RUN: no API request or model call was made.'
    return
}

if (-not $ConfirmModelCalls) {
    throw 'Document ingestion generates Embeddings. Pass -ConfirmModelCalls explicitly.'
}

if ([string]::IsNullOrWhiteSpace($Password)) {
    $Password = $env:DEMO_PASSWORD
}
if ([string]::IsNullOrWhiteSpace($Password)) {
    throw 'A demo password is required. Pass -Password or set DEMO_PASSWORD.'
}

function Get-HttpStatusCode {
    param([Parameter(Mandatory = $true)]$ErrorRecord)

    $response = $ErrorRecord.Exception.Response
    if ($null -eq $response) {
        return $null
    }
    try {
        return [int]$response.StatusCode
    }
    catch {
        return $null
    }
}

function Invoke-DemoApi {
    param(
        [Parameter(Mandatory = $true)]
        [ValidateSet('Get', 'Post', 'Delete')]
        [string]$Method,
        [Parameter(Mandatory = $true)]
        [string]$Path,
        [hashtable]$Headers,
        $Body,
        [string]$ContentType = 'application/json'
    )

    $arguments = @{
        Method = $Method
        Uri = "$BaseUrl$Path"
        UseBasicParsing = $true
    }
    if ($Headers) {
        $arguments.Headers = $Headers
    }
    if ($null -ne $Body) {
        $arguments.Body = $Body
        $arguments.ContentType = $ContentType
    }
    return Invoke-RestMethod @arguments
}

function Send-DemoDocument {
    param(
        [Parameter(Mandatory = $true)]
        [string]$KnowledgeBaseId,
        [Parameter(Mandatory = $true)]
        [System.IO.FileInfo]$File,
        [Parameter(Mandatory = $true)]
        [string]$AccessToken
    )

    Add-Type -AssemblyName System.Net.Http
    $client = [System.Net.Http.HttpClient]::new()
    $multipart = [System.Net.Http.MultipartFormDataContent]::new()
    $fileContent = $null
    $response = $null
    try {
        $client.DefaultRequestHeaders.Authorization =
            [System.Net.Http.Headers.AuthenticationHeaderValue]::new('Bearer', $AccessToken)
        $fileContent = [System.Net.Http.ByteArrayContent]::new(
            [System.IO.File]::ReadAllBytes($File.FullName)
        )
        $fileContent.Headers.ContentType =
            [System.Net.Http.Headers.MediaTypeHeaderValue]::new('text/markdown')
        $multipart.Add($fileContent, 'file', $File.Name)
        $response = $client.PostAsync(
            "$BaseUrl/knowledge-bases/$KnowledgeBaseId/documents",
            $multipart
        ).GetAwaiter().GetResult()
        $json = $response.Content.ReadAsStringAsync().GetAwaiter().GetResult()
        if (-not $response.IsSuccessStatusCode) {
            throw "Upload failed for $($File.Name): HTTP $([int]$response.StatusCode) $json"
        }
        return $json | ConvertFrom-Json
    }
    finally {
        if ($response) { $response.Dispose() }
        if ($fileContent) { $fileContent.Dispose() }
        $multipart.Dispose()
        $client.Dispose()
    }
}

function Wait-DemoIngestion {
    param(
        [Parameter(Mandatory = $true)]
        [string]$JobId,
        [Parameter(Mandatory = $true)]
        [hashtable]$Headers,
        [Parameter(Mandatory = $true)]
        [string]$DocumentName
    )

    $deadline = (Get-Date).AddSeconds($IngestionTimeoutSeconds)
    do {
        $job = Invoke-DemoApi -Method Get -Path "/ingestion-jobs/$JobId" -Headers $Headers
        $status = [string]$job.status
        Write-Output (
            "  {0}: {1} / {2}% / {3}" -f
            $DocumentName,
            $status,
            $job.progress_percent,
            $job.stage
        )
        if ($status -eq 'COMPLETED') {
            return $job
        }
        if ($status -eq 'FAILED') {
            throw "Ingestion failed for ${DocumentName}: $($job.error_code) $($job.error_message)"
        }
        Start-Sleep -Seconds $PollIntervalSeconds
    } while ((Get-Date) -lt $deadline)

    throw "Ingestion timed out for $DocumentName after $IngestionTimeoutSeconds seconds."
}

$registrationBody = @{
    username = $Username
    password = $Password
} | ConvertTo-Json

try {
    $null = Invoke-DemoApi -Method Post -Path '/auth/register' -Body $registrationBody
    Write-Output "Created demo account: $Username"
}
catch {
    if ((Get-HttpStatusCode -ErrorRecord $_) -ne 409) {
        throw
    }
    Write-Output "Reusing demo account: $Username"
}

$loginBody = 'username={0}&password={1}' -f @(
    [Uri]::EscapeDataString($Username),
    [Uri]::EscapeDataString($Password)
)
$login = Invoke-DemoApi `
    -Method Post `
    -Path '/auth/login' `
    -Body $loginBody `
    -ContentType 'application/x-www-form-urlencoded'
$token = [string]$login.access_token
$headers = @{ Authorization = "Bearer $token" }

$knowledgeBases = @(Invoke-DemoApi -Method Get -Path '/knowledge-bases?limit=100' -Headers $headers)
$knowledgeBase = $knowledgeBases |
    Where-Object { $_.name -eq $KnowledgeBaseName } |
    Select-Object -First 1

if ($null -eq $knowledgeBase) {
    $knowledgeBaseBody = @{
        name = $KnowledgeBaseName
        description = 'Synthetic enterprise policies for public demos; no real company or personal data.'
    } | ConvertTo-Json
    $knowledgeBase = Invoke-DemoApi `
        -Method Post `
        -Path '/knowledge-bases' `
        -Headers $headers `
        -Body $knowledgeBaseBody
    Write-Output "Created knowledge base: $($knowledgeBase.id)"
}
else {
    Write-Output "Reusing knowledge base: $($knowledgeBase.id)"
}

$documents = @(
    Invoke-DemoApi `
        -Method Get `
        -Path "/knowledge-bases/$($knowledgeBase.id)/documents?limit=100" `
        -Headers $headers
)
$seededDocuments = @()

foreach ($file in $sampleFiles) {
    $existing = $documents |
        Where-Object { $_.latest_version.original_filename -eq $file.Name } |
        Select-Object -First 1
    if ($null -ne $existing) {
        $status = [string]$existing.ingestion_job.status
        if ($status -ne 'COMPLETED') {
            throw (
                "Existing document {0} is {1}. Resolve or delete the demo knowledge base, " +
                'then run the script again.' -f $file.Name, $status
            )
        }
        Write-Output "Skipped existing document: $($file.Name)"
        $seededDocuments += [ordered]@{
            filename = $file.Name
            document_id = [string]$existing.id
            ingestion_job_id = [string]$existing.ingestion_job.id
            action = 'reused'
        }
        continue
    }

    Write-Output "Uploading synthetic document: $($file.Name)"
    $upload = Send-DemoDocument `
        -KnowledgeBaseId ([string]$knowledgeBase.id) `
        -File $file `
        -AccessToken $token
    $null = Wait-DemoIngestion `
        -JobId ([string]$upload.ingestion_job.id) `
        -Headers $headers `
        -DocumentName $file.Name
    $seededDocuments += [ordered]@{
        filename = $file.Name
        document_id = [string]$upload.document.id
        ingestion_job_id = [string]$upload.ingestion_job.id
        action = 'uploaded'
    }
}

New-Item -ItemType Directory -Force -Path $stateRoot | Out-Null
$state = [ordered]@{
    schema_version = 1
    generated_at = (Get-Date).ToUniversalTime().ToString('o')
    base_url = $BaseUrl
    username = $Username
    knowledge_base_id = [string]$knowledgeBase.id
    knowledge_base_name = $KnowledgeBaseName
    documents = $seededDocuments
}
$state | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $statePath -Encoding utf8

Write-Output "Demo data is ready: $($knowledgeBase.id)"
Write-Output "Local state written without credentials: $statePath"
