/* Keep the falcon flying between the boot screen and the login screen or the desktop.
 *
 * Without options it ends the boot screen. Plymouth has to leave the display before a display server
 * starts, and that one needs some seconds for its first picture. Until then this program draws the
 * scene on the kernel's own framebuffer, which stays visible until a display server shows something
 * and which nobody has to give up first.
 *
 * --login does the same on the root window of the login screen's X server, until the login screen has
 * loaded. valcon-login-start runs it. --free-console comes before both, see free_console().
 *
 * scene.h comes from generate.py: the names and places of the pictures in a folder.
 */
#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <X11/extensions/Xfixes.h>
#include <fcntl.h>
#include <glob.h>
#include <linux/fb.h>
#include <linux/kd.h>
#include <linux/vt.h>
#include <png.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>

#include "scene.h"

#define BOOT "/run/valcon-startup"
#define LOGIN "/run/valcon-login"
#define BEGAN "/run/valcon-falcon" /* When the falcon began to fly, so that --login goes on from there. */
#define PATIENCE 120 /* Seconds. Later something is wrong, and the console is more useful. */

struct picture { int x, y, width, height; uint32_t *pixels; };

static int login; /* Whether this is the flight before the login screen. */
static int framebuffer = -1;
static Display *server; /* The login screen's X server. */
static XImage *image;   /* "screen" in the words of that server. */
static struct fb_var_screeninfo mode;
static struct fb_fix_screeninfo memory;
static uint8_t *screen; /* What is on the display now. */
static uint8_t *still;  /* The same without the falcon. */
static size_t size;

static double now(void)
{
	struct timespec t;
	clock_gettime(CLOCK_MONOTONIC, &t);
	return t.tv_sec + t.tv_nsec / 1e9;
}

/* Which framebuffers the graphics driver shows and who made them, as text. Root may ask the kernel. */
static void shown(char *text, size_t length)
{
	glob_t files;
	char line[256];

	*text = 0;
	if (glob("/sys/kernel/debug/dri/*/state", 0, NULL, &files))
		return;
	for (size_t i = 0; i < files.gl_pathc; i++) {
		FILE *file = fopen(files.gl_pathv[i], "r");
		while (file && fgets(line, sizeof line, file))
			if ((!strncmp(line, "\tfb=", 4) || strstr(line, "allocated by")) && strlen(text) + strlen(line) < length)
				strcat(text, line);
		if (file)
			fclose(file);
	}
	globfree(&files);
}

/* Old graphics drivers don't tell what they show. A display server opens its socket shortly before its
   first picture. */
static int display_server_started(void)
{
	glob_t sockets;

	if (glob("{/tmp/.X11-unix/X*,/run/user/*/wayland-*}", GLOB_BRACE, NULL, &sockets))
		return 0;
	globfree(&sockets);
	return 1;
}

/* Count the files that a pattern names and whose text starts with the given one. */
static int count(const char *pattern, const char *start)
{
	glob_t files;
	char text[64];
	int found = 0;

	if (glob(pattern, 0, NULL, &files))
		return 0;
	for (size_t i = 0; i < files.gl_pathc; i++) {
		FILE *file = fopen(files.gl_pathv[i], "r");
		found += file && fgets(text, sizeof text, file) && !strncmp(text, start, strlen(start));
		if (file)
			fclose(file);
	}
	globfree(&files);
	return found;
}

static int load(struct picture *picture, const char *path)
{
	png_image png = {.version = PNG_IMAGE_VERSION};

	picture->pixels = NULL;
	if (!png_image_begin_read_from_file(&png, path))
		return 0;
	png.format = PNG_FORMAT_BGRA;
	picture->width = png.width;
	picture->height = png.height;
	picture->pixels = malloc(PNG_IMAGE_SIZE(png));
	if (picture->pixels && png_image_finish_read(&png, NULL, picture->pixels, 0, NULL))
		return 1;
	png_image_free(&png);
	free(picture->pixels);
	picture->pixels = NULL;
	return 0;
}

/* Lay a picture over what is in the given memory. Parts outside the display are left out. */
static void lay(const struct picture *picture, uint8_t *onto)
{
	for (int row = 0; row < picture->height; row++) {
		int y = picture->y + row;
		if (y < 0 || y >= (int)mode.yres)
			continue;
		uint8_t *line = onto + (size_t)y * memory.line_length;
		for (int column = 0; column < picture->width; column++) {
			int x = picture->x + column;
			const uint8_t *from = (const uint8_t *)&picture->pixels[(size_t)row * picture->width + column];
			if (x < 0 || x >= (int)mode.xres || !from[3])
				continue;
			for (int c = 0; c < 3; c++)
				line[4 * x + c] = (from[c] * from[3] + line[4 * x + c] * (255 - from[3]) + 127) / 255;
		}
	}
}

