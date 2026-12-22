# Runs in the virtual machine at the end of startup. valcon-probe.service has been sending since it began.
sleep 20
nmcli -c no -t -f DEVICE,STATE device
nft list tables
echo "tried $(wc -l < /run/tries) times"
systemctl is-active NetworkManager || { cat /etc/valcon-privacy/block.json; journalctl -b --no-pager -o cat -u valcon-privacy-block; }
