"""Exercise Windows PowerShell startup offline, without touching ADB or the board."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ADB = r"""
switch -Wildcard ($args[2]) {
    'get-state' {
        if ($env:CASE -eq 'disconnected') { cmd.exe /d /c 'exit 1'; return }
        cmd.exe /d /c 'echo * daemon not running; starting now at tcp:5037 1>&2 & echo device'
        return
    }
    'shell' {
        switch -Wildcard ($args[3]) {
            'docker inspect *' { '{"Config":{"Labels":{"org.dotpulse.project":"dotpulse-avatar"}},"State":{"Running":true}}' }
            '*dump_image*' {
                if ($env:CASE -eq 'other-sketch') { 'wrong  -' }
                else { 'fee07de92393d10155daba56dbf39b6a4e8c0f16381cd1dbec3d479ce66b87e7  -' }
            }
            'arduino-app-cli app ps *' {
                if ($env:CASE -eq 'busy') { '{"apps":[{"id":"busy"}]}' } else { '{"apps":null}' }
            }
            '*; reset; shutdown*' { Add-Content -Path resets.txt -Value reset }
            default { throw "Unexpected board command: $args" }
        }
    }
    default { throw "Unexpected ADB command: $args" }
}
"""

HARNESS = r"""
$ErrorActionPreference='Stop'
$env:DOTPULSE_ADB=Join-Path $PSScriptRoot 'fake-adb.ps1'
function Get-NetTCPConnection { @{LocalAddress='127.0.0.1'} }
function Start-Sleep {}
function Invoke-RestMethod {
    param($Uri,$TimeoutSec)
    if ($Uri -like '*/health') { return @{service='DotPulse';version=3;ok=$true} }
    if ($env:CASE -eq 'normal' -or ($env:CASE -eq 'recover' -and (Test-Path resets.txt))) {
        return @{connected=$true;ok=$true;seq=73;frame=('0'*104)}
    }
    if ($env:CASE -eq 'short-frame') { return @{connected=$true;ok=$true;frame='0'} }
    return @{connected=$false;ok=$false;last_error='method dp_apply not available (2)'}
}
& .\ops\start_unoq_dot.ps1 -NoBrowser
"""


@unittest.skipUnless(os.name == 'nt', 'Windows launcher')
class LauncherTests(unittest.TestCase):
    def test_startup(self):
        for case in ('normal','disconnected','short-frame','other-sketch','busy','recover','persistent'):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root/'ops').mkdir()
                shutil.copy(Path(__file__).with_name('start_unoq_dot.ps1'),root/'ops')
                (root/'fake-adb.ps1').write_text(ADB,encoding='ascii')
                (root/'test.ps1').write_text(HARNESS,encoding='ascii')
                run = subprocess.run(['powershell.exe','-NoProfile','-File','test.ps1'],
                                     cwd=root,env=dict(os.environ,CASE=case),
                                     capture_output=True,timeout=20)
                success = case in ('normal','recover')
                self.assertEqual(run.returncode == 0,success,run)
                self.assertEqual(b'MCU seq 73' in run.stdout,success,run)
                resets = root/'resets.txt'
                count = len(resets.read_bytes().splitlines()) if resets.exists() else 0
                self.assertEqual(count,int(case in ('recover','persistent')),run)
                if not success:
                    self.assertTrue((root/'.runtime'/'launcher.log').is_file(),run)


if __name__ == '__main__':
    unittest.main()
