<#
.SYNOPSIS
Exports the resolution-study sample from SPS TranscriptionLog: N sampled calls plus every
other call on the same loans within +/- ContextDays (used for repeat-contact outcomes).

.DESCRIPTION
Output is RAW and UNMASKED (real borrower data). It goes to data_sps/_private/, which the
pipeline never reads. Run scripts/prepare_sps_study.py next to mask, pseudonymize and build
the pipeline input. data_sps/ is gitignored; never move these files into data/.

Sampling is reproducible: eligible calls are ordered by SHA-256(Seed + TranscriptionLogId).
Eligible = CreatedDate in [From, To), has a LoanNo, transcript >= MinBytes, and an SPS summary
(not "No Summary Available"). Oversample slightly; the prepare step drops calls under 6 turns.

.EXAMPLE
powershell -ExecutionPolicy Bypass -File tools\export_sps_study.ps1 -Top 11000
#>
param(
    [int]$Top = 11000,
    [string]$From = "2026-01-01",
    [string]$To = "2026-04-01",
    [int]$ContextDays = 30,
    [int]$MinBytes = 800,
    [string]$Seed = "ci-study-v1",
    [string]$Server = "JXSQLDMRTLBDV01",
    [string]$Database = "InternProject",
    [string]$OutputPath = (Join-Path $PSScriptRoot "..\data_sps\_private\study_export.jsonl"),
    [int]$TimeoutSeconds = 1800
)

$ErrorActionPreference = "Stop"

$query = @"
WITH eligible AS (
    SELECT t.TranscriptionLogId, t.LoanNo, t.CreatedDate
    FROM dbo.TranscriptionLog AS t
    WHERE t.CreatedDate >= @From AND t.CreatedDate < @To
      AND t.LoanNo IS NOT NULL AND t.LoanNo <> ''
      AND DATALENGTH(t.TranscriptText) >= @MinBytes
      AND t.Summary IS NOT NULL AND t.Summary NOT LIKE '{"No Summary Available%'
),
picked AS (
    SELECT TOP (@Top) e.TranscriptionLogId, e.LoanNo, e.CreatedDate
    FROM eligible AS e
    ORDER BY HASHBYTES('SHA2_256', CONCAT(@Seed, ':', e.TranscriptionLogId))
),
ctx AS (
    SELECT DISTINCT h.TranscriptionLogId
    FROM dbo.TranscriptionLog AS h
    JOIN picked AS p ON p.LoanNo = h.LoanNo
    WHERE h.CreatedDate >= DATEADD(day, -@ContextDays, p.CreatedDate)
      AND h.CreatedDate <= DATEADD(day, @ContextDays, p.CreatedDate)
)
SELECT t.TranscriptionLogId, t.LoanNo, t.CreatedBy, t.CreatedDate, t.CallId, t.SessionID,
       CASE WHEN p.TranscriptionLogId IS NULL THEN 0 ELSE 1 END AS IsSample,
       CASE WHEN p.TranscriptionLogId IS NULL THEN NULL ELSE CAST(t.TranscriptText AS varchar(max)) END AS TranscriptText,
       CAST(t.Summary AS varchar(max)) AS Summary,
       (SELECT MAX(CreatedDate) FROM dbo.TranscriptionLog) AS DataEnd
FROM ctx
JOIN dbo.TranscriptionLog AS t ON t.TranscriptionLogId = ctx.TranscriptionLogId
LEFT JOIN picked AS p ON p.TranscriptionLogId = t.TranscriptionLogId
ORDER BY t.TranscriptionLogId
"@

function Get-Value($reader, [string]$name) {
    $value = $reader[$name]
    if ($value -is [System.DBNull]) { return $null }
    if ($value -is [datetime]) { return $value.ToString("s") }
    return $value
}

$outputFile = [System.IO.Path]::GetFullPath($OutputPath)
[System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($outputFile)) | Out-Null

$connection = New-Object System.Data.SqlClient.SqlConnection "Server=$Server;Database=$Database;Integrated Security=True;Application Name=CallInsights-StudyExport"
$command = $connection.CreateCommand()
$command.CommandText = $query
$command.CommandTimeout = $TimeoutSeconds
$command.Parameters.Add("@Top", [System.Data.SqlDbType]::Int).Value = $Top
$command.Parameters.Add("@From", [System.Data.SqlDbType]::DateTime2).Value = [datetime]$From
$command.Parameters.Add("@To", [System.Data.SqlDbType]::DateTime2).Value = [datetime]$To
$command.Parameters.Add("@ContextDays", [System.Data.SqlDbType]::Int).Value = $ContextDays
$command.Parameters.Add("@MinBytes", [System.Data.SqlDbType]::Int).Value = $MinBytes
$command.Parameters.Add("@Seed", [System.Data.SqlDbType]::VarChar, 100).Value = $Seed

# UTF-8 without a BOM: the prepare step parses each line with json.loads.
$writer = New-Object System.IO.StreamWriter($outputFile, $false, (New-Object System.Text.UTF8Encoding($false)))
$written = 0; $samples = 0
$started = Get-Date
try {
    Write-Host "Querying ${Server}/${Database}: $Top sampled calls from $From to $To (+/- $ContextDays day loan context)..."
    $connection.Open()
    $reader = $command.ExecuteReader()
    while ($reader.Read()) {
        $isSample = [int](Get-Value $reader "IsSample")
        $record = [ordered]@{
            transcription_log_id = Get-Value $reader "TranscriptionLogId"
            loan_no              = Get-Value $reader "LoanNo"
            created_by           = Get-Value $reader "CreatedBy"
            created_date         = Get-Value $reader "CreatedDate"
            call_id              = Get-Value $reader "CallId"
            session_id           = Get-Value $reader "SessionID"
            is_sample            = [bool]$isSample
            transcript_text      = Get-Value $reader "TranscriptText"
            summary              = Get-Value $reader "Summary"
            data_end             = Get-Value $reader "DataEnd"
        }
        $writer.WriteLine((ConvertTo-Json $record -Compress -Depth 3))
        $written++; $samples += $isSample
        if ($written % 5000 -eq 0) { Write-Host "  $written rows..." }
    }
    $reader.Close()
}
finally {
    $writer.Dispose()
    $connection.Dispose()
}

$elapsed = [math]::Round(((Get-Date) - $started).TotalSeconds)
Write-Host "Wrote $written rows ($samples sampled calls, $($written - $samples) loan-context calls) to $outputFile in ${elapsed}s"
