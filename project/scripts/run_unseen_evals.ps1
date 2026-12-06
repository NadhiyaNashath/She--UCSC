<#
.SYNOPSIS
  Runs every model evaluation for the multi-agent justification (docs/evidence/preregistration.md),
  moving to the next Groq key whenever one runs out of tokens.

.DESCRIPTION
  Steps, in order (about 960K tokens, roughly 5 free-tier keys):
    1. single_agent_rubric on the 100 fresh cases        label unseen_r1
    2. handoff_pipeline (multi-agent) on the adversarial label adversarial_r1
    3. single_agent_rubric on the adversarial cases      label adversarial_r1
    4. handoff_pipeline (multi-agent) on the fresh cases label unseen_r1
  With -Optional it then also runs (about 970K more, 5 more keys):
    5. classifier_assessor on the fresh cases            label unseen_r1
    6. single_agent_rubric on the fresh cases            label unseen_r2   (repeat)
    7. handoff_pipeline on the fresh cases               label unseen_r2   (repeat)

  A key is used until a run stops at its rate limit; that run is then finished with --resume on
  the next key. The script can be run again at any time: finished runs are skipped and an
  unfinished one is resumed. If it runs out of keys it says where to carry on (-StartKey).

  NEVER commit this file with real keys in it. Pass them with -Keys instead (see below).
  Do not commit or edit anything under app/ while it runs: --resume only works on the same commit.

.EXAMPLE
  # From the project folder (project/):
  powershell -ExecutionPolicy Bypass -File scripts/run_unseen_evals.ps1 -Keys 'gsk_aaa','gsk_bbb','gsk_ccc','gsk_ddd','gsk_eee'

.EXAMPLE
  # Preview the plan without calling the model:
  powershell -ExecutionPolicy Bypass -File scripts/run_unseen_evals.ps1 -DryRun

.EXAMPLE
  # Include the optional runs, carrying on from the 4th key:
  powershell -ExecutionPolicy Bypass -File scripts/run_unseen_evals.ps1 -Optional -StartKey 4 -Keys 'a','b','c','d','e','f','g','h'
#>
param(
    # Placeholders: replace them here (and do not commit), or pass -Keys on the command line.
    [string[]]$Keys = @('<key A>', '<key B>', '<key C>', '<key D>', '<key E>', '<key F>', '<key G>', '<key H>'),
    [switch]$Optional,
    [int]$StartKey = 1,
    [switch]$DryRun
)

$ErrorActionPreference = 'Continue'

# "powershell -File ... -Keys a,b,c" hands the script ONE string "a,b,c", so split it, and drop
# stray quotes and spaces. (Without this Groq would get all the keys glued together and reject it.)
$Keys = @($Keys | ForEach-Object { $_ -split '[,;\s]+' } | ForEach-Object { $_.Trim("'", '"') } | Where-Object { $_ })
$env:PYTHONIOENCODING = 'utf-8'
$project = Split-Path -Parent $PSScriptRoot
Set-Location $project
$python = Join-Path $project '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { Write-Error "Python not found at $python. Run from the repo's project folder."; exit 1 }

$steps = @(
    @{ Ablation = 'single_agent_rubric'; Label = 'unseen_r1';      Cases = 'tests/eval/fresh_cases.jsonl' },
    @{ Ablation = 'handoff_pipeline';    Label = 'adversarial_r1'; Cases = 'tests/eval/adversarial_cases.jsonl' },
    @{ Ablation = 'single_agent_rubric'; Label = 'adversarial_r1'; Cases = 'tests/eval/adversarial_cases.jsonl' },
    @{ Ablation = 'handoff_pipeline';    Label = 'unseen_r1';      Cases = 'tests/eval/fresh_cases.jsonl' }
)
if ($Optional) {
    $steps += @(
        @{ Ablation = 'classifier_assessor'; Label = 'unseen_r1'; Cases = 'tests/eval/fresh_cases.jsonl' },
        @{ Ablation = 'single_agent_rubric'; Label = 'unseen_r2'; Cases = 'tests/eval/fresh_cases.jsonl' },
        @{ Ablation = 'handoff_pipeline';    Label = 'unseen_r2'; Cases = 'tests/eval/fresh_cases.jsonl' }
    )
}

