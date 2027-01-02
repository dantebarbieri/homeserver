# PowerShell port of ~/.config/ghibli/ssh-theme.zsh, for hopping onwards from an
# SSH session that started in Ghostty. Windows Terminal picks its scheme per profile,
# so ssh is left alone there.

if ($env:SSH_CONNECTION -and $env:TERM -eq 'xterm-ghostty') {
    function script:Set-GhibliTheme([string]$name) {
        $file = Join-Path $HOME ".config/ghostty/themes/$name"
        if (-not (Test-Path $file)) { return }
        $e = [char]27
        $out = foreach ($line in Get-Content $file) {
            $key, $val = $line -split ' = ', 2
            switch ($key) {
                'palette'      { "$e]4;$($val -replace '=', ';')$e\" }
                'foreground'   { "$e]10;$val$e\" }
                'background'   { "$e]11;$val$e\" }
                'cursor-color' { "$e]12;$val$e\" }
            }
        }
        [Console]::Write(-join $out)
    }

    function script:Get-GhibliSshTheme([string[]]$sshArgs) {
        foreach ($line in (ssh.exe -G @sshArgs 2>$null)) {
            $key, $val = $line -split ' ', 2
            if ($key -notin 'host', 'hostname') { continue }
            switch -Regex ($val) {
                '^(calcifer|homeserver)(\..*)?$|^192\.168\.50\.100$|^100\.104\.46\.115$' { return 'calcifer' }
                '^no-face(\..*)?$|^100\.94\.21\.37$' { return 'no-face' }
                '^totoro(\..*)?$|^192\.168\.50\.180$|^100\.113\.62\.81$' { return 'totoro' }
                '^jiji(\..*)?$|^100\.105\.146\.77$' { return 'jiji' }
            }
        }
    }

    function global:ssh {
        $theme = if (-not [Console]::IsOutputRedirected) { Get-GhibliSshTheme $args }
        try {
            if ($theme) { Set-GhibliTheme $theme }
            if ($MyInvocation.ExpectingInput) { $input | ssh.exe @args } else { ssh.exe @args }
        } finally {
            if ($theme) { Set-GhibliTheme ([Environment]::MachineName.ToLower()) }
        }
    }
}
