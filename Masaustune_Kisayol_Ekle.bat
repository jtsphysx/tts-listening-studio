@echo off
chcp 65001 > nul
powershell -NoProfile -ExecutionPolicy Bypass -Command "$WshShell = New-Object -ComObject WScript.Shell; $Shortcut = $WshShell.CreateShortcut([System.IO.Path]::Combine([Environment]::GetFolderPath('Desktop'), 'TTS Studio.lnk')); $Shortcut.TargetPath = '%~dp0dist\TTS_Studio\TTS_Studio.exe'; $Shortcut.WorkingDirectory = '%~dp0dist\TTS_Studio'; $Shortcut.Description = 'Yerel Çevrimdışı TTS ve Whisper Ses Stüdyosu'; $Shortcut.Save(); Write-Host 'Masaüstüne TTS Studio kısayolu başarıyla eklendi!'"
pause

