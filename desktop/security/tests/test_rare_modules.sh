#!/bin/sh
# The list of drivers that stay out must not name one that Valcon, games or usual disks need. It loads nothing.
set -eu
list=$(cd "$(dirname "$0")/.." && pwd)/includes/usr/lib/modprobe.d/valcon-rare.conf
bad=0
fail() { echo "FAIL  $1"; bad=1; }
out=$(awk '$1 == "blacklist" || $1 == "install" {print $2}' "$list")
for needed in \
	af_alg algif_hash algif_skcipher bluetooth can_bcm can_raw cfg80211 esp4 esp6 l2tp_ppp ppp_generic pptp qrtr tun wireguard xfrm_user \
	act_mirred cls_bpf cls_flower cls_u32 sch_cake sch_fq sch_fq_codel sch_htb sch_ingress sch_netem sch_tbf \
	9p btrfs cifs erofs exfat ext4 f2fs fuse hfsplus isofs jfs nfs nilfs2 ntfs ntfs3 overlay squashfs udf vboxsf vfat xfs ntsync; do
	! printf '%s\n' "$out" | grep -qx "$needed" || fail "$needed is needed, but stays out"
done
[ -z "$(printf '%s\n' "$out" | sort | uniq -d)" ] || fail "a name is there twice"
[ -z "$(grep -vE '^(#.*|blacklist [a-z0-9_]+|install [a-z0-9_]+ /bin/false|)$' "$list")" ] || fail "a line that modprobe wouldn't understand"
[ $bad = 0 ] && echo "PASS  $(printf '%s\n' "$out" | wc -l) drivers stay out, none of them needed"
exit $bad
