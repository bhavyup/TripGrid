$p = Start-Process powershell.exe -ArgumentList '-NoProfile','-NoExit','-Command','wsl.exe -d Ubuntu -e python3 /mnt/d/codes/tripgrid/tools/proc-manager/procman.py' -WindowStyle Minimized -PassThru
"STARTED $($p.Id)"
