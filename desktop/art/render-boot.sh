#!/bin/sh
# Draw the images and fonts for the boot menu and the boot screen. Run by build.sh in the
# build chroot. GRUB and Plymouth can't draw SVG or read font files, so it is done here.
# usage: render-boot.sh WALLPAPER_PNG GRUB_DIR PLYMOUTH_THEME_DIR
set -eu
art=$(cd "$(dirname "$0")" && pwd)
wallpaper=$(realpath "$1") grub=$(realpath "$2") plymouth=$(realpath "$3")
theme=$grub/live-theme
amber=#F7931E navy=#0B1019 text=#E6EAF0

svg() { # WIDTH HEIGHT OUTPUT, drawing on standard input
	{ echo "<svg xmlns='http://www.w3.org/2000/svg' width='$1' height='$2' viewBox='0 0 $1 $2'>"; cat; echo '</svg>'; } \
		| rsvg-convert -o "$3"
}

# Boot menu background: the wallpaper, darkened so that the menu stays readable.
{
	echo "<svg xmlns='http://www.w3.org/2000/svg' xmlns:xlink='http://www.w3.org/1999/xlink' width='1920' height='1080'>"
	echo "<image width='1920' height='1080' xlink:href='data:image/png;base64,$(base64 -w0 "$wallpaper")'/>"
	echo "<rect width='1920' height='1080' fill='$navy' opacity='.62'/></svg>"
} | rsvg-convert --unlimited -o "$grub/splash.png"

rsvg-convert -w 132 "$art/logo.svg" -o "$theme/logo.png"

# Nine-part boxes: the menu card and the selected entry.
box() { # NAME RADIUS FILL FILL_OPACITY STROKE STROKE_OPACITY
	r=$2
	for part in nw:0:0 n:$r:0 ne:$((r + 8)):0 w:0:$r c:$r:$r e:$((r + 8)):$r sw:0:$((r + 8)) s:$r:$((r + 8)) se:$((r + 8)):$((r + 8)); do
		IFS=: read -r side x y <<-EOF
			$part
		EOF
		w=$r h=$r
		case $side in n|s|c) w=8 ;; esac
		case $side in w|e|c) h=8 ;; esac
		size=$((2 * r + 8))
		echo "<g transform='translate(-$x -$y)'><rect x='.75' y='.75' width='$((size - 2)).5' height='$((size - 2)).5' rx='$r'
			fill='$3' fill-opacity='$4' stroke='$5' stroke-opacity='$6' stroke-width='1.5'/></g>" \
			| svg $w $h "$theme/$1_$side.png"
	done
}
box menu 18 "$navy" .88 "#FFFFFF" .18
box select 10 "$amber" .20 "$amber" .95

for f in Regular:18 Regular:22 SemiBold:36; do
	style=${f%:*} size=${f#*:}
	grub-mkfont -n "Inter $style" -s "$size" -r 0x20-0x7E,0xA0-0x17F,0x2013-0x2026,0x2190-0x2193 -o "$theme/inter-$style-$size.pf2" \
		"/usr/share/fonts/opentype/inter/Inter-$style.otf"
done

# Boot screen.
rsvg-convert -w 200 "$art/logo.svg" -o "$plymouth/logo.png"
echo "<text x='200' y='42' text-anchor='middle' font-family='Inter' font-weight='600' font-size='34' fill='$text'>Valcon OS</text>
	<text x='200' y='74' text-anchor='middle' font-family='Inter' font-size='15' letter-spacing='2' fill='#9AA6B8'>CAZO NET</text>" \
	| svg 400 88 "$plymouth/name.png"
echo "<rect width='240' height='4' rx='2' fill='#FFFFFF' opacity='.14'/>" | svg 240 4 "$plymouth/track.png"
echo "<rect width='72' height='4' rx='2' fill='$amber'/>" | svg 72 4 "$plymouth/runner.png"
echo "<rect x='.75' y='.75' width='358.5' height='42.5' rx='10' fill='$navy' stroke='#FFFFFF' stroke-opacity='.22' stroke-width='1.5'/>" | svg 360 44 "$plymouth/field.png"
echo "<circle cx='4' cy='4' r='4' fill='$text'/>" | svg 8 8 "$plymouth/bullet.png"
line() { # TEXT COLOR FILE
	echo "<text x='200' y='18' text-anchor='middle' font-family='Inter' font-size='15' fill='$2'>$1</text>" | svg 400 26 "$plymouth/$3"
}
line "Enter the passphrase for this disk" "#C3CBD7" prompt.png
line "Enter the passphrase of your Valcon storage" "#C3CBD7" storage.png
line "Or press Enter to start without it. Nothing will be kept." "#9AA6B8" skip.png
line "That passphrase didn’t work. Try again." "$amber" wrong.png
