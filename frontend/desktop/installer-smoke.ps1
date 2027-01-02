$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true

$fixture = Join-Path $env:RUNNER_TEMP 'counter-fixture'
$screens = New-Item -ItemType Directory -Path (Join-Path $env:RUNNER_TEMP 'counter-screenshots')
$bundle = 'src-tauri/target/release/bundle'

function Get-Package($directory, $pattern) {
    $files = @(Get-ChildItem "$bundle/$directory" -File -Filter $pattern)
    if ($files.Count -ne 1) { throw "Expected one $pattern installer, found $($files.Count)" }
    $files[0].FullName
}

function Invoke-Installer($exe, $arguments) {
    $process = Start-Process $exe -ArgumentList $arguments -PassThru
    if (!$process.WaitForExit(45000)) {
        $process.Kill()
        throw "Installer timed out: $exe"
    }
    if ($process.ExitCode -ne 0) { throw "Installer failed: $exe ($($process.ExitCode))" }
}

function Wait-Until($description, [scriptblock]$condition, $seconds = 25) {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        if (& $condition) { return }
        Start-Sleep -Milliseconds 200
    } while ($timer.Elapsed.TotalSeconds -lt $seconds)
    throw "Timed out waiting for $description"
}

function Save-Screenshot($path) {
    if ($IsWindows) {
        Add-Type -AssemblyName System.Windows.Forms
        $bounds = [Windows.Forms.Screen]::PrimaryScreen.Bounds
        $bitmap = [Drawing.Bitmap]::new($bounds.Width, $bounds.Height)
        $graphics = [Drawing.Graphics]::FromImage($bitmap)
        try {
            $graphics.CopyFromScreen($bounds.Location, [Drawing.Point]::Empty, $bounds.Size)
            $bitmap.Save($path, [Drawing.Imaging.ImageFormat]::Png)
        } finally {
            $graphics.Dispose()
            $bitmap.Dispose()
        }
    } elseif ($IsMacOS) {
        screencapture -x -m $path
    } else {
        scrot $path
    }
    if (!(Test-Path $path)) { throw "Screenshot missing: $path" }
}

function Close-Counter($process, $exe) {
    if ($IsWindows) {
        if (!$process.CloseMainWindow()) { throw 'Could not close the counter window' }
    } elseif ($IsMacOS) {
        Invoke-Installer $exe '--smoke-close'
    }
    if ($IsWindows -or $IsMacOS) {
        Wait-Until 'the counter window to hide with the app still running' {
            if ($process.HasExited) { throw 'Closing the counter window exited the app' }
            Test-Path (Join-Path $fixture "hidden-$($process.Id)")
        } 5
    }
    if ($IsWindows) {
        Invoke-Installer $exe '--smoke-quit'
    } elseif ($IsMacOS) {
        osascript -l JavaScript -e 'ObjC.import("AppKit"); function run(argv) { if (!$.NSRunningApplication.runningApplicationWithProcessIdentifier(Number(argv[0])).terminate) throw Error("Could not quit the counter"); }' $process.Id
    } else {
        $window = xdotool search --onlyvisible --name '^Tori Counter$'
        xdotool windowactivate --sync $window key alt+F4
    }
    if (!$process.WaitForExit(5000)) { throw 'Counter did not exit' }
    if ($process.ExitCode -ne 0) { throw "Counter exited with $($process.ExitCode)" }
}

function Test-Counter($name, $exe) {
    foreach ($launch in 1..2) {
        $marker = Join-Path $fixture 'rendered'
        if (Test-Path $marker) { Remove-Item $marker }
        $process = Start-Process $exe -PassThru
        $capture = Join-Path $screens.FullName "$name-$launch.png"
        try {
            Wait-Until "$name launch $launch to render sign-in and refuse the login" {
                if ($process.HasExited) { throw "Counter exited early ($($process.ExitCode))" }
                Test-Path $marker
            }
            Save-Screenshot $capture
            if ($launch -eq 2) {
                $duplicate = Start-Process $exe -PassThru
                try {
                    if (!$duplicate.WaitForExit(8000) -or $duplicate.ExitCode -ne 0 -or $process.HasExited) {
                        throw 'The duplicate launch did not hand off to the running counter'
                    }
                } finally {
                    if (!$duplicate.HasExited) { $duplicate.Kill() }
                }
            }
            Close-Counter $process $exe
            Write-Host "$name launch $launch showed sign-in, refused login and quit"
        } catch {
            if (!(Test-Path $capture)) {
                try { Save-Screenshot $capture } catch { Write-Warning $_ }
            }
            throw
        } finally {
            if (!$process.HasExited) { $process.Kill() }
        }
    }
}

