/* Keep the falcon flying between the boot screen and the login screen or the desktop.
 *
 * Without options it ends the boot screen. Plymouth has to leave the display before a display server
 * starts, and that one needs some seconds for its first picture. Until then this program draws the
 * scene on the kernel's own framebuffer, which stays visible until a display server shows something
 * and which nobody has to give up first. It takes over in the middle of the falcon's flight and
 * returns as soon as the display is free. Its child flies the falcon.
 *
 * --login does the same on the root window of the login screen's X server, until the login screen has
 * loaded. valcon-login-start runs it.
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
#include <poll.h>
#include <png.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/inotify.h>
#include <sys/ioctl.h>
#include <sys/resource.h>
#include <time.h>
#include <unistd.h>

#include "scene.h"

#define BOOT "/run/valcon-startup"
#define LOGIN "/run/valcon-login"
#define PLACE "/run/valcon-falcon" /* Where the falcon is, so that --login and Splash.qml go on from there. */
#define PICTURES (FIRST + ROUND)
#define PATIENCE 120 /* Seconds. Later something is wrong, and the console is more useful. */

/* A picture with a palette: one byte for each pixel, and the colors of these. */
struct picture { int x, y, width, height; uint8_t *pixels; uint32_t colors[256]; };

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
	png.format = PNG_FORMAT_BGRA_COLORMAP;
	picture->width = png.width;
	picture->height = png.height;
	picture->pixels = malloc(PNG_IMAGE_SIZE(png));
	if (picture->pixels && png_image_finish_read(&png, NULL, picture->pixels, 0, picture->colors))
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
			const uint8_t *from = (const uint8_t *)&picture->colors[picture->pixels[(size_t)row * picture->width + column]];
			if (x < 0 || x >= (int)mode.xres || !from[3])
				continue;
			for (int c = 0; c < 3; c++)
				line[4 * x + c] = (from[c] * from[3] + line[4 * x + c] * (255 - from[3]) + 127) / 255;
		}
	}
}

/* Copy rows of the screen to the display. One write is one change, so nothing flickers. An X server
   also takes only the middle of them, as wide as the scene, which is less work. */
static void put(int from, int to)
{
	if (from < 0)
		from = 0;
	if (to > (int)mode.yres)
		to = mode.yres;
	if (from >= to)
		return;
	if (server) {
		int width = mode.xres < WIDTH ? (int)mode.xres : WIDTH, x = ((int)mode.xres - width) / 2;
		XPutImage(server, DefaultRootWindow(server), DefaultGC(server, DefaultScreen(server)), image, x, from, x, from,
			  width, to - from);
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

/* Draw the scene without the falcon, as Plymouth shows it. Returns whether the falcon can fly here. */
static int prepare(int *left, int *top)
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
		free(part.pixels);
	}
	memcpy(screen, still, size);
	return 1;
}

/* The next picture of the flight. The last round repeats. */
static int after(int number, int step)
{
	number += step;
	return number < PICTURES ? number : FIRST + (number - FIRST) % ROUND;
}

/* Which of the falcon's pictures the boot screen shows now. It opens each one when its time comes. */
static int boot_screen_shows(void)
{
	union { struct inotify_event event; char bytes[4096]; } news;
	struct pollfd wait = {.fd = inotify_init1(IN_CLOEXEC), .events = POLLIN};
	int number = -1;

	if (wait.fd < 0)
		return -1;
	if (inotify_add_watch(wait.fd, BOOT, IN_OPEN) >= 0 && poll(&wait, 1, 150) > 0) {
		ssize_t length = read(wait.fd, &news, sizeof news);
		for (char *at = news.bytes; at < news.bytes + length;) {
			struct inotify_event *event = (struct inotify_event *)at;
			int k;
			if (event->len && sscanf(event->name, "%d.png", &k) == 1 && k >= 0 && k < PICTURES)
				number = k;
			at += sizeof *event + event->len;
		}
	}
	close(wait.fd);
	return number;
}

/* Where the falcon was when the flight before this one ended. After a logout this is long ago. */
static int flight_before(void)
{
	double when;
	int number = 0;
	FILE *file = fopen(PLACE, "r");

	if (!file)
		return 0;
	if (fscanf(file, "%d %lf", &number, &when) != 2 || now() < when || now() > when + PATIENCE / 2)
		number = 0;
	fclose(file);
	return number < 0 || number >= PICTURES ? 0 : number;
}

/* Note where the falcon is, with the time since the computer started and with the time of day. */
static void note(int number)
{
	static int file = -1;
	struct timespec t;
	char text[80];

	if (file < 0)
		file = open(PLACE, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0644);
	clock_gettime(CLOCK_REALTIME, &t);
	int length = snprintf(text, sizeof text, "%-6d %18.3f %18.3f\n", number, now(), t.tv_sec + t.tv_nsec / 1e9);
	if (file >= 0 && pwrite(file, text, length, 0) < 0)
		perror(PLACE);
}