function Get-RunState($step) {
    (& $python scripts/eval_run_state.py state $step.Label $step.Ablation | Select-Object -Last 1).Trim()
}

function Test-Key($key) {
    # Groq answers 200 for a valid key and 401/403 for a rejected one; costs no tokens.
    $code = curl.exe -s -o NUL -w "%{http_code}" --max-time 30 https://api.groq.com/openai/v1/models -H "Authorization: Bearer $key"
    return [int]$code
}

# Every run records the commit; --resume refuses a different one, so the tree must not move.
$frozen = (git rev-parse HEAD).Trim()
Write-Host "Frozen commit: $frozen"
$dirty = git status --porcelain -- app
if ($dirty) { Write-Error "Uncommitted changes under app/. Commit or discard them first."; exit 1 }

$k = $StartKey - 1
Write-Host ("Plan ({0} steps, {1} keys, starting at key {2}):" -f $steps.Count, $Keys.Count, $StartKey)
foreach ($step in $steps) { Write-Host ("  {0,-20} {1,-15} {2,-11} {3}" -f $step.Ablation, $step.Label, (Get-RunState $step), $step.Cases) }
if ($DryRun) { exit 0 }

foreach ($step in $steps) {
    while ($true) {
        $state = Get-RunState $step
        if ($state -eq 'complete') { Write-Host "[done] $($step.Ablation) $($step.Label)"; break }

        if ($k -ge $Keys.Count) {
            Write-Host "Out of keys at $($step.Ablation) $($step.Label). Add keys and run again with -StartKey $($k + 1)."
            exit 2
        }
        if ($Keys[$k] -match '^<') { Write-Error "Key $($k + 1) is still a placeholder. Put your keys in -Keys."; exit 1 }
        if ((git rev-parse HEAD).Trim() -ne $frozen) { Write-Error "HEAD moved from $frozen. Runs must stay on one commit."; exit 1 }
        if (git status --porcelain -- app) { Write-Error "app/ changed while running."; exit 1 }

        $code = Test-Key $Keys[$k]
        if ($code -ne 200) {
            Write-Host "Key $($k + 1) was rejected by Groq (HTTP $code); skipping it. Check it is a full, current key from console.groq.com."
            $k++
            continue
        }
        $env:GROQ_API_KEY = $Keys[$k]
        $arguments = @('scripts/run_diagnosis_eval.py', '--ablation', $step.Ablation, '--label', $step.Label, '--cases', $step.Cases)
        if ($state -eq 'incomplete') { $arguments += '--resume' }
        Write-Host ""
        Write-Host ("=== key {0}/{1}: {2} {3} ({4}) ===" -f ($k + 1), $Keys.Count, $step.Ablation, $step.Label, $state)
        & $python @arguments
        if ($LASTEXITCODE -ne 0) { Write-Error "The run failed (exit $LASTEXITCODE). Fix the cause, then run again."; exit $LASTEXITCODE }

        if ((Get-RunState $step) -eq 'complete') { break }
        Write-Host "Key $($k + 1) reached its limit. Moving to key $($k + 2) and resuming."
        $k++
    }
}

Write-Host ""
Write-Host "All runs finished on commit $frozen. Results:"
foreach ($step in $steps) {
    Write-Host ("  {0,-20} {1,-15} {2}" -f $step.Ablation, $step.Label, (& $python scripts/eval_run_state.py summary $step.Label $step.Ablation))
}
Write-Host "Next: tell Claude the runs are done. Do not commit before the benchmark is updated."
