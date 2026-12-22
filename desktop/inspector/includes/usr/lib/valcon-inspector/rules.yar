/* Patterns for Valcon Inspector, written for this project.
   A rule's name, with - for _, is the finding's id in catalogue.py. */

rule eicar_test_file {
    strings:
        $a = "$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$" ascii wide
    condition: any of them
}

rule encoded_powershell {
    strings:
        $a = /(powershell|pwsh)(\.exe)?[^\r\n]{0,200}\s[\/\-]e(c|nc|nco|ncod|ncode|ncoded|ncodedcommand)?\s{1,5}["']?[A-Za-z0-9+\/]{40}/ nocase ascii wide
    condition: any of them
}

rule download_and_run {
    strings:
        $a = /(curl|wget)\s[^\r\n|;]{1,300}\|\s{0,5}(sudo\s{1,5})?(\/bin\/|\/usr\/bin\/)?(env\s{1,5})?(ba|da|z|k)?sh\b/ ascii wide
        $b = /(curl|wget)\s[^\r\n|;]{1,300}\|\s{0,5}(sudo\s{1,5})?(\/usr\/bin\/)?(python|perl|ruby|php)[0-9.]{0,4}\b/ ascii wide
        $c = /(iex|invoke-expression)[^\r\n]{0,80}(downloadstring|invoke-webrequest|iwr|irm|invoke-restmethod)/ nocase ascii wide
        $d = /(downloadstring|invoke-webrequest|iwr|irm|invoke-restmethod)[^\r\n]{1,300}\|\s{0,5}(iex|invoke-expression)\b/ nocase ascii wide
        $e = /certutil(\.exe)?[^\r\n]{0,60}[\/\-]urlcache/ nocase ascii wide
        $f = /mshta(\.exe)?["']?\s{1,5}["']?(https?:|javascript:|vbscript:)/ nocase ascii wide
        $g = /regsvr32(\.exe)?[^\r\n]{0,60}\/i:https?:/ nocase ascii wide
        $h = /bitsadmin(\.exe)?[^\r\n]{0,60}\/transfer/ nocase ascii wide
        $i = /(ba|da|z)?sh\s{1,5}(-c\s{1,5})?["']?(<\(|\$\()\s{0,5}(curl|wget)\s/ ascii wide
    condition: any of them
}

rule decode_and_run {
    strings:
        $a = /base64\s{1,5}(-d|--decode|-D)[^\r\n]{0,60}\|\s{0,5}(sudo\s{1,5})?(\/bin\/)?((ba|da|z)?sh|python[0-9.]{0,4}|perl)\b/ ascii wide
        $b = /(eval|assert)\s{0,5}\(\s{0,5}(gzinflate|gzuncompress|str_rot13|base64_decode)\s{0,5}\(/ nocase ascii wide
        $c = /(exec|eval)\s{0,5}\([^\r\n]{0,80}(b64decode|zlib\.decompress|marshal\.loads|bytes\.fromhex)/ ascii wide
        $d = /(eval|Function)\s{0,5}\(\s{0,5}(atob|unescape)\s{0,5}\(/ ascii wide
        $e = /frombase64string[^\r\n]{0,300}(iex|invoke-expression|\.invoke\(|assembly\]?::load)/ nocase ascii wide
        $f = /(iex|invoke-expression|assembly\]?::load)[^\r\n]{0,300}frombase64string/ nocase ascii wide
    condition: any of them
}

rule reverse_shell {
    strings:
        $a = /(ba|da|z|k)?sh\s{1,5}-i\s{0,5}[0-9]?[>&]{1,2}\s{0,5}\/dev\/(tcp|udp)\// ascii wide
        $b = /exec\s{1,5}[0-9]{1,3}<>\s{0,5}\/dev\/(tcp|udp)\// ascii wide
        $c = /\b(nc|ncat|netcat)(\.exe)?\s[^\r\n]{0,80}\s?-[a-z]{0,4}[ec]\s{1,5}(\/bin\/|\/usr\/bin\/)?((ba|da|z)?sh|cmd(\.exe)?|powershell)\b/ ascii wide
        $d = /mkfifo\s[^\r\n]{1,120}\|\s{0,5}(nc|ncat|netcat|openssl)\s/ ascii wide
        $e = /os\.dup2\(\s{0,5}[a-z_]{1,12}\.fileno\(\)\s{0,5},\s{0,5}[012]\s{0,5}\)/ ascii wide
        $f = /New-Object\s{1,5}(System\.)?Net\.Sockets\.TCPClient\s{0,5}\(/ nocase ascii wide
    condition: any of them
}

rule encoded_program {
    strings:
        $a = "TVqQAAMAAAAEAAAA" ascii wide
        $b = "TVpQAAIAAAAEAA8A" ascii wide
        $c = "4d5a90000300000004000000" nocase ascii wide
        $d = "AAAAEAAAAMAAQqVT" ascii wide  /* the first one reversed */
    condition: any of them
}

rule removes_backups {
    strings:
        $a = /vssadmin(\.exe)?["']?\s{1,5}(delete\s{1,5}shadows|resize\s{1,5}shadowstorage)/ nocase ascii wide
        $b = /wmic(\.exe)?["']?\s{1,5}shadowcopy\s{1,5}delete/ nocase ascii wide
        $c = /wbadmin(\.exe)?["']?\s{1,5}delete\s{1,5}(catalog|systemstatebackup)/ nocase ascii wide
        $d = /bcdedit(\.exe)?[^\r\n]{0,80}recoveryenabled\s{1,5}no/ nocase ascii wide
    condition: any of them
}

rule weakens_security {
    strings:
        $a = /Set-MpPreference[^\r\n]{0,80}-Disable/ nocase ascii wide
        $b = /Add-MpPreference[^\r\n]{0,80}-Exclusion/ nocase ascii wide
        $c = "DisableAntiSpyware" nocase ascii wide
        $d = /netsh(\.exe)?\s{1,5}(adv)?firewall\s[^\r\n]{0,80}\b(off|disable)\b/ nocase ascii wide
        $e = /\bsetenforce\s{1,5}0\b/ ascii
        $f = /systemctl\s[^\r\n]{0,40}(stop|disable|mask)\s[^\r\n]{0,40}(apparmor|firewalld|ufw|auditd)/ ascii
        $g = "AmsiScanBuffer" nocase ascii wide
        $h = "amsiInitFailed" nocase ascii wide
    condition: any of them
}

rule steals_passwords {
    strings:
        $a = "sekurlsa::" nocase ascii wide
        $b = "lsadump::" nocase ascii wide
        $c = /comsvcs(\.dll)?[^\r\n]{0,40}minidump/ nocase ascii wide
        $d = "lsass.dmp" nocase ascii wide
    condition: any of them
}

rule starts_itself {
    strings:
        $a = "\\CurrentVersion\\Run" nocase ascii wide
        $b = /schtasks(\.exe)?["']?\s{1,5}\/create/ nocase ascii wide
        $c = /\|\s{0,5}crontab\s{1,5}-/ ascii
        $d = />>\s{0,5}["']?(~|\$HOME|\$\{HOME\}|\/root|\/home\/[^\/\s]{1,32})\/\.(bashrc|profile|bash_profile|zshrc)/ ascii
        $e = />\s{0,5}["']?(\/etc\/systemd\/system|\/etc\/cron\.[a-z]{1,8}|(~|\$HOME)\/\.config\/(autostart|systemd\/user))\// ascii
        $f = />>\s{0,5}["']?[^\s"']{0,60}\.ssh\/authorized_keys/ ascii
    condition: any of them
}

rule hidden_window {
    strings:
        $a = /(powershell|pwsh)(\.exe)?[^\r\n]{0,200}\s[\/\-]w(in|indowstyle)?\s{1,5}(hidden|1)\b/ nocase ascii wide
    condition: any of them
}

rule embedded_program {
    strings:
        $a = "This program cannot be run in DOS mode" ascii
        $b = "This program must be run under Win32" ascii
    condition: uint16(0) != 0x5A4D and any of them
}

rule address_by_number {
    strings:
        $a = /https?:\/\/[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}[:\/]/ nocase ascii wide
    condition: any of them
}
