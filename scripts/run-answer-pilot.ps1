[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [Guid]$KnowledgeBaseId,
    [switch]$ConfirmPaidRun,
    [string]$ApiToken,
    [ValidateRange(1, 10)]
    [int]$Limit = 5,
    [int]$Port = 8000
)

$ErrorActionPreference = 'Stop'

if (-not $ConfirmPaidRun) {
    throw 'This pilot calls the answer and judge models. Pass -ConfirmPaidRun explicitly.'
}

if ([string]::IsNullOrWhiteSpace($ApiToken)) {
    $ApiToken = $env:EVALUATION_API_TOKEN
}
if ([string]::IsNullOrWhiteSpace($ApiToken)) {
    throw 'A JWT access token is required. Pass -ApiToken or set EVALUATION_API_TOKEN.'
}

$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$backendRoot = Join-Path $projectRoot 'backend'
$python = Join-Path $backendRoot '.venv\Scripts\python.exe'
$dataset = Join-Path $projectRoot 'data\evaluation\v2\retrieval_questions_v2.jsonl'
$documents = Join-Path $projectRoot 'data\evaluation\v2\documents'
$resultRoot = Join-Path $projectRoot 'evaluation-results\answer-quality'
$logRoot = Join-Path $projectRoot 'tmp\answer-evaluation'
$baseUrl = "http://127.0.0.1:$Port"
$server = $null
$previousEvaluationApiToken = $env:EVALUATION_API_TOKEN

if (-not (Test-Path -LiteralPath $python)) {
    throw "Backend virtual environment not found: $python"
}

New-Item -ItemType Directory -Force -Path $resultRoot, $logRoot | Out-Null
$env:EVALUATION_API_TOKEN = $ApiToken

Push-Location $backendRoot
try {
    $providerState = & $python -c `
        'from app.core.config import get_settings; s=get_settings(); print(s.llm_provider, int(bool(s.llm_api_key)), s.llm_model, s.embedding_provider, int(bool(s.embedding_api_key)), sep=chr(124))'
    if ($LASTEXITCODE -ne 0) {
        throw 'Unable to read the backend model configuration.'
    }
    $providerParts = $providerState.Trim() -split '\|'
    if ($providerParts[0] -ne 'openai_compatible' -or $providerParts[1] -ne '1') {
        throw 'A configured openai_compatible LLM provider is required.'
    }
    if ($providerParts[3] -eq 'openai_compatible' -and $providerParts[4] -ne '1') {
        throw 'The configured openai_compatible Embedding provider has no API key.'
    }

    try {
        $existingResponse = Invoke-WebRequest `
            -UseBasicParsing `
            -Uri "$baseUrl/api/v1/health" `
            -TimeoutSec 1
        if ($existingResponse.StatusCode -eq 200) {
            throw "An API is already running on port $Port. Stop it before the pilot."
        }
    }
    catch {
        if ($_.Exception.Message -like 'An API is already running*') {
            throw
        }
    }

    $stdoutLog = Join-Path $logRoot 'uvicorn.stdout.log'
    $stderrLog = Join-Path $logRoot 'uvicorn.stderr.log'
    $server = Start-Process `
        -FilePath $python `
        -ArgumentList @(
            '-m', 'uvicorn', 'app.main:app',
            '--host', '127.0.0.1',
            '--port', [string]$Port
        ) `
        -WorkingDirectory $backendRoot `
        -WindowStyle Hidden `
        -RedirectStandardOutput $stdoutLog `
        -RedirectStandardError $stderrLog `
        -PassThru

    $ready = $false
    for ($attempt = 1; $attempt -le 30; $attempt++) {
        if ($server.HasExited) {
            $errorText = Get-Content -LiteralPath $stderrLog -Raw -ErrorAction SilentlyContinue
            throw "FastAPI exited before readiness: $errorText"
        }
        try {
            $response = Invoke-WebRequest `
                -UseBasicParsing `
                -Uri "$baseUrl/api/v1/health/ready" `
                -TimeoutSec 2
            if ($response.StatusCode -eq 200) {
                $ready = $true
                break
            }
        }
        catch {
            Start-Sleep -Seconds 1
        }
    }
    if (-not $ready) {
        throw 'FastAPI did not become ready for the answer evaluation pilot.'
    }

    & $python -m app.evaluation.cli run-answers `
        --base-url $baseUrl `
        --knowledge-base-id $KnowledgeBaseId `
        --dataset $dataset `
        --documents-dir $documents `
        --limit $Limit `
        --output-dir $resultRoot `
        --confirm-paid-run
    if ($LASTEXITCODE -ne 0) {
        throw 'Answer evaluation pilot failed.'
    }
}
finally {
    if ($server -and -not $server.HasExited) {
        Stop-Process -Id $server.Id
        $server.WaitForExit()
    }
    $env:EVALUATION_API_TOKEN = $previousEvaluationApiToken
    Pop-Location
}

Write-Output "Answer evaluation pilot completed: questions=$Limit"