/* Copy rows of the screen to the display. One write is one change, so nothing flickers. */
static void put(int from, int to)
{
	if (from < 0)
		from = 0;
	if (to > (int)mode.yres)
		to = mode.yres;
	if (from >= to)
		return;
	if (server) {
		XPutImage(server, DefaultRootWindow(server), DefaultGC(server, DefaultScreen(server)), image, 0, from, 0, from,
			  mode.xres, to - from);
		XFlush(server);
	} else if (pwrite(framebuffer, screen + (size_t)from * memory.line_length, (size_t)(to - from) * memory.line_length,
				(off_t)from * memory.line_length) < 0)
		perror("/dev/fb0");
}

static int open_framebuffer(void)
{
	/* The text console is on this framebuffer without the kernel option fbcon=map:9. */
	if (count("/sys/class/vtconsole/*/name", "(M) frame buffer"))
		return 0;
	framebuffer = open("/dev/fb0", O_RDWR | O_CLOEXEC);
	return framebuffer >= 0 && !ioctl(framebuffer, FBIOGET_VSCREENINFO, &mode)
	       && !ioctl(framebuffer, FBIOGET_FSCREENINFO, &memory) && mode.bits_per_pixel == 32 && !mode.blue.offset
	       && mode.red.offset == 16 && !mode.yoffset;
}

static int open_server(void)
{
	server = XOpenDisplay(NULL);
	if (!server)
		return 0;
	int number = DefaultScreen(server), nothing;
	Visual *visual = DefaultVisual(server, number);

	mode.xres = DisplayWidth(server, number);
	mode.yres = DisplayHeight(server, number);
	memory.line_length = 4 * mode.xres;
	image = XCreateImage(server, visual, DefaultDepth(server, number), ZPixmap, 0, NULL, mode.xres, mode.yres, 32, 0);
	if (!image || image->bits_per_pixel != 32 || image->byte_order != LSBFirst || visual->blue_mask != 0xff)
		return 0;
	XSelectInput(server, DefaultRootWindow(server), SubstructureNotifyMask);
	if (XFixesQueryExtension(server, &nothing, &nothing))
		XFixesHideCursor(server, DefaultRootWindow(server)); /* Until this program ends. */
	return 1;
}

/* Whether a window as wide as the display has opened, which is the login screen. */
static int login_screen_opened(void)
{
	XEvent event;
	XWindowAttributes window;

	while (XPending(server)) {
		XNextEvent(server, &event);
		if (event.type == MapNotify && XGetWindowAttributes(server, event.xmap.window, &window)
		    && window.width >= (int)mode.xres)
			return 1;
	}
	return 0;
}

/* A window can be gone again before login_screen_opened() asks for its size. That is no reason to end. */
static int ignore(Display *from, XErrorEvent *error)
{
	(void)from;
	(void)error;
	return 0;
}

/* Show the scene as Plymouth left it. */
static int take_over(int *left, int *top)
{
	const char *files[] = {"radar", "lit", "name"};
	const short *places[] = {radar, lit, name};
	char path[64];

	/* With several displays the kernel shows one picture on all of them, at the size of the smallest. */
	if (count("/sys/class/drm/*/status", "connected") > 1)
		return 0;
	if (!(login ? open_server() : open_framebuffer()))
		return 0;
	size = (size_t)memory.line_length * mode.yres;
	screen = calloc(1, size);
	still = calloc(1, size);
	if (!screen || !still)
		return 0;
	if (image)
		image->data = (char *)screen;
	*left = (int)mode.xres / 2 - WIDTH / 2;
	*top = (int)mode.yres / 2 - HEIGHT / 2;
	for (int i = 0; i < 3; i++) {
		struct picture part;
		snprintf(path, sizeof path, "%s/%s.png", i == 2 ? "/usr/share/valcon/startup" : login ? LOGIN : BOOT, files[i]);
		if (!load(&part, path))
			return 0;
		part.x = *left + places[i][0];
		part.y = *top + places[i][1];
		if (places[i] == name && part.y > (int)mode.yres - NAME_SPACE)
			part.y = mode.yres - NAME_SPACE;
		lay(&part, still);
		lay(&part, screen);
		free(part.pixels);
	}
	put(0, mode.yres);
	return server || !ioctl(framebuffer, FBIOPAN_DISPLAY, &mode); /* Fails when a display server was faster. */
}

/* Plymouth leaves the console in graphics mode. The kernel refuses to switch away from such a console
   unless a program manages it, so Xorg, which runs the login screen, would wait forever for its own. */
