<#
.SYNOPSIS
  Builds the CSE363 submission folder and zip next to the repository.

.DESCRIPTION
  Creates ..\Submission\ with
    - the final report and the Azure bonus report (.pdf and .docx)
    - LabLend_Source\  the committed repository (git archive HEAD: no .env, no .git, no secrets)
    - Videos\          put the demo videos here (any .mp4/.mov/.mkv already there is kept)
    - README.txt       what is inside and where to find everything
  and zips it as ..\CSE363_LabLend_Final_Submission.zip.
  Re-run it after adding the videos to Submission\Videos to rebuild the zip.

.EXAMPLE
  .\scripts\make-submission.ps1
#>
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$root = Split-Path -Parent $repo
$out  = Join-Path $root "Submission"
$zip  = Join-Path $root "CSE363_LabLend_Final_Submission.zip"

# Keep any videos already placed in Submission\Videos.
$videos = Join-Path $out "Videos"
$keep = @()
if (Test-Path $videos) { $keep = Get-ChildItem $videos -File | Where-Object { $_.Extension -match '^\.(mp4|mov|mkv|webm|avi)$' } }
$tmpVideos = Join-Path $env:TEMP "lablend-submission-videos"
if (Test-Path $tmpVideos) { Remove-Item -Recurse -Force $tmpVideos }
New-Item -ItemType Directory -Force $tmpVideos | Out-Null
foreach ($v in $keep) { Move-Item $v.FullName $tmpVideos }

if (Test-Path $out) { Remove-Item -Recurse -Force $out }
New-Item -ItemType Directory -Force $out, $videos | Out-Null
Get-ChildItem $tmpVideos -File | Move-Item -Destination $videos
Remove-Item -Recurse -Force $tmpVideos

# Only committed files: the working tree must be clean.
$dirty = git -C $repo status --porcelain
if ($dirty) { throw "Commit your changes first (git status is not clean)." }
$commit = (git -C $repo rev-parse --short HEAD).Trim()

foreach ($name in "LabLend_Final_Report", "LabLend_Azure_Bonus_Report") {
    foreach ($ext in "pdf", "docx") { Copy-Item (Join-Path $repo "docs\$name.$ext") $out }
}

$srcZip = Join-Path $env:TEMP "lablend-source.zip"
git -C $repo archive --format=zip --prefix=LabLend_Source/ -o $srcZip HEAD
Expand-Archive $srcZip -DestinationPath $out
Remove-Item $srcZip

$videoList = (Get-ChildItem $videos -File | ForEach-Object { "  Videos/$($_.Name)" }) -join "`r`n"
if (-not $videoList) { $videoList = "  (add the bonus video and the Azure video to the Videos folder, then run scripts\make-submission.ps1 again)" }

$readme = @"
CSE363 Cloud Computing - Final Project (Milestone C)
LabLend: Lab Equipment Booking on AWS
====================================================

Files
-----
LabLend_Final_Report.pdf / .docx          final technical report (Milestone C)
LabLend_Azure_Bonus_Report.pdf / .docx    bonus 2: the same stack on Microsoft Azure
LabLend_Source/                           complete source code at commit $commit
  README.md                               setup, AWS and Azure deployment, MCP server, troubleshooting
  app/  mcp_server/  backup/  caddy/      application, MCP server, backup sidecar, reverse proxy
  compose*.yaml                           Docker Compose stack (local, EC2, HTTPS, Azure)
  scripts/aws/  scripts/azure/            numbered AWS CLI and Azure CLI scripts (build, deploy, test, teardown)
  tests/                                  smoke test (31 checks), MCP test (22), agent loop tests
  docs/evidence/  docs/azure/evidence/    measured output of every test script
  docs/test-cases.md                      T1-T8 and E1-E12 with results and evidence
  docs/diagrams/                          architecture diagrams (AWS, bonus MCP, Azure)
  docs/demo-script.md                     live demo plan, video scripts, oral questions
Videos/
$videoList

Links
-----
Repository (private, teaching team added as collaborators): https://github.com/zeyadosos216/lablend
Live system (while the AWS Learner Lab session runs):       https://lablend.duckdns.org
MCP endpoint (bonus 1, Bearer token required):              https://lablend.duckdns.org/mcp

No secrets are included: the server .env files exist only on the servers, and API tokens
are never committed.

How to run locally (Docker Desktop)
-----------------------------------
cd LabLend_Source
copy .env.example .env     (set the values)
docker compose up -d --build
open http://localhost:8000

Team: Rahma Hamdy, Zeyad Osama, Haneen Ehab, Ahmed Sherif, Ahmed Wael, Ahmed Mohamed, Fatema Fathy
Lecturer: Dr Mohamed ElKholi
"@
Set-Content -Path (Join-Path $out "README.txt") -Value $readme -Encoding utf8

if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path (Join-Path $out "*") -DestinationPath $zip
$size = [math]::Round((Get-Item $zip).Length / 1MB, 1)
Write-Output "Built $out and $zip ($size MB, commit $commit)"