$server = Start-Process node -ArgumentList 'desktop/installer-fixture.mjs serve' -PassThru `
    -RedirectStandardOutput "$fixture/requests.log" -RedirectStandardError "$fixture/errors.log"
try {
    Wait-Until 'the HTTPS fixture' { Test-Path "$fixture/ready" } 5
    if ($IsWindows) {
        $nsis = Get-Package nsis '*.exe'
        $msi = Get-Package msi '*.msi'
        $nsisDir = Join-Path $env:RUNNER_TEMP 'counter-nsis'
        Invoke-Installer $nsis "/S /D=$nsisDir"
        try {
            Test-Counter nsis "$nsisDir/tori-counter.exe"
        } finally {
            Invoke-Installer "$nsisDir/uninstall.exe" '/S'
        }
        Wait-Until 'NSIS to remove the executable' { !(Test-Path "$nsisDir/tori-counter.exe") } 10
        $installLog = Join-Path $env:RUNNER_TEMP 'counter-msi-install.log'
        $uninstallLog = Join-Path $env:RUNNER_TEMP 'counter-msi-uninstall.log'
        try {
            Invoke-Installer msiexec.exe "/i `"$msi`" /qn /norestart /L*v `"$installLog`""
            try {
                # WiX can reuse the directory recorded by NSIS, even after a silent uninstall.
                # The machine-wide MSI writes its resolved directory to the named InstallDir value.
                $msiDir = Get-ItemPropertyValue 'HKLM:\Software\tori\Tori Counter' -Name InstallDir
                $msiExe = Join-Path $msiDir 'tori-counter.exe'
                Write-Host "MSI installed to $msiDir"
                if (!(Test-Path -LiteralPath $msiExe -PathType Leaf)) { throw "MSI executable missing: $msiExe" }
                Test-Counter msi $msiExe
            } finally {
                Invoke-Installer msiexec.exe "/x `"$msi`" /qn /norestart /L*v `"$uninstallLog`""
            }
            if (Test-Path -LiteralPath $msiExe) { throw 'MSI left the executable installed' }
        } catch {
            foreach ($log in $installLog, $uninstallLog) {
                if (Test-Path -LiteralPath $log) {
                    Write-Host "Last 60 lines of $log"
                    Get-Content -LiteralPath $log -Tail 60
                }
            }
            throw
        }
    } elseif ($IsMacOS) {
        $dmg = Get-Package dmg '*.dmg'
        $mount = Join-Path $env:RUNNER_TEMP 'counter-mount'
        $app = Join-Path $env:RUNNER_TEMP 'Tori Counter.app'
        hdiutil attach $dmg -nobrowse -readonly -mountpoint $mount
        try {
            ditto "$mount/Tori Counter.app" $app
        } finally {
            hdiutil detach $mount
        }
        try {
            $exe = /usr/libexec/PlistBuddy -c 'Print CFBundleExecutable' "$app/Contents/Info.plist"
            Test-Counter dmg "$app/Contents/MacOS/$exe"
        } finally {
            Remove-Item -Recurse -Force $app
        }
    } else {
        Start-Process openbox
        $deb = Get-Package deb '*.deb'
        $package = dpkg-deb -f $deb Package
        sudo apt-get install -y $deb
        try {
            Test-Counter deb '/usr/bin/tori-counter'
        } finally {
            sudo apt-get remove -y $package
        }
        if (Test-Path '/usr/bin/tori-counter') { throw 'DEB left the executable installed' }
        $image = Get-Package appimage '*.AppImage'
        chmod +x $image
        $env:APPIMAGE_EXTRACT_AND_RUN = '1'
        Test-Counter appimage $image
    }
} finally {
    if (!$server.HasExited) { $server.Kill() }
    Get-Content "$fixture/requests.log", "$fixture/errors.log"
}