static int free_console(void)
{
	struct vt_mode console = {0};
	int file = open("/dev/tty0", O_RDWR | O_NOCTTY | O_CLOEXEC);

	if (file < 0 || ioctl(file, VT_GETMODE, &console)
	    || (console.mode == VT_AUTO && ioctl(file, KDSETMODE, KD_TEXT))) {
		perror("/dev/tty0");
		return 1;
	}
	return 0;
}

/* When the falcon began to fly. The login screen's flight goes on where the one before it ended, but
   after a logout it is a new one. */
static double flight_began(void)
{
	double start = now(), earlier;
	FILE *file = fopen(BEGAN, login ? "r" : "w");

	if (!file)
		return start;
	if (!login)
		fprintf(file, "%f\n", start);
	else if (fscanf(file, "%lf", &earlier) == 1 && earlier > start - PATIENCE / 2)
		start = earlier;
	fclose(file);
	return start;
}

int main(int arguments, char **argument)
{
	const char *option = arguments == 2 ? argument[1] : "";
	char before[1024] = "", after[1024], path[64];
	struct picture falcon = {0};
	double looked = 0, wait;
	int left = 0, top = 0, last = -1, from = 0, to = 0, covered = 0;

	if (!strcmp(option, "--free-console"))
		return free_console();
	login = !strcmp(option, "--login");
	int flying = take_over(&left, &top);
	double start = flight_began();

	if (login) {
		/* The login screen loads as soon as this process ends. Its child flies the falcon. */
		if (!flying || fork())
			_exit(!flying);
		setsid();
		XSetErrorHandler(ignore);
	} else if (access("/run/valcon-basic-picture", F_OK)) {
		/* Otherwise the display's card has no driver (see graphics/), and what another card shows says nothing. */
		shown(before, sizeof before);
	}
	while (!covered && now() < start + PATIENCE) {
		double begin = now();
		if (begin > looked + .2) {
			looked = begin;
			if (login) {
				covered = login_screen_opened();
			} else if (!*before) {
				covered = display_server_started();
			} else {
				shown(after, sizeof after);
				covered = flying ? strcmp(before, after) != 0 : !strstr(after, "plymouthd");
			}
		}
		wait = .2;
		if (flying) {
			int number = (begin - start) * PER_SECOND;
			if (number >= FIRST)
				number = FIRST + (number - ARRIVAL) % ROUND;
			snprintf(path, sizeof path, "%s/%d.png", login ? LOGIN : BOOT, number);
			if (number != last && load(&falcon, path)) {
				falcon.x = left + place[number][0];
				falcon.y = top + place[number][1];
				int first = from, end = to;
				from = falcon.y < 0 ? 0 : falcon.y;
				to = falcon.y + falcon.height > (int)mode.yres ? (int)mode.yres : falcon.y + falcon.height;
				if (last < 0 || from < first)
					first = from;
				if (to > end)
					end = to;
				memcpy(screen + (size_t)first * memory.line_length, still + (size_t)first * memory.line_length,
				       (size_t)(end - first) * memory.line_length);
				lay(&falcon, screen);
				free(falcon.pixels);
				put(first, end);
			}
			last = number;
			/* The starting system goes first: at most a quarter of one processor for the falcon. */
			wait = start + (int)((now() - start) * PER_SECOND + 1) / (double)PER_SECOND - now();
			if (wait < 3 * (now() - begin))
				wait = 3 * (now() - begin);
			/* A virtual machine may have been paused just now, and its clock then jumps. */
			if (wait > 1)
				wait = 1;
		}
		usleep(wait * 1e6);
	}

	/* The lit mark, without the falcon, waits behind everything that comes and goes from now on. */
	if (flying)
		memcpy(screen, still, size);
	if (login) {
		/* The login screen closes as soon as the password is right. The server then shows the background
		   of its root window, until the desktop takes the display. */
		Window root = DefaultRootWindow(server);
		GC pen = DefaultGC(server, DefaultScreen(server));
		Pixmap background = XCreatePixmap(server, root, mode.xres, mode.yres, image->depth);
		XPutImage(server, background, pen, image, 0, 0, 0, 0, mode.xres, mode.yres);
		XSetWindowBackgroundPixmap(server, root, background);
		XCloseDisplay(server);
		return execl("/usr/bin/rm", "rm", "-rf", LOGIN, NULL);
	}
	/* The kernel shows this framebuffer again when a display server has ended. */
	if (flying)
		put(0, mode.yres);
	/* The option fbcon=map:9 keeps the text console off the screen. It stays off, because it would paint
	   over the mark as soon as the desktop starts; getty@.service.d turns it on when someone opens one.
	   Without a login screen or a desktop it has to come back now. */
	execl("/bin/sh", "sh", "-c", covered ? "plymouth quit --retain-splash; rm -rf /run/valcon-startup"
					     : "plymouth quit; rm -rf /run/valcon-startup; con2fbmap 1 0", NULL);
	return 1;
}
