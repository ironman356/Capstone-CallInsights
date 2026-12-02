<#
.SYNOPSIS
Exports call transcripts from the SPS InternProject TranscriptionLog table to the JSONL
format the Rank 1 pipeline reads.

.DESCRIPTION
Uses Windows authentication via the .NET SqlClient that ships with Windows, so no extra
packages are needed. Output contains real borrower data: it is written under data_sps/,
which is gitignored. Do not move it into data/ or commit it.

.EXAMPLE
powershell -ExecutionPolicy Bypass -File tools\export_sps_transcripts.ps1 -Top 5000
#>
param(
    [int]$Top = 5000,
    [ValidateSet("random", "recent")]
    [string]$Sample = "random",
    [string]$Server = "JXSQLDMRTLBDV01",
    [string]$Database = "InternProject",
    [string]$OutputPath = (Join-Path $PSScriptRoot "..\data_sps\raw\transcripts\sps_transcriptionlog.jsonl"),
    [int]$TimeoutSeconds = 1800
)

$ErrorActionPreference = "Stop"

$orderBy = if ($Sample -eq "random") { "NEWID()" } else { "t.CreatedDate DESC" }
# Pick the ids first so the sort doesn't drag the large text columns along with it.
# prev/next call dates come from the loan's full call history (not just the sample) so
# repeat-call outcomes can be computed; data_end lets the analysis drop calls whose
# follow-up window runs past the end of the extract.
$query = @"
WITH picked AS (
    SELECT TOP (@Top) t.TranscriptionLogId
    FROM dbo.TranscriptionLog AS t
    WHERE t.TranscriptText IS NOT NULL AND DATALENGTH(t.TranscriptText) > 0
    ORDER BY $orderBy
),
picked_loans AS (
    SELECT DISTINCT t.LoanNo
    FROM dbo.TranscriptionLog AS t
    JOIN picked AS p ON p.TranscriptionLogId = t.TranscriptionLogId
    WHERE t.LoanNo IS NOT NULL AND t.LoanNo <> ''
),
history AS (
    SELECT h.TranscriptionLogId,
           LAG(h.CreatedDate) OVER (PARTITION BY h.LoanNo ORDER BY h.CreatedDate, h.TranscriptionLogId) AS PrevCallDate,
           LEAD(h.CreatedDate) OVER (PARTITION BY h.LoanNo ORDER BY h.CreatedDate, h.TranscriptionLogId) AS NextCallDate,
           COUNT(*) OVER (PARTITION BY h.LoanNo) AS LoanCallCount
    FROM dbo.TranscriptionLog AS h
    JOIN picked_loans AS l ON l.LoanNo = h.LoanNo
)
SELECT t.TranscriptionLogId, t.SessionID, t.LoanSessionId, t.LoanNo, t.AgentId, t.CallId,
       t.StartTime, t.EndTime, t.CreatedDate,
       hs.PrevCallDate, hs.NextCallDate, hs.LoanCallCount,
       (SELECT MAX(CreatedDate) FROM dbo.TranscriptionLog) AS DataEnd,
       CAST(t.TranscriptText AS varchar(max)) AS TranscriptText,
       CAST(t.Summary AS varchar(max)) AS Summary
FROM dbo.TranscriptionLog AS t
JOIN picked AS p ON p.TranscriptionLogId = t.TranscriptionLogId
LEFT JOIN history AS hs ON hs.TranscriptionLogId = t.TranscriptionLogId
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

$connection = New-Object System.Data.SqlClient.SqlConnection "Server=$Server;Database=$Database;Integrated Security=True;Application Name=CallInsights-Export"
$command = $connection.CreateCommand()
$command.CommandText = $query
$command.CommandTimeout = $TimeoutSeconds
$command.Parameters.Add("@Top", [System.Data.SqlDbType]::Int).Value = $Top

# UTF-8 without a BOM: the pipeline parses each line with json.loads.
$writer = New-Object System.IO.StreamWriter($outputFile, $false, (New-Object System.Text.UTF8Encoding($false)))
$written = 0
$started = Get-Date
try {
    Write-Host "Querying $Server/$Database for $Top $Sample transcripts..."
    $connection.Open()
    $reader = $command.ExecuteReader()
    while ($reader.Read()) {
        $logId = Get-Value $reader "TranscriptionLogId"
        $callId = Get-Value $reader "CallId"
        $text = [string](Get-Value $reader "TranscriptText")
        # Turns are separated by a literal "\n" in the source column.
        $text = $text.Replace('\r\n', "`n").Replace('\n', "`n").Trim()
        $record = [ordered]@{
            call_id         = if ($callId) { "SPS-$callId" } else { "SPS-TL$logId" }
            timestamp_start = Get-Value $reader "StartTime"
            timestamp_end   = Get-Value $reader "EndTime"
            agent_id        = Get-Value $reader "AgentId"
            queue           = $null
            team            = $null
            metadata        = [ordered]@{
                source              = "SPS TranscriptionLog"
                transcription_log_id = $logId
                session_id          = Get-Value $reader "SessionID"
                loan_session_id     = Get-Value $reader "LoanSessionId"
                loan_no             = Get-Value $reader "LoanNo"
                created_date        = Get-Value $reader "CreatedDate"
                prev_call_date      = Get-Value $reader "PrevCallDate"
                next_call_date      = Get-Value $reader "NextCallDate"
                loan_call_count     = Get-Value $reader "LoanCallCount"
                data_end            = Get-Value $reader "DataEnd"
                summary             = Get-Value $reader "Summary"
            }
            transcript_text = $text
        }
        $writer.WriteLine((ConvertTo-Json $record -Compress -Depth 4))
        $written++
        if ($written % 500 -eq 0) { Write-Host "  $written rows..." }
    }
    $reader.Close()
}
finally {
    $writer.Dispose()
    $connection.Dispose()
}

$elapsed = [math]::Round(((Get-Date) - $started).TotalSeconds)
Write-Host "Wrote $written transcripts to $outputFile in ${elapsed}s"