/* Show one picture of the falcon. Those of the round stay in memory, because they come again. */
static void show(int number, int left, int top)
{
	static struct picture pictures[PICTURES];
	static int from, to; /* The rows with the picture before this one. */
	struct picture *falcon = &pictures[number];
	char path[64];

	snprintf(path, sizeof path, "%s/%d.png", login ? LOGIN : BOOT, number);
	if (!falcon->pixels && !load(falcon, path))
		return;
	falcon->x = left + place[number][0];
	falcon->y = top + place[number][1];
	int first = falcon->y < 0 ? 0 : falcon->y;
	int end = falcon->y + falcon->height > (int)mode.yres ? (int)mode.yres : falcon->y + falcon->height;
	int upper = to > from && from < first ? from : first, lower = to > end ? to : end;
	memcpy(screen + (size_t)upper * memory.line_length, still + (size_t)upper * memory.line_length,
	       (size_t)(lower - upper) * memory.line_length);
	lay(falcon, screen);
	put(upper, lower);
	from = first;
	to = end;
	if (number < FIRST) {
		free(falcon->pixels);
		falcon->pixels = NULL;
	}
}

/* Plymouth leaves the console in graphics mode. The kernel refuses to switch away from such a console
   unless a program manages it, so Xorg, which runs the login screen, would wait forever for its own. */
static void free_console(void)
{
	struct vt_mode console = {0};
	int file = open("/dev/tty0", O_RDWR | O_NOCTTY | O_CLOEXEC);

	if (file < 0 || ioctl(file, VT_GETMODE, &console)
	    || (console.mode == VT_AUTO && ioctl(file, KDSETMODE, KD_TEXT)))
		perror("/dev/tty0");
}

/* Whether the login screen or the desktop has covered this flight. */
static int covered(const char *before, int flying)
{
	char text[1024];

	if (login)
		return login_screen_opened();
	if (!*before)
		return display_server_started();
	shown(text, sizeof text);
	return flying ? strcmp(before, text) != 0 : !strstr(text, "plymouthd");
}

int main(int arguments, char **argument)
{
	const double tick = 1. / PER_SECOND;
	char before[1024] = "";
	int left = 0, top = 0, number, step = 1, ended = 0;

	login = arguments == 2 && !strcmp(argument[1], "--login");
	/* It needs little time, but at the right moment, while everything else starts too. */
	setpriority(PRIO_PROCESS, 0, -10);
	int flying = prepare(&left, &top);
	if (login) {
		if (!flying)
			return 1;
		number = flight_before();
		put(0, mode.yres);
	} else {
		number = flying ? boot_screen_shows() : -1;
		if (flying && number < 0)
			number = FIRST; /* It waits for a passphrase or shows text. */
		if (!flying && system("plymouth update --status=valcon-alone && sleep .05"))
			fprintf(stderr, "The boot screen doesn't answer.\n");
		if (system("plymouth deactivate"))
			fprintf(stderr, "The boot screen doesn't leave.\n");
		if (flying) {
			show(number = after(number, 1), left, top);
			put(0, mode.yres);
			flying = !ioctl(framebuffer, FBIOPAN_DISPLAY, &mode); /* Fails when a display server was faster. */
		}
		free_console();
		/* With this file the display's card has no driver (see graphics/), and what another card shows says nothing. */
		if (access("/run/valcon-basic-picture", F_OK))
			shown(before, sizeof before);
	}
	/* What comes next can start as soon as this process ends. Its child flies the falcon. */
	pid_t child = fork();
	if (child)
		_exit(child < 0);
	setsid();
	if (login)
		XSetErrorHandler(ignore);

	double start = now(), due = start, looked = start, work = 0;
	while (!ended && now() < start + PATIENCE) {
		double begin = now();
		if (flying) {
			show(number, left, top);
			note(number);
			number = after(number, step);
		}
		/* Not in every round, because it takes longer than a picture. */
		if (begin > looked + .2) {
			looked = begin;
			ended = covered(before, flying);
		}
		/* All steps are alike, because the eye sees an uneven one as a stutter. A computer that needs
		   longer for a picture takes longer steps, and after a delay the falcon goes on from where it is. */
		work += (now() - begin - work) / 8;
		step = work < .8 * tick * step && work > .6 * tick * (step - 1) ? step : work / (.7 * tick) + 1;
		if (step > PER_SECOND / 5)
			step = PER_SECOND / 5;
		due += tick * step;
		if (due < now())
			due = now();
		/* A virtual machine may have been paused just now, and its clock then jumps. */
		if (due > now() + 1)
			due = now() + tick * step;
		usleep(flying ? (due - now()) * 1e6 > 0 ? (due - now()) * 1e6 : 0 : 2e5);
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
	execl("/bin/sh", "sh", "-c", ended ? "plymouth quit --retain-splash; rm -rf /run/valcon-startup"
					     : "plymouth quit; rm -rf /run/valcon-startup; con2fbmap 1 0", NULL);
	return 1;
}
