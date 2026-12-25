# build-packages.sh puts this into the commands of naabu, dnsx, httpx, katana and nuclei. These
# programs ask public DNS servers about every target, so a client's internal names would leak,
# and would not be found. $dns becomes the servers that this computer uses, with commas between
# them. It stays empty when the user names some with -r.
dns= named=
for option; do
	case $option in -r|--r|-r=*|--r=*|-resolver*|--resolver*) named=1 ;; esac
done
if [ -z "$named" ]; then
	# The programs cannot use addresses such as fe80::1%eth0.
	while read -r word server _ || [ -n "$word" ]; do
		case $word$server in nameserver*%*) ;; nameserver?*) dns=$dns${dns:+,}$server ;; esac
	done 2>/dev/null </etc/resolv.conf
	[ -n "$dns" ] || echo "${0##*/}: this computer names no DNS server, so public ones may be asked" >&2
fi
