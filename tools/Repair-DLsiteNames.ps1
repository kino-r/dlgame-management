[CmdletBinding(SupportsShouldProcess)]
param(
    [Parameter(Mandatory)]
    [string]$Path
)

$ErrorActionPreference = 'Stop'
$root = Get-Item -LiteralPath $Path
if (-not $root.PSIsContainer) { throw 'Path must be a folder.' }

$shiftJis = [Text.Encoding]::GetEncoding(
    932, [Text.EncoderFallback]::ExceptionFallback, [Text.DecoderFallback]::ExceptionFallback
)
$invalidChars = [IO.Path]::GetInvalidFileNameChars()
$plan = @(
    Get-ChildItem -LiteralPath $root.FullName -Recurse -Force |
        Where-Object { $_.Name -match '[\uEF80-\uEFFF]' } |
        Sort-Object { $_.FullName.Length } -Descending |
        ForEach-Object {
            $bytes = [Collections.Generic.List[byte]]::new()
            foreach ($character in $_.Name.ToCharArray()) {
                $code = [int]$character
                if ($code -ge 0xEF80 -and $code -le 0xEFFF) {
                    $bytes.Add([byte]($code -band 255))
                } else {
                    $bytes.AddRange([Text.Encoding]::UTF8.GetBytes([string]$character))
                }
            }
            $newName = $shiftJis.GetString($bytes.ToArray())
            if (-not $newName -or $newName.IndexOfAny($invalidChars) -ge 0 -or
                $newName.EndsWith('.') -or $newName.EndsWith(' ') -or
                $newName -match '^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\.|$)') {
                throw "Invalid restored name: $newName"
            }
            [pscustomobject]@{
                Source = $_.FullName
                Name = $newName
                Target = Join-Path ([IO.Path]::GetDirectoryName($_.FullName)) $newName
            }
        }
)

$targets = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
foreach ($entry in $plan) {
    if (-not $targets.Add($entry.Target) -or (Test-Path -LiteralPath $entry.Target)) {
        throw "Destination already exists or is listed twice: $($entry.Target)"
    }
}

foreach ($entry in $plan) {
    if ($PSCmdlet.ShouldProcess($entry.Source, "Rename to $($entry.Name)")) {
        Rename-Item -LiteralPath $entry.Source -NewName $entry.Name
    }
}
Write-Output "Names found: $($plan.Count)"
