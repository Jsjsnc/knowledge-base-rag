[CmdletBinding()]
param(
    [switch]$ConfirmPaidRun,
    [string]$ApiToken,
    [int[]]$ChunkSizes = @(300, 500, 800),
    [double]$OverlapRatio = 0.15,
    [int]$Port = 8000
)

$ErrorActionPreference = 'Stop'

if (-not $ConfirmPaidRun) {
    throw 'This experiment uses real Embedding APIs. Pass -ConfirmPaidRun explicitly.'
}
if ([string]::IsNullOrWhiteSpace($ApiToken)) {
    $ApiToken = $env:EVALUATION_API_TOKEN
}
if ([string]::IsNullOrWhiteSpace($ApiToken)) {
    throw 'A JWT access token is required. Pass -ApiToken or set EVALUATION_API_TOKEN.'
}
if ($OverlapRatio -lt 0 -or $OverlapRatio -ge 0.5) {
    throw 'OverlapRatio must be at least 0 and below 0.5.'
}

$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$backendRoot = Join-Path $projectRoot 'backend'
$python = Join-Path $backendRoot '.venv\Scripts\python.exe'
$dataset = Join-Path $projectRoot 'data\evaluation\v2\retrieval_questions_v2.jsonl'
$documents = Join-Path $projectRoot 'data\evaluation\v2\documents'
$resultRoot = Join-Path $projectRoot 'evaluation-results\v2-chunk-ablation'
$logRoot = Join-Path $projectRoot 'tmp\evaluation-v2'
$baseUrl = "http://127.0.0.1:$Port"

if (-not (Test-Path -LiteralPath $python)) {
    throw "Backend virtual environment not found: $python"
}

New-Item -ItemType Directory -Force -Path $resultRoot, $logRoot | Out-Null

$originalChunkSize = $env:CHUNK_SIZE
$originalChunkOverlap = $env:CHUNK_OVERLAP
$originalEvaluationApiToken = $env:EVALUATION_API_TOKEN
$env:EVALUATION_API_TOKEN = $ApiToken
$knowledgeBases = [ordered]@{}

Push-Location $backendRoot
try {
    $providerState = & $python -c `
        'from app.core.config import get_settings; s=get_settings(); print(s.embedding_provider, int(bool(s.embedding_api_key)), s.embedding_model, sep=chr(124))'
    if ($LASTEXITCODE -ne 0) {
        throw 'Unable to read the backend model configuration.'
    }
    $providerParts = $providerState.Trim() -split '\|'
    if ($providerParts[0] -ne 'openai_compatible' -or $providerParts[1] -ne '1') {
        throw 'A configured openai_compatible Embedding provider is required.'
    }

    $apiAlreadyRunning = $false
    try {
        $existingResponse = Invoke-WebRequest `
            -UseBasicParsing `
            -Uri "$baseUrl/api/v1/health" `
            -TimeoutSec 1
        $apiAlreadyRunning = $existingResponse.StatusCode -eq 200
    }
    catch {
        $apiAlreadyRunning = $false
    }
    if ($apiAlreadyRunning) {
        throw "An API is already running on port $Port. Stop it before the ablation."
    }

    foreach ($chunkSize in $ChunkSizes) {
        if ($chunkSize -lt 100) {
            throw "Invalid chunk size: $chunkSize"
        }
        $chunkOverlap = [Math]::Round($chunkSize * $OverlapRatio)
        $env:CHUNK_SIZE = [string]$chunkSize
        $env:CHUNK_OVERLAP = [string]$chunkOverlap

        $stdoutLog = Join-Path $logRoot "uvicorn-$chunkSize.stdout.log"
        $stderrLog = Join-Path $logRoot "uvicorn-$chunkSize.stderr.log"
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

        try {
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
                throw "FastAPI did not become ready for chunk size $chunkSize."
            }

            $prepareOutput = & $python -m app.evaluation.cli prepare `
                --base-url $baseUrl `
                --documents-dir $documents `
                --name "V2 Chunk $chunkSize"
            if ($LASTEXITCODE -ne 0) {
                throw "Knowledge base preparation failed for chunk size $chunkSize."
            }
            $idLine = $prepareOutput | Where-Object { $_ -like 'knowledge_base_id=*' }
            if (-not $idLine) {
                throw "Preparation output did not contain a knowledge base ID: $prepareOutput"
            }
            $knowledgeBaseId = ($idLine -split '=', 2)[1].Trim()
            $knowledgeBases[[string]$chunkSize] = $knowledgeBaseId

            $variantOutput = Join-Path $resultRoot "chunk-$chunkSize"
            & $python -m app.evaluation.cli run `
                --base-url $baseUrl `
                --knowledge-base-id $knowledgeBaseId `
                --dataset $dataset `
                --documents-dir $documents `
                --modes hybrid `
                --output-dir $variantOutput
            if ($LASTEXITCODE -ne 0) {
                throw "Hybrid evaluation failed for chunk size $chunkSize."
            }
        }
        finally {
            if ($server -and -not $server.HasExited) {
                Stop-Process -Id $server.Id
                $server.WaitForExit()
            }
        }
    }
}
finally {
    $env:CHUNK_SIZE = $originalChunkSize
    $env:CHUNK_OVERLAP = $originalChunkOverlap
    $env:EVALUATION_API_TOKEN = $originalEvaluationApiToken
    Pop-Location
}

Write-Output 'Chunk ablation completed.'
$knowledgeBases.GetEnumerator() | ForEach-Object {
    Write-Output ("chunk_size={0} knowledge_base_id={1}" -f $_.Key, $_.Value)
}
